"""2026-11-02 P2 review regressions: study constraints, compound admission
turns, subject detection and read-only embedding weights."""

import pytest

import main
from agents.planning import ADMISSION_SPLIT, admission_compound
from agents.resolver import validate_plan
from config import Settings
from conversation import ConversationWorkflow
from core.admission_contract import load_sources
from core.errors import InvalidModelOutput, ToolUnavailable
from retrieval import Corpus, FastEmbedEncoder, Retriever, VectorIndex, subject_terms
from schemas import ConversationRequest, ConversationResolution, StudyPlan
from tests.test_conversation import KEY, workflow
from tests.test_learning_privacy import engine, request

# Shared verbatim with Java SchoolCatalogServiceTest.compoundAdmissionCases.
COMPOUND = [
    "查询北京大学招生信息并解释TCP可靠传输",
    "给我北京大学招生官网链接，并安排3天复习计划",
    "查询北京大学招生信息，再推荐几所类似院校",
    "查询北京大学招生目录，顺便做几道TCP题",
]
SINGLE = [
    "查询北京大学招生信息",
    "给我北京大学招生官网链接",
    "查询北京大学统计学专业招生信息",
    "查询北京大学计算机组成原理方向招生目录",
    "推荐南京审计大学并给我招生网址",
]


def study_request(text: str, *, model: bool = True) -> ConversationRequest:
    return request(
        userInput=text,
        privacy={"modelAllowed": model, "scopes": ["stats"]},
        learningContext={"statistics": {"questionCount": 12, "correctCount": 5}},
        preparedPlan={
            "action": "STUDY_PLAN", "standaloneQuery": text, "planVersion": 2, "studyDays": 3,
            "steps": [{"agent": "STUDY_PLAN", "dependsOn": []}], "reads": ["stats"],
        },
    )


def model_plan(*tasks: str, basis: tuple[str, ...] = ()) -> StudyPlan:
    return StudyPlan(
        days=[{"day": day, "topic": "线程", "tasks": [tasks[day - 1] if day <= len(tasks) else "复习审核资料"]}
              for day in (1, 2, 3)],
        basis=list(basis),
    )


def study_section(result: dict) -> dict:
    return next(item for item in result["sections"] if item["agent"] == "STUDY_PLAN")


@pytest.mark.asyncio
async def test_unrealistic_daily_hours_are_not_planned_as_given():
    service = engine()
    result = await ConversationWorkflow(service).run(study_request("安排3天复习计划，每天18小时", model=False))
    basis = result["studyPlan"]["basis"]
    assert any("超过每日 12 小时上限" in line for line in basis)
    assert all("分钟" not in task for day in result["studyPlan"]["days"] for task in day["tasks"])


@pytest.mark.asyncio
@pytest.mark.parametrize(("text", "plan", "code"), [
    ("安排3天复习计划，每天2小时", model_plan("每天学习14小时，刷完线程专题"), "INVALID_OUTPUT"),
    ("安排3天复习计划", model_plan("学习线程2小时"), "INVALID_OUTPUT"),
    ("安排3天复习计划，每天2小时", model_plan("复习线程", basis=("目标408考到149分",)), "NUMBER_MISMATCH"),
    ("安排3天复习计划，每天2小时", model_plan("把正确率提升到90%"), "NUMBER_MISMATCH"),
    ("安排3天复习计划，每天2小时", model_plan("第5天复测线程"), "INVALID_OUTPUT"),
])
async def test_model_plans_breaking_constraints_fall_back(text, plan, code):
    service = engine()
    service.model.generate.return_value = plan
    result = await ConversationWorkflow(service).run(study_request(text))
    section = study_section(result)
    assert section["explanationMode"] == "fallback" and section["fallbackReason"] == code
    assert "用自己的话写出定义和适用条件" in result["studyPlan"]["days"][0]["tasks"][0]


@pytest.mark.asyncio
async def test_compliant_model_tasks_receive_authoritative_combined_time_without_model_statistics():
    service = engine()
    plan = model_plan("用自己的话解释线程和进程的关系", basis=("近期作答12次，正确5次，错误5次。",))
    plan.days[0].tasks.extend(["手画线程状态图", "做题并记录易错步骤"])
    service.model.generate.return_value = plan
    result = await ConversationWorkflow(service).run(study_request("安排3天复习计划，每天1小时30分钟"))
    assert study_section(result)["explanationMode"] == "ai"
    assert result["studyPlan"]["days"][0]["tasks"] == [
        "30 分钟 · 用自己的话解释线程和进程的关系",
        "30 分钟 · 手画线程状态图",
        "30 分钟 · 做题并记录易错步骤",
    ]
    assert "错误5次" not in str(result["studyPlan"]) and "错误5次" not in result["answer"]
    assert "90 分钟" in result["answer"]
    sent = service.model.generate.call_args.args[1]["constraints"]
    assert sent == {"hoursKnown": True, "availableMinutesPerDay": 90, "maxMinutesPerDay": 720}


