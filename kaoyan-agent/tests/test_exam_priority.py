"""exam-priority-rules-v1: wrong evidence combined with third-party exam chapter frequency."""
import json
from pathlib import Path

import pytest

from agents.study import StudyPlannerAgent
from exam_priority import (
    ExamReference, analyze, default_reference, model_reference, priority_lines, study_topics,
)
from learning import rule_learning_answer
from learning_suggestions import suggestion_candidates
from schemas import ConversationResolution
from tests.test_conversation import workflow
from tests.test_multiagent import request

FIXTURES = Path(__file__).parent / "fixtures"
CONFIG = Path(__file__).resolve().parents[2] / "config"
# Shared with kaoyan-frontend/tests/exam-priority-sample.json; both sides assert the same ranking.
SAMPLE = json.loads((CONFIG.parent / "kaoyan-frontend/tests/exam-priority-sample.json").read_text(encoding="utf-8"))


def test_every_current_question_knowledge_point_maps_to_one_chapter_of_its_subject():
    reference = default_reference()
    rows = json.loads((FIXTURES / "question-knowledge-points-20261118.json").read_text(encoding="utf-8"))["knowledgePoints"]
    assert len(rows) == 261
    for row in rows:
        without_subject = reference.chapter_of(row["knowledgePoint"])
        with_subject = reference.chapter_of(row["knowledgePoint"], row["subject"])
        assert without_subject is not None, row
        assert without_subject == with_subject and without_subject.subject == row["subject"], row


def test_longest_keyword_wins_and_ties_stay_unmapped():
    reference = default_reference()
    assert reference.chapter_of("拓扑排序").name == "图"
    assert reference.chapter_of("二叉排序树").name == "查找"
    assert reference.chapter_of("cache替换算法").name == "存储系统"
    assert reference.chapter_of("毫不相关的标签") is None


def test_shared_sample_ranking_matches_frontend_expectation():
    analysis = analyze(SAMPLE["points"])
    assert [p.chapter.label for p in analysis.priorities] == SAMPLE["expected"]["priorities"]
    assert [p.priority for p in analysis.priorities] == SAMPLE["expected"]["scores"]
    assert [c.label for c in analysis.untouched_hot] == SAMPLE["expected"]["untouchedHot"]
    assert list(analysis.unmapped) == SAMPLE["expected"]["unmapped"]


def test_exam_frequency_only_scales_wrong_evidence_and_never_adds_error_free_chapters():
    points = [
        {"knowledgePoint": "串", "questionCount": 10, "correctCount": 5},
        {"knowledgePoint": "页表", "questionCount": 10, "correctCount": 5},
        {"knowledgePoint": "TCP首部", "questionCount": 10, "correctCount": 10},
    ]
    analysis = analyze(points)
    labels = [p.chapter.label for p in analysis.priorities]
    # Same error rate: the frequently tested chapter ranks first; an error-free chapter is not ranked.
    assert labels == ["操作系统·内存管理", "数据结构·串"]
    assert "计算机网络·传输层" not in labels
    assert all(0 < p.exam_factor <= 1 for p in analysis.priorities)


def test_wrong_book_items_are_used_when_statistics_are_absent():
    items = [{"ref": "Q1", "subject": "操作系统", "knowledgePoint": "信号量", "inWrongBook": True},
             {"ref": "Q2", "subject": "操作系统", "knowledgePoint": "信号量同步", "inWrongBook": True}]
    analysis = analyze([], items)
    assert analysis.priorities[0].chapter.label == "操作系统·进程管理"
    assert analysis.priorities[0].wrong == 2


def test_no_evidence_produces_no_answer_lines_but_plan_starts_with_hot_chapters():
    analysis = analyze([])
    assert priority_lines(analysis) == []
    topics = study_topics(analysis, [])
    assert topics[0] == "计算机网络·网络层"
    assert study_topics(analysis, ["栈"]) == ["栈"]


@pytest.mark.asyncio
async def test_study_plan_basis_matches_profile_only_topic_order() -> None:
    req = request("安排3天复习计划", learningContext={"statistics": {
        "learningProfile": {"groups": [{"knowledgePoint": "栈", "samples": 1}]},
    }})
    plan = ConversationResolution(action="STUDY_PLAN", standaloneQuery=req.userInput, reads=["stats"],
                                  studyDays=3, planVersion=2, steps=[{"agent": "STUDY_PLAN"}])
    result = await StudyPlannerAgent(workflow().engine).handle((req, plan))
    study = result["studyPlan"]

    assert [day["topic"] for day in study["days"]] == ["栈", "栈", "栈"]
    assert any("按知识点顺序" in line for line in study["basis"])
    assert not any("真题累计分较高" in line for line in study["basis"])


def test_rule_answer_and_candidates_include_exam_priority_with_source_note():
    plan = ConversationResolution(action="LEARNING_ANALYSIS", standaloneQuery="分析")
    stats = {"questionCount": 30, "correctCount": 18, "knowledgePoints": SAMPLE["points"]}
    answer = rule_learning_answer({"statistics": stats}, plan)
    assert "结合408真题考情的复习优先" in answer and "第三方统计" in answer
    assert f"1. {SAMPLE['expected']['priorities'][0]}" in answer
    context = {"statistics": stats, "evidence": [{"ref": "S1", "kind": "stats"}]}
    texts = [c.text for c in suggestion_candidates(context, {}) if c.action == "PRACTICE_RELATED"]
    assert any(SAMPLE["expected"]["priorities"][0] in text and "第三方统计" in text for text in texts)


def test_model_reference_is_data_only():
    data = model_reference(analyze(SAMPLE["points"]))
    assert data["ruleVersion"] == "exam-priority-rules-v1"
    assert set(data) == {"ruleVersion", "source", "priorities", "untouchedHighFrequency", "unmappedCount"}
    assert all(set(row) <= {"subject", "chapter", "questionCount", "wrongAttempts", "examTotalScore",
                            "highFrequency", "smallSample", "points"} for row in data["priorities"])


def test_invalid_chapter_map_is_rejected():
    data = json.loads((CONFIG / "exam-analysis-408.json").read_text(encoding="utf-8"))
    chapter_map = json.loads((CONFIG / "exam-408-chapter-map.json").read_text(encoding="utf-8"))
    chapter_map["chapters"] = chapter_map["chapters"][1:]
    with pytest.raises(ValueError, match="EXAM_CHAPTER_MAP_INVALID"):
        ExamReference(data, chapter_map)
