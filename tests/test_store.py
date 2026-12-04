import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding, Embeddings

from app.rag import store as store_module
from app.rag.store import DEFAULT_RULES_PATH, ClaimRuleStore


@pytest.fixture
def fake_embeddings() -> DeterministicFakeEmbedding:
    return DeterministicFakeEmbedding(size=32)


def test_default_rules_file_has_exactly_ten_rules():
    docs = ClaimRuleStore().load_rule_documents()

    assert len(docs) == 10
    assert [d.splitlines()[0].split(":")[0] for d in docs] == [
        f"# Rule CLM-{n:03d}" for n in range(1, 11)
    ]


def test_disclaimer_preamble_is_not_a_rule():
    assert "illustrative" in DEFAULT_RULES_PATH.read_text(encoding="utf-8")

    docs = ClaimRuleStore().load_rule_documents()

    assert all(d.startswith("# Rule CLM-") for d in docs)
    assert not any("illustrative" in d for d in docs)


def test_chunking_custom_file(tmp_path):
    rules = tmp_path / "rules.md"
    rules.write_text(
        "Intro text that is not a rule.\n\n# Rule A-1: First\nBody one.\n\n# Rule A-2: Second\nBody two.\n",
        encoding="utf-8",
    )

    docs = ClaimRuleStore(rules_path=rules).load_rule_documents()

    assert docs == ["# Rule A-1: First\nBody one.", "# Rule A-2: Second\nBody two."]


def test_default_path_does_not_depend_on_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    assert len(ClaimRuleStore().load_rule_documents()) == 10


def test_retrieve_rules_with_fake_embeddings(fake_embeddings):
    store = ClaimRuleStore(embeddings=fake_embeddings)
    all_docs = store.load_rule_documents()

    results = store.retrieve_rules("prior authorization for imaging", top_k=4)

    assert len(results) == 4
    assert len(set(results)) == 4
    assert all(r in all_docs for r in results)


def test_vector_store_is_built_once(fake_embeddings, monkeypatch):
    store = ClaimRuleStore(embeddings=fake_embeddings)
    calls = []
    original = store.load_rule_documents
    monkeypatch.setattr(store, "load_rule_documents", lambda: calls.append(1) or original())

    store.retrieve_rules("a", top_k=1)
    store.retrieve_rules("b", top_k=1)

    assert calls == [1]


def test_default_embeddings_use_gemini_model(monkeypatch):
    created = {}

    class FakeGoogleEmbeddings(Embeddings):
        def __init__(self, model, google_api_key):
            created.update(model=model, google_api_key=google_api_key)
            self._inner = DeterministicFakeEmbedding(size=8)

        def embed_documents(self, texts):
            return self._inner.embed_documents(texts)

        def embed_query(self, text):
            return self._inner.embed_query(text)

    monkeypatch.setattr(store_module, "GoogleGenerativeAIEmbeddings", FakeGoogleEmbeddings)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    results = ClaimRuleStore().retrieve_rules("diagnosis", top_k=2)

    assert len(results) == 2
    assert created == {"model": "gemini-embedding-001", "google_api_key": "test-key"}
