"""Heuristic confidence evaluation for generated answers.

IMPORTANT: confidence_score is a weighted heuristic (0-100) built from several signals. It is NOT a
statistically calibrated probability that the answer is correct, and it is labelled as such in the UI.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas import ConfidenceAssessment
from app.services.ai_schemas import AnswerDraft
from app.services.retrieval import RetrievalQuality, content_tokens
from app.services.vector_store import RetrievedChunk

SUFFICIENCY_VALUE = {"sufficient": 1.0, "partial": 0.55, "insufficient": 0.1}


@dataclass
class ConfidenceInputs:
    draft: AnswerDraft
    retrieval: RetrievalQuality
    sources: dict[str, RetrievedChunk]
    invalid_citations: int
    threshold: float  # retrieval similarity threshold
    confidence_threshold: int
    retries_left: int


def _retrieval_signal(q: RetrievalQuality, threshold: float) -> float:
    if q.top_similarity is None:
        return 0.0
    low, high = threshold * 0.75, min(1.0, threshold + 0.3)
    value = (q.top_similarity - low) / max(1e-6, high - low)
    value = max(0.0, min(1.0, value))
    if q.quality == "weak":
        value *= 0.7
    return value


def _claim_support(draft: AnswerDraft, sources: dict[str, RetrievedChunk]) -> tuple[float, float, int]:
    """Returns (coverage, lexical_support, unsupported_claims)."""
    claims = [c for c in draft.claims if c.statement.strip()]
    if not claims:
        return 0.0, 0.0, 0
    covered = 0
    support_scores = []
    unsupported = 0
    for claim in claims:
        valid = [sources[s] for s in claim.source_ids if s in sources]
        if not valid:
            unsupported += 1
            support_scores.append(0.0)
            continue
        covered += 1
        claim_tokens = content_tokens(claim.statement)
        evidence_tokens = set().union(*(content_tokens(c.text) for c in valid))
        overlap = len(claim_tokens & evidence_tokens) / len(claim_tokens) if claim_tokens else 0.0
        support_scores.append(min(1.0, overlap / 0.6))  # 60% term overlap counts as fully supported
        if overlap < 0.25:
            unsupported += 1
    return covered / len(claims), sum(support_scores) / len(support_scores), unsupported


def assess(inp: ConfidenceInputs) -> ConfidenceAssessment:
    d = inp.draft
    retrieval = _retrieval_signal(inp.retrieval, inp.threshold)
    coverage, support, unsupported = _claim_support(d, inp.sources)
    model_suff = SUFFICIENCY_VALUE[d.evidence_sufficiency]

    score = 100 * (0.30 * retrieval + 0.20 * coverage + 0.20 * support + 0.30 * model_suff)
    penalties = {
        "contradictions": min(30, 15 * len(d.contradictions)),
        "missing_information": min(15, 5 * len(d.missing_information)),
        "invalid_citations": min(20, 10 * inp.invalid_citations),
        "unsupported_claims": min(20, 7 * unsupported),
    }
    score = int(round(max(0.0, min(100.0, score - sum(penalties.values())))))

    t = inp.confidence_threshold
    level = "high" if score >= min(100, t + 15) else "medium" if score >= max(0, t - 10) else "low"

    no_evidence = inp.retrieval.quality == "none" or not inp.sources
    if d.evidence_sufficiency == "insufficient" and d.clarification_question:
        decision = "clarify"
    elif level == "high":
        decision = "answer"
    elif level == "medium":
        decision = "answer_with_caveat"
    elif inp.retries_left > 0 and inp.retrieval.quality != "good":
        decision = "retry"
    else:
        decision = "clarify"
    # A model that itself says the evidence is insufficient is never presented as a confident answer.
    if d.evidence_sufficiency == "insufficient" and decision in ("answer", "answer_with_caveat"):
        decision = "clarify" if level == "low" or no_evidence else "answer_with_caveat"
        level = "low" if decision == "clarify" else "medium"

    reasons = []
    reasons.append(
        f"retrieval was {inp.retrieval.quality}"
        + (f" (best similarity {inp.retrieval.top_similarity:.2f})" if inp.retrieval.top_similarity is not None else "")
    )
    if d.claims:
        reasons.append(f"{round(coverage * 100)}% of claims cite a retrieved source")
    reasons.append(f"the model judged the evidence {d.evidence_sufficiency}")
    if d.contradictions:
        reasons.append(f"{len(d.contradictions)} contradiction(s) between sources")
    if inp.invalid_citations:
        reasons.append(f"{inp.invalid_citations} invalid citation(s) were removed")
    explanation = f"{level.capitalize()} confidence: " + "; ".join(reasons) + ". (Heuristic score, not a probability.)"

    return ConfidenceAssessment(
        confidence_level=level,
        confidence_score=score,
        evidence_sufficiency=d.evidence_sufficiency,
        missing_information=d.missing_information,
        decision=decision,
        explanation=explanation,
        signals={
            "retrieval_quality": inp.retrieval.quality,
            "retrieval_signal": round(retrieval, 3),
            "claim_coverage": round(coverage, 3),
            "lexical_support": round(support, 3),
            "model_sufficiency": d.evidence_sufficiency,
            "penalties": penalties,
            "score_is_calibrated_probability": False,
        },
    )


def not_applicable(explanation: str, level: str = "medium", score: int = 50) -> ConfidenceAssessment:
    return ConfidenceAssessment(
        confidence_level=level,
        confidence_score=score,
        evidence_sufficiency="not_applicable",
        decision="answer",
        explanation=explanation,
        signals={"score_is_calibrated_probability": False},
    )
