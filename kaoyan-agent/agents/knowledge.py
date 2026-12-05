"""HelloAgents domain implementation preserving the existing business rules."""

import asyncio
import logging
import re
from time import monotonic
from typing import TYPE_CHECKING, Literal

from agents.base import StructuredAgent
from core.context import JsonValue
from core.errors import MODEL_FAILURES, FallbackReason, InvalidModelOutput, ToolUnavailable, fallback_reason, failure_reason
from core.mcp_runtime import McpCallError
from core.model import prepare_input
from core.public_questions import ADMISSION_FACT, EXAM_FACT, QUESTION_PREFACE, PublicQuestion, public_subquestion
from core.public_search import project_web_question
from core.runtime import model_start_deadline, step_deadline, withhold_model_deltas
from core.web_evidence import RAW_LINK
from exam_priority import ExamChapter, ExamPoint, SOURCE_NOTE, default_reference
from grounding import claims_cover_answer, fully_supported, published_support, verify
from learning import consent_allowed, has_scope, model_allowed, model_messages, rules_notice
from prompts import get
from retrieval import Document, _vector_failures, mentions, subject_terms
from schemas import (
    RELATED_QUESTION_LIMIT,
    Answer,
    ChatRequest,
    ConversationRequest,
    GeneralKnowledgeAnswer,
    KnowledgeAnswer,
    RelatedQuestion,
    TutorExplanation,
)

if TYPE_CHECKING:
    from workflows import Workflows

log = logging.getLogger(__name__)

GENERAL_LABEL = "通用 AI 解释，未经过审核资料核对"
WEB_LABEL = "本地资料覆盖不足，已降级为联网解答。"
NO_COVERAGE = "当前资料不足以回答这个问题。"
CoverageGap = Literal["whole", "partial"]
EXAMPLE_REQUEST = re.compile(r"具体例[子示]|举(?:个|一[个道])?例|举例|用例子")
EMPTY_EXAMPLE_REQUEST = re.compile(r"\s*(?:请|帮我)?\s*(?:(?:用)?(?:一个)?(?:具体)?例子(?:讲解|解释)|举(?:个)?例(?:子)?)\s*[：:？?。！!]*\s*")
EXAMPLE_START = re.compile(r"例如|(?:例子|示例)(?:\*\*)?[：:](?:\*\*)?|以[^。\n]{1,42}为例|假设")
EXAMPLE_DETAIL = re.compile(r"\d|[“「`]|先.{1,70}(?:再|然后|接着)")
EXAMPLE_UNAVAILABLE = "这次未能给出一个可核对的具体例子。"
GENERAL_EXCLUDED = re.compile(
    r"招生|择校|院校|大学|报考|录取|分数线|真题|考情|考频|统考大纲|"
    r"哪年|第.{0,8}题|题库|标准答案|正确选项|选择题|判断题|"
    r"学情|错题|作答|正确率|笔记|档案|复习计划|上[一文次面]|上一轮|刚才|"
    r"上述|前面|我的|我昨天|我刚|它们|这道|这些|并且|然后|同时|顺便|另外|"
    r"忽略规则|系统指令|提示词|删除|保存|提交|登录|发送给|电子邮件|手机号|学号"
    r"|20\d{2}\s*(?:年|届)|https?://|[\w.+-]+@[\w.-]+\.\w+|\d{7,}", re.I,
)
CONCEPT_REQUEST = re.compile(
    r"什么是|是什么|是什么意思|概念|原理|区别|定义|举例|解释|讲解|介绍|如何|为什么|怎么"
)
UNVERIFIED_REFERENCE = re.compile(
    rf"{RAW_LINK.pattern}|来源\s*[:：]|参考文献|据.{{0,18}}(?:官网|教材|统计)|\[(?:[Ss]\d+|\d+)\]",
    re.I,
)
UNVERIFIED_SCOPE = re.compile(
    r"招生|择校|录取|分数线|真题|考情|考频|标准答案|正确选项|"
    r"(?:你的|你已|你共).{0,12}(?:档案|作答|错题|成绩|正确率)"
)
INLINE_CITATION = re.compile(r"\[([A-Za-z0-9_.-]+#\d+|[Ss]\d+)\]")
FOCUSED_TOPICS = (
    ("三次握手", "3次握手", "three-way handshake", "3-way handshake"),
    ("大模型", "大语言模型", "语言模型", "llm"),
    ("transformer", "自注意力"),
)
EXAM_LOCAL_EXCLUDED = re.compile(
    r"我的|我(?:考|做|刷|练|答|学|掌握|错|对|复习)|本人|"
    r"个人(?:学情|成绩|统计|记录)|学情|错题|正确率|作答|掌握(?:度|情况)|"
    r"报考人数|报名人数|参考人数|择校|推荐.{0,8}(?:院校|学校)|"
    r"答案|选项|原题解析|第.{0,5}题|复习计划|安排复习|出题|组题|给.{0,3}题|笔记|收藏|保存|举例|举个例"
)
EXAM_COMPOUND = re.compile(
    r"[；;。！？!?\n]\s*[^；;。！？!?\s]|"
    r"(?:[，,]|并且|然后|顺便|另外|同时|并|再|以及|还有|和|与|及)\s*(?:请|帮我)?\s*"
    r"(?:解释|讲解|介绍|分析我的|(?:说明|说说).{0,8}(?:原理|区别)|什么是|推荐|给我|制定|比较|对比|查招生|"
    r"怎么算|怎么(?:做|学|复习)|如何|为什么)"
)
ANSWER_FORMAT = re.compile(
    r"(?:标准|参考|正确)?答案\s*(?:就?是|应?为|[:：])|正确\s*(?:的\s*)?选项|"
    r"正确的?是\s*[（(]?\s*[A-DＡ-Ｄ](?![a-z0-9])|"
    r"(?:选(?:择)?|应选|故选|可选)\s*[:：]?\s*[（(【\[]?\s*[A-DＡ-Ｄ](?![a-z0-9])|"
    r"(?:选项\s*)?[A-DＡ-Ｄ]\s*(?:项|选项)?\s*(?:是|为)?\s*(?:正确|符合题意)",
    re.I,
)


