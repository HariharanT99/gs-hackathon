"""Groundedness / hallucination checking.

Splits an LLM answer into sentences, skips non-business lines (greetings,
questions, “I don’t know”), and measures how well each remaining claim is
supported by the provided source chunks.

Strategy:
  * **Primary**: ``sentence-transformers/all-MiniLM-L6-v2`` cosine similarity.
  * **Fallback**: Jaccard word-overlap (when sentence-transformers is not installed).

The fallback keeps the library functional without heavy ML dependencies.
Install the full ML stack with ``pip install agent-tool-firewall[ml]``.

This is embedding similarity, not a full NLI entailment model.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
_EXCERPT_LIMIT = 200

_ABBREVIATIONS = frozenset(
    {
        "mr",
        "mrs",
        "ms",
        "dr",
        "prof",
        "sr",
        "jr",
        "vs",
        "etc",
        "e.g",
        "i.e",
        "u.s",
        "u.k",
        "inc",
        "ltd",
        "st",
        "ave",
        "no",
    }
)

_GREETINGS = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "good morning",
        "good afternoon",
        "good evening",
        "thanks",
        "thank you",
        "you're welcome",
        "youre welcome",
        "sure",
        "of course",
        "happy to help",
        "let me know if you need anything",
    }
)

_NO_INFO_RES = [
    re.compile(r"^i don't know$"),
    re.compile(r"^i do not know$"),
    re.compile(r"^i'm not sure$"),
    re.compile(r"^i am not sure$"),
    re.compile(r"^i cannot find$"),
    re.compile(r"^i can't find$"),
    re.compile(r"^i don't have (that )?information$"),
    re.compile(r"^no information( available)?$"),
    re.compile(r"^i don't have enough (context|information)$"),
]

_INTERROGATIVE_START = frozenset(
    {
        "who",
        "what",
        "when",
        "where",
        "why",
        "how",
        "is",
        "are",
        "do",
        "does",
        "can",
        "could",
        "would",
        "should",
    }
)

_PUNCT_RE = re.compile(r"[.,;:!?()\[\]\"']")
_PUNCT_ONLY_RE = re.compile(r"^[^\w]+$")


@dataclass(frozen=True)
class ClaimResult:
    """Groundedness assessment for a single claim/sentence."""

    text: str
    supported: bool
    best_match_score: float
    best_match_chunk_index: int | None = None
    best_match_excerpt: str | None = None
    skipped: bool = False
    skip_reason: str | None = None


@dataclass(frozen=True)
class GroundednessReport:
    """Aggregated groundedness assessment."""

    claims: list[ClaimResult]
    skipped_claims: list[ClaimResult]
    overall_score: float
    threshold: float
    backend: str
    warning: str | None

    @property
    def is_fully_grounded(self) -> bool:
        """True if every scored claim is supported (no scored claims → True)."""
        return all(c.supported for c in self.claims)

    @property
    def ungrounded_claims(self) -> list[ClaimResult]:
        """Scored claims with supported=False."""
        return [c for c in self.claims if not c.supported]


# ---------------------------------------------------------------------------
# Embedding model (lazy singleton)
# ---------------------------------------------------------------------------

_model: Any = None
_MODEL_SENTINEL = "fallback"
_fallback_logged = False


def _get_model() -> Any:
    global _model, _fallback_logged
    if _model is not None:
        return _model
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore[import-untyped]

        _model = SentenceTransformer(_MODEL_NAME)
    except ImportError:
        _model = _MODEL_SENTINEL
        if not _fallback_logged:
            logger.info(
                "sentence-transformers not installed; using Jaccard fallback "
                "for groundedness checks"
            )
            _fallback_logged = True
    return _model


def _reset_model_for_tests(*, force_fallback: bool = True) -> None:
    """Test hook: pin the Jaccard backend so CI never downloads MiniLM."""
    global _model
    _model = _MODEL_SENTINEL if force_fallback else None


def _cosine_matrix(
    claim_embs: Any,
    source_embs: Any,
) -> list[tuple[float, int]]:
    """Return (best_score, best_index) per claim row."""
    try:
        import numpy as np  # type: ignore[import-untyped]
    except ImportError:
        return [(0.0, 0) for _ in range(len(claim_embs))]

    claims = np.asarray(claim_embs, dtype=float)
    sources = np.asarray(source_embs, dtype=float)
    if claims.ndim == 1:
        claims = claims.reshape(1, -1)
    if sources.ndim == 1:
        sources = sources.reshape(1, -1)

    c_norm = np.linalg.norm(claims, axis=1, keepdims=True)
    s_norm = np.linalg.norm(sources, axis=1, keepdims=True)
    c_norm = np.clip(c_norm, 1e-12, None)
    s_norm = np.clip(s_norm, 1e-12, None)
    sims = (claims / c_norm) @ (sources / s_norm).T
    best_idx = np.argmax(sims, axis=1)
    best_scores = sims[np.arange(len(claims)), best_idx]
    return [(float(best_scores[i]), int(best_idx[i])) for i in range(len(claims))]


def _tokens(text: str) -> set[str]:
    cleaned = _PUNCT_RE.sub(" ", text.lower())
    return {t for t in cleaned.split() if len(t) >= 2}


def _jaccard_sim(s1: str, s2: str) -> float:
    """Fallback: word-level Jaccard similarity."""
    set1 = _tokens(s1)
    set2 = _tokens(s2)
    if not set1 or not set2:
        return 0.0
    return len(set1 & set2) / len(set1 | set2)


# ---------------------------------------------------------------------------
# Sentence split + skip
# ---------------------------------------------------------------------------


def _fold_quotes(text: str) -> str:
    return text.replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")


def _split_sentences(text: str) -> list[str]:
    """Split on .!? without breaking abbreviations or decimals."""
    text = _fold_quotes(re.sub(r"\s+", " ", text).strip())
    if not text:
        return []

    sentences: list[str] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ".!?":
            if ch == ".":
                if i > 0 and i + 1 < n and text[i - 1].isdigit() and text[i + 1].isdigit():
                    i += 1
                    continue
                if i + 1 < n and text[i + 1].isalpha():
                    i += 1
                    continue
                word_start = i
                while word_start > 0 and (
                    text[word_start - 1].isalpha() or text[word_start - 1] == "."
                ):
                    word_start -= 1
                token = text[word_start:i].rstrip(".").lower()
                if token in _ABBREVIATIONS:
                    i += 1
                    continue
            if i + 1 >= n or text[i + 1].isspace():
                piece = text[start : i + 1].strip()
                if piece and not _PUNCT_ONLY_RE.match(piece):
                    sentences.append(piece)
                start = i + 1
        i += 1

    tail = text[start:].strip()
    if tail and not _PUNCT_ONLY_RE.match(tail):
        sentences.append(tail)
    return sentences


def _normalize_for_skip(sentence: str) -> str:
    folded = _fold_quotes(sentence).lower().strip()
    return re.sub(r"[.!,;:]+$", "", folded).strip()


def _skip_reason(sentence: str) -> str | None:
    stripped = sentence.strip()
    if stripped.endswith("?"):
        return "question"

    norm = _normalize_for_skip(stripped)
    if not norm:
        return None
    if norm in _GREETINGS:
        return "greeting"
    for pattern in _NO_INFO_RES:
        if pattern.match(norm):
            return "no_information"

    words = norm.split()
    if (
        words
        and words[0] in _INTERROGATIVE_START
        and len(words) <= 12
        and "but" not in words
    ):
        return "question"
    return None


def _excerpt(chunk: str) -> str:
    chunk = chunk.strip()
    if len(chunk) <= _EXCERPT_LIMIT:
        return chunk
    return chunk[: _EXCERPT_LIMIT - 3].rstrip() + "..."


def _build_warning(claims: list[ClaimResult]) -> str | None:
    ungrounded = [c for c in claims if not c.supported]
    if not ungrounded:
        return None
    lowest = min(c.best_match_score for c in ungrounded)
    return (
        f"Groundedness warning: {len(ungrounded)} of {len(claims)} claims look "
        f"unsupported (lowest score {lowest:.2f}). This answer may not be accurate."
    )


def _empty_report(
    threshold: float,
    backend: str,
    skipped: list[ClaimResult] | None = None,
) -> GroundednessReport:
    return GroundednessReport(
        claims=[],
        skipped_claims=list(skipped or []),
        overall_score=1.0,
        threshold=threshold,
        backend=backend,
        warning=None,
    )


def _skipped_result(text: str, reason: str) -> ClaimResult:
    return ClaimResult(
        text=text,
        supported=False,
        best_match_score=0.0,
        skipped=True,
        skip_reason=reason,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def check_groundedness(
    answer: str,
    source_chunks: list[str],
    threshold: float = 0.5,
) -> GroundednessReport:
    """Check how well each business claim in *answer* is supported by *source_chunks*."""

    threshold = max(0.0, min(1.0, float(threshold)))
    model = _get_model()
    backend = "jaccard" if model is _MODEL_SENTINEL else "embedding"

    sentences = _split_sentences(answer)
    skipped: list[ClaimResult] = []
    claim_texts: list[str] = []
    for sent in sentences:
        reason = _skip_reason(sent)
        if reason:
            skipped.append(_skipped_result(sent, reason))
        else:
            claim_texts.append(sent)

    if not claim_texts:
        return _empty_report(threshold, backend, skipped)

    sources = [c.strip() for c in source_chunks if c and str(c).strip()]

    if not sources:
        claims = [
            ClaimResult(text=text, supported=False, best_match_score=0.0)
            for text in claim_texts
        ]
        return GroundednessReport(
            claims=claims,
            skipped_claims=skipped,
            overall_score=0.0,
            threshold=threshold,
            backend=backend,
            warning=_build_warning(claims),
        )

    scores: list[tuple[float, int]]
    if model is not _MODEL_SENTINEL:
        source_embs = model.encode(sources)
        claim_embs = model.encode(claim_texts)
        scores = _cosine_matrix(claim_embs, source_embs)
    else:
        scores = []
        for text in claim_texts:
            best_score = 0.0
            best_idx = 0
            for idx, chunk in enumerate(sources):
                score = _jaccard_sim(text, chunk)
                if score > best_score:
                    best_score = score
                    best_idx = idx
            scores.append((best_score, best_idx))

    claims: list[ClaimResult] = []
    supported_count = 0
    for text, (best_score, best_idx) in zip(claim_texts, scores, strict=True):
        supported = best_score >= threshold
        if supported:
            supported_count += 1
        claims.append(
            ClaimResult(
                text=text,
                supported=supported,
                best_match_score=best_score,
                best_match_chunk_index=best_idx,
                best_match_excerpt=_excerpt(sources[best_idx]),
            )
        )

    return GroundednessReport(
        claims=claims,
        skipped_claims=skipped,
        overall_score=supported_count / len(claims),
        threshold=threshold,
        backend=backend,
        warning=_build_warning(claims),
    )


def format_grounded_answer(answer: str, report: GroundednessReport) -> str:
    """Return the answer with ungrounded sentences marked and a warning footer.

    Grounded / skipped sentences are left unchanged. Fully grounded answers
    (or answers with no scored claims) are returned unchanged.
    """
    if report.warning is None:
        return answer

    occurrences: list[tuple[int, ClaimResult]] = []
    search_from = 0
    for claim in report.ungrounded_claims:
        idx = answer.find(claim.text, search_from)
        if idx < 0:
            idx = answer.find(claim.text)
        if idx < 0:
            continue
        occurrences.append((idx, claim))
        search_from = idx + len(claim.text)

    occurrences.sort(key=lambda item: item[0], reverse=True)
    result = answer
    for idx, claim in occurrences:
        mark = f" [⚠ ungrounded, score={claim.best_match_score:.2f}]"
        insert_at = idx + len(claim.text)
        result = result[:insert_at] + mark + result[insert_at:]

    return result.rstrip() + "\n\n⚠ " + report.warning
