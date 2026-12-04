import os
from pathlib import Path
from dotenv import load_dotenv
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_google_genai import GoogleGenerativeAIEmbeddings

load_dotenv()

class ClaimRuleStore:
    def __init__(self, rules_path: str = "data/claim_rules.md"):
        self.rules_path = rules_path
        self._vector_store: InMemoryVectorStore | None = None

    def _get_store(self) -> InMemoryVectorStore:
        if self._vector_store is None:
            embeddings = GoogleGenerativeAIEmbeddings(
                model="gemini-embedding-001",
                google_api_key=os.getenv("GEMINI_API_KEY"),
            )
            text = Path(self.rules_path).read_text(encoding="utf-8")
            # Skip any preamble before the first "# Rule " heading.
            chunks = [c.strip() for c in text.split("# Rule ")[1:] if c.strip()]
            documents = [f"# Rule {c}" for c in chunks]
            self._vector_store = InMemoryVectorStore.from_texts(
                texts=documents,
                embedding=embeddings,
            )
        return self._vector_store

    def retrieve_rules(self, query: str, top_k: int = 3) -> list[str]:
        docs = self._get_store().similarity_search(query, k=top_k)
        return [d.page_content for d in docs]

rule_store = ClaimRuleStore()