"""One bounded plan resolver for conversation and synchronous compatibility callers."""

import asyncio
import logging
import re
from typing import TYPE_CHECKING

from pydantic import ValidationError

from agents.knowledge import local_exam_focus, missing_example_topic
from agents.planning import (
    ADMISSION_SPLIT,
    ModelConversationResolution,
    admission_links_plan,
    admission_scope_requested,
    local_orchestration,
    school_lookup_plan,
)
from agents.school_input import (
    NATURAL_CONDITION,
    SCHOOL_COMMAND,
    SUBJECTS,
    SchoolConditionQuotes,
    merge_form_conditions,
    school_route,
    stated_conditions,
)
from core.errors import MODEL_FAILURES, InvalidModelOutput, failure_reason
from core.public_questions import ADMISSION_FACT, EXAM_FACT, EXAM_SCOPE, EXPLICIT_LINK, multiple_public_parts, public_subquestion
from intents import (
    REGIONS,
    YEAR,
    ConditionExtractor,
    IntentResolver,
    local_document_plan,
    local_learning_plan,
)
from learning import has_scope, model_allowed, model_messages
from prompts import get
from schemas import ChatRequest, ConversationConditions, ConversationRequest, ConversationResolution
from score_query import combo_supplement

if TYPE_CHECKING:
    from workflows import Workflows

log = logging.getLogger(__name__)

SUPPLEMENT_MAX_CHARS = 30
SUPPLEMENT_CONDITIONS = re.compile(
    "|".join(sorted(REGIONS, key=len, reverse=True)) + r"|" + YEAR + r"|(?<!\d)\d{6}(?!\d)|学硕|专硕"
)
# Only connective wording may surround the conditions. Anything else (不、难、同学、
# 交大、数学一、问号…) means the turn says more than a supplement and goes to the model.
SUPPLEMENT_FILLER = re.compile(
    r"只考虑|仅考虑|限定为|限定在|限于|只考|只要|改为|改成|换成|换为|还是|选择|报考|考研|"
    r"优先|都可以|都行|也行|可以|地区|入学|就|只|仅|选|考|要|我|想|吧|的|了|啊|省|市|年|届|"
    r"[\s，,、。；;！!和与或及]"
)
SCHOOL_FILLER = re.compile(
    r"请比较符合条件的院校|帮我|请|推荐|满足|符合|条件|比较|根据|档案|偏好|院校|学校|专业|"
    r"择校|报考|选择|目标|非全日制|全日制|只接受|只去|只看|必须在|必须是|"
    r"地区不限|不限地区|考试科目|科目|统考|初试|408|并|[,，。！？?！\s]"
)


def clarify(plan: ConversationResolution, message: str) -> ConversationResolution:
    """Return an inert clarification; no business reads or steps may execute."""
    return ConversationResolution(
        action=plan.action if plan.action in {"LEARNING_ANALYSIS", "DOCUMENT_CREATE", "DOCUMENT_UPDATE", "ADMISSION_LINKS", "SCHOOL_LOOKUP"} else "CHAT",
        standaloneQuery=plan.standaloneQuery,
        clarification=message, modelCallsUsed=plan.modelCallsUsed,
    )


