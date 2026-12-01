"""Study planning over the authoritative profile, with optional consented prose."""

import json
import logging
import re
from decimal import Decimal

from agents.base import StructuredAgent
from core.errors import MODEL_FAILURES, InvalidModelOutput, fallback_reason, failure_reason
from exam_priority import model_reference, study_topics, try_analyze
from grounding import trusted_numbers
from learning import has_scope, model_allowed, model_messages, safe_learning_context
from prompts import get
from schemas import ConversationRequest, ConversationResolution, StudyPlan

log = logging.getLogger(__name__)

# A sustainable daily ceiling; longer stated availability is not planned as-is.
MAX_DAILY_MINUTES = 720
DURATION = re.compile(r"(\d+(?:\.\d+)?)\s*(小时|分钟|h(?![a-z])|min(?![a-z]))", re.I)
DAILY_DURATION = re.compile(
    r"每(?:天|日)\s*(?:(?:最多|只有|有|能学|可用|学习|可学习|大约|约)\s*)*"
    r"(?P<duration>\d+(?:\.\d+)?\s*(?:小时(?:\s*\d+(?:\.\d+)?\s*分钟)?|分钟))"
)
# Scores and rates are facts, not suggestions (“分钟、分析、分类…” are not scores).
SCORE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:分(?!钟|析|类|别|布|配|解|支|组|层|块|段|享|开|割|治|成|期|批|片|量|步)|%|％)"
)
STAT = re.compile(r"(?:作答|答对|答错|做对|做错|正确|错误)\D{0,4}?(\d+(?:\.\d+)?)\s*(?:次|题|道)")
DAY = re.compile(r"第\s*(\d+)\s*天")
# Payload field names and enums must be explained in Chinese, never quoted to users.
INTERNAL_FIELD = re.compile(
    r"(?<![A-Za-z_])(?:questionCount|correctCount|uniqueQuestions|wrongCount|wrongAttempts|accuracy"
    r"|revision|algorithmVersion|blueprintVersion|referenceScore|coverage|independentSamples"
    r"|assistedSamples|unknownSamples|sufficient|masteryIndex|sampleStatus|weight|priority|anomaly"
    r"|learningProfile|availableMinutesPerDay|maxMinutesPerDay|hoursKnown"
    r"|ACTIVE|NOT_DIAGNOSED|INSUFFICIENT|SUFFICIENT|EASY|MEDIUM|HARD)(?![A-Za-z_])"
)


def _minutes(value: str, unit: str) -> float:
    """Convert one stated duration to minutes."""
    return float(value) * (60 if unit.lower() in {"小时", "h"} else 1)


def daily_minutes(text: str) -> float | None:
    """Normalize a stated daily duration, preserving combined hours and minutes."""
    values = {
        sum(_minutes(value, unit) for value, unit in DURATION.findall(match["duration"]))
        for match in DAILY_DURATION.finditer(text)
    }
    return next(iter(values)) if len(values) == 1 else None


def schedule_tasks(plan: StudyPlan, minutes: int | None, basis: list[str]) -> StudyPlan:
    """Apply one authoritative daily budget and preserve the approved task text."""
    days = plan.model_dump()["days"]
    if minutes is not None:
        for day in days:
            tasks = day["tasks"][:minutes]
            allotted, remaining = divmod(minutes, len(tasks))
            day["tasks"] = [
                f"{allotted + (index < remaining)} 分钟 · {task}"
                for index, task in enumerate(tasks)
            ]
    return StudyPlan(days=days, basis=basis)


def check_study_plan(plan: StudyPlan, facts: str, available: float | None, days: int) -> None:
    """Reject model plans that break time, score, statistics or period constraints.

    Durations must fit the stated daily availability (never above 12 hours) and
    are not allowed when no availability was given. Scores, percentages and
    attempt counts must already be trusted facts of this turn. Internal payload
    field names and enums are rejected so users only read Chinese explanations.
    """
    limit = min(available, MAX_DAILY_MINUTES) if available else None
    allowed = trusted_numbers(facts)

    def durations(text: str) -> float:
        total = 0.0
        for value, unit in DURATION.findall(text):
            minutes = _minutes(value, unit)
            if limit is None or minutes > limit:
                raise InvalidModelOutput("study_time_exceeded")
            total += minutes
        return total

    for day in plan.days:
        if sum(durations(text) for text in (day.topic, *day.tasks)) > (limit or 0):
            raise InvalidModelOutput("study_time_exceeded")
    for text in plan.basis:
        durations(text)
    for text in (*plan.basis, *(item for day in plan.days for item in (day.topic, *day.tasks))):
        if INTERNAL_FIELD.search(text):
            raise InvalidModelOutput("study_internal_field")
        if any(Decimal(value) not in allowed for value in SCORE.findall(text) + STAT.findall(text)):
            raise InvalidModelOutput("study_number_mismatch")
        if any(not 1 <= int(value) <= days for value in DAY.findall(text)):
            raise InvalidModelOutput("study_period_mismatch")


