import pytest
from fastapi.testclient import TestClient

from app import main
from app.schemas import ClaimAuditReport

AUDIT_URL = "/api/v1/claims/audit"

GRAPH_RESULT = {
    "risk_score": 25,
    "status": "REQUIRES_CORRECTION",
    "retrieved_rules": ["# Rule CLM-004: Line Item Net Amount Arithmetic\nBody."],
    "findings": [
        {
            "rule_id": "CLM-004",
            "rejection_code": "AMT-004",
            "severity": "MEDIUM",
            "explanation": "2 x 40 != 90",
            "json_patch_suggestion": {"op": "replace", "path": "/item/1/net/value", "value": 80},
        }
    ],
}


class FakeGraph:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.states = result, error, []

    async def ainvoke(self, state):
        self.states.append(state)
        if self.error:
            raise self.error
        return self.result


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.fixture
def fake_graph(monkeypatch):
    fake = FakeGraph(result=GRAPH_RESULT)
    monkeypatch.setattr(main, "auditor_graph", fake)
    return fake


def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_valid_claim_returns_report(client, fake_graph, minor_claim):
    response = client.post(
        AUDIT_URL, json={"claim_id": "CLM-DEMO-002", "fhir_payload": minor_claim}
    )

    assert response.status_code == 200
    report = ClaimAuditReport.model_validate(response.json())
    assert report.claim_id == "CLM-DEMO-002"
    assert report.status == "REQUIRES_CORRECTION"
    assert report.retrieved_rules_applied == ["# Rule CLM-004: Line Item Net Amount Arithmetic"]
    assert report.findings[0].rejection_code == "AMT-004"
    assert report.latency_ms >= 0

    (state,) = fake_graph.states
    assert state["claim_id"] == "CLM-DEMO-002"
    assert state["fhir_payload"] == minor_claim
    assert state["extracted_summary"] == ""


def test_invalid_json_returns_422(client, fake_graph):
    response = client.post(
        AUDIT_URL, content="{not valid json", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert fake_graph.states == []


def test_missing_body_returns_422(client, fake_graph):
    response = client.post(AUDIT_URL)

    assert response.status_code == 422
    assert fake_graph.states == []


@pytest.mark.parametrize(
    "body",
    [
        {"claim_id": "CLM-1"},
        {"fhir_payload": {"resourceType": "Claim"}},
        {"claim_id": "CLM-1", "fhir_payload": "not an object"},
        {"claim_id": "CLM-1", "fhir_payload": {}, "claim_type": "unknown"},
    ],
)
def test_invalid_body_returns_422(client, fake_graph, body):
    assert client.post(AUDIT_URL, json=body).status_code == 422
    assert fake_graph.states == []


def test_pipeline_error_returns_500(client, monkeypatch):
    monkeypatch.setattr(main, "auditor_graph", FakeGraph(error=RuntimeError("model unavailable")))

    response = client.post(AUDIT_URL, json={"claim_id": "CLM-1", "fhir_payload": {}})

    assert response.status_code == 500
    assert response.json()["detail"] == "Audit pipeline failed: model unavailable"


def test_invalid_llm_status_returns_500(client, monkeypatch):
    bad = GRAPH_RESULT | {"status": "MAYBE"}
    monkeypatch.setattr(main, "auditor_graph", FakeGraph(result=bad))

    response = client.post(AUDIT_URL, json={"claim_id": "CLM-1", "fhir_payload": {}})

    assert response.status_code == 500
    assert response.json()["detail"].startswith("Audit pipeline failed:")
