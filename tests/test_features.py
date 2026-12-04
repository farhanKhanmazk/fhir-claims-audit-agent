import copy

import pytest

from app.agent.graph import (
    PRIOR_AUTH_EXTENSION_URL,
    extract_claim_features,
    extract_features_node,
)


def make_claim(**overrides) -> dict:
    claim = {
        "resourceType": "Claim",
        "id": "CLM-TEST-001",
        "provider": {"identifier": {"value": "PROV-TEST-001"}},
        "insurer": {"identifier": {"value": "INS-TEST-001"}},
        "insurance": [{"sequence": 1, "focal": True, "coverage": {"reference": "Coverage/C1"}}],
        "diagnosis": [
            {"sequence": 1, "diagnosisCodeableConcept": {"coding": [{"code": "J06.9"}]}}
        ],
        "item": [
            {
                "sequence": 1,
                "productOrService": {"coding": [{"code": "IMG-MRI-KNEE"}]},
                "servicedDate": "2026-01-02",
                "quantity": {"value": 1},
                "unitPrice": {"value": 1500.0, "currency": "USD"},
                "net": {"value": 1500.0, "currency": "USD"},
            }
        ],
    }
    claim.update(overrides)
    return claim


# --- Samples -----------------------------------------------------------------


def test_clean_sample_features(clean_claim):
    f = extract_claim_features(clean_claim)

    assert f["provider_id"] == "PROV-DEMO-001"
    assert f["insurer_id"] == "INS-DEMO-001"
    assert f["claim_preauth_refs"] == ["PA-DEMO-000123"]
    assert f["diagnoses"] == ["S83.2"]
    assert [i["code"] for i in f["items"]] == ["CONS-ORTHO-NEW", "IMG-MRI-KNEE"]
    assert all(i["has_preauth"] for i in f["items"])
    assert all(i["currency"] == "USD" for i in f["items"])
    mri = f["items"][1]
    assert (mri["quantity"], mri["unitPrice"], mri["net"]) == (1, 1250.0, 1250.0)
    assert mri["servicedDate"] == "2026-03-04"


def test_minor_issues_sample_features(minor_claim):
    f = extract_claim_features(minor_claim)

    assert f["claim_preauth_refs"] == []
    assert not any(i["has_preauth"] for i in f["items"])
    hba1c, lipid = f["items"][1], f["items"][2]
    # Arithmetic error is visible to retrieval: 2 x 40 != 90.
    assert (hba1c["quantity"], hba1c["unitPrice"], hba1c["net"]) == (2, 40.0, 90.0)
    # Service date outside the 2026-04-10..2026-04-12 billable period.
    assert lipid["servicedDate"] == "2026-04-15"
    # Unit price has no currency.
    assert lipid["currency"] == "MISSING/USD"


def test_high_risk_sample_features(high_risk_claim):
    f = extract_claim_features(high_risk_claim)

    assert f["provider_id"] == "PROV-DEMO-003"
    assert f["insurer_id"] == "MISSING"
    assert f["diagnoses"] == ["Z00.0"]
    # The malformed reference is passed through so the rules can flag it.
    assert f["claim_preauth_refs"] == ["PA-12345"]
    assert all(i["preauth_refs"] == ["PA-12345"] for i in f["items"])
    codes = [i["code"] for i in f["items"]]
    assert codes == ["IMG-MRI-SPINE", "IMG-MRI-SPINE", "IMG-CT-ABD"]


# --- Edge cases --------------------------------------------------------------


def test_missing_provider_and_insurer():
    claim = make_claim()
    del claim["provider"]
    del claim["insurer"]

    f = extract_claim_features(claim)

    assert f["provider_id"] == "MISSING"
    assert f["insurer_id"] == "MISSING"


def test_no_prior_auth_anywhere():
    f = extract_claim_features(make_claim())

    assert f["claim_preauth_refs"] == []
    assert f["items"][0]["has_preauth"] is False


def test_empty_extension_list_is_not_prior_auth():
    claim = make_claim()
    claim["item"][0]["extension"] = []

    assert extract_claim_features(claim)["items"][0]["has_preauth"] is False