class StudyPlannerAgent(StructuredAgent):
    """Suggest study work, never mutate mastery coefficients or saved documents."""

    async def handle(
        self, state: tuple[ConversationRequest, ConversationResolution]
    ) -> dict:
        """Build a useful local plan even when external model access is disabled."""
        req, resolution = state
        context = safe_learning_context(req, external=False, plan=resolution)
        stats = context.get("statistics", {})
        profile = stats.get("learningProfile", {})
        points = [item.get("knowledgePoint") for item in profile.get("groups", [])]
        points += [
            item.get("knowledgePoint") or item.get("name")
            for item in stats.get("knowledgePoints", [])
        ]
        points += [item.get("knowledgePoint") for item in context.get("items", [])]
        points = list(dict.fromkeys(str(point)[:255] for point in points if point))
        exam = try_analyze(stats.get("knowledgePoints", []), context.get("items", []))
        no_attempts = stats.get("questionCount") == 0 and not context.get("items")
        topics = ["408基础摸底"] if no_attempts else (
            (study_topics(exam, points) if exam else points[:10]) or ["408基础知识"]
        )
        requested = daily_minutes(req.userInput)
        minutes = int(requested) if requested is not None and 1 <= requested <= MAX_DAILY_MINUTES else None
        if minutes is not None:
            time_basis = f"每天按 {minutes} 分钟安排任务。"
        elif requested is not None and requested > MAX_DAILY_MINUTES:
            time_basis = "提供的时长超过每日 12 小时上限。请补充每天实际可用时间。"
        else:
            time_basis = "你可以补充每天可用时间，再把任务排成时间块。"
        topic_basis = "先做基础摸底，再按错因复练。" if no_attempts else "优先回顾近期错题，再做同类题自测。"
        basis = [topic_basis, time_basis]
        days = [
            {
                "day": day,
                "topic": topics[(day - 1) % len(topics)],
                "tasks": [
                    "用自己的话写出定义和适用条件，各举一个例子",
                    "独立做几道同类题，标出不确定的步骤",
                    "对照判分整理一条错因，写下下次要检查的步骤",
                ],
            }
            for day in range(1, resolution.studyDays + 1)
        ]
        if no_attempts:
            days[0]["tasks"] = ["独立做一组基础题，标记卡住的知识点，再按错因决定下一次练什么"]
        plan = schedule_tasks(StudyPlan(days=days), minutes, basis)
        mode = "rules"
        notice = None
        reason = None
        if not no_attempts and model_allowed(req, self.settings) and has_scope(req, "stats"):
            external = safe_learning_context(req, plan=resolution)
            if exam and exam.has_evidence:
                external["examReference"] = model_reference(exam)
            payload = {
                "input": req.userInput,
                "messages": model_messages(req),
                "days": resolution.studyDays,
                "learningContext": external,
                "constraints": {
                    "hoursKnown": minutes is not None,
                    "availableMinutesPerDay": minutes,
                    "maxMinutesPerDay": MAX_DAILY_MINUTES,
                },
            }
            if requested and minutes is None:
                payload["constraints"]["rejectedMinutesPerDay"] = requested
            try:
                candidate = await self.model.generate(get("study_planner"), payload, StudyPlan)
                if len(candidate.days) != resolution.studyDays:
                    raise InvalidModelOutput("study_period_mismatch")
                check_study_plan(candidate, json.dumps(payload, ensure_ascii=False), minutes, resolution.studyDays)
                for day in candidate.days:
                    if any(DURATION.search(text) or SCORE.search(text) or STAT.search(text) for text in (day.topic, *day.tasks)):
                        raise InvalidModelOutput("study_task_contains_metrics")
                plan = schedule_tasks(candidate, minutes, basis)
                mode = "ai"
            except MODEL_FAILURES as error:
                log.warning("expert=STUDY_PLAN failure=%s reason=%s", type(error).__name__, failure_reason(error))
                mode = "fallback"
                reason = fallback_reason(error)
                notice = "AI规划不可用，已保留规则复习安排。"
        result = {
            "outcome": "COMPLETED",
            "answer": f"已安排{len(plan.days)}天复习建议。{time_basis}",
            "studyPlan": plan.model_dump(),
            "references": [],
            "explanationMode": mode,
            "conditions": req.conditions.model_dump(),
        }
        if mode == "fallback" and reason:
            result["fallbackReason"] = reason
        if notice:
            result["notice"] = notice
        return result
