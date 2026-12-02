"""The chat pipeline: context -> memory -> rewrite -> retrieve (+retry) -> answer -> confidence -> save.

Each stage records what it did so the response is fully inspectable ("How I found this answer").
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Conversation, Document, Message, utcnow
from app.schemas import (
    ChatRequest,
    ChatResponse,
    Citation,
    ConfidenceAssessment,
    MemoryUsed,
    RetrievalAttempt,
    RetrievalSource,
    RuntimeSettings,
)
from app.services import settings_service
from app.services.ai_schemas import AlternativeQuery, AnswerDraft, RewritePlan
from app.services.citations import resolve_citations
from app.services.confidence import ConfidenceInputs, assess, not_applicable
from app.services.llm import LLMError, LLMNotConfigured, LLMOutputError
from app.services.memory.base import MemoryRecord
from app.services.prompts import (
    ANSWER_SYSTEM,
    GENERAL_CHAT_SYSTEM,
    RECALL_SYSTEM,
    RETRY_SYSTEM,
    build_answer_prompt,
    build_recall_prompt,
    build_retry_prompt,
)
from app.services.query_rewriter import rewrite_query
from app.services.retrieval import FilterSpec, RetrievalQuality, build_filters, evaluate_retrieval, retrieve
from app.services.vector_store import RetrievedChunk
from app.state import AppState

logger = logging.getLogger(__name__)

HISTORY_MESSAGES = 10


class ChatError(RuntimeError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


@dataclass
class Trace:
    steps: list[str] = field(default_factory=list)
    attempts: list[RetrievalAttempt] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def step(self, text: str) -> None:
        self.steps.append(text)


@dataclass
class ChatOutcome:
    response: ChatResponse
    post_process: Callable[[], None] | None = None


def _attempt(n: int, query: str, spec: FilterSpec, q: RetrievalQuality) -> RetrievalAttempt:
    return RetrievalAttempt(
        attempt=n, query=query, filters=spec.describe(), num_results=q.num_results,
        num_above_threshold=q.num_above_threshold, top_similarity=q.top_similarity, quality=q.quality, note=q.note,
    )


class ChatPipeline:
    def __init__(self, state: AppState):
        self.state = state

    # ------------------------------------------------------------------ helpers
    def _conversation(self, db: Session, owner_id: str, conversation_id: str | None, first_message: str) -> Conversation:
        if conversation_id:
            conv = db.get(Conversation, conversation_id)
            if conv is None or conv.owner_id != owner_id:
                raise ChatError("Conversation not found", 404)
            return conv
        title = first_message.strip().replace("\n", " ")
        conv = Conversation(owner_id=owner_id, title=(title[:60] + "…") if len(title) > 60 else title)
        db.add(conv)
        db.flush()
        return conv

    def _history(self, db: Session, conv: Conversation, exclude_ids: set[str]) -> list[dict]:
        rows = db.scalars(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at.desc()).limit(HISTORY_MESSAGES + 2)
        ).all()
        rows = [r for r in rows if r.id not in exclude_ids][:HISTORY_MESSAGES]
        return [{"role": r.role, "content": r.content} for r in reversed(rows)]

    def _documents(self, db: Session, owner_id: str) -> list[dict]:
        docs = db.scalars(
            select(Document).where(Document.owner_id == owner_id, Document.status == "indexed").order_by(Document.uploaded_at)
        ).all()
        return [
            {"id": d.id, "filename": d.filename, "content_type": d.content_type,
             "uploaded_at": d.uploaded_at.date().isoformat(), "page_count": d.page_count}
            for d in docs
        ]

    def _memories(self, owner_id: str, query: str, runtime: RuntimeSettings, trace: Trace) -> list[MemoryRecord]:
        if not runtime.enable_memory:
            trace.step("Long-term memory is turned off in Settings, so no memories were used.")
            return []
        try:
            found = self.state.memory.provider.search(owner_id, query, top_k=5, min_score=runtime.similarity_threshold)
        except Exception as exc:
            logger.warning("Memory search failed: %s", exc)
            trace.warnings.append("Memory search failed, so the answer was generated without saved memories.")
            return []
        trace.step(
            f"Searched long-term memory ({self.state.memory.status.active}) and found {len(found)} relevant memor"
            f"{'y' if len(found) == 1 else 'ies'}."
        )
        return found

    def _alternative_query(self, question: str, tried: list[str], plan: RewritePlan, runtime: RuntimeSettings) -> str:
        if runtime.enable_query_rewriting:
            try:
                alt = self.state.llm.generate_structured(
                    RETRY_SYSTEM, build_retry_prompt(question, tried, plan.search_keywords), AlternativeQuery
                )
                if alt.query.strip() and alt.query.strip().lower() not in {t.lower() for t in tried}:
                    return alt.query.strip()
            except LLMError as exc:
                logger.info("Alternative query generation failed: %s", exc)
        keywords = " ".join(plan.search_keywords)
        if keywords and keywords.lower() not in {t.lower() for t in tried}:
            return keywords
        return question if question.lower() not in {t.lower() for t in tried} else question + " details"

    @staticmethod
    def _merge(existing: list[RetrievedChunk], new: list[RetrievedChunk], top_k: int) -> list[RetrievedChunk]:
        by_id = {c.chunk_id: c for c in existing}
        for c in new:
            if c.chunk_id not in by_id or c.similarity > by_id[c.chunk_id].similarity:
                by_id[c.chunk_id] = c
        merged = sorted(by_id.values(), key=lambda c: c.similarity, reverse=True)
        from app.services.retrieval import dedupe

        return dedupe(merged)[:top_k]

    # ------------------------------------------------------------------ main entry
    def run(self, db: Session, owner_id: str, req: ChatRequest) -> ChatOutcome:
        state = self.state
        if not state.llm.configured:
            raise ChatError(
                "The AI provider is not configured. Add GEMINI_API_KEY to backend/.env and restart the backend.", 503
            )
        runtime = settings_service.load(db, state.env)
        trace = Trace()

        # Stage 1-2: conversation and context
        conv = self._conversation(db, owner_id, req.conversation_id, req.message)
        question = req.message
        exclude: set[str] = set()
        if req.regenerate:
            last_msgs = db.scalars(
                select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at.desc()).limit(2)
            ).all()
            if last_msgs and last_msgs[0].role == "assistant":
                db.delete(last_msgs[0])
                db.flush()
                last_msgs = last_msgs[1:]
            if not last_msgs or last_msgs[0].role != "user":
                raise ChatError("There is no question to retry in this conversation.", 400)
            user_msg = last_msgs[0]
            question = user_msg.content
            trace.step("Regenerating the answer to your last question.")
        else:
            user_msg = Message(conversation_id=conv.id, role="user", content=question)
            db.add(user_msg)
            db.flush()
        exclude.add(user_msg.id)
        history = self._history(db, conv, exclude)
        trace.step(f"Loaded {len(history)} recent message(s) from this conversation for context.")

        documents = self._documents(db, owner_id)
        owned_ids = {d["id"] for d in documents}
        all_owned = set(db.scalars(select(Document.id).where(Document.owner_id == owner_id)).all())
        bad = [i for i in req.document_ids if i not in all_owned]
        if bad:
            raise ChatError("One or more selected documents were not found.", 404)
        selected = [i for i in req.document_ids if i in owned_ids]
        if req.document_ids and not selected:
            trace.warnings.append("The selected documents are not indexed yet, so they cannot be searched.")

        # Stage 3: long-term memory
        memories = self._memories(owner_id, question, runtime, trace)
        mem_dicts = [{"id": m.id, "content": m.content, "category": m.category} for m in memories]

        # Stage 4: dynamic query rewriting
        rw = rewrite_query(
            state.llm, question=question, history=history, memories=mem_dicts, documents=documents,
            selected_document_ids=selected, enabled=runtime.enable_query_rewriting,
        )
        plan = rw.plan
        trace.warnings.extend(rw.warnings)
        if not runtime.enable_query_rewriting:
            trace.step("Query rewriting is turned off, so your question was searched as written.")
        elif rw.applied:
            trace.step(f'Rewrote your question as: "{plan.rewritten_query}" (intent: {plan.intent.replace("_", " ")}).')
            for ref in plan.resolved_references:
                trace.step(f'Resolved "{ref.phrase}" to "{ref.resolved_to}" using {ref.source.replace("_", " ")}.')
        else:
            trace.step("Your question was already specific, so it was searched as written.")

        common = dict(
            db=db, owner_id=owner_id, conv=conv, user_msg=user_msg, question=question, plan=plan,
            rewrite_applied=rw.applied, memories=memories, trace=trace, runtime=runtime,
        )

        if plan.clarification_needed:
            trace.step(f"The question has more than one plausible meaning: {plan.clarification_reason or 'unclear reference'}.")
            text = plan.clarification_question or "Could you clarify what you mean?"
            conf = ConfidenceAssessment(
                confidence_level="low", confidence_score=0, evidence_sufficiency="not_applicable",
                missing_information=[plan.clarification_reason] if plan.clarification_reason else [],
                decision="clarify", explanation="Asked for clarification before searching because the question is ambiguous.",
                signals={"score_is_calibrated_probability": False},
            )
            return self._finish(answer=text, answer_type="clarification", citations=[], sources=[], cited=set(),
                                confidence=conf, retry_count=0, clarification_question=text, **common)

        if plan.intent == "general_chat":
            return self._general_chat(history=history, mem_dicts=mem_dicts, **common)
        if plan.intent == "conversation_recall":
            return self._recall(**common)
        return self._answer_from_documents(history=history, mem_dicts=mem_dicts, documents=documents, req=req, **common)

    # ------------------------------------------------------------------ intents
    def _general_chat(self, *, history, mem_dicts, question, plan, trace, **common) -> ChatOutcome:
        trace.step("This looks like small talk, so no documents were searched.")
        answer = self.state.llm.generate_text(
            GENERAL_CHAT_SYSTEM,
            build_answer_prompt(question, plan.rewritten_query, history, mem_dicts, [], "No document search was needed."),
        )
        conf = not_applicable("No document evidence was needed for this message.", "high", 90)
        return self._finish(answer=answer, answer_type="general_chat", citations=[], sources=[], cited=set(),
                            confidence=conf, retry_count=0, clarification_question=None, question=question,
                            plan=plan, trace=trace, **common)

    def _recall(self, *, db, owner_id, question, plan, trace, user_msg, **common) -> ChatOutcome:
        tc = plan.time_constraints
        now = utcnow()
        if tc.applies_to == "conversation" and (tc.start_date or tc.end_date):
            start = datetime.combine(datetime.fromisoformat(tc.start_date or tc.end_date).date(), time.min, timezone.utc)
            end = datetime.combine(datetime.fromisoformat(tc.end_date or tc.start_date).date(), time.max, timezone.utc)
        else:
            start, end = now - timedelta(days=7), now
        rows = db.execute(
            select(Message, Conversation.title)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .where(Conversation.owner_id == owner_id, Message.role == "user",
                   Message.created_at >= start, Message.created_at <= end, Message.id != user_msg.id)
            .order_by(Message.created_at).limit(60)
        ).all()
        log = [{"created_at": m.created_at.strftime("%Y-%m-%d %H:%M"), "conversation_title": title, "role": m.role,
                "content": m.content} for m, title in rows]
        period = f"{start.date().isoformat()} to {end.date().isoformat()}"
        trace.step(f"Looked up your own messages from {period} across conversations ({len(log)} found).")
        answer = self.state.llm.generate_text(RECALL_SYSTEM, build_recall_prompt(question, log, period))
        conf = not_applicable(
            f"Answered from your saved conversation history ({len(log)} message(s) in the period).",
            "high" if log else "low", 85 if log else 20,
        )
        return self._finish(answer=answer, answer_type="conversation_recall", citations=[], sources=[], cited=set(),
                            confidence=conf, retry_count=0, clarification_question=None, db=db, owner_id=owner_id,
                            question=question, plan=plan, trace=trace, user_msg=user_msg, **common)

    def _answer_from_documents(self, *, db, owner_id, question, plan, trace, runtime, history, mem_dicts, documents,
                               req, **common) -> ChatOutcome:
        state = self.state
        if not documents:
            trace.step("No indexed documents are available to search.")
            text = (
                "I don't have any indexed documents to search yet, so I can't answer this from your documents. "
                "Upload a PDF, DOCX, TXT or Markdown file on the **Documents** page and ask again."
            )
            conf = ConfidenceAssessment(
                confidence_level="low", confidence_score=0, evidence_sufficiency="insufficient",
                missing_information=["No indexed documents"], decision="clarify",
                explanation="There were no indexed documents to retrieve evidence from.",
                signals={"score_is_calibrated_probability": False},
            )
            return self._finish(answer=text, answer_type="insufficient_evidence", citations=[], sources=[], cited=set(),
                                confidence=conf, retry_count=0, clarification_question=None, db=db, owner_id=owner_id,
                                question=question, plan=plan, trace=trace, runtime=runtime, **common)

        spec = build_filters(owner_id, plan, request_filters=req.filters,
                             metadata_filters_enabled=runtime.enable_metadata_filters)
        threshold = runtime.similarity_threshold
        top_k = runtime.retrieval_top_k
        max_retries = runtime.max_retrieval_retries
        retries = 0
        tried: list[str] = []

        mode_note = ""
        # Stage 5: retrieval (or ordered reading for summaries)
        if plan.intent == "summarize_document" and plan.selected_document_ids:
            doc_id = plan.selected_document_ids[0]
            chunks = state.store.get_document_chunks(doc_id, owner_id, limit=max(top_k, 12))
            name = next((d["filename"] for d in documents if d["id"] == doc_id), "the document")
            quality = RetrievalQuality("good" if chunks else "none", len(chunks), len(chunks), 1.0 if chunks else None,
                                       None, None, f"Read the first {len(chunks)} chunk(s) of {name} in order.")
            trace.attempts.append(_attempt(1, f"summary of {name}", FilterSpec(owner_id, [doc_id]), quality))
            trace.step(f"Read {len(chunks)} chunk(s) of \"{name}\" in order to summarise it.")
            mode_note = (f'The user wants a summary of the document "{name}". The excerpts below are the beginning of '
                         "that document in reading order. Summarise it and cite the excerpts.")
        else:
            query = plan.rewritten_query
            chunks = retrieve(state.store, state.embedder, query, spec, top_k)
            tried.append(query)
            quality = evaluate_retrieval(chunks, threshold, plan.search_keywords)
            trace.attempts.append(_attempt(1, query, spec, quality))
            trace.step(f"Searched your documents: {quality.note}")

            # Stage 6: retrieval-quality evaluation and retries
            while quality.quality != "good" and retries < max_retries:
                retries += 1
                query = self._alternative_query(question, tried, plan, runtime)
                use_spec = spec.relaxed() if retries >= 2 or quality.quality == "none" else spec
                new = retrieve(state.store, state.embedder, query, use_spec, top_k)
                tried.append(query)
                chunks = self._merge(chunks, new, top_k)
                quality = evaluate_retrieval(chunks, threshold, plan.search_keywords)
                trace.attempts.append(_attempt(retries + 1, query, use_spec, evaluate_retrieval(new, threshold, plan.search_keywords)))
                trace.step(f'Retrieval was weak, so I retried with "{query}". Combined result: {quality.note}')

        # Stage 7-8: grounded answer and confidence, with an optional confidence-driven retry
        while True:
            sources = {f"S{i + 1}": c for i, c in enumerate(chunks)}
            excerpts = [{"source_id": sid, "document_name": c.document_name, "page_number": c.page_number,
                         "chunk_index": c.chunk_index, "text": c.text} for sid, c in sources.items()]
            try:
                draft = state.llm.generate_structured(
                    ANSWER_SYSTEM, build_answer_prompt(question, plan.rewritten_query, history, mem_dicts, excerpts, mode_note), AnswerDraft
                )
            except LLMOutputError:
                trace.warnings.append("The structured answer was malformed, so a plain answer was generated instead.")
                text = state.llm.generate_text(
                    ANSWER_SYSTEM.split("Return JSON only")[0],
                    build_answer_prompt(question, plan.rewritten_query, history, mem_dicts, excerpts, mode_note),
                )
                draft = AnswerDraft(answer=text, evidence_sufficiency="partial",
                                    missing_information=["Answer structure could not be verified"])
            resolved = resolve_citations(draft.answer, sources)
            if resolved.invalid_labels:
                trace.warnings.append(f"Removed {len(resolved.invalid_labels)} citation(s) to sources that were not retrieved.")
            conf = assess(ConfidenceInputs(
                draft=draft, retrieval=quality, sources=sources, invalid_citations=len(resolved.invalid_labels),
                threshold=threshold, confidence_threshold=runtime.confidence_threshold, retries_left=max_retries - retries,
            ))
            if conf.decision != "retry":
                break
            retries += 1
            query = self._alternative_query(question, tried, plan, runtime)
            new = retrieve(state.store, state.embedder, query, spec.relaxed(), top_k)
            tried.append(query)
            chunks = self._merge(chunks, new, top_k)
            quality = evaluate_retrieval(chunks, threshold, plan.search_keywords)
            trace.attempts.append(_attempt(retries + 1, query, spec.relaxed(), evaluate_retrieval(new, threshold, plan.search_keywords)))
            trace.step(f'Answer confidence was low, so I searched again with "{query}".')

        trace.step(conf.explanation)
        cited = set(resolved.used_labels) | {s for c in draft.claims for s in c.source_ids if s in sources}
        citations = []
        seen = set()
        for label in resolved.used_labels:
            c = sources[label]
            if c.chunk_id in seen:
                continue
            seen.add(c.chunk_id)
            citations.append(Citation(
                source_id=label, label=resolve_citations(f"[{label}]", sources).text, document_id=c.document_id,
                document_name=c.document_name, page_number=c.page_number, chunk_index=c.chunk_index,
                snippet=c.text[:300], similarity=round(c.similarity, 4),
            ))

        answer_text = resolved.text
        clarification_question = None
        answer_type = "grounded" if citations else ("general_knowledge" if draft.used_general_knowledge else "insufficient_evidence")
        if conf.decision == "clarify":
            clarification_question = draft.clarification_question or self._default_clarification(chunks)
            if draft.evidence_sufficiency == "insufficient":
                body = answer_text
            else:
                body = ("I found some possibly related passages, but I couldn't verify an answer from them, "
                        "so I'd rather not guess.")
            answer_text = f"{body}\n\n**To help me answer:** {clarification_question}"
            answer_type = "clarification" if draft.clarification_question else "insufficient_evidence"
            trace.step("Evidence was not strong enough for a reliable answer, so I asked for clarification.")
        elif conf.decision == "answer_with_caveat":
            missing = f" Missing: {'; '.join(conf.missing_information)}." if conf.missing_information else ""
            answer_text = (f"> **Note:** This answer is only partly supported by your documents. "
                           f"Please check the cited sources.{missing}\n\n{answer_text}")

        return self._finish(
            answer=answer_text, answer_type=answer_type, citations=citations, sources=list(sources.items()),
            cited=cited, confidence=conf, retry_count=retries, clarification_question=clarification_question,
            db=db, owner_id=owner_id, question=question, plan=plan, trace=trace, runtime=runtime, **common,
        )

    @staticmethod
    def _default_clarification(chunks: list[RetrievedChunk]) -> str:
        if not chunks:
            return ("Could you rephrase the question or name the document it relates to? If the information isn't in "
                    "your uploaded documents, uploading a document that covers it will help.")
        return ("Could you add more detail, such as the document, project, or time period you mean? If this "
                "information isn't in your uploaded documents, uploading a document that covers it will help.")

    # ------------------------------------------------------------------ Stage 9-10
    def _finish(self, *, db: Session, owner_id: str, conv: Conversation, user_msg: Message, question: str,
                plan: RewritePlan, rewrite_applied: bool, memories: list[MemoryRecord], trace: Trace,
                runtime: RuntimeSettings, answer: str, answer_type: str, citations: list[Citation],
                sources: list[tuple[str, RetrievedChunk]], cited: set[str], confidence: ConfidenceAssessment,
                retry_count: int, clarification_question: str | None) -> ChatOutcome:
        retrieval_sources = [
            RetrievalSource(source_id=sid, document_id=c.document_id, document_name=c.document_name,
                            page_number=c.page_number, chunk_index=c.chunk_index, similarity=round(c.similarity, 4),
                            distance=round(c.distance, 4), text=c.text[:1200], cited=sid in cited)
            for sid, c in sources
        ]
        assistant = Message(conversation_id=conv.id, role="assistant", content=answer)
        db.add(assistant)
        conv.updated_at = utcnow()
        db.flush()
        response = ChatResponse(
            answer=answer, answer_type=answer_type, citations=citations, confidence=confidence,
            original_query=question, rewritten_query=plan.rewritten_query, rewrite_applied=rewrite_applied,
            rewrite_plan=plan.model_dump(), intent=plan.intent, memory_used=bool(memories),
            memories_used=[MemoryUsed(id=m.id, content=m.content, category=m.category) for m in memories],
            retrieval_sources=retrieval_sources, retrieval_attempts=trace.attempts, retry_count=retry_count,
            clarification_needed=clarification_question is not None, clarification_question=clarification_question,
            reasoning_summary=trace.steps, warnings=trace.warnings, conversation_id=conv.id,
            message_id=assistant.id, user_message_id=user_msg.id,
        )
        assistant.details = response.model_dump(mode="json", exclude={"answer"})
        db.commit()

        post = None
        if runtime.enable_memory and answer_type not in ("clarification",):
            memory, llm = self.state.memory, self.state.llm

            def post() -> None:
                try:
                    saved = memory.extract_and_store(llm, owner_id, question, answer)
                    if saved:
                        logger.info("Saved %d new memory item(s)", len(saved))
                except Exception as exc:  # never break the chat because of memory
                    logger.warning("Memory extraction failed: %s", exc)

        return ChatOutcome(response=response, post_process=post)


__all__ = ["ChatPipeline", "ChatError", "LLMNotConfigured"]
