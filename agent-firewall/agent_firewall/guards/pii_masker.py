"""Reversible PII masking via regex detection.

Detected PII types: EMAIL, PHONE, CREDIT_CARD, SSN, IPV4.

The masker maintains a bidirectional mapping so that authorised output paths
can call ``unmask()`` to restore original values, while the LLM only ever
sees ``[REDACTED_EMAIL_1]``-style tokens.

Each ``PIIMasker`` instance is request-scoped.  The module-level convenience
functions (``mask_pii``, ``unmask_pii``, etc.) use a ``ContextVar``-backed
instance so the mapping is automatically isolated per async task / thread.
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Pattern bank
# ---------------------------------------------------------------------------

PII_PATTERNS: dict[str, re.Pattern[str]] = {
    "EMAIL": re.compile(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b"
    ),
    "PHONE": re.compile(
        r"(?<!\d)"
        r"(?:\+?1[-.\s]?)?"
        r"\(?[2-9]\d{2}\)?"
        r"[-.\s]?"
        r"\d{3}"
        r"[-.\s]?"
        r"\d{4}"
        r"(?!\d)"
    ),
    "CREDIT_CARD": re.compile(
        r"\b(?:"
        r"4\d{3}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}"       # Visa 16
        r"|4\d{3}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{1}"       # Visa 13
        r"|5[1-5]\d{2}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}"  # Mastercard
        r"|3[47]\d{2}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{3}"   # Amex (15)
        r"|3[47]\d{13}"                                     # Amex no sep
        r"|6(?:011|5\d{2})[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}"  # Discover
        r"|4[0-9]{12}(?:[0-9]{3})?"                         # Visa plain
        r"|5[1-5][0-9]{14}"                                  # MC plain
        r")\b"
    ),
    "SSN": re.compile(
        r"\b(?:(?!000)(?!666)(?:[0-6]\d{2}|7(?:[0-6]\d|7[012]))[-\s]?"
        r"(?!00)\d{2}[-\s]?(?!0000)\d{4})\b"
    ),
    "IPV4": re.compile(r"\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b"),
}


# ---------------------------------------------------------------------------
# PIIMasker class
# ---------------------------------------------------------------------------

@dataclass
class PIIMasker:
    """Regex-based PII detection with reversible masking."""

    _mapping: dict[str, str] = field(default_factory=dict)          # token → original
    _reverse_mapping: dict[str, str] = field(default_factory=dict)  # original → token
    _counters: dict[str, int] = field(default_factory=dict)         # pii_type → count

    def mask(self, text: str) -> str:
        """Replace all PII in *text* with ``[REDACTED_<TYPE>_N]`` tokens."""
        masked_text = text
        for pii_type, pattern in PII_PATTERNS.items():
            unique_matches = {m.group(0) for m in pattern.finditer(masked_text)}
            for match_val in unique_matches:
                if match_val in self._reverse_mapping:
                    token = self._reverse_mapping[match_val]
                else:
                    self._counters[pii_type] = self._counters.get(pii_type, 0) + 1
                    token = f"[REDACTED_{pii_type}_{self._counters[pii_type]}]"
                    self._mapping[token] = match_val
                    self._reverse_mapping[match_val] = token
                masked_text = masked_text.replace(match_val, token)
        return masked_text

    def unmask(self, masked_text: str) -> str:
        """Restore original PII values from tokens."""
        text = masked_text
        for token, original in self._mapping.items():
            text = text.replace(token, original)
        return text

    def get_mapping(self) -> dict[str, str]:
        """Return the current ``{token: original}`` mapping."""
        return self._mapping.copy()

    def reset(self) -> None:
        """Clear all mappings for a new request."""
        self._mapping.clear()
        self._reverse_mapping.clear()
        self._counters.clear()

    def get_detected_types(self) -> list[str]:
        """Return PII types found so far."""
        return list(self._counters.keys())

    @property
    def has_pii(self) -> bool:
        """``True`` if any PII has been detected."""
        return bool(self._counters)


# ---------------------------------------------------------------------------
# Request-scoped convenience functions (ContextVar-backed)
# ---------------------------------------------------------------------------

_request_masker: ContextVar[PIIMasker | None] = ContextVar(
    "_request_masker", default=None
)


def _get_masker() -> PIIMasker:
    masker = _request_masker.get()
    if masker is None:
        masker = PIIMasker()
        _request_masker.set(masker)
    return masker


def mask_pii(text: str) -> str:
    """Mask PII in *text* using the request-scoped masker."""
    return _get_masker().mask(text)


def unmask_pii(text: str) -> str:
    """Restore PII from tokens using the request-scoped masker."""
    return _get_masker().unmask(text)


def reset_pii_masker() -> None:
    """Clear the request-scoped masker state."""
    _get_masker().reset()


def get_pii_mapping() -> dict[str, str]:
    """Return the current ``{token: original}`` mapping."""
    return _get_masker().get_mapping()


def scan_payload_for_pii(
    payload: dict[str, Any],
    fields: list[str] | None = None,
    types_to_detect: list[str] | None = None,
) -> dict[str, list[str]]:
    """Scan *payload* string fields for PII.

    Returns ``{field_name: [pii_types_found]}`` for fields where PII was detected.
    Does *not* mutate the payload; use ``mask_payload_pii`` for that.
    """

    active_patterns = PII_PATTERNS
    if types_to_detect:
        active_patterns = {
            k: v for k, v in PII_PATTERNS.items() if k in types_to_detect
        }

    results: dict[str, list[str]] = {}
    for key, value in payload.items():
        if not isinstance(value, str):
            continue
        if fields is not None and key not in fields:
            continue
        found_types: list[str] = []
        for pii_type, pattern in active_patterns.items():
            if pattern.search(value):
                found_types.append(pii_type)
        if found_types:
            results[key] = found_types
    return results


def mask_payload_pii(
    payload: dict[str, Any],
    fields: list[str] | None = None,
    masker: PIIMasker | None = None,
) -> dict[str, Any]:
    """Return a copy of *payload* with PII masked in string fields."""

    m = masker or PIIMasker()
    masked = dict(payload)
    for key, value in masked.items():
        if not isinstance(value, str):
            continue
        if fields is not None and key not in fields:
            continue
        masked[key] = m.mask(value)
    return masked
