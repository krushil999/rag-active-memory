"""3. Query rewriting with structured output  4. Invalid rewrite fallback
5. Metadata-aware retrieval  6. Citation formatting"""

from datetime import date

from app.services.ai_schemas import RewritePlan
from app.services.citations import format_citation, resolve_citations
from app.services.embeddings import HashEmbeddings
from app.services.llm import MockLLMProvider
from app.services.query_rewriter import rewrite_query
from app.services.retrieval import FilterSpec, build_filters, evaluate_retrieval, retrieve
from app.services.vector_store import RetrievedChunk, VectorStore, distance_to_similarity

DOCS = [
    {"id": "a" * 32, "filename": "alpha.pdf", "content_type": "pdf", "uploaded_at": "2026-10-01", "page_count": 3},
    {"id": "b" * 32, "filename": "beta.md", "content_type": "md", "uploaded_at": "2026-10-02", "page_count": None},
]


def test_structured_rewrite_resolves_reference():
    plan = {
        "original_query": "summarize the second document",
        "rewritten_query": "Summary of beta.md",
        "intent": "summarize_document",
        "resolved_references": [{"phrase": "the second document", "resolved_to": "beta.md", "source": "document_list"}],
        "selected_document_ids": ["b" * 32],
        "search_keywords": ["beta", "summary"],
    }
    llm = MockLLMProvider({"RewritePlan": plan})
    res = rewrite_query(llm, question="summarize the second document", history=[], memories=[], documents=DOCS,
                        selected_document_ids=[], enabled=True, today=date(2026, 10, 22))
    assert res.used_llm and res.applied
    assert res.plan.intent == "summarize_document"
    assert res.plan.selected_document_ids == ["b" * 32]
    assert res.plan.resolved_references[0].resolved_to == "beta.md"
    # the prompt numbered the documents so "second" can be resolved
    assert '2. id=' + "b" * 32 in llm.calls[0]["prompt"]


def test_rewrite_drops_invented_ids_names_and_dates():
    plan = {
        "original_query": "x", "rewritten_query": "x", "intent": "document_question",
        "selected_document_ids": ["f" * 32],
        "metadata_filters": {"document_names": ["ghost.pdf", "alpha.pdf"], "content_types": [], "page_numbers": [2]},
        "time_constraints": {"start_date": "yesterday-ish", "applies_to": "document_upload"},
    }
    res = rewrite_query(MockLLMProvider({"RewritePlan": plan}), question="x", history=[], memories=[],
                        documents=DOCS, selected_document_ids=[], enabled=True)
    assert res.plan.selected_document_ids == ["a" * 32]
    assert res.plan.metadata_filters.document_names == ["alpha.pdf"]
    assert res.plan.time_constraints.start_date is None
    assert res.warnings


def test_invalid_rewrite_output_falls_back_to_original_query():
    llm = MockLLMProvider({"RewritePlan": '{"rewritten_query": 42, "oops": true'})
    res = rewrite_query(llm, question="What is Nimbus?", history=[], memories=[], documents=DOCS,
                        selected_document_ids=["a" * 32], enabled=True)
    assert res.plan.rewritten_query == "What is Nimbus?"
    assert res.plan.selected_document_ids == ["a" * 32]
    assert not res.applied and not res.used_llm
    assert "original question" in res.warnings[0]


def test_rewrite_disabled_makes_no_llm_call():
    llm = MockLLMProvider({})
    res = rewrite_query(llm, question="q", history=[], memories=[], documents=DOCS, selected_document_ids=[], enabled=False)
    assert res.plan.rewritten_query == "q" and llm.calls == []


