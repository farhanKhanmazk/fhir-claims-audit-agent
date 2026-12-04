import json
from pathlib import Path

import pytest

from app.agent.graph import get_llm

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"
API_KEY_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")


def load_sample(name: str) -> dict:
    return json.loads((SAMPLES_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def no_api_keys(request, monkeypatch):
    """Run every non-live test without API keys so nothing can reach the network."""
    if request.node.get_closest_marker("live"):
        yield
        return
    for var in API_KEY_VARS:
        monkeypatch.delenv(var, raising=False)
    get_llm.cache_clear()
    yield
    get_llm.cache_clear()


@pytest.fixture
def clean_claim() -> dict:
    return load_sample("claim-01-clean.json")


@pytest.fixture
def minor_claim() -> dict:
    return load_sample("claim-02-minor-issues.json")


@pytest.fixture
def high_risk_claim() -> dict:
    return load_sample("claim-03-high-risk.json")