def validate_plan(
    plan: ConversationResolution, request: ConversationRequest,
) -> ConversationResolution:
    """Reject inconsistent executable plans, including mutated prepared objects."""
    wire = plan.model_dump(by_alias=True)
    wire.pop("schoolQuotes", None)
    wire["conditionPatch"] = plan.conditionPatch.model_dump(by_alias=True, exclude_unset=True)
    plan = ConversationResolution.model_validate(wire)
    names = {step.agent for step in plan.steps}
    if plan.clarification:
        if plan.reads or plan.operation != "NONE" or plan.steps:
            raise InvalidModelOutput("clarification_must_be_inert")
        return plan
    if plan.steps and plan.action not in {"MULTI_AGENT", "STUDY_PLAN"}:
        raise InvalidModelOutput("action_steps_mismatch")
    if plan.action in {"CHAT", "KNOWLEDGE_QA", "SCHOOL_RECOMMEND", "WRONG_QUESTION_TUTOR", "ADMISSION_LINKS", "SCHOOL_LOOKUP"} and plan.reads:
        raise InvalidModelOutput("action_reads_mismatch")
    if plan.action == "SCHOOL_LOOKUP":
        expected = school_lookup_plan(request)
        if expected is None or expected.schoolLookup != plan.schoolLookup or plan.operation != "NONE":
            raise InvalidModelOutput("school_lookup_intent_mismatch")
    elif plan.schoolLookup is not None:
        raise InvalidModelOutput("unexpected_school_lookup")
    if plan.action == "STUDY_PLAN" and "STUDY_PLAN" not in names:
        raise InvalidModelOutput("missing_study_expert")
    if plan.studyDays != 7 and "STUDY_PLAN" not in names:
        raise InvalidModelOutput("study_days_without_study")
    if plan.action == "DOCUMENT_UPDATE" and request.document is None:
        raise InvalidModelOutput("document_snapshot_required")
    document_intent = local_document_plan(request.userInput, request.pageContext, request.document is not None)
    if "NOTE" in names and document_intent is not None and document_intent.action == "DOCUMENT_UPDATE" and request.document is None:
        raise InvalidModelOutput("document_snapshot_required")
    if plan.action == "WRONG_QUESTION_TUTOR" and request.attempt is None:
        raise InvalidModelOutput("attempt_snapshot_required")
    if plan.action == "ADMISSION_LINKS":
        expected = admission_links_plan(request)
        if expected is None or expected.admissionLinks != plan.admissionLinks or plan.admissionLinks is None:
            raise InvalidModelOutput("admission_intent_mismatch")
    elif plan.admissionLinks is not None:
        raise InvalidModelOutput("unexpected_admission_parameters")
    if plan.operation != "NONE":
        if (plan.steps and "PRACTICE" not in names) or (not plan.steps and plan.action != "LEARNING_ANALYSIS"):
            raise InvalidModelOutput("operation_expert_mismatch")
        local = local_learning_plan(request.userInput, request.pageContext)
        if local is None or local.operation != plan.operation:
            raise InvalidModelOutput("operation_not_requested")
        required_read = {"wrong": "wrong", "favorite": "favorite", "normal": "questions"}.get(plan.target)
        if required_read is not None and required_read not in plan.reads:
            raise InvalidModelOutput("operation_read_mismatch")
        if not plan.reads:
            raise InvalidModelOutput("operation_requires_reads")
    if len(plan.reads) != len(set(plan.reads)):
        raise InvalidModelOutput("duplicate_reads")
    return plan


