"""9. Memory storage and retrieval  10. Memory-disabled behaviour (plus safety filter and dedupe)."""

from tests.conftest import USER_A, USER_B, upload


def test_memory_crud_and_semantic_search(client, state):
    r = client.post("/api/memories", json={"content": "The user prefers answers as short bullet points",
                                           "category": "response_format"}, headers=USER_A)
    assert r.status_code == 201
    mem_id = r.json()["id"]
    client.post("/api/memories", json={"content": "The user studies marine biology", "category": "study_work_context"},
                headers=USER_A)

    hits = state.memory.provider.search("test-user-aaaa", "bullet points answers", top_k=5, min_score=0.1)
    assert hits[0].id == mem_id

    listing = client.get("/api/memories?q=bullet", headers=USER_A).json()
    assert listing["total"] == 1
    upd = client.patch(f"/api/memories/{mem_id}", json={"content": "The user prefers numbered lists"}, headers=USER_A)
    assert upd.status_code == 200 and upd.json()["content"] == "The user prefers numbered lists"
    assert client.delete(f"/api/memories/{mem_id}", headers=USER_A).status_code == 204
    assert client.get("/api/memories", headers=USER_A).json()["total"] == 1


def test_memories_persist_across_conversations_and_are_used(client, mock_llm):
    upload(client, "doc.txt", b"Nimbus releases happen in June.")
    client.post("/api/memories", json={"content": "The user prefers answers in bullet points about Nimbus releases",
                                       "category": "response_format"}, headers=USER_A)
    r = client.post("/api/chat", json={"message": "When do Nimbus releases happen?"}, headers=USER_A).json()
    assert r["memory_used"] is True
    answer_prompt = next(c["prompt"] for c in mock_llm.calls if c["key"] == "AnswerDraft")
    assert "bullet points" in answer_prompt


def test_memory_disabled(client, mock_llm):
    upload(client, "doc.txt", b"Nimbus releases happen in June.")
    client.post("/api/memories", json={"content": "The user prefers bullet points about Nimbus releases"}, headers=USER_A)
    assert client.patch("/api/settings", json={"enable_memory": False}, headers=USER_A).status_code == 200
    mock_llm.handlers["MemoryCandidates"] = {"memories": [{"content": "The user likes June", "category": "other"}]}
    r = client.post("/api/chat", json={"message": "I prefer June. When do Nimbus releases happen?"}, headers=USER_A).json()
    assert r["memory_used"] is False and r["answer"]
    assert not any(c["key"] == "MemoryCandidates" for c in mock_llm.calls)
    assert client.get("/api/memories", headers=USER_A).json()["total"] == 1  # nothing new saved


def test_auto_extraction_saves_durable_facts_with_dedupe(client, mock_llm):
    upload(client, "doc.txt", b"Nimbus releases happen in June.")
    mock_llm.handlers["MemoryCandidates"] = {"memories": [
        {"content": "The user prefers short answers", "category": "response_format"}]}
    for _ in range(2):
        client.post("/api/chat", json={"message": "I prefer short answers. When are releases?"}, headers=USER_A)
    items = client.get("/api/memories", headers=USER_A).json()["items"]
    assert [m["content"] for m in items] == ["The user prefers short answers"]
    assert items[0]["source"] == "auto"


def test_one_off_questions_do_not_trigger_extraction(client, mock_llm):
    upload(client, "doc.txt", b"Nimbus releases happen in June.")
    client.post("/api/chat", json={"message": "When are releases?"}, headers=USER_A)
    assert not any(c["key"] == "MemoryCandidates" for c in mock_llm.calls)


def test_sensitive_memories_rejected(client):
    for text in ["My password is hunter22", "api_key=AIzaSyA1234567890abcdefghijkl", "card 4111 1111 1111 1111"]:
        r = client.post("/api/memories", json={"content": text}, headers=USER_A)
        assert r.status_code == 422, text
    ok = client.post("/api/memories", json={"content": "The user asks about API token rate limits"}, headers=USER_A)
    assert ok.status_code == 201


def test_memory_isolation_and_clear_all(client):
    a = client.post("/api/memories", json={"content": "User A likes cats"}, headers=USER_A).json()
    client.post("/api/memories", json={"content": "User B likes dogs"}, headers=USER_B)
    assert client.get("/api/memories", headers=USER_B).json()["total"] == 1
    assert client.delete(f"/api/memories/{a['id']}", headers=USER_B).status_code == 404
    assert client.delete("/api/memories", headers=USER_A).status_code == 400  # confirmation required
    assert client.delete("/api/memories?confirm=true", headers=USER_A).json() == {"deleted": 1}
    assert client.get("/api/memories", headers=USER_B).json()["total"] == 1