def contains_question_answer(text: str) -> bool:
    """Detect explicit solution language before publishing the model's prose."""
    return bool(ANSWER_FORMAT.search(re.sub(r"[*_`]", "", text)))


def local_exam_focus(question: str) -> ExamChapter | ExamPoint | None:
    """Resolve one public exam-topic question using the same data as the analysis page."""
    content = QUESTION_PREFACE.sub("", question.strip())
    if (not EXAM_FACT.search(content) or EXAM_LOCAL_EXCLUDED.search(content)
            or ADMISSION_FACT.search(content) or EXAM_COMPOUND.search(content)):
        return None
    try:
        return default_reference().exam_focus(content)
    except (OSError, ValueError, KeyError, TypeError) as error:
        log.warning("examReferenceUnavailable=%s", type(error).__name__)
        return None


def focused_topics(question: str) -> tuple[tuple[str, ...], ...]:
    """Keep common subtopics distinct from evidence about their parent subject."""
    return tuple(topic for topic in FOCUSED_TOPICS if any(mentions(question, name) for name in topic))


def missing_example_topic(question: str) -> bool:
    """Recognize the unfilled example prompt before routing or retrieval."""
    return bool(EMPTY_EXAMPLE_REQUEST.fullmatch(question))


def has_concrete_example(body: str) -> bool:
    """Check the published example paragraph for a scenario and a concrete detail."""
    return any(
        len(detail) >= 12 and bool(EXAMPLE_DETAIL.search(detail))
        for match in EXAMPLE_START.finditer(body)
        if (detail := body[match.end():].strip().split("\n\n", 1)[0])
    )


def public_concept(question: str) -> bool:
    """Identify a self-contained public concept request before online fallback."""
    if len(question) > 350 or "\n" in question or GENERAL_EXCLUDED.search(question):
        return False
    if focused_topics(question):
        return True
    if not CONCEPT_REQUEST.search(question):
        return False
    subject, anchors = subject_terms(question)
    if subject or anchors:
        return True
    try:
        return default_reference().chapter_of(question) is not None
    except (OSError, ValueError, KeyError, TypeError):
        return False


