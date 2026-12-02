"""11. Document deletion and vector cleanup  12. Conversation persistence
13. API validation and error responses  14. Cross-user resource isolation (local profiles)."""

from app.database import create_schema, init_engine
from app.services import settings_service
from tests.conftest import USER_A, USER_B, upload


def test_health_and_dashboard(client):
    assert client.get("/api/health").json()["status"] == "ok"
    stats = client.get("/api/dashboard/stats", headers=USER_A).json()
    assert stats["total_documents"] == 0 and stats["saved_memories"] == 0
    assert "providers" in stats


def test_document_delete_removes_vectors_and_file(client, state, env):
    doc = upload(client, "a.md", b"# Title\n\nSome content about turbines.")
    assert state.store.count({"document_id": doc["id"]}) == doc["chunk_count"] > 0
    files = list(env.upload_path.iterdir())
    assert len(files) == 1
    assert client.delete(f"/api/documents/{doc['id']}", headers=USER_A).status_code == 204
    assert state.store.count({"document_id": doc["id"]}) == 0
    assert list(env.upload_path.iterdir()) == []
    assert client.get(f"/api/documents/{doc['id']}", headers=USER_A).status_code == 404


def test_failed_indexing_is_consistent_and_retryable(client, state, monkeypatch):
    calls = {"n": 0}
    real = state.embedder.embed_documents

    def flaky(texts):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("embedding service down")
        return real(texts)

    monkeypatch.setattr(state.embedder, "embed_documents", flaky)
    r = client.post("/api/documents/upload", files={"file": ("x.txt", b"hello turbines")}, headers=USER_A)
    doc = client.get(f"/api/documents/{r.json()['id']}", headers=USER_A).json()
    assert doc["status"] == "failed" and "embedding service down" in doc["error"]
    assert state.store.count({"document_id": doc["id"]}) == 0
    client.post(f"/api/documents/{doc['id']}/reindex", headers=USER_A)
    assert client.get(f"/api/documents/{doc['id']}", headers=USER_A).json()["status"] == "indexed"


def test_upload_validation(client, env):
    r = client.post("/api/documents/upload", files={"file": ("evil.exe", b"MZ...")}, headers=USER_A)
    assert r.status_code == 422 and r.json()["error"]["code"] == "http_422"
    r = client.post("/api/documents/upload", files={"file": ("fake.pdf", b"hello")}, headers=USER_A)
    assert r.status_code == 422
    big = b"a" * (env.max_upload_bytes + 1)
    assert client.post("/api/documents/upload", files={"file": ("big.txt", big)}, headers=USER_A).status_code == 413
    # directory traversal in the filename is neutralised
    doc = upload(client, "../../etc/passwd.txt", b"safe text")
    assert doc["filename"] == "passwd.txt"
    assert all(p.parent == env.upload_path for p in env.upload_path.iterdir())


def test_conversation_crud_and_persistence(client, env):
    upload(client, "n.txt", b"Nimbus uses Kafka for ingestion.")
    r = client.post("/api/chat", json={"message": "What does Nimbus use?"}, headers=USER_A).json()
    cid = r["conversation_id"]
    client.post("/api/chat", json={"message": "And for storage?", "conversation_id": cid}, headers=USER_A)

    # Simulate a backend restart: new engine on the same database file, cleared caches.
    init_engine(env.resolved_database_url)
    create_schema()
    settings_service.reset_cache()

    detail = client.get(f"/api/conversations/{cid}", headers=USER_A).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["messages"][1]["details"]["citations"]
    assert client.patch(f"/api/conversations/{cid}", json={"title": "Kafka chat"}, headers=USER_A).json()["title"] == "Kafka chat"
    listing = client.get("/api/conversations?q=Kafka", headers=USER_A).json()
    assert listing["total"] == 1 and listing["items"][0]["message_count"] == 4
    assert client.delete(f"/api/conversations/{cid}", headers=USER_A).status_code == 204
    assert client.get(f"/api/conversations/{cid}", headers=USER_A).status_code == 404


def test_validation_errors(client):
    r = client.post("/api/chat", json={"message": "   "}, headers=USER_A)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    assert client.post("/api/chat", json={"message": "x", "conversation_id": "../../etc"}, headers=USER_A).status_code == 422
    assert client.post("/api/chat", json={"message": "x", "unexpected": 1}, headers=USER_A).status_code == 422
    assert client.post("/api/chat", json={"message": "x", "filters": {"page_numbers": [0]}}, headers=USER_A).status_code == 422
    assert client.get("/api/documents/not-an-id", headers=USER_A).status_code == 422
    assert client.get("/api/conversations?page_size=1000", headers=USER_A).status_code == 422
    assert client.get("/api/health", headers={"X-User-Id": "bad id!"}).status_code == 200  # health needs no user
    assert client.get("/api/documents", headers={"X-User-Id": "bad id!"}).status_code == 400
    assert client.post("/api/chat", json={"message": "x", "conversation_id": "a" * 32}, headers=USER_A).status_code == 404


def test_settings_validation_and_persistence(client):
    s = client.get("/api/settings", headers=USER_A).json()
    assert "gemini_api_key" not in str(s).lower() and "api_key" not in s["runtime"]
    assert client.patch("/api/settings", json={"retrieval_top_k": 50}, headers=USER_A).status_code == 422
    assert client.patch("/api/settings", json={"gemini_model": "evil-model"}, headers=USER_A).status_code == 422
    assert client.patch("/api/settings", json={"chunk_size": 400, "chunk_overlap": 300}, headers=USER_A).status_code == 422
    assert client.patch("/api/settings", json={"database_url": "x"}, headers=USER_A).status_code == 422
    ok = client.patch("/api/settings", json={"retrieval_top_k": 7, "enable_query_rewriting": False}, headers=USER_A)
    assert ok.status_code == 200 and ok.json()["runtime"]["retrieval_top_k"] == 7
    settings_service.reset_cache()
    assert client.get("/api/settings", headers=USER_A).json()["runtime"]["retrieval_top_k"] == 7


def test_cross_user_isolation(client):
    doc = upload(client, "private.txt", b"User A secret plans about turbines.")
    r = client.post("/api/chat", json={"message": "turbines?"}, headers=USER_A).json()
    cid = r["conversation_id"]

    assert client.get("/api/documents", headers=USER_B).json()["total"] == 0
    assert client.get(f"/api/documents/{doc['id']}", headers=USER_B).status_code == 404
    assert client.delete(f"/api/documents/{doc['id']}", headers=USER_B).status_code == 404
    assert client.get(f"/api/conversations/{cid}", headers=USER_B).status_code == 404
    assert client.post("/api/chat", json={"message": "x", "conversation_id": cid}, headers=USER_B).status_code == 404
    assert client.post("/api/chat", json={"message": "x", "document_ids": [doc["id"]]}, headers=USER_B).status_code == 404
    # User B's retrieval never sees User A's chunks
    rb = client.post("/api/chat", json={"message": "turbines secret plans"}, headers=USER_B).json()
    assert rb["retrieval_sources"] == [] and rb["answer_type"] == "insufficient_evidence"


def test_rate_limit(client, state):
    state.chat_limiter.per_minute = 1
    client.post("/api/chat", json={"message": "hello"}, headers=USER_A)
    r = client.post("/api/chat", json={"message": "hello"}, headers=USER_A)
    assert r.status_code == 429 and "Retry-After" in r.headers
