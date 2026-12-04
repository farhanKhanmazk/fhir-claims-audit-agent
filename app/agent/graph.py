import json
import os
from typing import TypedDict
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, START, END
from pydantic import BaseModel
from app.rag.store import rule_store
from app.schemas import ViolationFinding

load_dotenv()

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

llm = ChatGoogleGenerativeAI(
    model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
    temperature=0,
    google_api_key=os.getenv("GEMINI_API_KEY")
)

def extract_features_node(state: AuditState) -> dict:
    payload = state["fhir_payload"]
    provider_id = payload.get("provider", {}).get("identifier", {}).get("value", "MISSING")
    insurer_id = payload.get("insurer", {}).get("identifier", {}).get("value", "MISSING")
    diagnoses = [
        c.get("code")
        for d in payload.get("diagnosis", [])
        for c in d.get("diagnosisCodeableConcept", {}).get("coding", [])
    ]
    items = [
        {
            "code": c.get("code"),
            "net": item.get("net", {}).get("value"),
            "has_preauth": "extension" in item
        }
        for item in payload.get("item", [])
        for c in item.get("productOrService", {}).get("coding", [])
    ]
    summary = (
        f"Provider ID: {provider_id}, Insurer ID: {insurer_id}, "
        f"Diagnoses: {diagnoses}, Line Items: {items}"
    )
    return {"extracted_summary": summary}

def retrieve_rules_node(state: AuditState) -> dict:
    rules = rule_store.retrieve_rules(state["extracted_summary"], top_k=4)
    return {"retrieved_rules": rules}

def audit_and_patch_node(state: AuditState) -> dict:
    structured_llm = llm.with_structured_output(LlmAuditDecision)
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
        "findings": [f.model_dump() for f in decision.findings]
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