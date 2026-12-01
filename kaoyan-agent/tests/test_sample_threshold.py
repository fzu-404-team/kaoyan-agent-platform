"""Small-sample threshold lowered from 5 to 1 for classroom demos (2026-11-19).

Selected regression cases pin the former threshold of 5 through the legacy_sample_threshold
fixture; this module checks what the current threshold actually produces.
"""
import pytest

from agents.learning_validation import _legacy_suggestion
from core.errors import InvalidModelOutput
from learning import LearningSuggestion, rule_learning_answer
from learning_suggestions import interval_small_sample_text, suggestion_candidates
from schemas import ConversationResolution

STATS_EVIDENCE = [{"ref": "stats", "kind": "stats"}]


def rule_text(stats: dict) -> str:
    """Render the deterministic learning answer for one statistics snapshot."""
    plan = ConversationResolution(action="LEARNING_ANALYSIS", standaloneQuery="分析薄弱点")
    return rule_learning_answer({"statistics": stats}, plan)


def test_single_attempt_points_are_judged_and_only_empty_groups_need_samples() -> None:
    stats = {
        "questionCount": 3, "correctCount": 1, "from": "2026-11-01", "to": "2026-11-19",
        "knowledgePoints": [
            {"knowledgePoint": "线程", "questionCount": 1, "correctCount": 0},
            {"knowledgePoint": "栈", "questionCount": 2, "correctCount": 1},
        ],
        "learningProfile": {"revision": 1, "independentSamples": 1, "groups": [
            {"knowledgePoint": "线程", "difficulty": "EASY", "samples": 1},
            {"knowledgePoint": "调度时机", "difficulty": "MEDIUM", "samples": 0},
        ]},
    }
    text = rule_text(stats)
    assert "线程：作答1次，错1次，正确率0.0%" in text
    assert "栈：作答2次，错1次，正确率50.0%" in text
    assert "作答样本不足" not in text
    assert "画像复习优先（各组独立样本均不少于1条）：线程（简单）。" in text
    assert "以下画像分组独立样本不足1条，建议补充独立样本：调度时机（中等，0条）。" in text


def test_collect_samples_candidates_only_appear_without_any_attempt() -> None:
    one = {"evidence": STATS_EVIDENCE, "statistics": {
        "questionCount": 1, "knowledgePoints": [{"knowledgePoint": "线程", "questionCount": 1}]}}
    assert not [c for c in suggestion_candidates(one, {}) if c.action == "COLLECT_SAMPLES"]

    empty = {"evidence": STATS_EVIDENCE, "statistics": {"questionCount": 0, "knowledgePoints": []}}
    texts = [c.text for c in suggestion_candidates(empty, {}) if c.action == "COLLECT_SAMPLES"]
    assert texts == [interval_small_sample_text()]
    assert "本轮区间统计样本不足1次" in texts[0]


def test_validation_rejects_interval_small_sample_advice_once_one_attempt_exists() -> None:
    suggestion = LearningSuggestion(action="COLLECT_SAMPLES", evidenceRefs=["stats"], sourceIds=[])
    evidence = {"stats": {"ref": "stats", "kind": "stats"}}
    with pytest.raises(InvalidModelOutput, match="suggestion_requires_small_sample_evidence"):
        _legacy_suggestion(suggestion, {"statistics": {"questionCount": 1}}, {}, evidence)
    text = _legacy_suggestion(suggestion, {"statistics": {"questionCount": 0}}, {}, evidence)
    assert text == interval_small_sample_text()
