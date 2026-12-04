import json
import os
from functools import lru_cache
from typing import Any, TypedDict

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from app.rag.store import rule_store
from app.schemas import ViolationFinding

load_dotenv()

# The only item-level extension accepted as a prior-authorization reference.
# The standard FHIR R4 location, Claim.insurance[].preAuthRef, is always accepted.
PRIOR_AUTH_EXTENSION_URL = "http://example.org/fhir/StructureDefinition/prior-authorization-ref"


class AuditState(TypedDict):
    claim_id: str
    fhir_payload: dict
    extracted_summary: str
    retrieved_rules: list[str]
    risk_score: int
    status: str
    findings: list[dict]


class LlmAuditDecision(BaseModel):
    risk_score: int
    status: str
    findings: list[ViolationFinding]


@lru_cache(maxsize=1)
def get_llm() -> ChatGoogleGenerativeAI:
    """Create the chat model on first use so the app can import without an API key."""
    return ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
        temperature=0,
        google_api_key=os.getenv("GEMINI_API_KEY"),
    )


def claim_prior_auth_refs(payload: dict[str, Any]) -> list[str]:
    """Prior-authorization references from Claim.insurance[].preAuthRef."""
    return [
        ref
        for insurance in payload.get("insurance", [])
        for ref in insurance.get("preAuthRef", [])
        if ref
    ]


def item_prior_auth_refs(item: dict[str, Any]) -> list[str]:
    """Prior-authorization references from item extensions with the named prior-auth URL."""
    return [
        ext["valueString"]
        for ext in item.get("extension", [])
        if ext.get("url") == PRIOR_AUTH_EXTENSION_URL and ext.get("valueString")
    ]


def _currency(item: dict[str, Any]) -> str:
    unit = item.get("unitPrice", {}).get("currency")
    net = item.get("net", {}).get("currency")
    if unit and unit == net:
        return unit
    return f"{unit or 'MISSING'}/{net or 'MISSING'}"


def extract_claim_features(payload: dict[str, Any]) -> dict[str, Any]:
    """Pull out the claim fields used to retrieve relevant rules."""
    claim_refs = claim_prior_auth_refs(payload)
    items = []
    for item in payload.get("item", []):
        refs = item_prior_auth_refs(item) + claim_refs
        for coding in item.get("productOrService", {}).get("coding", []):
            items.append(
                {
                    "sequence": item.get("sequence"),
                    "code": coding.get("code"),
                    "servicedDate": item.get("servicedDate"),
                    "quantity": item.get("quantity", {}).get("value"),
                    "unitPrice": item.get("unitPrice", {}).get("value"),
                    "net": item.get("net", {}).get("value"),
                    "currency": _currency(item),
                    "has_preauth": bool(refs),
                    "preauth_refs": refs,
                }
            )
    return {
        "provider_id": payload.get("provider", {}).get("identifier", {}).get("value", "MISSING"),
        "insurer_id": payload.get("insurer", {}).get("identifier", {}).get("value", "MISSING"),
        "claim_preauth_refs": claim_refs,
        "diagnoses": [
            c.get("code")
            for d in payload.get("diagnosis", [])
            for c in d.get("diagnosisCodeableConcept", {}).get("coding", [])
        ],
        "items": items,
    }


def extract_features_node(state: AuditState) -> dict:
    f = extract_claim_features(state["fhir_payload"])
    summary = (
        f"Provider ID: {f['provider_id']}, Insurer ID: {f['insurer_id']}, "
        f"Claim prior-auth refs: {f['claim_preauth_refs']}, "
        f"Diagnoses: {f['diagnoses']}, Line Items: {f['items']}"
    )
    return {"extracted_summary": summary}


def retrieve_rules_node(state: AuditState) -> dict:
    rules = rule_store.retrieve_rules(state["extracted_summary"], top_k=4)
    return {"retrieved_rules": rules}


def audit_and_patch_node(state: AuditState) -> dict:
    structured_llm = get_llm().with_structured_output(LlmAuditDecision)
    rules_context = "\n\n".join(state["retrieved_rules"])
    prompt = f"""You are a senior healthcare claims compliance auditor reviewing HL7 FHIR R4 Claim resources.
Audit the following FHIR Claim JSON strictly against the retrieved claim rules.

RETRIEVED RULES:
{rules_context}

FHIR CLAIM PAYLOAD:
{json.dumps(state["fhir_payload"], indent=2)}

Instructions:
1. Identify every rule violation accurately. Do not invent rules outside the provided context.
2. Calculate a risk_score (0-100).
3. Set status to APPROVED_FOR_SUBMISSION (0 violations), REQUIRES_CORRECTION (minor/fixable issues), or HIGH_REJECTION_RISK (critical violation such as missing prior authorization or missing provider/insurer identifiers).
4. For each violation, provide a concrete corrective JSON patch snippet.
"""
    decision: LlmAuditDecision = structured_llm.invoke(prompt)
    return {
        "risk_score": decision.risk_score,
        "status": decision.status,
        "findings": [f.model_dump() for f in decision.findings],
    }


builder = StateGraph(AuditState)
builder.add_node("extract_features", extract_features_node)
builder.add_node("retrieve_rules", retrieve_rules_node)
builder.add_node("audit_and_patch", audit_and_patch_node)

builder.add_edge(START, "extract_features")
builder.add_edge("extract_features", "retrieve_rules")
builder.add_edge("retrieve_rules", "audit_and_patch")
builder.add_edge("audit_and_patch", END)

auditor_graph = builder.compile()
