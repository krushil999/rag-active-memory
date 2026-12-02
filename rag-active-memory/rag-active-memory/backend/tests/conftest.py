"""Test fixtures: isolated SQLite + Chroma in a temp folder, hash embeddings, and a scripted mock LLM.

No network access or API keys are needed to run the suite.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import create_schema, init_engine
from app.main import create_app
from app.services import settings_service
from app.services.embeddings import HashEmbeddings
from app.services.llm import MockLLMProvider
from app.services.vector_store import VectorStore
from app.state import build_state

USER_A = {"X-User-Id": "test-user-aaaa"}
USER_B = {"X-User-Id": "test-user-bbbb"}


def question_from(prompt: str) -> str:
    m = re.search(r"<question>\n(.*?)\n</question>", prompt, re.S)
    return m.group(1) if m else ""


def excerpts_from(prompt: str) -> list[tuple[str, str]]:
    return re.findall(r'<document_excerpt id="(S\d+)"[^>]*>\n(.*?)\n</document_excerpt>', prompt, re.S)


def echo_rewrite(system: str, prompt: str) -> dict:
    q = question_from(prompt)
    return {"original_query": q, "rewritten_query": q, "intent": "document_question"}


def grounded_answer(system: str, prompt: str) -> dict:
    ex = excerpts_from(prompt)
    if not ex:
        return {"answer": "The uploaded documents don't contain this information.", "claims": [],
                "evidence_sufficiency": "insufficient", "missing_information": ["No relevant excerpts"]}
    sid, text = ex[0]
    sentence = text.split(". ")[0].strip()
    return {"answer": f"{sentence} [{sid}].", "claims": [{"statement": sentence, "source_ids": [sid]}],
            "evidence_sufficiency": "sufficient"}


@pytest.fixture
def mock_llm() -> MockLLMProvider:
    return MockLLMProvider({
        "RewritePlan": echo_rewrite,
        "AnswerDraft": grounded_answer,
        "AlternativeQuery": {"query": "alternative phrasing", "keywords": []},
        "MemoryCandidates": {"memories": []},
        "text": "Hello! I answer questions about your documents.",
    })


@pytest.fixture
def env(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        gemini_api_key="",
        embedding_provider="hash",
        memory_provider="local",
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        chroma_persist_directory=str(tmp_path / "chroma"),
        upload_directory=str(tmp_path / "uploads"),
        retrieval_threshold=0.2,
        confidence_threshold=60,
        max_retrieval_retries=2,
        chunk_size=400,
        chunk_overlap=50,
        chat_rate_limit_per_minute=1000,
        upload_rate_limit_per_minute=1000,
    )


@pytest.fixture
def state(env, mock_llm):
    init_engine(env.resolved_database_url)
    create_schema()
    settings_service.reset_cache()
    embedder = HashEmbeddings()
    store = VectorStore(env.chroma_path, embedder.collection_key)
    st = build_state(env, llm=mock_llm, embedder=embedder, store=store)
    yield st
    settings_service.reset_cache()


@pytest.fixture
def client(env, state) -> TestClient:
    app = create_app(env, init_state=False)
    with TestClient(app) as c:
        yield c


def upload(client: TestClient, name: str, content: bytes, headers=USER_A) -> dict:
    r = client.post("/api/documents/upload", files={"file": (name, content)}, headers=headers)
    assert r.status_code == 202, r.text
    doc = client.get(f"/api/documents/{r.json()['id']}", headers=headers).json()
    assert doc["status"] == "indexed", doc
    return doc