class PlanResolver:
    """Compose application rules and the one optional HelloAgents model parser."""

    def __init__(self, engine: "Workflows") -> None:
        """Reuse immutable resources and the application's only model adapter."""
        self.engine = engine
        self.keywords = tuple(
            word for doc in engine.corpus.documents if doc.domain == "knowledge" and not doc.archived_exam_statistics
            for word in doc.keywords
        )

    def condition_supplement(self, text: str) -> bool:
        """Return whether a short turn only supplies school conditions.

        Such turns (“学硕”、“081200学硕”、“只考虑江苏”) are fully covered by the
        deterministic extractor. Questions, negations, references, other
        capabilities and conflicting choices still go to the bounded model parser.
        """
        text = text.strip()
        if not text or len(text) > SUPPLEMENT_MAX_CHARS or ConditionExtractor.conflicting(text):
            return False
        if SUPPLEMENT_FILLER.sub("", SUPPLEMENT_CONDITIONS.sub("", text)):
            return False
        if IntentResolver.fallback_action(text, self.keywords) != "SCHOOL_RECOMMEND":
            return False
        return bool(ConditionExtractor.extract(text).model_fields_set)

    def fallback(self, req: ConversationRequest) -> ConversationResolution:
        """Resolve explicit conditions and bounded historical references locally."""
        text = req.userInput
        action = IntentResolver.fallback_action(text, self.keywords)
        # Only school turns may change session conditions.
        patch = ConditionExtractor.extract(text) if action == "SCHOOL_RECOMMEND" else ConversationConditions()
        clarification = None
        if any(word in text for word in ("它们", "它的", "上述", "刚才")):
            previous = next((
                message.content for message in reversed(req.messages)
                if message.role == "user" and (
                    not model_allowed(req, self.engine.settings)
                    or message.scopes is not None and set(message.scopes) <= set(req.privacy.scopes)
                )
            ), None)
            if previous:
                text = (previous + "；追问：" + text)[-8000:]
                action = "KNOWLEDGE_QA" if action == "CHAT" else action
            else:
                clarification = "请说明你指的是哪个知识点或哪份文档。"
        if ConditionExtractor.conflicting(req.userInput):
            clarification = "本轮出现多个年份或学位条件，请明确希望采用的条件。"
        return ConversationResolution(
            action=action, standaloneQuery=text, conditionPatch=patch,
            clarification=clarification,
        )

    def _plain_school_command(self, text: str) -> bool:
        """Recognize a recommendation composed entirely of supported literal conditions."""
        literals = {p.major for p, _ in self.engine.programs if p.major} | set(SUBJECTS)
        for value in sorted(literals, key=len, reverse=True):
            text = text.replace(value, "")
        text = SCHOOL_FILLER.sub("", SUPPLEMENT_CONDITIONS.sub("", text))
        return not SUPPLEMENT_FILLER.sub("", text)

    async def resolve(
        self, req: ConversationRequest, *, allow_model: bool = True,
    ) -> ConversationResolution:
        """Validate prepared plans or build one plan, without model retries."""
        if req.preparedPlan is not None:
            return validate_plan(req.preparedPlan, req)
        try:
            return await self._build(req, allow_model=allow_model)
        except (InvalidModelOutput, ValidationError) as error:
            # A locally built plan that fails its own post-conditions asks for
            # clarification instead of turning ordinary input into a 503.
            log.warning("localPlanInvalid=%s", type(error).__name__)
            return ConversationResolution(
                action="CHAT", standaloneQuery=req.userInput,
                clarification="未能确定本轮请求的对象或条件，请换一种说法或补充具体对象。",
            )

    async def _build(
        self, req: ConversationRequest, *, allow_model: bool,
    ) -> ConversationResolution:
        """Build and validate one new plan from local rules or one model parse."""
        if missing_example_topic(req.userInput):
            return ConversationResolution(
                action="KNOWLEDGE_QA", standaloneQuery=req.userInput,
                clarification="请填写要讲解的知识点。",
            )
        if admission_scope_requested(req.userInput):
            return ConversationResolution(action="CHAT", standaloneQuery=req.userInput)
        if req.attempt is None and local_exam_focus(req.userInput) is not None:
            return ConversationResolution(action="KNOWLEDGE_QA", standaloneQuery=req.userInput)
        public = (
            public_subquestion(req.userInput)
            if self.engine.settings.knowledge_web_enabled and req.attempt is None else None
        )
        if (self.engine.settings.knowledge_web_enabled and req.attempt is None
                and public is None and multiple_public_parts(req.userInput)):
            return ConversationResolution(action="CHAT", standaloneQuery=req.userInput,
                clarification="本轮有多项独立的公开问题，请先选一个问题查询。")
        local = local_orchestration(req, public)
        if (public and public.kind == "admission" and public.text == req.userInput.strip()
                and local and local.clarification == ADMISSION_SPLIT):
            local = ConversationResolution(action="KNOWLEDGE_QA", standaloneQuery=req.userInput)
        if local is None and req.attempt is not None:
            local = ConversationResolution(action="WRONG_QUESTION_TUTOR", standaloneQuery=req.userInput)
        if local is None:
            local = IntentResolver.local_plan(req.userInput, req.pageContext, req.document is not None)
        if local is None and public:
            local = ConversationResolution(action="KNOWLEDGE_QA", standaloneQuery=req.userInput)
        if local is None and self.engine.settings.knowledge_web_enabled and req.attempt is None:
            if ADMISSION_FACT.search(req.userInput) and not EXPLICIT_LINK.search(req.userInput):
                local = ConversationResolution(action="CHAT", standaloneQuery=req.userInput,
                    clarification="请补充要查询的院校全名、招生年份及专业名称或代码。")
            elif EXAM_FACT.search(req.userInput) and EXAM_SCOPE.search(req.userInput):
                local = ConversationResolution(action="CHAT", standaloneQuery=req.userInput,
                    clarification="请明确要查询的考试、年份或统计范围。")
        if local is None and (self.condition_supplement(req.userInput) or combo_supplement(req.userInput)):
            # A generic model clarification must not discard explicit conditions.
            local = self.fallback(req)
        school_needs_parse = False
        if (local is None and SCHOOL_COMMAND.search(req.userInput)
                and not re.search(r"是什么|是什么意思|有什么区别|如何使用|怎么操作", req.userInput)):
            candidate = self.fallback(req)
            if candidate.action == "SCHOOL_RECOMMEND":
                local = candidate
                school_needs_parse = not self._plain_school_command(req.userInput)
        local_school = local is not None and school_route(local.action, {step.agent for step in local.steps})
        quotes = None
        if ((local is None or school_needs_parse
             or local_school and local.steps and NATURAL_CONDITION.search(req.userInput))
                and allow_model and model_allowed(req, self.engine.settings)):
            prior = local
            try:
                parsed = await self.engine.model.generate(
                    get("conversation_resolver_0"),
                    {
                        "input": req.userInput, "messages": model_messages(req),
                        "conditions": req.conditions.model_dump() if has_scope(req, "profile") else {},
                        "selectedDocument": {
                            "ref": "D1", "title": req.document.title,
                            "contentAvailable": True, "version": req.document.version,
                        } if req.document and has_scope(req, "document") else None,
                    },
                    ModelConversationResolution, router=True,
                )
                if parsed.operation != "NONE":
                    raise InvalidModelOutput("model_operation_forbidden")
                quotes = getattr(parsed, "schoolQuotes", None)
                if quotes is not None:
                    quotes = SchoolConditionQuotes.model_validate(quotes)
                if local is None:
                    local = parsed
                    if local.clarification and school_route(local.action, {step.agent for step in local.steps}):
                        local = local.model_copy(update={"clarification": None})
                    elif local.clarification:
                        local = clarify(local, local.clarification)
                    local = validate_plan(local, req)
            except MODEL_FAILURES as error:
                log.warning("planFailure=%s reason=%s", type(error).__name__, failure_reason(error))
                quotes = None
                local = prior or self.fallback(req)
        if local is None:
            local = self.fallback(req)
        if school_route(local.action, {step.agent for step in local.steps}):
            local_text = req.userInput
            if local.steps and public and public.text != local_text.strip():
                local_text = local_text.replace(public.text, "", 1)
            local = local.model_copy(update={
                "conditionPatch": stated_conditions(local_text, self.engine.programs, quotes),
                **({"standaloneQuery": req.userInput} if local.action == "SCHOOL_RECOMMEND" else {}),
            })
        elif isinstance(local, ModelConversationResolution) or local.conditionPatch.model_fields_set:
            local = local.model_copy(update={"conditionPatch": ConversationConditions()})
        if local.action == "DOCUMENT_UPDATE" and req.document is None:
            local = clarify(local, "请先选择要修改的个人笔记。")
        document_intent = local_document_plan(req.userInput, req.pageContext, req.document is not None)
        if any(step.agent == "NOTE" for step in local.steps) and document_intent is not None and document_intent.action == "DOCUMENT_UPDATE" and req.document is None:
            local = clarify(document_intent, "请先选择要修改的个人笔记。")
        if local.clarification:
            local = clarify(local, local.clarification)
        return validate_plan(local, req)

    async def independent_school(self, req: ChatRequest) -> tuple[ChatRequest, list[str]]:
        """Parse at most once under the synchronous task's existing model budget."""
        text = req.userInput or ""
        quotes = None
        if (NATURAL_CONDITION.search(text) and not self._plain_school_command(text)
                and model_allowed(req, self.engine.settings)):
            try:
                parsed = await asyncio.wait_for(
                    self.engine.model.generate(
                        get("school_condition_quotes"), {"input": text},
                        SchoolConditionQuotes, router=True,
                    ),
                    timeout=self.engine.settings.CONVERSATION_PARSE_TIMEOUT,
                )
                if not isinstance(parsed, SchoolConditionQuotes):
                    raise InvalidModelOutput("school_conditions_schema")
                quotes = parsed
            except MODEL_FAILURES as error:
                log.warning("schoolParseFailure=%s reason=%s", type(error).__name__, failure_reason(error))
        return merge_form_conditions(req, stated_conditions(text, self.engine.programs, quotes))

    async def legacy(self, req: ChatRequest, *, allow_model: bool) -> str:
        """Project a unified plan into the capabilities of the old sync endpoint."""
        conversation = ConversationRequest.model_validate(req.model_dump())
        plan = await self.resolve(conversation, allow_model=allow_model)
        if (not plan.clarification and self.engine.settings.knowledge_web_enabled
                and plan.action != "SCHOOL_RECOMMEND"
                and (plan.action == "SCHOOL_LOOKUP" or any(step.agent == "KNOWLEDGE" for step in plan.steps))
                and public_subquestion(req.userInput or "")):
            return "KNOWLEDGE_QA"
        return plan.action if not plan.clarification and not plan.steps and plan.action in {
            "KNOWLEDGE_QA", "SCHOOL_RECOMMEND",
        } else "CHAT"