def _store(tmp_path):
    emb = HashEmbeddings()
    store = VectorStore(tmp_path / "chroma", emb.collection_key)
    rows = [
        ("d1:0", "rocket engines burn fuel", {"document_id": "d1", "page_number": 1, "content_type": "pdf", "owner_id": "u1", "upload_timestamp": 100}),
        ("d1:1", "rocket landing legs deploy", {"document_id": "d1", "page_number": 2, "content_type": "pdf", "owner_id": "u1", "upload_timestamp": 100}),
        ("d2:0", "rocket recipes for salad", {"document_id": "d2", "page_number": -1, "content_type": "md", "owner_id": "u1", "upload_timestamp": 200}),
        ("d3:0", "rocket secrets of another user", {"document_id": "d3", "page_number": -1, "content_type": "md", "owner_id": "u2", "upload_timestamp": 200}),
    ]
    for i, (cid, text, meta) in enumerate(rows):
        meta |= {"document_name": meta["document_id"] + ".x", "chunk_index": i}
    store.add_chunks([r[0] for r in rows], [r[1] for r in rows], emb.embed_documents([r[1] for r in rows]),
                     [r[2] for r in rows])
    return store, emb


def test_metadata_filters_restrict_results(tmp_path):
    store, emb = _store(tmp_path)
    all_u1 = retrieve(store, emb, "rocket", FilterSpec(owner_id="u1"), 10)
    assert {c.document_id for c in all_u1} == {"d1", "d2"}  # never another user's chunks
    only_d2 = retrieve(store, emb, "rocket", FilterSpec(owner_id="u1", document_ids=["d2"]), 10)
    assert {c.document_id for c in only_d2} == {"d2"}
    page2 = retrieve(store, emb, "rocket", FilterSpec(owner_id="u1", page_numbers=[2]), 10)
    assert [c.page_number for c in page2] == [2]
    pdf_only = retrieve(store, emb, "rocket", FilterSpec(owner_id="u1", content_types=["pdf"]), 10)
    assert {c.content_type for c in pdf_only} == {"pdf"}
    assert all(c.page_number is None for c in only_d2)  # -1 sentinel is mapped back to None


def test_build_filters_respects_toggle():
    plan = RewritePlan(original_query="q", rewritten_query="q", intent="document_question",
                       metadata_filters={"content_types": ["pdf"], "page_numbers": [3]})
    on = build_filters("u1", plan, request_filters=None, metadata_filters_enabled=True)
    off = build_filters("u1", plan, request_filters=None, metadata_filters_enabled=False)
    assert on.content_types == ["pdf"] and on.page_numbers == [3]
    assert off.content_types == [] and off.page_numbers == []
    assert off.to_where() == {"owner_id": "u1"}


def test_distance_is_converted_before_thresholding():
    assert distance_to_similarity(0.0) == 1.0
    assert distance_to_similarity(0.3) == 0.7
    assert distance_to_similarity(1.5) == 0.0
    chunk = RetrievedChunk("c", "text", "d", "n", 0, None, "txt", 0, distance=0.3, similarity=0.7)
    assert evaluate_retrieval([chunk], threshold=0.5, keywords=[]).quality in ("good", "weak")
    assert evaluate_retrieval([], threshold=0.5, keywords=[]).quality == "none"
    low = RetrievedChunk("c", "text", "d", "n", 0, None, "txt", 0, distance=0.8, similarity=0.2)
    assert evaluate_retrieval([low], threshold=0.5, keywords=[]).quality == "none"


def _chunk(name, page, idx):
    return RetrievedChunk(f"{name}:{idx}", "t", "id", name, idx, page, "pdf", 0, 0.1, 0.9)


def test_citation_formatting_and_invalid_labels_removed():
    assert format_citation("Guide.pdf", 4, 2) == "[Guide.pdf, page 4]"
    assert format_citation("notes.md", None, 12) == "[notes.md, chunk 12]"
    sources = {"S1": _chunk("Guide.pdf", 4, 2), "S2": _chunk("notes.md", None, 12)}
    res = resolve_citations("Fact one [S1]. Fact two [S2, S9]. Fake [S7].", sources)
    assert res.text == "Fact one [Guide.pdf, page 4]. Fact two [notes.md, chunk 12]. Fake."
    assert res.used_labels == ["S1", "S2"]
    assert sorted(res.invalid_labels) == ["S7", "S9"]
