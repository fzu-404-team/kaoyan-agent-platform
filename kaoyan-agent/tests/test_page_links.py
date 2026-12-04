"""Page-linked knowledge answers and deterministic 408 exam statistics."""

import hashlib
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from agents.knowledge import NO_COVERAGE, contains_question_answer, local_exam_focus
from config import ROOT, Settings
from core.errors import ModelUnavailable
from core.mcp_client import McpKnowledgeClient
from core.public_questions import PublicQuestion
from core.runtime import CallBudget, retrieval_budget
from exam_priority import SOURCE_NOTE, default_reference
from main import create_app
from retrieval import Corpus, Document, Retriever, VectorIndex
from tests.test_knowledge_web_fallback import AUTH, payload, settings

BASE = json.loads((ROOT / "knowledge/corpus.json").read_text(encoding="utf-8"))
QUERY = "什么是栈与队列？"
LOCAL_ANSWER = "栈通常使用后进先出（LIFO）次序。"


def question_record(question_id: int = 321) -> dict:
    """Use a synthetic published question with a distinguishable stem."""
    point = "栈和队列"
    stem = f"哪种访问方式描述了栈和队列？（变体 {question_id - 320}）"
    return {
        "id": "question-" + hashlib.sha256(f"{question_id}:4".encode()).hexdigest()[:12],
        "domain": "question", "url": "", "title": stem,
        "locator": "测试语料", "version": "4", "retrievedAt": "2026-12-02",
        "license": "测试", "subject": "数据结构", "keywords": [point], "reviewStatus": "verified",
        "content": f"{stem}\nA. 甲\nB. 乙\nC. 丙\nD. 丁",
        "metadata": {
            "kind": "question_stem", "questionId": question_id, "version": 4, "subject": "数据结构",
            "knowledgePoint": point, "difficulty": "MEDIUM", "sourceType": "COURSE_EXERCISE",
        },
    }


def write_corpus(path: Path, rows: list[dict]) -> Path:
    """Write an isolated release to use with the real corpus parser."""
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.mark.parametrize("field", ["answer", "analysis", "standardAnswer", "userAnswer", "recordId"])
def test_rejects_answer_and_private_fields(field: str) -> None:
    """Reject unwanted keys both at the document root and among metadata."""
    row = question_record()
    with pytest.raises(ValidationError):
        Document.model_validate({**row, field: "private"})
    with pytest.raises(ValidationError):
        Document.model_validate({**row, "metadata": {**row["metadata"], field: "private"}})


def test_question_validation_and_reference_boundary() -> None:
    """Question stems require the exact metadata and cannot become references."""
    row = question_record()
    document = Document.model_validate(row)
    assert document.evidence_level() is None
    with pytest.raises(ValueError, match="正式引用"):
        document.reference()
    for patch in [
        {"reviewStatus": "catalog_approved"}, {"url": "https://docs.python.org/x"},
        {"metadata": {**row["metadata"], "kind": "not_stem"}},
        *({"metadata": {k: v for k, v in row["metadata"].items() if k != field}}
          for field in row["metadata"]),
    ]:
        with pytest.raises(ValidationError):
            Document.model_validate({**row, **patch})


@pytest.mark.parametrize("backend", ["lexical", "bm25"])
def test_question_domain_does_not_reorder_knowledge(tmp_path: Path, backend: str) -> None:
    """Even many matching questions leave the knowledge ranking intact."""
    config = Settings(_env_file=None, RAG_BACKEND=backend)
    bare = Corpus(write_corpus(tmp_path / "bare.json", BASE))
    mixed = Corpus(write_corpus(tmp_path / "mixed.json", BASE + [
        question_record(number) for number in range(321, 331)
    ]))
    original, enriched = Retriever(config, bare), Retriever(config, mixed)
    assert enriched.search(QUERY) == original.search(QUERY)
    assert len(enriched.search(QUERY, "question", 2)) == 2


def test_vector_search_uses_distinct_collections(tmp_path: Path) -> None:
    """Verify routing with a stand-in client and already-ready marker."""
    corpus = Corpus(write_corpus(tmp_path / "mixed.json", BASE + [question_record()]))
    config = Settings(_env_file=None, RAG_INDEX=tmp_path)
    client = Mock()
    client.query_points.return_value.points = []
    encoder = Mock()
    encoder.encode.return_value = [[1.0]]
    index = VectorIndex(config, corpus, encoder=encoder, client=client)
    index.marker.touch()
    index.search(QUERY, "knowledge")
    index.search(QUERY, "question")
    assert [call.args[0] for call in client.query_points.call_args_list] == [
        index.collection, index.question_collection,
    ]
    assert index.collection != index.question_collection


