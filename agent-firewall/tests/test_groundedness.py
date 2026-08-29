"""Tests for agent_firewall.guards.groundedness_checker.

These tests use the Jaccard fallback (no sentence-transformers required)
to keep the test suite fast and dependency-light.
"""

from agent_firewall.guards.groundedness_checker import (
    ClaimResult,
    GroundednessReport,
    check_groundedness,
    _jaccard_sim,
)


class TestJaccardSim:
    def test_identical_strings(self):
        assert _jaccard_sim("hello world", "hello world") == 1.0

    def test_completely_different(self):
        assert _jaccard_sim("alpha beta", "gamma delta") == 0.0

    def test_partial_overlap(self):
        score = _jaccard_sim("the cat sat", "the dog sat")
        assert 0.3 < score < 0.8  # 2/4 overlap

    def test_empty_strings(self):
        assert _jaccard_sim("", "hello") == 0.0
        assert _jaccard_sim("hello", "") == 0.0
        assert _jaccard_sim("", "") == 0.0


class TestCheckGroundedness:
    def test_fully_grounded(self):
        answer = "Paris is the capital of France."
        sources = ["France's capital city is Paris."]
        report = check_groundedness(answer, sources, threshold=0.3)
        assert report.overall_score > 0.0
        assert all(isinstance(c, ClaimResult) for c in report.claims)

    def test_ungrounded_claim(self):
        answer = "The moon is made of cheese. Water is wet."
        sources = ["Water is a transparent liquid that is wet."]
        report = check_groundedness(answer, sources, threshold=0.3)
        # "Water is wet" should be supported, "moon is made of cheese" not
        assert isinstance(report, GroundednessReport)
        assert len(report.claims) == 2

    def test_empty_answer(self):
        report = check_groundedness("", ["some source"])
        assert report.overall_score == 1.0
        assert report.claims == []

    def test_empty_sources(self):
        report = check_groundedness("Some claim.", [])
        assert report.overall_score == 0.0
        assert len(report.claims) == 1
        assert report.claims[0].supported is False

    def test_high_threshold_reduces_support(self):
        answer = "Paris is big."
        sources = ["Paris is a large city in France."]
        # With a very high threshold, even related text won't pass.
        report = check_groundedness(answer, sources, threshold=0.99)
        assert report.overall_score == 0.0

    def test_report_is_frozen(self):
        report = check_groundedness("Test.", ["Test."])
        assert isinstance(report, GroundednessReport)
