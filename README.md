# FHIR Claims Audit Agent

An agentic AI service that audits HL7 FHIR R4 `Claim` resources against compliance rules before submission, and explains every issue with a risk score and a corrective JSON patch.

## Problem → Solution

Healthcare claims are often rejected for avoidable reasons: a missing prior-authorization reference, a line total that doesn't add up, or a service date outside the billing period. Each rejection costs a resubmission cycle.

This service checks a claim before it is submitted. A LangGraph pipeline pulls out the claim's key features, uses RAG to find the relevant rules, and asks Gemini for a structured audit. It returns a risk score, a status and a JSON patch for each finding, so a billing system or a person can fix the claim before it goes out.

## Demo

> **TODO:** A live demo and UI walkthrough will be added here.

## Architecture

```mermaid
graph LR
    A[FHIR R4 Claim JSON] --> B[FastAPI endpoint]
    B --> C[LangGraph: Extract features]
    C --> D[LangGraph: RAG rule retrieval]
    D --> E[LangGraph: Gemini structured audit]
    E --> F[Risk score, status and JSON patches]
```

1. **Extract features**: summarises the provider and insurer identifiers, diagnosis codes and line items (code, service date, quantity, unit price, net amount, currency and prior-authorization references from `insurance.preAuthRef` or a named item extension).
2. **RAG rule retrieval**: embeds the rule book with `gemini-embedding-001` into an in-memory vector store and retrieves the rules most relevant to the claim summary.
3. **Structured audit**: a Gemini chat model audits the full claim against the retrieved rules only. Its output is parsed into typed Pydantic models: risk score (0–100), status and findings with JSON patch suggestions.

## Tech Stack

| Area | Tools |
|---|---|
| API | Python 3.12+, FastAPI, Uvicorn, Pydantic v2 |
| Agent orchestration | LangGraph |
| LLM and embeddings | Google Gemini via `langchain-google-genai` |
| Retrieval | LangChain `InMemoryVectorStore` |
| Data standard | HL7 FHIR R4 (`Claim` resource) |
| Packaging | Docker |

## Quickstart

Prerequisites: Python 3.12+ and a [Google AI Studio](https://aistudio.google.com/) API key.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then set GEMINI_API_KEY in .env
uvicorn app.main:app --reload
```

Interactive API docs: http://localhost:8000/docs

The files in `samples/` are raw FHIR `Claim` resources. The API expects them wrapped in a request body, which `jq` can do:

```bash
jq '{claim_id: .id, fhir_payload: .}' samples/claim-03-high-risk.json \
  | curl -s -X POST http://localhost:8000/api/v1/claims/audit \
      -H "Content-Type: application/json" -d @-
```

| Sample | Scenario | Expected status |
|---|---|---|
| `samples/claim-01-clean.json` | Complete claim with a valid prior authorization | `APPROVED_FOR_SUBMISSION` |
| `samples/claim-02-minor-issues.json` | Arithmetic error, service date outside the billable period, missing currency | `REQUIRES_CORRECTION` |
| `samples/claim-03-high-risk.json` | No insurer, malformed prior-authorization reference, duplicate imaging line | `HIGH_REJECTION_RISK` |

### Docker

```bash
docker build -t fhir-claims-audit-agent .
docker run -p 8000:8000 --env-file .env fhir-claims-audit-agent
```

## Example Response

Response for `samples/claim-03-high-risk.json` (trimmed to two of four findings):

```json
{
  "claim_id": "CLM-DEMO-003",
  "risk_score": 85,
  "status": "HIGH_REJECTION_RISK",
  "retrieved_rules_applied": [
    "# Rule CLM-007: Duplicate Line Items",
    "# Rule CLM-001: Prior Authorization for High-Cost Line Items",
    "# Rule CLM-002: Provider and Insurer Identification",
    "# Rule CLM-004: Line Item Net Amount Arithmetic"
  ],
  "findings": [
    {
      "rule_id": "CLM-001",
      "rejection_code": "PA-001",
      "severity": "HIGH",
      "explanation": "Line item 1 has a net amount of 2400.0 USD (> 1000) but is missing the prior-authorization reference extension matching pattern PA-DEMO-######.",
      "json_patch_suggestion": {
        "op": "add",
        "path": "/item/0/extension",
        "value": [
          {
            "url": "http://example.org/fhir/StructureDefinition/prior-authorization-ref",
            "valueString": "PA-DEMO-000123"
          }
        ]
      }
    },
    {
      "rule_id": "CLM-007",
      "rejection_code": "DUP-007",
      "severity": "MEDIUM",
      "explanation": "Line item 2 is a duplicate of line item 1, sharing the same productOrService code (IMG-MRI-SPINE), servicedDate (2026-05-20), and unitPrice (2400.0).",
      "json_patch_suggestion": { "op": "remove", "path": "/item/1" }
    }
  ],
  "latency_ms": 11120.85
}
```

Status values: `APPROVED_FOR_SUBMISSION`, `REQUIRES_CORRECTION`, `HIGH_REJECTION_RISK`.

## Project Structure

```
app/
  main.py            FastAPI app: /health and /api/v1/claims/audit
  schemas.py         Request and response models
  agent/graph.py     LangGraph pipeline: extract -> retrieve -> audit
  rag/store.py       Rule loading, embedding and retrieval
data/
  claim_rules.md     Rule book, one "# Rule <ID>: <title>" section per rule
samples/             Synthetic FHIR R4 Claim resources
Dockerfile
requirements.txt
.env.example
```

To change the rules, edit `data/claim_rules.md`. Each rule must start with a `# Rule ` heading, because the store splits the file on that marker.

## Roadmap

- [ ] Unit and API tests with GitHub Actions CI
- [ ] Evaluation harness measuring finding precision and recall against labelled claims
- [ ] Self-check loop that validates the model's findings and patches before returning them
- [ ] Persistent vector store instead of re-embedding the rules on startup
- [ ] Web UI and hosted live demo
- [ ] Integration with a FHIR validation service for structural checks

## Disclaimer

All rules, codes, identifiers and claims in this repository are synthetic and invented for demonstration. This project is not affiliated with, endorsed by or based on the policies of any payer, regulator or government body. It is not intended for production use with real patient data.
