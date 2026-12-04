import time

from fastapi import FastAPI, HTTPException

from app.agent.graph import auditor_graph
from app.schemas import ClaimAuditReport, ClaimAuditRequest

app = FastAPI(
    title="FHIR Claims AI Auditor",
    description="Multi-step LangGraph + RAG auditor for FHIR healthcare claims.",
    version="1.0.0",
)


@app.get("/health")
def health_check():
    return {"status": "healthy", "engine": "LangGraph + Gemini + in-memory vector RAG"}


@app.post("/api/v1/claims/audit", response_model=ClaimAuditReport)
async def audit_claim(request: ClaimAuditRequest):
    start = time.perf_counter()
    try:
        result = await auditor_graph.ainvoke(
            {
                "claim_id": request.claim_id,
                "fhir_payload": request.fhir_payload,
                "extracted_summary": "",
                "retrieved_rules": [],
                "risk_score": 0,
                "status": "APPROVED_FOR_SUBMISSION",
                "findings": [],
            }
        )
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return ClaimAuditReport(
            claim_id=request.claim_id,
            risk_score=result["risk_score"],
            status=result["status"],
            retrieved_rules_applied=[r.splitlines()[0] for r in result["retrieved_rules"]],
            findings=result["findings"],
            latency_ms=elapsed_ms,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Audit pipeline failed: {exc}") from exc
