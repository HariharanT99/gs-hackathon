"""Groundedness / hallucination checking.

Splits an LLM answer into sentences and measures how well each sentence is
supported by the provided source chunks.

Strategy:
  * **Primary**: ``sentence-transformers/all-MiniLM-L6-v2`` cosine similarity.
  * **Fallback**: Jaccard word-overlap (when sentence-transformers is not installed).

The fallback keeps the library functional without heavy ML dependencies.
Install the full ML stack with ``pip install agent-firewall[ml]``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ClaimResult:
    """Groundedness assessment for a single claim/sentence."""

    text: str
    supported: bool
    best_match_score: float


@dataclass(frozen=True)
class GroundednessReport:
    """Aggregated groundedness assessment."""

    claims: list[ClaimResult]
    overall_score: float  # fraction of supported claims (0–1)


# ---------------------------------------------------------------------------
# Embedding model (lazy singleton)
# ---------------------------------------------------------------------------

_model: Any = None
_MODEL_SENTINEL = "fallback"


def _get_model() -> Any:
    global _model
    if _model is not None:
        return _model
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore[import-untyped]

        _model = SentenceTransformer("all-MiniLM-L6-v2")
    except ImportError:
        _model = _MODEL_SENTINEL
    return _model


def _cosine_sim(v1: Any, v2: Any) -> float:
    try:
        import numpy as np  # type: ignore[import-untyped]
    except ImportError:
        return 0.0
    dot = float(np.dot(v1, v2))
    norm1 = float(np.linalg.norm(v1))
    norm2 = float(np.linalg.norm(v2))
    if norm1 == 0 or norm2 == 0:
        return 0.0
    return dot / (norm1 * norm2)


def _jaccard_sim(s1: str, s2: str) -> float:
    """Fallback: word-level Jaccard similarity."""
    set1 = set(s1.lower().split())
    set2 = set(s2.lower().split())
    if not set1 or not set2:
        return 0.0
    return len(set1 & set2) / len(set1 | set2)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def check_groundedness(
    answer: str,
    source_chunks: list[str],
    threshold: float = 0.5,
) -> GroundednessReport:
    """Check how well each sentence of *answer* is supported by *source_chunks*.

    Parameters
    ----------
    answer:
        The LLM-generated text to verify.
    source_chunks:
        The source/reference passages that should back the answer.
    threshold:
        Minimum similarity score for a claim to be considered "supported".

    Returns
    -------
    GroundednessReport
        Per-sentence assessment and an overall score (fraction of supported claims).
    """

    model = _get_model()

    sentences = [s.strip() for s in re.split(r"[.!?]+", answer) if s.strip()]
    if not sentences:
        return GroundednessReport(claims=[], overall_score=1.0)

    if not source_chunks:
        claims = [
            ClaimResult(text=s, supported=False, best_match_score=0.0)
            for s in sentences
        ]
        return GroundednessReport(claims=claims, overall_score=0.0)

    # Pre-compute source embeddings when using the real model.
    source_embeddings = None
    if model is not _MODEL_SENTINEL:
        source_embeddings = model.encode(source_chunks)

    claims: list[ClaimResult] = []
    supported_count = 0

    for sent in sentences:
        best_score = 0.0
        if model is not _MODEL_SENTINEL and source_embeddings is not None:
            sent_emb = model.encode([sent])[0]
            for src_emb in source_embeddings:
                score = _cosine_sim(sent_emb, src_emb)
                if score > best_score:
                    best_score = float(score)
        else:
            for chunk in source_chunks:
                score = _jaccard_sim(sent, chunk)
                if score > best_score:
                    best_score = score

        supported = best_score >= threshold
        if supported:
            supported_count += 1
        claims.append(
            ClaimResult(text=sent, supported=supported, best_match_score=best_score)
        )

    return GroundednessReport(
        claims=claims,
        overall_score=supported_count / len(sentences) if sentences else 1.0,
    )