@pytest.mark.asyncio
@pytest.mark.parametrize("task", ["限时20分钟完成5道线程练习", "每题5分钟，完成线程专题", "复习线程约1h"])
async def test_timeboxed_tasks_without_stated_hours_fall_back(task):
    """2026-11-03: a timebox is still an invented duration when no daily time was given."""
    service = engine()
    service.model.generate.return_value = model_plan(task)
    result = await ConversationWorkflow(service).run(study_request("分析我的薄弱点，安排3天复习"))
    section = study_section(result)
    assert section["explanationMode"] == "fallback" and section["fallbackReason"] == "INVALID_OUTPUT"


@pytest.mark.asyncio
async def test_quantity_based_plan_without_stated_hours_is_kept():
    service = engine()
    plan = model_plan("完成5道线程相关审核练习", "整理2道错题的错因")
    service.model.generate.return_value = plan
    result = await ConversationWorkflow(service).run(study_request("分析我的薄弱点，安排3天复习"))
    assert study_section(result)["explanationMode"] == "ai"
    assert result["studyPlan"]["days"] == plan.model_dump()["days"]
    assert "补充每天可用时间" in result["answer"]
    sent = service.model.generate.call_args.args[1]["constraints"]
    assert sent == {"hoursKnown": False, "availableMinutesPerDay": None, "maxMinutesPerDay": 720}


def test_planner_prompt_names_forbidden_timeboxes():
    from prompts import get
    text = get("study_planner")
    assert all(term in text for term in ("hoursKnown为false", "限时20分钟", "每题5分钟", "题量"))


@pytest.mark.parametrize("text", COMPOUND)
def test_compound_admission_detection(text):
    assert admission_compound(text)


@pytest.mark.parametrize("text", SINGLE)
def test_single_admission_requests_are_not_compound(text):
    assert not admission_compound(text)


@pytest.mark.asyncio
@pytest.mark.parametrize("text", COMPOUND)
async def test_compound_admission_turn_asks_to_split_without_parameters(text):
    plan = await workflow().plan(ConversationRequest(taskId="t", userId=1, taskType="CHAT", userInput=text))
    assert plan.clarification == ADMISSION_SPLIT
    assert plan.schoolLookup is None and plan.admissionLinks is None
    assert not plan.reads and not plan.steps and plan.operation == "NONE"


@pytest.mark.asyncio
async def test_single_admission_requests_keep_their_routes():
    flow = workflow()
    lookup = await flow.plan(ConversationRequest(taskId="t", userId=1, taskType="CHAT", userInput=SINGLE[0]))
    assert lookup.action == "SCHOOL_LOOKUP" and lookup.schoolLookup.schoolName == "北京大学"
    links = await flow.plan(ConversationRequest(taskId="t", userId=1, taskType="CHAT", userInput=SINGLE[1]))
    assert links.action == "ADMISSION_LINKS" and links.admissionLinks is not None


def test_prepared_link_plan_for_a_compound_turn_is_rejected():
    code = next(source.code for source in load_sources().values() if source.name == "北京大学")
    req = ConversationRequest(taskId="t", userId=1, taskType="CHAT", userInput=COMPOUND[1])
    forged = ConversationResolution(action="ADMISSION_LINKS", standaloneQuery=COMPOUND[1],
                                    admissionLinks={"schoolCode": code})
    with pytest.raises(InvalidModelOutput):
        validate_plan(forged, req)


@pytest.mark.parametrize(("text", "subject"), [
    ("解释计算机网络中的TCP协议栈", "计算机网络"),
    ("TCP协议栈", "计算机网络"),
    ("TCP/IP模型", "计算机网络"),
    ("pipeline怎么设计", None),
    ("栈和队列有什么区别", "数据结构"),
])
def test_full_terms_and_explicit_subjects_win(text, subject):
    assert subject_terms(text)[0] == subject


