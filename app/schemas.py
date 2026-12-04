from typing import Any, Literal

from pydantic import BaseModel, Field


class ClaimAuditRequest(BaseModel):
    claim_id: str = Field(..., json_schema_extra={"example": "CLM-DEMO-003"})
    claim_type: Literal["institutional", "oral", "pharmacy", "professional", "vision"] = (
        "professional"
    )
    fhir_payload: dict[str, Any] = Field(
        ...,
        json_schema_extra={
            "example": {
                "resourceType": "Claim",
                "id": "CLM-DEMO-003",
                "provider": {"identifier": {"value": "PROV-DEMO-003"}},
                "diagnosis": [{"diagnosisCodeableConcept": {"coding": [{"code": "E11"}]}}],
                "item": [
                    {
                        "sequence": 1,
                        "productOrService": {"coding": [{"code": "IMG-MRI-SPINE"}]},
                        "net": {"value": 2200, "currency": "USD"},
                    }
                ],
            }
        },
    )


class ViolationFinding(BaseModel):
    rule_id: str = Field(..., description="Rule identifier e.g. CLM-001")
    rejection_code: str = Field(..., description="Rejection code defined by the rule e.g. PA-001")
    severity: Literal["HIGH", "MEDIUM", "LOW"]
    explanation: str
    json_patch_suggestion: dict[str, Any] = Field(
        ..., description="Corrective JSON snippet to fix the claim"
    )


class ClaimAuditReport(BaseModel):
    claim_id: str
    risk_score: int = Field(..., ge=0, le=100, description="0 = clean, 100 = guaranteed rejection")
    status: Literal["APPROVED_FOR_SUBMISSION", "REQUIRES_CORRECTION", "HIGH_REJECTION_RISK"]
    retrieved_rules_applied: list[str]
    findings: list[ViolationFinding]
    latency_ms: float
