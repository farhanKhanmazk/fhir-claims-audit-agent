"""End-to-end tests against the real Gemini API.

Skipped by default (see addopts in pyproject.toml). Run with: pytest -m live
"""

import os

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import ClaimAuditReport

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
        reason="GEMINI_API_KEY is not set",
    ),
]


@pytest.mark.parametrize(
    ("fixture_name", "expected_status"),
    [
        ("clean_claim", "APPROVED_FOR_SUBMISSION"),
        ("minor_claim", "REQUIRES_CORRECTION"),
        ("high_risk_claim", "HIGH_REJECTION_RISK"),
    ],
)
def test_live_audit_status(request, fixture_name, expected_status):
    claim = request.getfixturevalue(fixture_name)

    response = TestClient(app).post(
        "/api/v1/claims/audit", json={"claim_id": claim["id"], "fhir_payload": claim}
    )

    assert response.status_code == 200, response.text
    report = ClaimAuditReport.model_validate(response.json())
    assert report.status == expected_status