@pytest.mark.parametrize(("text", "subject", "anchors"), [
    ("多级反馈队列为什么要定期提升低优先级作业？", "操作系统", ("多级反馈队列",)),
    ("就绪队列中的作业", "操作系统", ("就绪队列",)),
    ("资源分配图中存在环路", "操作系统", ("资源分配图",)),
    ("位示图记录空闲块", "操作系统", ("位示图",)),
    ("单级页表和缓存的访问时间", None, ("页表", "缓存")),
    ("段页式系统的TLB缓存", None, ("段页式", "缓存")),
    ("页式存储管理如何用位图", None, ("页式存储管理", "图")),
    ("动态分区存储管理如何利用主存", None, ("动态分区存储管理", "主存")),
    ("二级分页的主存按字节编址", None, ("二级分页", "主存")),
    ("段表的作用", "操作系统", ("段表",)),
    ("磁盘块读入主存缓冲区", None, ("磁盘块", "主存")),
    ("指令如何从用户态进入内核态", None, ("用户态", "内核态", "指令")),
    ("系统调用如何查找文件", None, ("系统调用", "查找")),
    ("数据通路由哪些元件组成", "计算机组成原理", ("数据通路",)),
    ("本地域名服务器无缓存", None, ("域名服务器", "缓存")),
    ("协议栈", "计算机网络", ("协议栈",)),
    ("队列", "数据结构", ("队列",)),
    ("栈", "数据结构", ("栈",)),
    ("图的排序与查找", "数据结构", ("排序", "查找", "图")),
    ("散列", "数据结构", ("散列",)),
    ("指令与缓存", "计算机组成原理", ("指令", "缓存")),
    ("采用页式虚拟存储管理时，执行指令如何访问存储单元", "计算机组成原理", ("指令",)),
    ("采用页式虚拟存储管理时，主存如何编址", "计算机组成原理", ("主存",)),
    ("调度", "操作系统", ("调度",)),
])
def test_subject_terms_preserve_full_cross_subject_hints(
    text: str, subject: str | None, anchors: tuple[str, ...],
) -> None:
    """Check specific hints, mixed subjects, and the original standalone hints."""
    assert subject_terms(text) == (subject, anchors)


@pytest.mark.asyncio
async def test_chunks_sharing_only_weak_words_are_not_answers():
    # The demo corpus has a deque/stack chunk and a TCP chunk, neither about "协议栈".
    result = await workflow().run(ConversationRequest(
        taskId="t", userId=1, taskType="KNOWLEDGE_QA", userInput="协议栈的分层结构"))
    assert result["outcome"] == "UNSUPPORTED"
    assert not result.get("references")


@pytest.mark.asyncio
async def test_relevant_chunks_still_answer():
    result = await workflow().run(ConversationRequest(
        taskId="t", userId=1, taskType="KNOWLEDGE_QA", userInput="解释计算机网络中的TCP协议栈"))
    assert result["outcome"] == "COMPLETED"
    assert [ref["id"].split("#")[0] for ref in result["references"]] == ["cn-tcp"]


def test_serving_retriever_never_downloads_weights(monkeypatch):
    created = {}

    class Recorder(Retriever):
        def __init__(self, settings, corpus, local_files_only=False):
            created["local_files_only"] = local_files_only
            super().__init__(settings, corpus, local_files_only=local_files_only)

    monkeypatch.setattr(main, "Retriever", Recorder)
    main.create_app(Settings(_env_file=None, AGENT_INTERNAL_KEY=KEY))
    assert created == {"local_files_only": True}


def test_missing_weight_cache_is_tool_unavailable(monkeypatch):
    import fastembed

    class Missing(fastembed.TextEmbedding):
        """Keeps the class API qdrant_client inspects; only loading fails."""

        def __init__(self, **kwargs):
            raise ValueError("Could not load model from any source.")

    monkeypatch.setattr(fastembed, "TextEmbedding", Missing)
    with pytest.raises(ToolUnavailable):
        FastEmbedEncoder("BAAI/bge-small-zh-v1.5", local_files_only=True)
    with pytest.raises(ValueError):
        FastEmbedEncoder("BAAI/bge-small-zh-v1.5", local_files_only=False)


def test_hybrid_falls_back_when_index_exists_but_weights_are_missing(monkeypatch, tmp_path):
    import fastembed

    class Missing(fastembed.TextEmbedding):
        """Keeps the class API qdrant_client inspects; only loading fails."""

        def __init__(self, **kwargs):
            raise ValueError("Could not load model from any source.")

    monkeypatch.setattr(fastembed, "TextEmbedding", Missing)
    config = Settings(_env_file=None, AGENT_INTERNAL_KEY=KEY, RAG_BACKEND="hybrid", RAG_INDEX=tmp_path,
                      QUESTION_MODEL_CACHE=tmp_path / "embedding", RAG_MIN_SCORE=0)
    corpus = Corpus(config.RAG_DATA)
    # A ready marker and store exist, so only the weight cache is missing.
    builder = VectorIndex(config, corpus)
    builder.marker.write_text("{}", encoding="utf-8")
    builder.close()
    retriever = Retriever(config, corpus, local_files_only=True)
    try:
        found = retriever.search("TCP可靠传输")
        assert found and found[0].id.startswith("cn-tcp")
    finally:
        retriever.close()