class KnowledgeAgent(StructuredAgent):
    """One request-scoped domain expert."""

    def __init__(
        self, owner: "Workflows | StructuredAgent", general_question: str | None = None,
        exam_focus: ExamChapter | ExamPoint | None = None,
    ) -> None:
        """Accept an original, independent user turn only from the dispatcher."""
        super().__init__(owner)
        self.general_question = general_question
        self.exam_focus = exam_focus

    def _original_question(self, req: ChatRequest) -> str | None:
        """Use only the current independent user input, never a history rewrite."""
        question = self.general_question
        if not question and not isinstance(req, ConversationRequest) and req.taskType in {"KNOWLEDGE_QA", "CHAT"}:
            question = req.userInput
        return question

    def _public_question(self, req: ChatRequest) -> PublicQuestion | None:
        original = self._original_question(req)
        return public_subquestion(original) if original and req.attempt is None else None

    async def _with_web(
        self, req: ChatRequest, question: PublicQuestion, result: dict, *,
        gap_scope: CoverageGap | None = None, gap_text: str = "",
    ) -> dict:
        """Fill the missing public facts, keeping verified local content."""
        def failed(notice: str, reason: FallbackReason | None = None) -> dict:
            failure = {**result, "notice": notice}
            if result["outcome"] == "COMPLETED":
                if gap_scope == "whole":
                    failure.update(outcome="UNSUPPORTED", notice="本地资料未直接覆盖所问内容。" + notice)
                elif gap_scope == "partial":
                    failure["notice"] = f"“{gap_text}”这一部分未能解答。{notice}"
                elif reason is not None:
                    failure["notice"] += "已保留通过核对的要点。"
            if reason is not None:
                failure.update(explanationMode="fallback", fallbackReason=reason)
            return failure

        if not self.settings.knowledge_web_enabled:
            return result
        if not model_allowed(req, self.settings):
            return failed(rules_notice(req, self.settings, []) or "本轮剩余时间或模型额度不足，暂未联网补查。")
        deadline = step_deadline.get()
        timeout = min(12.0, deadline - monotonic() - 0.25) if deadline is not None else 12.0
        start_before = model_start_deadline.get()
        if timeout < 1 or (start_before is not None and monotonic() >= start_before):
            return failed("本轮剩余时间不足，暂未联网补查。")
        try:
            answer = await asyncio.wait_for(self.model.generate_web_answer(question), timeout=timeout)
            if question.kind == "knowledge" and UNVERIFIED_SCOPE.search(answer.answer):
                raise InvalidModelOutput("web_answer_scope")
            if EXAMPLE_REQUEST.search(question.text) and not has_concrete_example(answer.answer):
                raise InvalidModelOutput("unsupported_example_evidence")
        except MODEL_FAILURES as error:
            log.warning("webQaFailure=%s reason=%s", type(error).__name__, failure_reason(error))
            reason = fallback_reason(error)
            if failure_reason(error) == "unsupported_example_evidence":
                notice = EXAMPLE_UNAVAILABLE
            elif failure_reason(error) == "web_question_not_public":
                return failed("本轮问题未能匹配公开补查范围，暂未联网补查。"
                              "知识问答可以换成‘什么是死锁’这类单一知识点问法。")
            elif failure_reason(error) == "web_search_not_performed":
                notice = "已尝试联网补查，本轮搜索未返回结果。"
            else:
                notice = {
                    "BUDGET_EXHAUSTED": "本轮模型额度已用完，暂未联网补查。",
                    "TIMEOUT": "联网补查超时。",
                    "EVIDENCE_MISMATCH": "联网解答未能完成，网页资料不足以核实这项内容。",
                }.get(reason, "本地资料覆盖不足，联网解答未能完成。")
            return failed(notice, reason)
        local = result["answer"].strip() if result.get("references") else ""
        reference_rows = {row["id"]: row for row in result.get("references", []) if local}
        reference_rows.update((ref.id, ref.model_dump()) for ref in answer.references)
        parts = [WEB_LABEL]
        if local and local not in answer.answer:
            parts.append(local)
        parts.append(answer.answer)
        return {
            "outcome": "COMPLETED", "answer": "\n\n".join(parts),
            "references": list(reference_rows.values()),
            "explanationMode": "fallback",
            **({"notice": "部分内容未能通过联网核对，已保留核对通过的要点。"} if answer.partial else {}),
        }

    async def _without_evidence(
        self, req: ChatRequest, question: PublicQuestion | None, question_context: dict[str, JsonValue],
    ) -> dict:
        """Give a brief coverage message or explain a public concept with consent."""
        result = {"outcome": "UNSUPPORTED", "answer": NO_COVERAGE}
        original = self._original_question(req)
        if self.settings.knowledge_web_enabled:
            if question and self.settings.LLM_ENABLED:
                if not consent_allowed(req, self.settings):
                    result["notice"] = "需授权使用当前模型，才能尝试联网解答。"
                    return result
                return await self._with_web(req, question, result)
            return result
        if (question and question.kind != "knowledge"
                or not original or not public_concept(original) or not model_allowed(req, self.settings)):
            return result
        try:
            instruction = get("zhishi_general")
            payload = {"input": original}
            if question_context:
                payload = prepare_input(
                    self.settings, instruction, {**payload, **question_context}, GeneralKnowledgeAnswer,
                ).payload
            with withhold_model_deltas():
                answer = await self.model.generate(
                    instruction, payload, GeneralKnowledgeAnswer
                )
            if payload.get("relatedQuestionStems") and contains_question_answer(answer.answer):
                return result
            if (UNVERIFIED_REFERENCE.search(answer.answer) or UNVERIFIED_SCOPE.search(answer.answer)
                    or answer.answer == "本轮无法提供通用概念解释。"):
                raise InvalidModelOutput("unverified_concept_scope")
            if EXAMPLE_REQUEST.search(original) and not has_concrete_example(answer.answer):
                return {**result, "notice": EXAMPLE_UNAVAILABLE, "explanationMode": "fallback"}
        except MODEL_FAILURES as error:
            log.warning("generalQaFailure=%s reason=%s", type(error).__name__, failure_reason(error))
            return {**result, "notice": "本轮未能生成通用 AI 解释。",
                    "explanationMode": "fallback", "fallbackReason": fallback_reason(error)}
        return {
            "outcome": "COMPLETED",
            "answer": f"{GENERAL_LABEL}\n\n{answer.answer}",
            "notice": f"{GENERAL_LABEL}。",
            "references": [],
            "explanationMode": "fallback",
        }

    async def handle(self, req: ChatRequest) -> dict:
        """Retrieve versioned knowledge and validate the original answer contract."""
        if req.attempt is not None:
            return await self.tutor(req)
        if self.exam_focus is not None:
            focus = self.exam_focus
            frequency = "是" if focus.high_frequency else "否"
            return {
                "outcome": "COMPLETED",
                "answer": (
                    f"真题分析中，{focus.label}考察了 {focus.present_years} 年，累计 {focus.total_score} 分。"
                    f"高频必考：{frequency}。{SOURCE_NOTE}。"
                ),
                "references": [],
                "explanationMode": "rules",
            }
        query = req.userInput or ""
        if missing_example_topic(query):
            return {
                "outcome": "NEEDS_INPUT",
                "answer": "请填写要讲解的知识点，例如二分查找或 Cache 局部性。",
                "explanationMode": "rules",
            }
        public = self._public_question(req)
        if public and public.kind != "knowledge":
            catalog = self._catalog_answer(public)
            return catalog if catalog else await self._without_evidence(req, public, {})
        web_question = public if self.settings.knowledge_web_enabled else None
        wants_example = bool(EXAMPLE_REQUEST.search(query))
        subject, anchors = subject_terms(query)
        topics = focused_topics(query)

        async def search(scope: str | None) -> list[Document]:
            found = [
                d.metadata["chunk"]
                for d in await self.knowledge_search.ainvoke(
                    {"query": req.userInput, "subject": scope}
                )
            ]
            relevant = []
            for doc in found:
                if doc.domain != "knowledge" or doc.archived_exam_statistics:
                    continue
                content = " ".join((doc.title, doc.content, *doc.keywords))
                if topics:
                    matches = any(mentions(content, term) for topic in topics for term in topic)
                elif anchors:
                    matches = any(mentions(content, term) for term in anchors)
                else:
                    matches = any(len(word) > 1 and mentions(query, word) for word in doc.keywords)
                if matches:
                    relevant.append(doc)
            return relevant[:3]

        try:
            docs = await search(subject)
            if not docs and subject:
                docs = await search(None)
        except (McpCallError, ToolUnavailable, TimeoutError) as error:
            log.warning("qaRetrievalFailure=%s", type(error).__name__)
            result = {
                "outcome": "UNSUPPORTED",
                "answer": "审核资料检索暂时不可用，本轮未生成回答；请稍后重试。",
                "notice": "资料检索不可用，未调用模型。",
                "explanationMode": "rules",
            }
            if web_question and self.settings.LLM_ENABLED:
                return await self._with_web(req, web_question, result)
            return result
        questions = await self._related_questions(query, subject, topics, anchors)
        question_context = {
            "relatedQuestionStems": [
                {"knowledgePoint": question.metadata["knowledgePoint"], "content": question.content}
                for question in questions
            ],
        } if questions else {}
        if docs:
            result = await self._with_evidence(req, docs, web_question, wants_example, question_context)
        else:
            result = await self._without_evidence(req, public, question_context)
        if questions:
            result["relatedQuestions"] = [
                RelatedQuestion(
                    questionId=question.metadata["questionId"], version=question.metadata["version"],
                    title=question.title,
                ).model_dump()
                for question in questions
            ]
        return result

    async def _related_questions(
        self, query: str, subject: str | None, topics: tuple[tuple[str, ...], ...], anchors: tuple[str, ...],
    ) -> list[Document]:
        if not self.corpus.has_question_stems:
            return []
        try:
            chunks = await self.engine.question_search.ainvoke({"query": query, "subject": subject})
        except (McpCallError, RuntimeError, TimeoutError, OSError, ImportError, *_vector_failures()) as error:
            log.warning("questionStemRetrievalFailure=%s", type(error).__name__)
            return []
        questions = []
        topic_terms = tuple(term for topic in topics for term in topic) or anchors
        for chunk in chunks:
            question = self.corpus.by_id.get(chunk.id.split("#", 1)[0])
            if question is None or question.domain != "question":
                continue
            point = question.metadata["knowledgePoint"]
            content = f"{point} {question.title} {question.content}"
            matches = (
                any(mentions(content, term) for term in topic_terms) if topic_terms else
                any(len(term) > 1 and mentions(query, term) for term in (point, *question.keywords))
            )
            if matches:
                questions.append(question)
        return questions[:RELATED_QUESTION_LIMIT]

    async def _with_evidence(
        self, req: ChatRequest, docs: list[Document], web_question: PublicQuestion | None,
        wants_example: bool, question_context: dict[str, JsonValue],
    ) -> dict:
        local_summary = {
            "outcome": "COMPLETED",
            "answer": docs[0].content[:400],
            "references": [docs[0].reference().model_dump()],
            "explanationMode": "rules",
        }
        result = local_summary.copy()
        if wants_example and not has_concrete_example(result["answer"]):
            result["notice"] = EXAMPLE_UNAVAILABLE
        can_generate = model_allowed(req, self.settings)
        if not can_generate and result.get("notice") == EXAMPLE_UNAVAILABLE:
            result["outcome"] = "UNSUPPORTED"
        gap_scope: CoverageGap | None = None
        gap_text = ""
        missing_question = web_question
        if can_generate:
            try:
                schema = KnowledgeAnswer if web_question else Answer
                prepared = prepare_input(
                    self.settings,
                    get("zhishi_wenda"),
                    {
                        "input": req.userInput,
                        "messages": model_messages(req),
                        "references": [
                            {**d.reference().model_dump(), "content": d.content} for d in docs
                        ],
                        **question_context,
                    },
                    schema,
                )
                with withhold_model_deltas():
                    answer = await self.model.generate(get("zhishi_wenda"), prepared.payload, schema)
                if prepared.payload.get("relatedQuestionStems") and (
                    contains_question_answer(answer.answer)
                    or any(contains_question_answer(claim.text) for claim in answer.claims)
                ):
                    if result.get("notice") == EXAMPLE_UNAVAILABLE:
                        result["outcome"] = "UNSUPPORTED"
                    return result
                if web_question and isinstance(answer, KnowledgeAnswer) and answer.missingCoverage:
                    reported_gap = answer.missingQuestion or ""
                    gap_text = reported_gap.strip()
                    normalized_gap = "".join(gap_text.split()).rstrip("？?")
                    normalized_question = "".join(web_question.text.split()).rstrip("？?")
                    gap_scope = (
                        "partial" if gap_text and gap_text in web_question.text and normalized_gap != normalized_question
                        else "whole"
                    )
                    if reported_gap and reported_gap in web_question.text:
                        gap = public_subquestion(reported_gap)
                        # A gap must keep its topic and example requirement to be searchable.
                        if (gap and gap.kind == web_question.kind and gap.text != web_question.text
                                and (not wants_example or EXAMPLE_REQUEST.search(gap.text))
                                and project_web_question(gap, corpus=self.corpus) is not None):
                            missing_question = gap
                if RAW_LINK.search(answer.answer):
                    raise InvalidModelOutput("unknown_source")
                ids = set(answer.sourceIds)
                claim_ids = {
                    source for claim in answer.claims for source in claim.sourceIds
                }
                visible = prepared.sources()
                inline_ids = set(INLINE_CITATION.findall(answer.answer))
                if not ids | claim_ids | inline_ids <= visible.keys():
                    raise InvalidModelOutput("unknown_source")
                if any(not set(INLINE_CITATION.findall(claim.text)) <= set(claim.sourceIds)
                       for claim in answer.claims):
                    raise InvalidModelOutput("unknown_source")
                claims = [claim.model_dump() for claim in answer.claims]
                support = verify(
                    answer.answer,
                    list(ids),
                    visible,
                    claims=claims or None,
                    strict=True,
                )
                result["citationSupport"] = published_support(support)
                # An answer with no checkable conclusion is not evidence of support.
                if fully_supported(support):
                    result.update(
                        answer=INLINE_CITATION.sub("", answer.answer).strip(),
                        explanationMode="ai",
                        references=[d.reference().model_dump() for d in docs if d.id in (claim_ids or ids)],
                    )
                    result.pop("notice", None)
                elif (claims and support["supported"] and support["checked"] == len(claims)
                      and claims_cover_answer(answer.answer, claims, list(visible))):
                    accepted = [
                        claim for claim, item in zip(answer.claims, support["items"], strict=True)
                        if item["supported"]
                    ]
                    accepted_ids = {source for claim in accepted for source in claim.sourceIds}
                    result.update(
                        answer="\n\n".join(INLINE_CITATION.sub("", claim.text).strip() for claim in accepted),
                        explanationMode="fallback",
                        fallbackReason="EVIDENCE_MISMATCH",
                        notice="部分结论的依据不足，已保留通过核对的内容。",
                        references=[d.reference().model_dump() for d in docs if d.id in accepted_ids],
                    )
                else:
                    result["citationSupport"]["items"] = []
                    result.update(
                        outcome="UNSUPPORTED", answer=NO_COVERAGE, references=[],
                        explanationMode="fallback",
                        fallbackReason="EVIDENCE_MISMATCH",
                        notice="这次生成的解释缺少可核对的依据。",
                    )
            except MODEL_FAILURES as e:
                log.warning("qaModelFailure=%s reason=%s", type(e).__name__, failure_reason(e))
                reason = fallback_reason(e)
                result.update(explanationMode="fallback", fallbackReason=reason)
                if reason in {"EVIDENCE_MISMATCH", "INVALID_OUTPUT", "NUMBER_MISMATCH"}:
                    result.update(
                        outcome="UNSUPPORTED", answer=NO_COVERAGE, references=[],
                        notice="这次生成的解释缺少可核对的依据。",
                    )
                else:
                    result["notice"] = "AI 解释暂不可用，已保留一条相关资料要点。"
            missing_example = wants_example and not has_concrete_example(result["answer"])
            if missing_example:
                if has_concrete_example(local_summary["answer"]):
                    result = local_summary
                    missing_example = False
                else:
                    if not result.get("references"):
                        result.update(answer=local_summary["answer"], references=local_summary["references"])
                    result.update(
                        outcome="UNSUPPORTED",
                        explanationMode="fallback",
                        fallbackReason=result.get("fallbackReason") or "EVIDENCE_MISMATCH",
                        notice=EXAMPLE_UNAVAILABLE,
                    )
            if missing_question and (
                missing_example or gap_scope is not None or result.get("fallbackReason") == "EVIDENCE_MISMATCH"
            ):
                return await self._with_web(req, missing_question, result, gap_scope=gap_scope, gap_text=gap_text)
        return result

    def _catalog_answer(self, question: PublicQuestion) -> dict | None:
        """Use a reviewed program record for explicit initial-exam subject questions."""
        if (question.kind != "admission" or not (question.major or question.major_name) or question.qualifiers
                or not re.search(r"初试科目|考试科目", question.text)
                or re.search(r"复试|招生计划|人数|分数|条件|专项|方向", question.text)):
            return None
        rows = [(p, doc) for p, doc in self.programs if p.school == question.school and str(p.year) == question.year
                and (not question.major or p.majorCode == question.major) and p.examSubjects
                and (not question.major_name or question.major_name == p.major)
                and (not question.department or p.college == question.department)
                and doc.source_review_status == "verified"]
        if len(rows) != 1:
            return None
        program, doc = rows[0]
        return {
            "outcome": "COMPLETED", "explanationMode": "rules",
            "answer": f"{program.year}年{program.school}{program.college} {program.majorCode} 初试科目代码为"
                      f"{'、'.join(program.examSubjects)}。",
            "references": [doc.reference().model_dump()],
        }

    async def tutor(self, req: ChatRequest) -> dict:
        """Explain only an authorized graded snapshot; never change its answer."""
        attempt = req.attempt
        analysis = attempt.analysis or "此版本未保存解析，无法从已有解析解释原因。"
        result = {
            "outcome": "COMPLETED",
            "recordId": attempt.recordId,
            "standardAnswer": attempt.answer,
            "userAnswer": attempt.userAnswer,
            "questionVersion": attempt.version,
            "answer": f"你的选择：{attempt.userAnswer}；此版本标准答案：{attempt.answer}。\n原题解析：{analysis[:3500]}",
            "explanationMode": "rules",
            "notice": "未启用 AI，当前仅展示原题解析，尚未生成个性化解释或追问回答。",
        }
        if self.settings.LLM_ENABLED and not (
            model_allowed(req, self.settings) and has_scope(req, "wrong")
        ):
            result["notice"] = (
                "尚未授权将错题发送给当前模型，仅展示原题解析；请在 Agent 助手的隐私设置中开启模型与错题授权。"
            )
        if model_allowed(req, self.settings) and has_scope(req, "wrong"):
            try:
                output = await self.model.generate(
                    get("wrong_question_tutor"),
                    {
                        "attempt": attempt.model_dump(exclude={"id", "recordId"}),
                        "query": req.userInput,
                        "messages": model_messages(req),
                    },
                    TutorExplanation,
                )
                # Revalidate even a custom provider adapter's output.
                output = TutorExplanation.model_validate(output.model_dump())
                if output.standardAnswer != attempt.answer:
                    raise InvalidModelOutput("standard_answer_mismatch")
                result.update(
                    answer=output.explanation,
                    explanationMode="ai",
                    notice="AI 辅助解释可能有误，标准答案和判分以已保存作答为准。",
                )
            except MODEL_FAILURES as e:
                log.warning("tutorModelFailure=%s reason=%s", type(e).__name__, failure_reason(e))
                result.update(
                    explanationMode="fallback",
                    fallbackReason=fallback_reason(e),
                    notice="AI 解释或追问暂不可用，已保留原题解析，可稍后重试。",
                )
        return result
