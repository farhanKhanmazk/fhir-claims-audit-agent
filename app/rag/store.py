import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_google_genai import GoogleGenerativeAIEmbeddings

load_dotenv()

RULE_HEADING = "# Rule "
DEFAULT_RULES_PATH = Path(__file__).resolve().parents[2] / "data" / "claim_rules.md"


class ClaimRuleStore:
    def __init__(
        self,
        rules_path: str | Path = DEFAULT_RULES_PATH,
        embeddings: Embeddings | None = None,
    ):
        self.rules_path = Path(rules_path)
        self._embeddings = embeddings
        self._vector_store: InMemoryVectorStore | None = None

    def load_rule_documents(self) -> list[str]:
        """Split the rules file into one document per "# Rule " section."""
        text = self.rules_path.read_text(encoding="utf-8")
        # Skip any preamble before the first "# Rule " heading.
        chunks = [c.strip() for c in text.split(RULE_HEADING)[1:] if c.strip()]
        return [f"{RULE_HEADING}{c}" for c in chunks]

    def _get_embeddings(self) -> Embeddings:
        if self._embeddings is None:
            self._embeddings = GoogleGenerativeAIEmbeddings(
                model="gemini-embedding-001",
                google_api_key=os.getenv("GEMINI_API_KEY"),
            )
        return self._embeddings

    def _get_store(self) -> InMemoryVectorStore:
        if self._vector_store is None:
            self._vector_store = InMemoryVectorStore.from_texts(
                texts=self.load_rule_documents(),
                embedding=self._get_embeddings(),
            )
        return self._vector_store

    def retrieve_rules(self, query: str, top_k: int = 3) -> list[str]:
        docs = self._get_store().similarity_search(query, k=top_k)
        return [d.page_content for d in docs]


rule_store = ClaimRuleStore()
