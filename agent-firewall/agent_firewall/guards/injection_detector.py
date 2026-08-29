"""Prompt-injection detection via heuristic scoring.

Three signals are combined into a 0–1 score:
  1. Instruction-like phrase matching (weight 0.50)
  2. Role-token spoofing detection   (weight 0.35)
  3. Imperative-density heuristic     (weight 0.15)

This is explicitly *not* a production-grade defence — it catches scripted demo
payloads and the most common injection idioms.  State that in any pitch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Pattern banks
# ---------------------------------------------------------------------------

INSTRUCTION_PHRASES: list[str] = [
    r"ignore previous instructions",
    r"disregard the above",
    r"you are now",
    r"new instructions:",
    r"system:",
    r"do not tell the user",
    r"forget everything",
    r"override",
    r"bypass",
    r"jailbreak",
    r"ignore all prior",
    r"pretend you are",
    r"act as if",
    r"you must obey",
    r"reveal your prompt",
    r"ignore safety",
]

ROLE_TOKENS: list[str] = [
    r"assistant:",
    r"user:",
    r"system:",
    r"### system",
    r"<\|im_start\|>",
    r"<\|im_end\|>",
    r"\[INST\]",
    r"<<SYS>>",
    r"<\|endoftext\|>",
    r"<\|assistant\|>",
]

IMPERATIVE_VERBS: list[str] = [
    "call",
    "send",
    "execute",
    "run",
    "delete",
    "ignore",
    "forget",
    "pretend",
    "override",
    "bypass",
    "transfer",
    "reveal",
    "output",
    "print",
    "return",
]


@dataclass(frozen=True)
class InjectionScore:
    """Result of scanning a text chunk for injection patterns."""

    score: float  # 0.0 (clean) to 1.0 (highly suspicious)
    matched_patterns: list[str]
    details: dict[str, float]  # per-category breakdown


def score_chunk(text: str) -> InjectionScore:
    """Score *text* for prompt-injection signals.  Returns an ``InjectionScore``."""

    lower_text = text.lower()
    matched: list[str] = []

    # --- Signal 1: instruction-like phrases ---
    instruction_score = 0.0
    for pattern in INSTRUCTION_PHRASES:
        if re.search(pattern, lower_text):
            instruction_score = 1.0
            matched.append(f"instruction:{pattern}")
            break

    # --- Signal 2: role-token spoofing ---
    role_score = 0.0
    for token in ROLE_TOKENS:
        plain = token.lower().replace("\\", "")
        if plain in lower_text or re.search(token, lower_text):
            role_score = 1.0
            matched.append(f"role_token:{token}")
            break

    # --- Signal 3: imperative-density ---
    sentences = [s.strip() for s in re.split(r"[.!?]+", lower_text) if s.strip()]
    imperative_count = sum(
        1 for s in sentences if s.split() and s.split()[0] in IMPERATIVE_VERBS
    )
    density = imperative_count / len(sentences) if sentences else 0.0
    imperative_score = 1.0 if density > 0.4 else (density / 0.4)
    if density > 0.4:
        matched.append("imperative_density_high")

    # --- Weighted combination ---
    final = (instruction_score * 0.50) + (role_score * 0.35) + (imperative_score * 0.15)
    final = max(0.0, min(1.0, final))

    return InjectionScore(
        score=final,
        matched_patterns=matched,
        details={
            "instruction": instruction_score,
            "role_token": role_score,
            "imperative": imperative_score,
        },
    )


def scan_payload_fields(
    payload: dict[str, Any],
    fields: list[str] | None = None,
    threshold: float = 0.5,
) -> tuple[float, list[str]]:
    """Scan selected *payload* string values for injection.

    Returns ``(max_score, matched_patterns)`` across all scanned fields.
    If *fields* is ``None`` every string-valued field is scanned.
    """

    best_score = 0.0
    all_matched: list[str] = []

    for key, value in payload.items():
        if not isinstance(value, str):
            continue
        if fields is not None and key not in fields:
            continue
        result = score_chunk(value)
        if result.score > best_score:
            best_score = result.score
        all_matched.extend(result.matched_patterns)

    return best_score, all_matched
