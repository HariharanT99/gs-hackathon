"""Tests for agent_firewall.guards.groundedness_checker.

Forced onto the Jaccard fallback so the suite stays fast and never downloads
MiniLM, even if sentence-transformers is installed locally.
"""

import dataclasses

import pytest

from agent_firewall.guards.groundedness_checker import (
    ClaimResult,
    GroundednessReport,
    _jaccard_sim,
    _reset_model_for_tests,
    _split_sentences,
    check_groundedness,
    format_grounded_answer,
)

REFUND_CLAIM = "The refund window is 30 days."
REFUND_SOURCE = "The refund window is 30 days for all plans."
MARS_CLAIM = "The CEO lives on Mars."


@pytest.fixture(autouse=True)
def _jaccard_backend():
    _reset_model_for_tests(force_fallback=True)
    yield
    _reset_model_for_tests(force_fallback=True)


class TestJaccardSim:
    def test_identical_strings(self):
        assert _jaccard_sim("hello world", "hello world") == 1.0

    def test_completely_different(self):
        assert _jaccard_sim("alpha beta", "gamma delta") == 0.0

    def test_partial_overlap(self):
        score = _jaccard_sim("the cat sat", "the dog sat")
        assert 0.3 < score < 0.8  # 2/4 overlap

    def test_empty_and_punctuation_only(self):
        assert _jaccard_sim("", "hello") == 0.0
        assert _jaccard_sim("hello", "") == 0.0
        assert _jaccard_sim("", "") == 0.0
        assert _jaccard_sim("...", "???") == 0.0


class TestSplitSentences:
    def test_abbreviation_and_decimal_stay_intact(self):
        parts = _split_sentences("Dr. Smith approved it. The amount is 3.14.")
        assert len(parts) == 2
        assert parts[0].startswith("Dr. Smith")
        assert "3.14" in parts[1]


class TestCheckGroundedness:
    def test_fully_grounded(self):
        report = check_groundedness(REFUND_CLAIM, [REFUND_SOURCE])
        assert len(report.claims) == 1
        assert report.claims[0].supported is True
        assert report.overall_score == 1.0
        assert report.warning is None
        assert report.is_fully_grounded is True
        assert report.backend == "jaccard"

    def test_mixed_claims(self):
        answer = f"{REFUND_CLAIM} {MARS_CLAIM}"
        report = check_groundedness(answer, [REFUND_SOURCE])
        assert len(report.claims) == 2
        assert report.claims[0].supported is True
        assert report.claims[1].supported is False
        assert 0.0 < report.overall_score < 1.0
        assert report.warning is not None
        assert "may not be accurate" in report.warning
        assert report.is_fully_grounded is False
        assert len(report.ungrounded_claims) == 1

    def test_empty_answer(self):
        report = check_groundedness("", ["some source"])
        assert report.claims == []
        assert report.overall_score == 1.0
        assert report.warning is None
        assert report.is_fully_grounded is True

    def test_empty_sources(self):
        report = check_groundedness("Some claim.", [])
        assert report.overall_score == 0.0
        assert len(report.claims) == 1
        assert report.claims[0].supported is False
        assert report.warning is not None

    def test_whitespace_sources_treated_as_empty(self):
        report = check_groundedness("Some claim.", ["  ", "\n"])
        assert report.overall_score == 0.0
        assert report.claims[0].supported is False

    def test_high_threshold_reduces_support(self):
        report = check_groundedness(REFUND_CLAIM, [REFUND_SOURCE], threshold=0.99)
        assert report.overall_score == 0.0
        assert report.claims[0].supported is False

    def test_split_quality_via_checker(self):
        report = check_groundedness(
            "Dr. Smith approved it. The amount is 3.14.",
            ["unrelated"],
            threshold=0.99,
        )
        assert len(report.claims) == 2
        assert report.claims[0].text.startswith("Dr. Smith")
        assert "3.14" in report.claims[1].text

    def test_greeting_plus_claim(self):
        report = check_groundedness(f"Hello. {REFUND_CLAIM}", [REFUND_SOURCE])
        assert len(report.skipped_claims) == 1
        assert report.skipped_claims[0].skip_reason == "greeting"
        assert len(report.claims) == 1
        assert report.claims[0].supported is True

    def test_question_skipped(self):
        report = check_groundedness("What is the refund window?", [REFUND_SOURCE])
        assert report.claims == []
        assert report.overall_score == 1.0
        assert report.warning is None
        assert report.skipped_claims[0].skip_reason == "question"

    def test_no_information_skipped(self):
        report = check_groundedness("I don't know.", [REFUND_SOURCE])
        assert report.claims == []
        assert report.skipped_claims[0].skip_reason == "no_information"
        assert report.overall_score == 1.0

    def test_mixed_hedge_is_scored(self):
        answer = "I don't know the exact figure, but the contract says 30 days."
        report = check_groundedness(answer, [REFUND_SOURCE])
        assert len(report.claims) == 1
        assert report.claims[0].skipped is False
        assert report.skipped_claims == []

    def test_best_match_chunk_index(self):
        sources = [
            "Unrelated text about weather and cats.",
            REFUND_SOURCE,
        ]
        report = check_groundedness(REFUND_CLAIM, sources)
        assert report.claims[0].best_match_chunk_index == 1
        assert "refund" in (report.claims[0].best_match_excerpt or "").lower()

    def test_score_bounds(self):
        report = check_groundedness(
            f"{REFUND_CLAIM} {MARS_CLAIM}",
            [REFUND_SOURCE],
        )
        for claim in report.claims:
            assert 0.0 <= claim.best_match_score <= 1.0

    def test_report_is_frozen(self):
        report = check_groundedness(REFUND_CLAIM, [REFUND_SOURCE])
        assert isinstance(report, GroundednessReport)
        assert isinstance(report.claims[0], ClaimResult)
        with pytest.raises(dataclasses.FrozenInstanceError):
            report.overall_score = 0.0  # type: ignore[misc]


class TestFormatGroundedAnswer:
    def test_fully_grounded_unchanged(self):
        report = check_groundedness(REFUND_CLAIM, [REFUND_SOURCE])
        assert format_grounded_answer(REFUND_CLAIM, report) == REFUND_CLAIM

    def test_marks_ungrounded_and_adds_footer(self):
        answer = f"{REFUND_CLAIM} {MARS_CLAIM}"
        report = check_groundedness(answer, [REFUND_SOURCE])
        text = format_grounded_answer(answer, report)
        assert "[⚠ ungrounded, score=" in text
        assert MARS_CLAIM in text
        assert "may not be accurate" in text
        lowest = min(c.best_match_score for c in report.ungrounded_claims)
        assert f"{lowest:.2f}" in text
        assert REFUND_CLAIM in text
        # grounded sentence is not marked
        grounded_line = text.split(MARS_CLAIM)[0]
        assert "ungrounded" not in grounded_line

    def test_only_skipped_sentences_unchanged(self):
        answer = "Hello. What is the refund window?"
        report = check_groundedness(answer, [REFUND_SOURCE])
        assert report.claims == []
        assert format_grounded_answer(answer, report) == answer