def test_vector_search_with_question_only_corpus_has_no_knowledge_hits(tmp_path: Path) -> None:
    """A stem-only release never queries a missing knowledge collection."""
    corpus = Corpus(write_corpus(tmp_path / "stems.json", [question_record()]))
    config = Settings(_env_file=None, RAG_INDEX=tmp_path)
    client = Mock()
    index = VectorIndex(config, corpus, client=client)
    index.marker.touch()
    assert index.search(QUERY, "knowledge") == []
    client.query_points.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_question_search_does_not_spend_the_knowledge_allowance(tmp_path: Path) -> None:
    """The shared stdio child searches each domain without taking a knowledge attempt."""
    config = settings(RAG_DATA=write_corpus(tmp_path / "mixed.json", BASE + [question_record()]))
    client = McpKnowledgeClient(config, Corpus(config.RAG_DATA))
    allowance = CallBudget(1)
    token = retrieval_budget.set(allowance)
    try:
        async with client.connect():
            stems = await client.search_questions(QUERY, "数据结构")
            assert [item.domain for item in stems] == ["question"]
            assert allowance.used == 0
            evidence = await client.search(QUERY, "数据结构")
            assert evidence and all(item.domain == "knowledge" for item in evidence)
            assert allowance.used == 1
    finally:
        retrieval_budget.reset(token)


@pytest.mark.parametrize("answer", ["答案是乙", "答案为 **Ａ**", "选 A", "选择（C）", "应选`D`",
                                    "正确选项是第二项", "B 项正确"])
def test_detects_explicit_answers(answer: str) -> None:
    """Block common textual and Markdown variants of a solved choice."""
    assert contains_question_answer(answer)
    assert not contains_question_answer("这道练习考查栈的访问次序。")


class PageModel:
    """Record local model data and reject any unexpected router or web call."""

    def __init__(self, reply: str = LOCAL_ANSWER, missing: bool = False) -> None:
        """Set the synthetic answer and an optional model-reported public gap."""
        self.reply = reply
        self.missing = missing
        self.inputs: list[dict] = []
        self.web_queries: list[str] = []

    async def generate(self, instruction: str, data: dict, schema: type, **options: object) -> object:
        """Simulate a structured knowledge response with or without a safe body."""
        assert not options.get("router")
        self.inputs.append(data)
        return schema(
            answer=self.reply, sourceIds=[data["references"][0]["id"]],
            claims=[{"text": self.reply, "sourceIds": [data["references"][0]["id"]]}],
            missingCoverage=self.missing,
        )

    async def generate_web_answer(self, question: PublicQuestion) -> object:
        """Record public search use, returning the ordinary unavailable path."""
        self.web_queries.append(question.text)
        raise ModelUnavailable("fixture_web_unavailable")

    async def close(self) -> None:
        """Match the application-owned transport shutdown hook."""