def test_unrelated_extension_is_not_prior_auth():
    claim = make_claim()
    claim["item"][0]["extension"] = [
        {"url": "http://example.org/fhir/StructureDefinition/something-else", "valueString": "X"}
    ]

    item = extract_claim_features(claim)["items"][0]
    assert item["has_preauth"] is False
    assert item["preauth_refs"] == []


def test_named_prior_auth_extension_counts():
    claim = make_claim()
    claim["item"][0]["extension"] = [
        {"url": "http://example.org/other", "valueString": "IGNORED"},
        {"url": PRIOR_AUTH_EXTENSION_URL, "valueString": "PA-DEMO-000777"},
    ]

    item = extract_claim_features(claim)["items"][0]
    assert item["has_preauth"] is True
    assert item["preauth_refs"] == ["PA-DEMO-000777"]


def test_named_extension_without_value_is_not_prior_auth():
    claim = make_claim()
    claim["item"][0]["extension"] = [{"url": PRIOR_AUTH_EXTENSION_URL}]

    assert extract_claim_features(claim)["items"][0]["has_preauth"] is False


def test_insurance_preauthref_covers_every_item():
    claim = make_claim()
    second = copy.deepcopy(claim["item"][0])
    second["sequence"] = 2
    claim["item"].append(second)
    claim["insurance"][0]["preAuthRef"] = ["PA-DEMO-000123"]

    f = extract_claim_features(claim)

    assert f["claim_preauth_refs"] == ["PA-DEMO-000123"]
    assert [i["has_preauth"] for i in f["items"]] == [True, True]


def test_preauthrefs_from_all_insurances_and_blank_refs_ignored():
    claim = make_claim(
        insurance=[
            {"sequence": 1, "preAuthRef": ["PA-DEMO-000001", ""]},
            {"sequence": 2, "preAuthRef": ["PA-DEMO-000002"]},
        ]
    )

    assert extract_claim_features(claim)["claim_preauth_refs"] == [
        "PA-DEMO-000001",
        "PA-DEMO-000002",
    ]


def test_item_and_claim_refs_are_combined():
    claim = make_claim()
    claim["insurance"][0]["preAuthRef"] = ["PA-DEMO-000123"]
    claim["item"][0]["extension"] = [
        {"url": PRIOR_AUTH_EXTENSION_URL, "valueString": "PA-DEMO-000456"}
    ]

    item = extract_claim_features(claim)["items"][0]
    assert item["preauth_refs"] == ["PA-DEMO-000456", "PA-DEMO-000123"]


@pytest.mark.parametrize(
    ("unit_currency", "net_currency", "expected"),
    [
        ("USD", "USD", "USD"),
        ("EUR", "USD", "EUR/USD"),
        (None, "USD", "MISSING/USD"),
        (None, None, "MISSING/MISSING"),
    ],
)
def test_currency_summary(unit_currency, net_currency, expected):
    claim = make_claim()
    item = claim["item"][0]
    item["unitPrice"] = {"value": 1.0} | ({"currency": unit_currency} if unit_currency else {})
    item["net"] = {"value": 1.0} | ({"currency": net_currency} if net_currency else {})

    assert extract_claim_features(claim)["items"][0]["currency"] == expected


def test_empty_claim_does_not_crash():
    f = extract_claim_features({"resourceType": "Claim"})

    assert f == {
        "provider_id": "MISSING",
        "insurer_id": "MISSING",
        "claim_preauth_refs": [],
        "diagnoses": [],
        "items": [],
    }


def test_node_returns_summary_with_all_fields(minor_claim):
    summary = extract_features_node({"fhir_payload": minor_claim})["extracted_summary"]

    for expected in (
        "Provider ID: PROV-DEMO-002",
        "Insurer ID: INS-DEMO-001",
        "Claim prior-auth refs: []",
        "'E11.9'",
        "'servicedDate': '2026-04-15'",
        "'quantity': 2",
        "'unitPrice': 40.0",
        "'net': 90.0",
        "'currency': 'MISSING/USD'",
    ):
        assert expected in summary
