"""Concise study priorities grounded in the current statistics and exam reference."""

import logging
import re
from collections.abc import Mapping

from pydantic import Field

from agents.base import StructuredAgent
from agents.learning_validation import PERSONAL_FACT
from core.context import JsonValue
from core.errors import MODEL_FAILURES, InvalidModelOutput, fallback_reason, failure_reason
from core.model import prepare_input
from core.runtime import withhold_model_deltas
from exam_priority import ExamAnalysis, model_reference, try_analyze
from intents import positive_request
from learning import model_allowed, model_messages, rules_notice, safe_learning_context, weak_point_topics
from learning_suggestions import count, rows
from prompts import get
from schemas import ConversationRequest, ConversationResolution, StrictModel


log = logging.getLogger(__name__)
OVERVIEW = re.compile(r"学情|薄弱|掌握|复习.{0,6}(?:重点|优先|建议|安排)|(?:怎么|如何|优先|安排).{0,10}复习")
STAT_DETAIL = re.compile(r"明细|逐(?:项|条)|分别|正确率|百分比|作答次数|错题数|(?:多少|几)(?:道|题|次)")
UNSUPPORTED_STEP = re.compile(r"[\r\n<>\[\]％%]|https?[:：]|www\.|408os\.cn|必考|累计|预测分|录取", re.I)
MAX_TOPIC_LENGTH = 255


class ReviewFocus(StrictModel):
    """Select one snapshot topic and propose one short study action."""

    topic: str = Field(min_length=1, max_length=MAX_TOPIC_LENGTH)
    nextStep: str = Field(min_length=1, max_length=72)


class LearningOverview(StrictModel):
    """Model output for a general learning review, kept internal to the expert."""

    priorities: list[ReviewFocus] = Field(min_length=1, max_length=2)


def is_overview(plan: ConversationResolution) -> bool:
    """Identify a general stats review while preserving direct record requests."""
    query = positive_request(plan.standaloneQuery)
    return (
        plan.operation == "NONE"
        and not plan.clarification
        and plan.reads == ["stats"]
        and plan.knowledgePoint is None
        and not plan.questionRefs
        and plan.ordinal is None
        and bool(OVERVIEW.search(query))
        and not STAT_DETAIL.search(query)
    )


def _review_topics(stats: Mapping[str, JsonValue], exam: ExamAnalysis | None = None) -> list[str]:
    """Return topics with actual interval errors, optionally ordered by exam evidence."""
    points = []
    for row in rows(stats.get("knowledgePoints")):
        attempts = count(row, "questionCount", "count")
        correct = count(row, "correctCount", "correct")
        name = row.get("knowledgePoint") or row.get("name")
        if isinstance(name, str) and name and attempts is not None and correct is not None and attempts > correct:
            points.append({**row, "knowledgePoint": name, "questionCount": attempts, "correctCount": correct})
    topics = weak_point_topics(points, limit=len(points), max_topic_length=MAX_TOPIC_LENGTH)
    if exam is None:
        return topics
    ordered = [name for priority in exam.priorities for name in priority.points if name in topics]
    return list(dict.fromkeys(ordered + topics))


def _render_overview(
    stats: Mapping[str, JsonValue], topics: list[str], priorities: list[ReviewFocus] | None = None,
) -> str:
    """Describe the next action without reprinting the exam report."""
    total = count(stats, "questionCount")
    if total is None:
        return "暂未读取到本轮学习统计。可以先去学习统计查看所选范围的有效作答。"
    if total == 0:
        return "这段时间还没有已提交的练习。先选一组基础题独立完成，记录卡住的知识点，之后再判断复习重点。"
    if not topics:
        if count(stats, "wrongAttempts") == 0:
            return "这段时间的作答没有出现错误。可以换一组不同题型独立练习，看看换个问法是否同样会做。"
        return "现有记录还不足以定位具体薄弱点。先回看近期错题，按出错步骤归类，再挑一个最常出错的知识点复练。"
    if priorities is None:
        focus = "、".join(topics[:2])
        action = f"先复盘{focus}的错题，找出卡住的步骤，再做几道同类题检验。"
    else:
        lines = "\n".join(f"- **{item.topic}**。{item.nextStep.strip()}" for item in priorities)
        action = "建议优先复习以下内容。\n\n" + lines
    return f"{action}\n\n完整记录可在学习统计查看。"


async def learning_overview(
    agent: StructuredAgent, req: ConversationRequest, plan: ConversationResolution, conditions: dict,
) -> dict:
    """Use one authorized model attempt for an action-oriented analysis, with local fallback."""
    local = safe_learning_context(req, external=False, plan=plan)
    stats = local.get("statistics", {})
    has_attempts = bool(count(stats, "questionCount"))
    exam = try_analyze(stats.get("knowledgePoints", [])) if has_attempts else None
    topics = _review_topics(stats, exam) if has_attempts else []
    result = {
        "outcome": "COMPLETED",
        "answer": _render_overview(stats, topics),
        "conditions": conditions,
        "standaloneQuery": plan.standaloneQuery,
        "evidence": local.get("evidence", []),
        "explanationMode": "rules",
    }
    notice = rules_notice(req, agent.settings, ["stats"])
    if notice:
        result["notice"] = notice
    if not topics or not model_allowed(req, agent.settings) or notice:
        return result
    external = safe_learning_context(req, plan=plan)
    if exam and exam.has_evidence:
        external["examReference"] = model_reference(exam)
    prompt = get("learning_overview")
    try:
        prepared = prepare_input(agent.settings, prompt, {
            "input": req.userInput,
            "messages": model_messages(req),
            "learningContext": external,
        }, LearningOverview)
        visible = prepared.payload.get("learningContext")
        visible_stats = visible.get("statistics") if isinstance(visible, dict) else None
        if not isinstance(visible_stats, dict):
            raise InvalidModelOutput("learning_statistics_missing")
        allowed = set(_review_topics(visible_stats))
        if not allowed:
            raise InvalidModelOutput("learning_statistics_missing")
        with withhold_model_deltas():
            answer = await agent.model.generate(prompt, prepared.payload, LearningOverview)
        selected = {item.topic for item in answer.priorities}
        if not selected <= allowed or len(selected) != len(answer.priorities):
            raise InvalidModelOutput("unknown_suggestion_evidence")
        if any(
            not item.nextStep.strip()
            or PERSONAL_FACT.search(item.nextStep)
            or UNSUPPORTED_STEP.search(item.nextStep)
            for item in answer.priorities
        ):
            raise InvalidModelOutput("invalid_learning_action")
        result["answer"] = _render_overview(stats, topics, answer.priorities)
        result["explanationMode"] = "ai"
    except MODEL_FAILURES as error:
        log.warning("learningOverviewFailure=%s reason=%s", type(error).__name__, failure_reason(error))
        result.update(
            explanationMode="fallback",
            fallbackReason=fallback_reason(error),
            notice="AI分析暂不可用，已按本轮学习记录给出复习建议。",
        )
    return result