def wire_result(client: TestClient, body: dict, streaming: bool) -> tuple[dict, list[dict]]:
    """Read the synchronous response or the prepared-plan SSE result."""
    if not streaming:
        response = client.post("/internal/rag/chat", headers=AUTH, json=body)
        assert response.status_code == 200, response.text
        return response.json(), []
    chat = {**body, "taskType": "CHAT"}
    plan = client.post("/internal/rag/conversation/plan", headers=AUTH, json=chat)
    assert plan.status_code == 200, plan.text
    assert plan.json()["action"] == "KNOWLEDGE_QA"
    response = client.post("/internal/rag/conversation/stream", headers=AUTH,
                           json={**chat, "preparedPlan": plan.json()})
    assert response.status_code == 200, response.text
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    return next(event["response"] for event in events if event["type"] == "result"), events


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("leaks", [False, True])
def test_related_questions_remain_separate_and_solutions_degrade(
    tmp_path: Path, streaming: bool, leaks: bool,
) -> None:
    """Protect the model input and published text on the two normal entry points."""
    questions = [question_record(number) for number in (321, 322, 323)]
    config = settings(RAG_DATA=write_corpus(tmp_path / "mixed.json", BASE + questions))
    model = PageModel("这道题的答案为 B。" if leaks else LOCAL_ANSWER, missing=leaks)
    with TestClient(create_app(config, model=model)) as client:
        response, events = wire_result(client, payload(config, QUERY), streaming)
    result = response["result"]
    assert response["status"] == "SUCCESS" and result["outcome"] == "COMPLETED"
    assert len(model.inputs) == 1 and not model.web_queries
    input_data = model.inputs[0]
    assert len(input_data["relatedQuestionStems"]) == len(result["relatedQuestions"]) == 2
    assert all(set(row) == {"knowledgePoint", "content"} for row in input_data["relatedQuestionStems"])
    assert all("D. 丁" in row["content"] for row in input_data["relatedQuestionStems"])
    assert all(set(row) == {"questionId", "version", "title"} and row["version"] == 4
               for row in result["relatedQuestions"])
    assert all(row["id"].startswith("ds-deque") for row in input_data["references"] + result["references"])
    assert "questionId" not in json.dumps(input_data) and "question-" not in json.dumps(input_data)
    if leaks:
        assert result["explanationMode"] == "rules"
        assert result["answer"] == BASE[0]["content"]
        assert "答案为 B" not in json.dumps(events, ensure_ascii=False)
    else:
        assert result["explanationMode"] == "ai" and result["answer"] == LOCAL_ANSWER


def test_question_matches_neither_supply_coverage_nor_change_web_eligibility(tmp_path: Path) -> None:
    """A matching stem alone leaves the existing public-web attempt and empty citations."""
    config = settings(RAG_DATA=write_corpus(tmp_path / "stems.json", [question_record()]))
    model = PageModel()
    with TestClient(create_app(config, model=model)) as client:
        response, _ = wire_result(client, payload(config, QUERY), streaming=False)
    result = response["result"]
    assert result["answer"] == NO_COVERAGE and result["references"] == []
    assert len(result["relatedQuestions"]) == 1
    assert model.web_queries == [QUERY] and not model.inputs


@pytest.mark.parametrize(("query", "name"), [
    ("408真题中，内存管理考过几次，累计多少分？", "内存管理"),
    ("Cache 在408真题里常考吗？", "Cache"),
    ("408真题 顺序查找考过几次？", "顺序查找"),
    ("408真题 红黑树考过几次？", "红黑树"),
])
def test_local_exam_answers_do_not_enter_public_or_model_dispatch(
    monkeypatch: pytest.MonkeyPatch, query: str, name: str,
) -> None:
    """Plans and both execution routes use the page statistics without remote work."""
    def unexpected_web(question: str) -> None:
        pytest.fail("本地考情进入了公开联网判断")

    for module in ("agents.resolver", "agents.coordinator", "agents.knowledge"):
        monkeypatch.setattr(f"{module}.public_subquestion", unexpected_web)
    config = settings()
    model = PageModel()
    with TestClient(create_app(config, model=model)) as client:
        for streaming in (False, True):
            response, _ = wire_result(client, payload(config, query), streaming)
            result = response["result"]
            topic = default_reference().exam_focus(query)
            assert topic is not None and topic.name == name
            assert result["outcome"] == "COMPLETED" and result["explanationMode"] == "rules"
            assert result["references"] == [] and result["resolvedTaskType"] == "KNOWLEDGE_QA"
            for text in ("真题分析", SOURCE_NOTE, name, f"{topic.present_years} 年", f"{topic.total_score} 分",
                         "高频必考：是" if topic.high_frequency else "高频必考：否"):
                assert text in result["answer"]
    assert not model.inputs and not model.web_queries


@pytest.mark.parametrize("query", [
    "我的 Cache 真题考情怎么样？", "Cache 真题错题考情怎样？", "分析学情和 Cache 的真题考情",
    "2025年408报考人数是多少，Cache 常考吗？", "2025年408报名人数和 Cache 真题考情？",
    "Cache 常考吗？再解释 Cache 原理。", "Cache 真题考情如何，并讲解 Cache 原理",
    "Cache 和线性表的真题考情如何？", "408真题考过几次？", "408 考情统计图表怎么看？",
    "2027年DNS真题的标准答案是什么？", "408真题第2题 Cache 的选项是什么？",
])
def test_local_exam_exclusions(query: str) -> None:
    """Keep personal, admissions, compound and unrecognized prompts on prior paths."""
    assert local_exam_focus(query) is None
