import pytest

from app.agent import graph
from app.agent.graph import LlmAuditDecision, auditor_graph
from app.schemas import ClaimAuditReport, ViolationFinding

RULES = [
    "# Rule CLM-001: Prior Authorization for High-Cost Line Items\nBody one.",
    "# Rule CLM-002: Provider and Insurer Identification\nBody two.",
]

DECISION = LlmAuditDecision(
    risk_score=85,
    status="HIGH_REJECTION_RISK",
    findings=[
        ViolationFinding(
            rule_id="CLM-002",
            rejection_code="ID-002",
            severity="HIGH",
            explanation="Insurer identifier is missing.",
            json_patch_suggestion={
                "op": "add",
                "path": "/insurer",
                "value": {"identifier": {"value": "INS-DEMO-001"}},
            },
        )
    ],
)


class FakeRetriever:
    def __init__(self):
        self.calls = []

    def retrieve_rules(self, query: str, top_k: int = 3) -> list[str]:
        self.calls.append((query, top_k))
        return RULES


class FakeStructuredLlm:
    def __init__(self):
        self.prompts = []

    def invoke(self, prompt: str) -> LlmAuditDecision:
        self.prompts.append(prompt)
        return DECISION


class FakeLlm:
    def __init__(self):
        self.structured = FakeStructuredLlm()
        self.schemas = []

    def with_structured_output(self, schema):
        self.schemas.append(schema)
        return self.structured


@pytest.fixture
def fakes(monkeypatch):
    retriever, llm = FakeRetriever(), FakeLlm()
    monkeypatch.setattr(graph, "rule_store", retriever)
    monkeypatch.setattr(graph, "get_llm", lambda: llm)
    return retriever, llm


def initial_state(claim: dict) -> dict:
    return {
        "claim_id": claim["id"],
        "fhir_payload": claim,
        "extracted_summary": "",
        "retrieved_rules": [],
        "risk_score": 0,
        "status": "APPROVED_FOR_SUBMISSION",
        "findings": [],
    }


def test_state_flows_through_all_nodes(fakes, high_risk_claim):
    retriever, llm = fakes

    result = auditor_graph.invoke(initial_state(high_risk_claim))

    # extract_features -> retrieve_rules: the summary is the retrieval query.
    assert retriever.calls == [(result["extracted_summary"], 4)]
    assert "Provider ID: PROV-DEMO-003" in result["extracted_summary"]
    assert "Insurer ID: MISSING" in result["extracted_summary"]

    # retrieve_rules -> audit_and_patch: rules and payload reach the prompt.
    assert result["retrieved_rules"] == RULES
    assert llm.schemas == [LlmAuditDecision]
    (prompt,) = llm.structured.prompts
    assert "HL7 FHIR R4 Claim resources" in prompt
    assert all(rule in prompt for rule in RULES)
    assert '"id": "CLM-DEMO-003"' in prompt

    # audit_and_patch -> END: the decision lands in the state.
    assert result["risk_score"] == 85
    assert result["status"] == "HIGH_REJECTION_RISK"
    assert result["findings"] == [f.model_dump() for f in DECISION.findings]


def test_graph_output_matches_report_schema(fakes, clean_claim):
    result = auditor_graph.invoke(initial_state(clean_claim))

    report = ClaimAuditReport(
        claim_id=result["claim_id"],
        risk_score=result["risk_score"],
        status=result["status"],
        retrieved_rules_applied=[r.splitlines()[0] for r in result["retrieved_rules"]],
        findings=result["findings"],
        latency_ms=1.0,
    )

    assert report.retrieved_rules_applied == [
        "# Rule CLM-001: Prior Authorization for High-Cost Line Items",
        "# Rule CLM-002: Provider and Insurer Identification",
    ]
    assert report.findings[0].rejection_code == "ID-002"


def test_get_llm_defaults_and_override(monkeypatch):
    created = []
    monkeypatch.setattr(graph, "ChatGoogleGenerativeAI", lambda **kw: created.append(kw) or kw)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    graph.get_llm.cache_clear()
    assert graph.get_llm() is graph.get_llm()  # cached
    monkeypatch.setenv("GEMINI_MODEL", "gemini-custom")
    graph.get_llm.cache_clear()
    graph.get_llm()

    assert created == [
        {"model": "gemini-3.5-flash", "temperature": 0, "google_api_key": "test-key"},
        {"model": "gemini-custom", "temperature": 0, "google_api_key": "test-key"},
    ]
