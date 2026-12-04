"""Exercise native web fallback through the pinned SDK on both task entry points."""

import asyncio
import hashlib
import json
import re
import runpy
from collections.abc import Callable
from itertools import permutations
from pathlib import Path
from time import monotonic
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import APITimeoutError, AsyncOpenAI

from agents.knowledge import NO_COVERAGE, WEB_LABEL
from config import ROOT, Settings, provider_identifier
from core.errors import InvalidModelOutput, ModelBudgetExceeded, ModelUnavailable, ToolUnavailable
from core.model import ModelClient
from core.public_questions import PublicQuestion, public_subquestion
from core.public_search import project_web_question
from core.runtime import CallBudget, execution_budget, model_start_deadline, step_model_allowed
from core.web_evidence import verified_web_answer
from main import create_app
from retrieval import Corpus
from source_policy import ReferenceSourcePolicy, knowledge_source_label

# Tracked test corpus: the same 52 knowledge records as the local-only school-score corpus
# (school-score-corpus-a90ca0d3d45795e0.json, not in git) plus a 15-school subset of its school records.
BASE = ROOT / "knowledge/real-corpus-20261118-e92bb1489403b84e.json"
TCP = "请用具体例子讲解：tcp三次握手"
LLM = "请用具体例子讲解：大模型基本原理"
RFC_URL = "https://www.rfc-editor.org/rfc/rfc9293.html"
PAPER_URL = "https://arxiv.org/abs/1706.03762"
DNS_QUESTION = "请用具体例子讲解 DNS 递归查询和迭代查询的区别"
DNS_RFC_URL = "https://www.rfc-editor.org/rfc/rfc1034.html#section-4.3.1"
DNS_RFC_INFO_URL = "https://www.rfc-editor.org/info/rfc1034/"
AUTH = {"X-Internal-Key": "synthetic-knowledge-test"}
AURORA = "极光为什么会有不同颜色？"
NASA_URL = "https://science.nasa.gov/sun/auroras/"
AURORA_ANSWER = "极光的颜色取决于发光的气体。氧原子可以发出绿光和红光。"
CORNELL_COURSE_URL = "https://www.cs.cornell.edu/courses/cs4410/2016fa/slides/05-deadlocks.pdf"
CORNELL_TA_URL = "https://www.cs.cornell.edu/~hweather/ta/cs162/section-notes/sec6.txt"
PKU_COURSE_URL = "https://www.math.pku.edu.cn/teachers/sunm/ds2017/slides/lecture6.pdf"
ADMISSION = "南京大学2027年085404招生人数是多少？"
ADMISSION_URL = "https://yzb.nju.edu.cn/fixture.htm"
ADMISSION_ANSWER = "南京大学2027年085404招生人数为27人。"
EXAM_QUESTION = "2027年408报名人数是多少？"
EXAM_URL = "https://www.neea.edu.cn/fixture"
EXAM_ANSWER = "2027年408报名人数为32万人。"
# Strict ASCII subset of Java URI syntax for these fixtures.
URI_PATH_CHAR = r"(?:[A-Za-z0-9._~!$&'()*+,;=:@/-]|%[0-9A-Fa-f]{2})"
URI_QUERY_OR_FRAGMENT = rf"(?:{URI_PATH_CHAR}|[?\[\]])*"
JAVA_HTTPS_URI = re.compile(
    rf"https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/{URI_PATH_CHAR}*)?"
    rf"(?:\?{URI_QUERY_OR_FRAGMENT})?(?:#{URI_QUERY_OR_FRAGMENT})?"
)
PUBLIC_INPUTS = {
    TCP: "请用具体例子讲解：TCP 三次握手。",
    LLM: "请用具体例子讲解：大语言模型的基本原理。",
    DNS_QUESTION: "请用具体例子讲解：DNS 递归查询与迭代查询的区别。",
    AURORA: "请讲解：极光颜色的成因。",
    ADMISSION: "请核对南京大学2027年085404的公开招生人数。",
}


def settings(**overrides) -> Settings:
    arguments = {
        "AGENT_INTERNAL_KEY": AUTH["X-Internal-Key"], "RAG_DATA": BASE, "RAG_BACKEND": "bm25",
        "LLM_ENABLED": True, "LLM_API_KEY": "synthetic", "LLM_BASE_URL": "https://api.deepseek.com/v1",
        "LLM_MODEL_MAIN": "deepseek-flash",
    }
    return Settings(_env_file=None, **(arguments | overrides))


def payload(config: Settings, question: str) -> dict:
    return {
        "taskId": "knowledge-web", "userId": 1, "taskType": "KNOWLEDGE_QA", "userInput": question,
        "privacy": {"modelAllowed": True, "provider": provider_identifier(config.LLM_BASE_URL)},
        "messages": [{"role": "user", "content": "旧轮内容不能外发"}],
    }


def native_message(url: str, answer: str, *, actual_url: str | None = None, snippet: str | None = None) -> dict:
    return {
        "role": "assistant", "content": answer,
        "annotations": [{"type": "url_citation", "url_citation": {
            "url": url, "title": "模型标题不采用", "start_index": 0, "end_index": len(answer),
        }}],
        "server_tool_calls": [{"calls": [{
            "type": "deepseek_web_search", "kind": "search", "status": "completed",
            "sources": [{"type": "url", "url": actual_url or url, "title": "原始文件", "snippet": snippet or answer}],
        }]}],
    }


def model_stub(
    config: Settings, *messages: dict | Callable[[dict], dict], clock: Callable[[], float] = monotonic,
) -> tuple[ModelClient, list[dict]]:
    sent = []

    def provider(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.deepseek.com/v1/chat/completions"
        sent.append(json.loads(request.content))
        supplied = messages[len(sent) - 1]
        message = supplied(sent[-1]) if callable(supplied) else supplied
        if sent[-1]["stream"]:
            chunk = {
                "id": "fixture", "object": "chat.completion.chunk", "created": 0, "model": "deepseek-flash",
                "choices": [{"index": 0, "finish_reason": "stop", "delta": message}],
            }
            return httpx.Response(200, text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n",
                                  headers={"Content-Type": "text/event-stream"})
        return httpx.Response(200, json={
            "id": "fixture", "object": "chat.completion", "created": 0, "model": "deepseek-flash",
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        })

    model = ModelClient(config, clock=clock)
    model.client = AsyncOpenAI(
        base_url=config.LLM_BASE_URL, api_key="synthetic", max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(provider)),
    )
    return model, sent


def _entry_result(client: TestClient, request: dict, entry: str) -> dict:
    if entry == "sync":
        response = client.post("/internal/rag/chat", headers=AUTH, json=request)
        assert response.status_code == 200, response.text
        return response.json()["result"]
    request = {**request, "taskType": "CHAT"}
    plan = client.post("/internal/rag/conversation/plan", headers=AUTH, json=request)
    assert plan.status_code == 200, plan.text
    response = client.post("/internal/rag/conversation/stream", headers=AUTH,
                           json={**request, "preparedPlan": plan.json()})
    assert response.status_code == 200, response.text
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    return next(event["response"]["result"] for event in events if event["type"] == "result")


@pytest.mark.parametrize("entry", ["sync", "single", "compound"])
def test_comma_preserves_the_topic_for_local_knowledge(entry: str) -> None:
    """Retrieve the same tracked Dijkstra lecture with and without the comma."""
    config = settings(LLM_ENABLED=False, KNOWLEDGE_WEB_FALLBACK_ENABLED=True,
                      RAG_DATA=ROOT / "knowledge/reviewed-knowledge-lectures-20261202.json")
    assert config.knowledge_web_enabled
    model, sent = model_stub(config)
    prefix = "分析我的学情；" if entry == "compound" else ""
    question = "Dijkstra 算法，为什么要求边权非负？"
    with TestClient(create_app(config, model=model)) as client:
        unpunctuated = _entry_result(client, payload(config, prefix + question.replace("，", "")), entry)
        punctuated = _entry_result(client, payload(config, prefix + question), entry)
    assert not sent
    assert unpunctuated["outcome"] == "COMPLETED"
    assert punctuated["outcome"] == "COMPLETED"
    expected_ids = [row["id"] for row in unpunctuated["references"]]
    assert any(source.split("#", 1)[0] == "lecture-ds-dijkstra" for source in expected_ids)
    assert [row["id"] for row in punctuated["references"]] == expected_ids
    if entry == "compound":
        assert {row["agent"] for row in punctuated["sections"]} == {"LEARNING", "KNOWLEDGE"}


@pytest.mark.parametrize(("question", "agents"), [
    ("整理成笔记；页面置换，如何选择淘汰页？", ["KNOWLEDGE", "NOTE"]),
    ("分析我的学情；银行家算法，怎么判断安全状态？", ["LEARNING", "KNOWLEDGE"]),
])
def test_comma_topic_keeps_every_compound_step(question: str, agents: list[str]) -> None:
    """A comma before 怎么/如何 must not drop another expert from the local plan."""
    config = settings(LLM_ENABLED=False, KNOWLEDGE_WEB_FALLBACK_ENABLED=True,
                      RAG_DATA=ROOT / "knowledge/reviewed-knowledge-lectures-20261202.json")
    model, sent = model_stub(config)
    with TestClient(create_app(config, model=model)) as client:
        plans = [
            client.post("/internal/rag/conversation/plan", headers=AUTH,
                        json={**payload(config, text), "taskType": "CHAT"}).json()
            for text in (question, question.replace("，", ""))
        ]
    assert not sent
    for plan in plans:
        assert plan["action"] == "MULTI_AGENT"
        assert sorted(step["agent"] for step in plan["steps"]) == sorted(agents)


@pytest.mark.parametrize("entry", ["sync", "single", "compound"])
@pytest.mark.parametrize("no_web", [False, True])
def test_local_question_keeps_web_projection_private(
    entry: str, no_web: bool, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pin the pre-fix projection input and SDK request for a turn with private context."""
    config = settings(KNOWLEDGE_WEB_FALLBACK_ENABLED=True)
    model, sent = model_stub(config, native_message(NASA_URL, AURORA_ANSWER))
    candidates: list[PublicQuestion] = []

    def record(question: PublicQuestion, *, corpus: Corpus | None = None) -> PublicQuestion | None:
        candidates.append(question)
        return project_web_question(question, corpus=corpus)

    monkeypatch.setattr("core.model.project_web_question", record)
    prefix = "分析我的学情，" if entry == "compound" else ""
    question = prefix + "我的手机尾号是1234；" + AURORA
    if no_web:
        question += "；不要联网"
    with TestClient(create_app(config, model=model)) as client:
        _entry_result(client, payload(config, question), entry)
    if no_web:
        assert candidates == [] and not any(call.get("tools") for call in sent)
    else:
        assert candidates == [PublicQuestion(AURORA, "knowledge")]
        assert len(sent) == 1
        assert json.loads(sent[0]["messages"][1]["content"]) == {"input": PUBLIC_INPUTS[AURORA]}
        assert "1234" not in json.dumps(sent[0], ensure_ascii=False)


@pytest.mark.parametrize("question,url,answer,entry", [
    (TCP, RFC_URL, "例子：客户端先发 SYN(seq=100)，服务端回 SYN+ACK(ack=101)，客户端最后发 ACK。", "KNOWLEDGE_QA"),
    (TCP, RFC_URL, "例子：客户端先发 SYN(seq=100)，服务端回 SYN+ACK(ack=101)，客户端最后发 ACK。", "CHAT"),
    (LLM, PAPER_URL, "例子：给定“太阳从东方”，先预测“升”，接着用“太阳从东方升”继续预测“起”。", "stream"),
    (DNS_QUESTION, DNS_RFC_URL, "假设查询 `www.example.com`。递归服务器代客户端查询，迭代中的上级服务器返回转介。", "stream"),
    (DNS_QUESTION, DNS_RFC_INFO_URL, "假设查询 `www.example.com`。递归服务器代客户端查询，迭代中的上级服务器返回转介。", "stream"),
    (AURORA, NASA_URL, AURORA_ANSWER, "CHAT"),
    (AURORA, NASA_URL, AURORA_ANSWER, "stream"),
    (ADMISSION, ADMISSION_URL, ADMISSION_ANSWER, "KNOWLEDGE_QA"),
])
def test_reported_questions_search_when_old_corpus_lacks_the_topic(question, url, answer, entry):
    """Answer using one completed search and a matching original source."""
    config = settings()
    model, sent = model_stub(config, native_message(url, answer))
    request = payload(config, question)
    with TestClient(create_app(config, model=model)) as client:
        if entry == "stream":
            request["taskType"] = "CHAT"
            plan = client.post("/internal/rag/conversation/plan", headers=AUTH, json=request).json()
            assert plan["action"] == "KNOWLEDGE_QA" and plan["modelCallsUsed"] == 0
            request["preparedPlan"] = plan
            response = client.post("/internal/rag/conversation/stream", headers=AUTH, json=request)
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            result = events[-1]["response"]["result"]
            assert "".join(event["text"] for event in events if event["type"] == "delta") == result["answer"]
        else:
            request["taskType"] = entry
            result = client.post("/internal/rag/chat", headers=AUTH, json=request).json()["result"]
    assert result["outcome"] == "COMPLETED" and result["explanationMode"] == "fallback"
    assert result["answer"] == WEB_LABEL + "\n\n" + answer
    expected_url = DNS_RFC_URL.partition("#")[0] if url == DNS_RFC_URL else url
    assert all(JAVA_HTTPS_URI.fullmatch(ref["url"]) for ref in result["references"])
    assert [reference["url"] for reference in result["references"]] == [expected_url]
    assert result["references"][0]["title"].endswith("联网来源】原始文件")
    assert "citationSupport" not in result
    assert len(sent) == model.budget.calls == 1
    assert sent[0]["tools"] == [{"type": "deepseek_web_search"}]
    assert sent[0]["thinking"] == {"type": "disabled"}
    assert not sent[0]["stream"] and "response_format" not in sent[0]
    assert len(sent[0]["messages"]) == 2
    assert json.loads(sent[0]["messages"][1]["content"]) == {"input": PUBLIC_INPUTS[question]}


def test_knowledge_web_prompt_limits_search_and_answer_to_original_sources() -> None:
    """Check the ordinary knowledge rules in the system message sent to the SDK."""
    config = settings()
    model, sent = model_stub(config, native_message(NASA_URL, AURORA_ANSWER))
    with TestClient(create_app(config, model=model)) as client:
        result = _entry_result(client, payload(config, AURORA), "sync")

    assert result["outcome"] == "COMPLETED"
    assert len(sent) == model.budget.calls == 1
    system = sent[0]["messages"][0]
    assert system["role"] == "system"
    instruction = system["content"]
    assert "仅适用于提供了原始出处检索范围的普通知识补查" in instruction
    assert "搜索语句以带范围内 `site:` 条件为主" in instruction
    assert "可另加一条不带 `site:` 的主题搜索" in instruction
    assert "每条搜索语句都带" not in instruction
    assert "从本轮给出的范围中选择与主题学科相关的站点" in instruction
    assert "正文每句只依据并引用本轮搜索实际返回的范围内结果" in instruction
    assert "范围外结果（如科普、百科、问答、博客、云厂商社区、网盘）不引用，也不作为正文依据" in instruction
    assert "范围内结果覆盖不到的内容不写" in instruction
    assert "范围内没有可用结果时，只用一句话说明未找到原始出处" in instruction
    assert "site:science.nasa.gov" in instruction.partition("本轮可引用的原始出处检索范围：")[2]


def test_neural_network_search_guides_provider_to_cite_an_eligible_course():
    config = settings()
    question = "请用具体例子讲解：神经网络"
    mit = "https://ocw.mit.edu/courses/6-7960-deep-learning-fall-2024/resources/mit6_7960_f24_lec2_pdf/"
    unapproved = "https://cloud.kepuchina.cn/newSearch/imgText"
    answer = "神经元先计算输入的加权和。例子：假设输入是 2 和 3，权重分别是 1 和 2，加权和为 8，再经过激活函数得到输出。"

    def select_source(body: dict) -> dict:
        # The failing response returned a course in search results but cited
        # another site. Both fixtures keep the same answer and search hits.
        selected = mit if "site:ocw.mit.edu/courses/" in body["messages"][0]["content"] else unapproved
        message = native_message(selected, answer)
        hits = message["server_tool_calls"][0]["calls"][0]["sources"]
        hits.append({"type": "url", "url": mit if selected == unapproved else unapproved,
                     "title": "另一项检索结果", "snippet": answer})
        return message

    model, sent = model_stub(config, select_source)
    request = payload(config, question) | {"taskType": "CHAT"}
    with TestClient(create_app(config, model=model)) as client:
        plan = client.post("/internal/rag/conversation/plan", headers=AUTH, json=request).json()
        response = client.post("/internal/rag/conversation/stream", headers=AUTH, json=request | {"preparedPlan": plan})
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    result = events[-1]["response"]["result"]
    assert result["outcome"] == "COMPLETED" and result["answer"] == WEB_LABEL + "\n\n" + answer
    assert [ref["url"] for ref in result["references"]] == [mit]
    assert len(sent) == 1
    assert json.loads(sent[0]["messages"][1]["content"]) == {"input": "请用具体例子讲解：神经网络。"}


@pytest.mark.parametrize("parameters", [
    "?ns-enrollment-id=learn.ai-technical-concepts&ns-enrollment-type=learningpath&pivots=video#1",
    "?tabs=github-codespaces#clean-up-resources#1",
    "?WT.mc_id=studentamb_601892&trk=public_post_comment-text&ns-enrollment-type=learningpath"
    "&ns-enrollment-id=learn.ai-technical-concepts&pivots=video#1",
    "#1",
])
def test_rag_online_answer_preserves_example_and_normalizes_official_lesson(parameters):
    config = settings()
    query = "请用具体例子讲解：RAG"
    canonical = "https://learn.microsoft.com/zh-hk/training/modules/rag-fundamentals/2-understand-rag"
    answer = ("RAG 先检索相关资料，再根据检索结果生成回答。\n\n"
              "例子：假设员工手册规定出租车报销上限是 50 元。收到提问后，系统先找到这一条规定，再据此回答 50 元。")
    if parameters == "#1":
        footer = "\n\n**参考资料**：\n微软官方课程\n"
        # Native citation offsets still refer to the unmodified answer.
    else:
        footer = ""
    message = native_message(canonical + parameters, answer + footer, snippet=answer)
    model, sent = model_stub(config, message)
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, query)).json()["result"]
    assert result["outcome"] == "COMPLETED"
    assert result["answer"] == WEB_LABEL + "\n\n" + answer
    assert [ref["url"] for ref in result["references"]] == [canonical]
    assert len(sent) == 1
    assert json.loads(sent[0]["messages"][1]["content"]) == {"input": "请用具体例子讲解：RAG。"}


def test_rag_search_guides_provider_to_cite_the_official_lesson():
    config = settings()
    query = "请用具体例子讲解：RAG"
    official = "https://learn.microsoft.com/en-us/training/modules/rag-fundamentals/2-understand-rag"
    third_party = "https://cloud.kepuchina.cn/h5/detail?id=7523236820990906368"
    answer = ("RAG 先检索资料，再让模型根据找到的内容回答。\n\n"
              "例子：假设报销手册写着“单次上限 50 元”，系统先找出这条规定，再回答上限是 50 元。")

    def select_source(body: dict) -> dict:
        # In the production replay, the provider found Microsoft documents but cited only other pages.
        selected = official if "site:learn.microsoft.com/en-us/training/modules/rag-fundamentals/2-understand-rag" in (
            body["messages"][0]["content"]
        ) else third_party
        message = native_message(selected, answer)
        message["server_tool_calls"][0]["calls"][0]["sources"].append({
            "type": "url", "url": official if selected == third_party else third_party,
            "title": "另一项检索结果", "snippet": answer,
        })
        return message

    model, sent = model_stub(config, select_source)
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, query)).json()["result"]
    assert result["outcome"] == "COMPLETED", result.get("notice")
    assert result["answer"] == WEB_LABEL + "\n\n" + answer
    assert [ref["url"] for ref in result["references"]] == [official]
    assert len(sent) == 1


@pytest.mark.parametrize("entry", ["sync", "stream"])
def test_thread_and_process_comparison_searches_when_local_answer_only_covers_threads(entry):
    config = settings()
    query = "讲解一下线程与进程的区别"
    local = "课程把线程视为虚拟处理器。线程切换需要保存当前执行状态，选择可运行线程，再恢复其状态。"
    local_message = {"role": "assistant", "content": json.dumps({
        "answer": local, "sourceIds": ["real-knowledge-ce8032c29f01#0"], "missingCoverage": True,
    })}
    sources = [
        "https://pages.cs.wisc.edu/~remzi/OSTEP/threads-intro.pdf",
        "https://learn.microsoft.com/zh-cn/windows/win32/com/processes--threads--and-apartments",
        "https://docs.oracle.com/javase/tutorial/essential/concurrency/procthread.html",
        "https://docs.oracle.com/cd/E36784_01/html/E36868/mtintro-95600.html",
    ]
    online = "不同进程有各自的虚拟地址空间。同一进程的线程共享该地址空间，但各自有程序计数器、寄存器和栈。"
    message = native_message(sources[0], online)
    for url in sources[1:]:
        extra = native_message(url, online)
        message["annotations"].extend(extra["annotations"])
        message["server_tool_calls"][0]["calls"][0]["sources"].extend(
            extra["server_tool_calls"][0]["calls"][0]["sources"]
        )
    model, sent = model_stub(config, local_message, message)
    request = payload(config, query)
    with TestClient(create_app(config, model=model)) as client:
        if entry == "stream":
            request["taskType"] = "CHAT"
            plan = client.post("/internal/rag/conversation/plan", headers=AUTH, json=request).json()
            response = client.post("/internal/rag/conversation/stream", headers=AUTH,
                                   json=request | {"preparedPlan": plan})
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            result = events[-1]["response"]["result"]
        else:
            result = client.post("/internal/rag/chat", headers=AUTH, json=request).json()["result"]
    assert online in result["answer"], result.get("notice")
    assert local in result["answer"]
    assert [ref["url"] for ref in result["references"] if ref["version"] == "live-web"] == sources[:3]
    assert len(sent) == 2
    assert json.loads(sent[-1]["messages"][1]["content"]) == {"input": "请讲解：线程与进程的区别。"}


def test_microsoft_document_with_unknown_query_still_fails_source_validation():
    config = settings()
    page = "https://learn.microsoft.com/zh-hk/training/modules/rag-fundamentals/2-understand-rag"
    url = page + "?tabs=github-codespaces&redirect=https%3A%2F%2Fexample.com"
    model, sent = model_stub(config, native_message(url, "RAG 先检索资料再生成回答。"))
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, "RAG 是什么？")).json()["result"]
    assert result["outcome"] == "UNSUPPORTED" and not result["references"]
    assert len(sent) == 1


@pytest.mark.parametrize("url,actual,response_text", [
    ("https://www.408os.cn/analysis", None, "考情统计内容。"),
    ("https://github.com/arbitrary/copied-results/blob/main/article.md", None, "第三方资料。"),
    (RFC_URL, PAPER_URL, "实际搜索未返回所引页面。"),
    (RFC_URL, None, "可读 https://www.408os.cn/analysis。"),
    (DNS_RFC_URL, None, "跳转 `https://www.example.com`。"),
    (DNS_RFC_URL, None, "跳转 `www.example.com/dns`。"),
    (DNS_RFC_URL, None, "跳转 [示例](www.example.com)。"),
    (DNS_RFC_URL, None, "参考 `www.example.com.third-party.invalid`。"),
    (DNS_RFC_URL, None, "参考 `www.408os.cn`。"),
    ("https://www.rfc-editor.org/info/rfc1034/other", None, "不是官方发布页路径。"),
    ("https://www.rfc-editor.org/info/rfc1034/?url=malicious", None, "带查询参数的链接。"),
    ("https://learn.microsoft.com/zh-tw/archive/blogs/willy-peter_schaub/index", None, "归档个人博客。"),
    ("https://learn.microsoft.com/archive/blogs/dotnet/", None, "归档博客。"),
    ("https://learn.microsoft.com/en-us/answers/questions/1459265/how-to-access-saved-collections-in-microsoft-learn",
     None, "社区问答。"),
    ("https://learn.microsoft.com/community/", None, "社区创作。"),
    ("https://learn.microsoft.com/users/example", None, "个人资料。"),
    ("https://developer.mozilla.org/en-US/blog/new-community-page/", None, "MDN 博文。"),
    ("https://developer.mozilla.org/en-US/community", None, "MDN 社区。"),
    ("https://science.nasa.gov/blog/curiosity-blog-sols-4913-4915/", None, "任务博文。"),
    ("https://science.nasa.gov/blogs/notes-from-the-field/", None, "现场博客归档。"),
    ("https://science.nasa.gov/science-blogs/", None, "NASA 博客目录。"),
    ("https://spaceplace.nasa.gov/art-challenge/en/", None, "读者投稿专区。"),
    ("https://www.noaa.gov/office-education/outreach-communication/eppmsi-and-hollings-scholar-blog/"
     "eppmsi-and-hollings-scholar-blog-day-in-life", None, "学生博文。"),
    ("https://www.noaa.gov/office-education/hollings-scholarship/eppmsi-and-hollings-scholar-blog-2024-intern-posts",
     None, "学生博客年刊。"),
    ("https://www.noaa.gov/office-education/hollings-scholarship/stories/"
     "guest-post-how-my-internship-in-department-of-commerce-allowed-me-to-learn-about-and-gain-interest",
     None, "具名客座稿。"),
])
def test_untrusted_or_unmatched_web_sources_are_never_published(url, actual, response_text):
    config = settings()
    model, sent = model_stub(config, native_message(url, response_text, actual_url=actual))
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, TCP)).json()["result"]
    assert result["outcome"] == "UNSUPPORTED" and result["answer"] == NO_COVERAGE
    assert "联网解答未能完成" in result["notice"]
    assert result["references"] == [] and len(sent) == 1


@pytest.mark.parametrize("url", [
    "https://learn.microsoft.com/zh-tw/archive",
    "https://learn.microsoft.com/EN-us//ArChIvE/blogs/example",
    "https://learn.microsoft.com/archive/",
    "https://learn.microsoft.com/en/answers/questions/42",
])
def test_primary_source_label_excludes_learn_non_document_paths(url: str) -> None:
    """Match the path segment even without a trailing slash or with alternate case."""
    assert knowledge_source_label(url) is None


@pytest.mark.parametrize("url", [
    "https://www.cs.cmu.edu/~410-f16/lectures/L14_Deadlock.pdf",
    "https://www.cs.cmu.edu/~15213/lectures/fixture.pdf",
    "https://www.cs.cmu.edu/~15-213/lectures/fixture.pdf",
    CORNELL_COURSE_URL,
    "https://www.cs.cornell.edu/courses/cs414/1999fa/HW3-soln.htm",
    "https://cims.nyu.edu/~gottlieb/courses/2000s/2009-10-fall/os2250/class-notes.htm",
    "https://lass.cs.umass.edu/~shenoy/courses/fall12/lectures/Lec11.pdf",
    "https://www.cs.colostate.edu/~cs370/Spring24/lectures/CS370-L18-Deadlocks-PartC.pdf",
    "https://math.pku.edu.cn/teachers/sunm/ds2017/slides/lecture6.pdf",
    "https://math.pku.edu.cn/teachers/qiuzy/ds/slides/ds_5.pdf",
    "https://www.CS.Cornell.edu/courses/cs4410/fixture.pdf",
])
def test_university_course_urls_are_primary_sources(url: str) -> None:
    """Qualifying course paths pass both the shared host policy and the source classifier."""
    assert knowledge_source_label(url) == "高校课程资料"
    ReferenceSourcePolicy().validate_url(url)


@pytest.mark.parametrize("url", [
    CORNELL_TA_URL,
    "https://www.cs.cornell.edu/courses-old/cs4410/fixture.pdf",
    "https://www.cs.cornell.edu/Courses/cs4410/fixture.pdf",
    "https://sub.www.cs.cornell.edu/courses/cs4410/fixture.pdf",
    "https://www.cs.cmu.edu/~bryant/",
    "https://www.cs.cmu.edu/~410-f16-notes/fixture.pdf",
    "https://cims.nyu.edu/~gottlieb/notes/fixture.htm",
    "https://lass.cs.umass.edu/~shenoy/courses-old/fixture.pdf",
    "https://www.cs.colostate.edu/~cs370user/lectures/fixture.pdf",
    "https://www.math.pku.edu.cn/teachers/x/ds/notes/fixture.pdf",
    "https://www.math.pku.edu.cn/teachers/x/ds/slides-old/fixture.pdf",
    "https://box.nju.edu.cn/fixture.pdf",
    "https://www.tup.tsinghua.edu.cn/fixture.pdf",
    "https://blog.csdn.net/example/article/details/123",
    "http://www.cs.cornell.edu/courses/cs4410/fixture.pdf",
    "https://www.cs.cornell.edu:443/courses/cs4410/fixture.pdf",
    "https://www.cs.cornell.edu:8443/courses/cs4410/fixture.pdf",
    "https://www.cs.cornell.edu/courses/../private/fixture.pdf",
    "https://www.cs.cornell.edu/courses/%2e%2e/private/fixture.pdf",
])
def test_university_course_policy_rejects_other_paths_and_urls(url: str) -> None:
    """The course policy is limited to approved origins and complete path segments."""
    assert knowledge_source_label(url) is None


def test_university_course_citation_is_retained_with_source_label() -> None:
    """A cited Cornell course source from the completed native search is retained."""
    question = PublicQuestion("请讲解：银行家算法；安全状态。", "knowledge")
    message = native_message(CORNELL_COURSE_URL, "安全状态存在可行的完成顺序。")
    answer = verified_web_answer(message, ReferenceSourcePolicy(), question)
    assert answer.answer == message["content"]
    assert [(ref.url, ref.title) for ref in answer.references] == [
        (CORNELL_COURSE_URL, "【高校课程资料 · 联网来源】原始文件"),
    ]


@pytest.mark.parametrize(("url", "actual_url", "canonical", "label", "content"), [
    pytest.param(
        "https://www.cs.colostate.edu/%7Ecs370/Spring24/lectures/CS370-L20-MemoryManagement-PartB-Spring24-Pouchet.pdf#1#1#1",
        None,
        "https://www.cs.colostate.edu/~cs370/Spring24/lectures/CS370-L20-MemoryManagement-PartB-Spring24-Pouchet.pdf",
        "高校课程资料", "页表用于将虚拟页映射到物理页框。", id="colostate-encoded-tilde",
    ),
    pytest.param(
        "https://www.ocw.mit.edu/courses/18-200-principles-of-discrete-applied-mathematics-spring-2024/"
        "resources/18200-lecture-17/",
        None,
        "https://ocw.mit.edu/courses/18-200-principles-of-discrete-applied-mathematics-spring-2024/"
        "resources/18200-lecture-17/",
        "MIT 原始课程", "树是无环连通图。", id="mit-ocw-alias",
    ),
    pytest.param(
        "https://www.cs.cmu.edu/~15110-n15/lectures/unit07-2-Compression-handout.pdf",
        None,
        "https://www.cs.cmu.edu/~15110-n15/lectures/unit07-2-Compression-handout.pdf",
        "高校课程资料", "数据压缩可以减少表示数据所需的位数。", id="cmu-summer-term",
    ),
    pytest.param(
        "https://math.pku.edu.cn/teachers/qiuzy/ds_python/courseware/DS5-tree-3.pdf",
        "https://www.math.pku.edu.cn/teachers/qiuzy/ds_python/courseware/DS5-tree-3.pdf",
        "https://math.pku.edu.cn/teachers/qiuzy/ds_python/courseware/DS5-tree-3.pdf",
        "高校课程资料", "线索二叉树利用空链记录遍历顺序。", id="pku-courseware",
    ),
])
def test_known_course_sources_survive_web_evidence_checks(
    url: str, actual_url: str | None, canonical: str, label: str, content: str,
) -> None:
    """Publish an eligible course citation using its canonical URL."""
    message = native_message(url, content, actual_url=actual_url)
    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion("请讲解这个概念。", "knowledge"))

    assert answer.answer == content and answer.partial is False
    assert [(ref.url, ref.title) for ref in answer.references] == [(canonical, f"【{label} · 联网来源】原始文件")]


def test_web_answer_discards_an_untitled_trailing_link_list() -> None:
    """Keep the cited explanation and drop the standalone Markdown reference list."""
    url = "https://pages.cs.wisc.edu/~remzi/OSTEP/Chinese/19.pdf"
    content = "用地址空间标识符（ASID）区分不同进程的条目。"
    message = native_message(url, content)
    message["content"] += f"\n\n1. [第19章 分页：快速地址转换（TLB）]({url})\n2. [另一份资料]({CORNELL_COURSE_URL})"

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion("TLB 如何区分进程？", "knowledge"))

    assert answer.answer == content and answer.partial is False
    assert [ref.url for ref in answer.references] == [url]


def test_web_answer_discards_a_single_line_reference_footer() -> None:
    """Replay a final labeled list containing both in-range and out-of-range links."""
    content = "线索二叉树利用空链指针记录遍历的前驱或后继。"
    course = PKU_COURSE_URL + "#2#2#2"
    message = native_message(course, content)
    message["content"] += (
        "\n\n参考出处：[线索二叉树的概念与存储结构（科普中国）]"
        "(https://cloud.kepuchina.cn/h5/detail?id=6974124367638171648#1)；"
        f"[线索二叉树的结点标志与中序线索化（北京大学数学学院课件）]({course})；"
        "[南京大学课件](https://box.nju.edu.cn/fixture.pdf)"
    )

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion("什么是线索二叉树？", "knowledge"))

    assert answer.answer == content and answer.partial is False
    assert [ref.url for ref in answer.references] == [PKU_COURSE_URL.replace("www.math.", "math.", 1)]


def test_web_answer_discards_a_reference_label_above_a_bulleted_list() -> None:
    """Replay the TLB answer whose reference label occupies its own line."""
    url = "https://pages.cs.wisc.edu/~remzi/OSTEP/Chinese/19.pdf"
    content = "操作系统处理快表未命中后，更新快表，然后重试该指令。"
    message = native_message(url, content)
    message["content"] += (
        f"\n\n参考出处：\n- [OSTEP 中文版第19章：分页：快速地址转换（TLB）]({url})"
        "\n- [OSTEP 英文讲义：Virtualizing Memory: Faster with TLBs]"
        "(https://pages.cs.wisc.edu/~remzi/OSTEP/vm-tlbs.pdf)"
    )

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion("什么是快表？", "knowledge"))

    assert answer.answer == content and answer.partial is False
    assert [ref.url for ref in answer.references] == [url]


@pytest.mark.parametrize("label", [
    pytest.param("**参考出处**：", id="bold-label"),
    pytest.param("**出处:**\n", id="bold-label-including-colon"),
    pytest.param("### **来源**\r\n", id="heading-without-colon"),
    pytest.param("", id="no-label"),
])
def test_reference_footer_combines_label_styles_and_link_separators(label: str) -> None:
    """Accept optional Markdown labels with mixed list markers and separators."""
    message = native_message(NASA_URL, AURORA_ANSWER)
    message["content"] += f"\n\n{label}1. [原始资料]({NASA_URL})；[相关资料]({RFC_URL})\n* [其他资料]({DNS_RFC_URL})"

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))

    assert answer.answer == AURORA_ANSWER
    assert [ref.url for ref in answer.references] == [NASA_URL]


@pytest.mark.parametrize("label", ["参考资料", "参考文献", "参考来源", "资料来源", "引用来源", "参考出处", "出处", "来源"])
def test_single_line_reference_footer_accepts_documented_labels_and_separators(label: str) -> None:
    """Accept the documented labels, ASCII colon and all list separators."""
    message = native_message(NASA_URL, AURORA_ANSWER)
    link = f"[原始资料]({NASA_URL})"
    links = f"{link}；{link}; {link}、{link}，{link},{link}。{link}"
    message["content"] += f"\n\n{label}: {links}。"

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))

    assert answer.answer == AURORA_ANSWER
    assert [ref.url for ref in answer.references] == [NASA_URL]


@pytest.mark.parametrize(("path", "fragment"), [
    pytest.param("/afs/cs/academic/class/15213-f22/www/activities/vm-details-soln.pdf", "#1#1#1", id="cs"),
    pytest.param("/afs/cs.cmu.edu/academic/class/15213-s23/www/lectures/17-vm-details.pdf", "#1#2#1", id="cs-cmu-edu"),
])
def test_cmu_afs_course_citation_is_retained(path: str, fragment: str) -> None:
    """Replay CMU's AFS course sources and retain their canonical HTTPS URLs."""
    content = "快表缓存近期使用的虚拟页到物理页框的映射。"
    message = native_message(f"http://www.cs.cmu.edu{path}{fragment}", content)

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion("什么是快表？", "knowledge"))

    assert answer.answer == content and answer.partial is False
    assert [(ref.url, ref.title) for ref in answer.references] == [
        (f"https://www.cs.cmu.edu{path}", "【高校课程资料 · 联网来源】原始文件"),
    ]


def test_knowledge_url_decodes_unreserved_path_characters_after_host_normalization() -> None:
    """Match an encoded HTTP search result to a canonical HTTPS citation."""
    url = "https://ocw.mit.edu/courses/Az0-._~.pdf"
    actual_url = "http://www.ocw.mit.edu/%63%6F%75%72%73%65%73/%41%7a%30%2d%2e%5f%7e.pdf"
    message = native_message(url, "树是无环连通图。", actual_url=actual_url)

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion("什么是树？", "knowledge"))

    assert [ref.url for ref in answer.references] == [url]


def test_cmu_course_accepts_an_m_summer_term() -> None:
    """Recognize the other documented summer suffix as a course directory."""
    url = "https://www.cs.cmu.edu/~15110-m15/lectures/fixture.pdf"
    message = native_message(url, "数据压缩可以减少表示数据所需的位数。")
    question = PublicQuestion("什么是数据压缩？", "knowledge")

    answer = verified_web_answer(message, ReferenceSourcePolicy(), question)

    assert [ref.url for ref in answer.references] == [url]


@pytest.mark.parametrize("url", [
    pytest.param("https://www.cs.colostate.edu/~cs370%2FLectures/fixture.pdf", id="encoded-slash"),
    pytest.param("https://www.cs.colostate.edu/~cs370/lectures/fixture%28v2%29.pdf", id="encoded-parentheses"),
    pytest.param("https://www.cs.colostate.edu/~cs370/%2E%2E/private/fixture.pdf", id="encoded-dot-dot"),
    pytest.param("https://www.cs.colostate.edu/~cs370/%2E/lectures/fixture.pdf", id="encoded-dot"),
    pytest.param("https://www.cs.cmu.edu/~15110-x15/lectures/fixture.pdf", id="unknown-term"),
    pytest.param("https://www.cs.cmu.edu/afs/cs/project/fixture.pdf", id="cmu-afs-project"),
    pytest.param("https://www.cs.cmu.edu/afs/cs/academic/class/15213/www/fixture.pdf", id="cmu-afs-no-term"),
    pytest.param("https://www.cs.cmu.edu/afs/cs/academic/class/15213-f22/private/fixture.pdf", id="cmu-afs-private"),
    pytest.param("https://www.cs.cmu.edu/afs/cs/academic/class/5213-f22/www/fixture.pdf", id="cmu-afs-short-course"),
    pytest.param("https://math.pku.edu.cn/teachers/a/b/notes/fixture.pdf", id="non-courseware-path"),
    pytest.param("https://www.ocw.mit.edu:443/courses/fixture.pdf", id="alias-with-port"),
    pytest.param("https://reader@www.ocw.mit.edu/courses/fixture.pdf", id="alias-with-userinfo"),
])
def test_knowledge_url_normalization_retains_source_restrictions(url: str) -> None:
    """Reject encoded separators, traversal and ineligible authorities or paths."""
    message = native_message(url, "页表用于将虚拟页映射到物理页框。")
    with pytest.raises(InvalidModelOutput, match="^web_citation_not_supported$"):
        verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion("什么是页表？", "knowledge"))


def test_web_answer_discards_plain_and_bulleted_reference_links() -> None:
    """Recognize a final link paragraph with optional markers and CRLF breaks."""
    message = native_message(NASA_URL, AURORA_ANSWER)
    message["content"] += (
        f"\r\n \t\r\n[原始资料]({NASA_URL})\r\n - [另一个来源]({RFC_URL}) \r\n"
        "\t* [带括号的地址](http://example.org/entry_(one))\t\r\n"
    )

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))

    assert answer.answer == AURORA_ANSWER
    assert [ref.url for ref in answer.references] == [NASA_URL]


@pytest.mark.parametrize("content", [
    pytest.param(f"极光的颜色参见[原始资料]({NASA_URL})。发光气体决定颜色。", id="inline-link"),
    pytest.param(f"{AURORA_ANSWER}\n\n- [原始资料]({NASA_URL})\n\n氮也能发光。", id="prose-after-list"),
    pytest.param(f"{AURORA_ANSWER}\n\n- [原始资料]({NASA_URL}) 还要看高度。", id="prose-on-link-line"),
    pytest.param(f"{AURORA_ANSWER}\n- [原始资料]({NASA_URL})", id="no-paragraph-break"),
    pytest.param(f"{AURORA_ANSWER}\n\n参考资料：[原始资料]({NASA_URL})；还要看高度。", id="prose-in-labeled-list"),
    pytest.param(f"{AURORA_ANSWER}\n\n参考出处：[原始资料]({NASA_URL})\n\n氮也能发光。", id="prose-after-labeled-list"),
    pytest.param(f"{AURORA_ANSWER}\n\n参考出处：补充说明\n- [原始资料]({NASA_URL})", id="prose-after-label"),
    pytest.param(
        f"{AURORA_ANSWER}\n\n参考出处：\n- [原始资料]({NASA_URL})\n- [相关资料]({RFC_URL}) 还要看高度。",
        id="prose-on-labeled-list-line",
    ),
])
def test_web_answer_rejects_markdown_links_outside_a_pure_final_paragraph(content: str) -> None:
    """Keep rejecting links that appear in prose or mingle with it."""
    message = native_message(NASA_URL, content, snippet=AURORA_ANSWER)
    with pytest.raises(InvalidModelOutput, match="^web_answer_invalid$"):
        verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))


@pytest.mark.parametrize(("question", "url", "content"), [
    (PublicQuestion(ADMISSION, "admission"), ADMISSION_URL, ADMISSION_ANSWER),
    (PublicQuestion(EXAM_QUESTION, "exam"), EXAM_URL, EXAM_ANSWER),
], ids=["admission", "exam"])
@pytest.mark.parametrize("prefix", [
    pytest.param("1. ", id="untitled"),
    pytest.param("参考出处：", id="labeled"),
    pytest.param("参考出处：\n- ", id="label-on-its-own-line"),
])
def test_official_web_answer_rejects_a_trailing_link_list(
    question: PublicQuestion, url: str, content: str, prefix: str,
) -> None:
    """Official answers still reject Markdown links even in a final reference list."""
    message = native_message(url, content)
    message["content"] += f"\n\n{prefix}[原始资料]({url})"
    with pytest.raises(InvalidModelOutput, match="^web_answer_invalid$"):
        verified_web_answer(message, ReferenceSourcePolicy(), question)


@pytest.mark.parametrize("citation_fragment", ["#2#2#2", "#page=2"])
@pytest.mark.parametrize("duplicate", [False, True])
def test_pku_course_reference_discards_fragments_and_deduplicates(citation_fragment: str, duplicate: bool) -> None:
    """Replay the invalid PDF anchor and identify references by the underlying page."""
    content = "线索二叉树利用空链指针记录遍历的前驱或后继。"
    question = PublicQuestion("什么是线索二叉树？", "knowledge")
    message = native_message(PKU_COURSE_URL + citation_fragment, content, actual_url=PKU_COURSE_URL + "#2#2#2")
    if duplicate:
        extra = native_message(PKU_COURSE_URL + "#page=3", content)
        message["annotations"] += extra["annotations"]
        message["server_tool_calls"] += extra["server_tool_calls"]

    answer = verified_web_answer(message, ReferenceSourcePolicy(), question)

    assert all(JAVA_HTTPS_URI.fullmatch(ref.url) for ref in answer.references)
    expected = "https://math.pku.edu.cn/teachers/sunm/ds2017/slides/lecture6.pdf"
    assert [ref.url for ref in answer.references] == [expected]
    assert answer.references[0].id == "web-" + hashlib.sha256(expected.encode()).hexdigest()[:20]
    assert answer.answer == content and answer.partial is False


@pytest.mark.parametrize("fragment", ["#page 2", "#<page>", "#page%z3"])
@pytest.mark.parametrize("on_search_result", [True, False])
def test_knowledge_fragment_normalization_does_not_hide_other_invalid_syntax(
    fragment: str, on_search_result: bool,
) -> None:
    """Check each provider URL before disregarding the anchor for matching."""
    url = PKU_COURSE_URL + fragment
    message = native_message(
        PKU_COURSE_URL if on_search_result else url, "线索二叉树利用空链指针记录遍历顺序。",
        actual_url=url if on_search_result else PKU_COURSE_URL,
    )
    with pytest.raises(InvalidModelOutput, match="^web_citation_not_supported$"):
        verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion("什么是线索二叉树？", "knowledge"))


@pytest.mark.parametrize(("url", "label", "title", "expected"), [
    ("https://www.math.pku.edu.cn/teachers/sunm/ds2017/slides/lecture6.pdf", "高校课程资料",
     "p = rightChild(top (s)); ", "math.pku.edu.cn · lecture6.pdf"),
    (CORNELL_COURSE_URL, "高校课程资料", "Deadlock Avoidance", "Deadlock Avoidance"),
    (CORNELL_COURSE_URL, "高校课程资料", "Safety Algorithm: Is this state safe?",
     "Safety Algorithm: Is this state safe?"),
    (CORNELL_COURSE_URL, "高校课程资料", "操作系统（第六讲）", "操作系统（第六讲）"),
    (CORNELL_COURSE_URL, "高校课程资料", "rightChild(s)", "www.cs.cornell.edu · 05-deadlocks.pdf"),
    (NASA_URL, "NASA 官方资料", "氧 2", "science.nasa.gov"),
    (NASA_URL, "NASA 官方资料", "  ", "science.nasa.gov"),
])
def test_native_search_uses_readable_reference_titles(url: str, label: str, title: str, expected: str) -> None:
    """Publish the original readable title or the source's host and filename."""
    message = native_message(url, AURORA_ANSWER)
    message["server_tool_calls"][0]["calls"][0]["sources"][0]["title"] = title
    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))
    assert answer.references[0].title == f"【{label} · 联网来源】{expected}"
    assert answer.references[0].excerpt == AURORA_ANSWER


@pytest.mark.parametrize(("ineligible", "search_url"), [
    (RFC_URL, NASA_URL),
    (CORNELL_TA_URL, CORNELL_TA_URL),
    ("https://www.408os.cn/analysis", "https://www.408os.cn/analysis"),
])
def test_knowledge_removes_only_exclusively_ineligible_statements(ineligible: str, search_url: str) -> None:
    """Use provider offsets in the original text and preserve uncited paragraphs."""
    shared = "极光的颜色取决于发光的气体。"
    remove = "未经核对的颜色解释。"
    example = "**补充说明**\n\n同一段里的  两个空格应保留。"
    content = f"  {shared} {remove}\n\n{example}\n\n**参考资料**：\n原始文件"
    message = native_message(NASA_URL, content, snippet=shared)
    shared_end = content.index(shared) + len(shared)
    message["annotations"][0]["url_citation"].update(start_index=shared_end - 2, end_index=shared_end - 1)
    extra = native_message(ineligible, content, actual_url=search_url)
    extra["annotations"][0]["url_citation"]["end_index"] = content.index(remove) + len(remove)
    message["annotations"] += extra["annotations"]
    message["server_tool_calls"] += extra["server_tool_calls"]

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))
    assert answer.answer == f"{shared}\n\n{example}"
    assert answer.partial is True
    assert [ref.url for ref in answer.references] == [NASA_URL]


@pytest.mark.parametrize(("start", "end"), [(None, None), (True, 5), (-1, 5), (5, 5), (0, 1000)])
def test_ineligible_knowledge_citation_requires_valid_offsets(start: int | None, end: int | None) -> None:
    """Reject the entire answer when removal cannot be located safely."""
    message = native_message(NASA_URL, AURORA_ANSWER)
    citation = {"url": CORNELL_TA_URL}
    if start is not None or end is not None:
        citation.update(start_index=start, end_index=end)
    message["annotations"].append({"type": "url_citation", "url_citation": citation})
    with pytest.raises(InvalidModelOutput, match="^web_citation_not_supported$"):
        verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))


@pytest.mark.parametrize("uncited", ["", "\n\n没有引用的补充内容。"])
def test_knowledge_rejects_empty_answer_or_missing_eligible_reference(uncited: str) -> None:
    """Distinguish a fully removed answer from a retained answer with zero eligible sources."""
    message = native_message(CORNELL_TA_URL, AURORA_ANSWER + uncited)
    message["annotations"][0]["url_citation"]["end_index"] = len(AURORA_ANSWER)
    reason = "web_citation_count" if uncited else "web_citation_not_supported"
    with pytest.raises(InvalidModelOutput, match=f"^{reason}$"):
        verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))


@pytest.mark.parametrize("with_offsets", [True, False])
def test_eligible_knowledge_citations_preserve_prose(with_offsets: bool) -> None:
    """Good references keep their existing count, even without native offsets."""
    content = AURORA_ANSWER + "\n\n另一个段落保留  原来的空格。"
    message = native_message(NASA_URL, content)
    if not with_offsets:
        citation = message["annotations"][0]["url_citation"]
        del citation["start_index"], citation["end_index"]
    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))
    assert answer.answer == content
    assert answer.partial is False
    assert [ref.url for ref in answer.references] == [NASA_URL]


def test_knowledge_checks_citation_coverage_beyond_the_display_limit() -> None:
    """Count the first three eligible references but check every annotation."""
    urls = [NASA_URL, RFC_URL, CORNELL_COURSE_URL, DNS_RFC_URL, CORNELL_TA_URL]
    first = AURORA_ANSWER
    fourth_supported = "有第四条合格引用支撑的内容。"
    removed = "只有不合格来源支撑的内容。"
    content = first + fourth_supported + removed
    message = native_message(urls[0], content)
    message["annotations"][0]["url_citation"]["end_index"] = len(first)
    for index, url in enumerate(urls[1:], start=1):
        extra = native_message(url, content)
        citation = extra["annotations"][0]["url_citation"]
        if index < 3:
            citation["end_index"] = len(first)
        else:
            citation["start_index"] = len(first)
            if index == 3:
                citation["end_index"] = len(first + fourth_supported)
        message["annotations"] += extra["annotations"]
        message["server_tool_calls"] += extra["server_tool_calls"]

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))
    assert answer.answer == first + fourth_supported
    assert answer.partial is True
    assert [ref.url for ref in answer.references] == urls[:3]


def test_university_course_policy_rejects_cornell_ta_citation() -> None:
    """The only sentence is removed because its citation points to a TA's personal page."""
    question = PublicQuestion("请讲解：银行家算法；安全状态。", "knowledge")
    message = native_message(CORNELL_TA_URL, "安全状态存在可行的完成顺序。")
    with pytest.raises(InvalidModelOutput, match="^web_citation_not_supported$"):
        verified_web_answer(message, ReferenceSourcePolicy(), question)


def test_university_course_search_sites_follow_active_host_policy(tmp_path: Path) -> None:
    """Search hints cover the new hosts and honor a shared allowlist override."""
    assert {
        "site:www.cs.cmu.edu",
        "site:www.cs.cornell.edu/courses",
        "site:cims.nyu.edu",
        "site:lass.cs.umass.edu",
        "site:www.cs.colostate.edu",
        "site:www.math.pku.edu.cn/teachers",
    } <= set(ReferenceSourcePolicy().knowledge_search_sites())
    policy_path = tmp_path / "reference-hosts.json"
    policy_path.write_text('{"allowedHosts":["www.cs.cornell.edu"]}', encoding="utf-8")
    assert ReferenceSourcePolicy(policy_path).knowledge_search_sites() == ("site:www.cs.cornell.edu/courses",)


def test_archive_citation_is_dropped_when_official_document_is_cited() -> None:
    """A qualifying document still supports the answer and supplies its display label."""
    archive = "https://learn.microsoft.com/zh-tw/archive/blogs/willy-peter_schaub/index"
    official = "https://learn.microsoft.com/en-us/training/modules/rag-fundamentals/"
    message = native_message(archive + "?wt.mc_id=fixture#section", "RAG 将检索结果交给生成模型。")
    official_result = native_message(official, message["content"])
    message["annotations"] += official_result["annotations"]
    message["server_tool_calls"] += official_result["server_tool_calls"]
    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion("请讲解：RAG。", "knowledge"))
    assert answer.answer == message["content"]
    assert [(ref.url, ref.title) for ref in answer.references] == [
        (official, "【微软官方文档 · 联网来源】原始文件"),
    ]


def test_missing_consent_never_opens_web_request():
    config = settings()
    model, sent = model_stub(config)
    request = payload(config, TCP)
    request["privacy"]["modelAllowed"] = False
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=request).json()["result"]
    assert result["outcome"] == "UNSUPPORTED" and not result["references"]
    assert not sent


def test_online_definition_cannot_pass_an_explicit_request_for_a_worked_example():
    config = settings()
    model, sent = model_stub(config, native_message(
        RFC_URL, "TCP三次握手用来建立连接并同步初始序号。"
    ))
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, TCP)).json()["result"]
    assert result["outcome"] == "UNSUPPORTED"
    assert "具体例子" in result["notice"]
    assert len(sent) == 1 and result["references"] == []


def test_unchecked_local_answer_uses_one_online_attempt_inside_sync_budget():
    config = settings()
    propositional = {
        "role": "assistant", "content": json.dumps({
            "answer": "TCP 默认端口为 99999。", "sourceIds": ["real-knowledge-6acf9aa564af#0"],
        }),
    }
    model, sent = model_stub(config, propositional, native_message(RFC_URL, "TCP 采用序号、确认和重传。"))
    with TestClient(create_app(config, model=model)) as client:
        request = payload(config, "TCP 如何保证可靠传输？")
        result = client.post("/internal/rag/chat", headers=AUTH, json=request).json()["result"]
    assert result["answer"].startswith(WEB_LABEL) and "99999" not in result["answer"]
    assert len(sent) == model.budget.calls == 2 and "tools" not in sent[0] and "tools" in sent[1]


def test_tcp_example_request_with_mixed_case_sends_the_public_topic():
    config = settings()
    local = "TCP向应用提供可靠且按序交付的字节流服务。"
    local_message = {"role": "assistant", "content": json.dumps({
        "answer": local, "sourceIds": ["real-knowledge-6acf9aa564af#0"],
    })}
    example = "例子：假设客户端先发100字节，接收方回确认。发送方等到超时仍没收到确认，就重传这100字节。"
    model, sent = model_stub(config, local_message, native_message(RFC_URL, example))
    with TestClient(create_app(config, model=model)) as client:
        request = payload(config, "用具体例子讲解：TCp")
        result = client.post("/internal/rag/chat", headers=AUTH, json=request).json()["result"]
    assert result["outcome"] == "COMPLETED" and local in result["answer"] and example in result["answer"]
    assert len(sent) == 2
    assert json.loads(sent[-1]["messages"][1]["content"]) == {"input": "请用具体例子讲解：TCP。"}


@pytest.mark.parametrize("entry", ["sync", "stream"])
@pytest.mark.parametrize("local_mode", ["summary", "invalid_json"])
def test_partial_tcp_coverage_accepts_a_worked_example_from_web(entry, local_mode):
    config = settings()
    local = "TCP向应用提供面向连接、可靠且按序交付的字节流服务，而不是保留应用每次发送的报文边界。"
    grounded_summary = json.dumps({
        "answer": local, "sourceIds": ["real-knowledge-6acf9aa564af#0"], "missingCoverage": False,
    })
    local_message = {"role": "assistant", "content": grounded_summary if local_mode == "summary" else "bad JSON"}
    example = "**示例：**发送方发出序号为100至199的字节。接收方收齐后回复 ACK=200，表示下一字节应从200开始。"
    model, sent = model_stub(config, local_message, native_message(RFC_URL, example))
    request = payload(config, "请用具体例子讲解：TCP")
    with TestClient(create_app(config, model=model)) as client:
        if entry == "stream":
            request["taskType"] = "CHAT"
            plan = client.post("/internal/rag/conversation/plan", headers=AUTH, json=request).json()
            request["preparedPlan"] = plan
            response = client.post("/internal/rag/conversation/stream", headers=AUTH, json=request)
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            result = events[-1]["response"]["result"]
            assert "".join(event["text"] for event in events if event["type"] == "delta") == result["answer"]
        else:
            result = client.post("/internal/rag/chat", headers=AUTH, json=request).json()["result"]
    assert len(sent) == model.budget.calls == 2
    assert "tools" not in sent[0] and sent[1]["tools"] == [{"type": "deepseek_web_search"}]
    assert json.loads(sent[1]["messages"][1]["content"]) == {"input": "请用具体例子讲解：TCP。"}
    assert result["outcome"] == "COMPLETED", result
    assert all(part in result["answer"] for part in (WEB_LABEL, local, example))
    assert len(result["references"]) == 2
    assert result["references"][0]["id"] == "real-knowledge-6acf9aa564af#0"
    assert result["references"][1]["url"] == RFC_URL


@pytest.mark.parametrize("question,url,answer", [
    (AURORA, NASA_URL, AURORA_ANSWER),
    (ADMISSION, ADMISSION_URL, ADMISSION_ANSWER),
])
def test_compound_plan_and_stream_send_only_the_approved_public_projection(question, url, answer):
    config = settings()
    model, sent = model_stub(config, native_message(url, answer))
    request = payload(config, "分析我的学情，私人材料为仅自己可见；" + question)
    request.update(taskType="CHAT", profile={"background": "个人档案不能进入搜索"})
    with TestClient(create_app(config, model=model)) as client:
        plan = client.post("/internal/rag/conversation/plan", headers=AUTH, json=request).json()
        assert plan["action"] == "MULTI_AGENT" and plan["modelCallsUsed"] == 0
        assert [step["agent"] for step in plan["steps"]] == ["LEARNING", "KNOWLEDGE"]
        plan["standaloneQuery"] += " 扩写文本不能进入搜索"
        response = client.post("/internal/rag/conversation/stream", headers=AUTH, json=request | {"preparedPlan": plan})
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        result = events[-1]["response"]["result"]
    assert WEB_LABEL in result["answer"] and answer in result["answer"]
    assert len(sent) == 1
    assert json.loads(sent[0]["messages"][1]["content"]) == {"input": PUBLIC_INPUTS[question]}
    serialized = json.dumps(sent[0], ensure_ascii=False)
    for private in ("旧轮内容不能外发", "私人材料为仅自己可见", "个人档案不能进入搜索", "扩写文本不能进入搜索"):
        assert private not in serialized


@pytest.mark.parametrize("snippet,url", [
    (ADMISSION_ANSWER.replace("2027", "2026"), ADMISSION_URL),
    (ADMISSION_ANSWER.replace("085404", "085405"), ADMISSION_URL),
    (ADMISSION_ANSWER.replace("27人", "25人"), ADMISSION_URL),
    ("南京大学2025年085404招生人数为27人。2027年专业目录暂未发布。", ADMISSION_URL),
    (ADMISSION_ANSWER, "https://yzbm.tsinghua.edu.cn/fixture.htm"),
])
def test_admissions_evidence_must_support_the_school_year_major_and_number(snippet, url):
    config = settings()
    model, sent = model_stub(config, native_message(url, ADMISSION_ANSWER, snippet=snippet))
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, ADMISSION)).json()["result"]
    assert result["outcome"] == "UNSUPPORTED"
    assert result["fallbackReason"] == "EVIDENCE_MISMATCH"
    assert "27人" not in result["answer"] and not result["references"]
    assert len(sent) == 1


@pytest.mark.parametrize("question,claim,snippet,url", [
    (ADMISSION, ADMISSION_ANSWER.replace("27人", "30人"),
     "南京大学2027年085404招生人数为27人，录取人数为30人。", ADMISSION_URL),
    (ADMISSION, ADMISSION_ANSWER, "南京大学2027年085404统考招生人数为27人。", ADMISSION_URL),
    (ADMISSION, ADMISSION_ANSWER.replace("27人", "2027人"), ADMISSION_ANSWER, ADMISSION_URL),
    (ADMISSION, "南京大学2027年085404招生人数为27人且无需参加初试。", ADMISSION_ANSWER, ADMISSION_URL),
    (ADMISSION, ADMISSION_ANSWER, "网传南京大学2027年085404招生人数为27人，实际暂无公布。", ADMISSION_URL),
    (ADMISSION, ADMISSION_ANSWER, "南京大学2027年085404招生人数为27人，不含推免。", ADMISSION_URL),
    (ADMISSION, ADMISSION_ANSWER, "南京大学2027年085404招生人数为27人；不含推免。", ADMISSION_URL),
    (ADMISSION, ADMISSION_ANSWER, "南京大学2027年085404招生人数为27人。不含推免。", ADMISSION_URL),
    (ADMISSION, ADMISSION_ANSWER, "南京大学2027年085404招生人数为27人，以上人数仅作示例。", ADMISSION_URL),
    ("2027年408报名人数是多少？", "2027年全国硕士研究生招生考试报名人数为55万人。",
     "2027年全国硕士研究生招生考试报名人数为55万人。", "https://www.neea.edu.cn/fixture"),
    ("2027年408报名人数是多少？", "2027年408报名人数为32万人。",
     "2027年408参考人数为32万人。", "https://www.neea.edu.cn/fixture"),
    ("2027年408报名人数是多少？", "2027年408报名人数为1408人。",
     "2027年报名人数为1408人。", "https://www.neea.edu.cn/fixture"),
    ("2027年408报名人数是多少？", "2027年408报名人数为408人。",
     "2027年408报名人数为520人。", "https://www.neea.edu.cn/fixture"),
])
def test_official_web_numbers_must_match_the_requested_metric_and_scope(question, claim, snippet, url):
    config = settings()
    model, sent = model_stub(config, native_message(url, claim, snippet=snippet))
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, question)).json()["result"]
    assert len(sent) == 1
    assert result["outcome"] == "UNSUPPORTED" and not result["references"]


def test_official_numeric_reply_can_publish_when_metric_and_scope_match():
    config = settings()
    answer = "2027年408报名人数为32万人。"
    model, sent = model_stub(config, native_message("https://www.neea.edu.cn/fixture", answer))
    with TestClient(create_app(config, model=model)) as client:
        request = payload(config, "2027年408报名人数是多少？")
        result = client.post("/internal/rag/chat", headers=AUTH, json=request).json()["result"]
    assert len(sent) == 1 and result["outcome"] == "COMPLETED"
    assert result["answer"] == WEB_LABEL + "\n\n" + answer


@pytest.mark.parametrize(("query", "url", "content"), [
    (ADMISSION, ADMISSION_URL, ADMISSION_ANSWER),
    (EXAM_QUESTION, EXAM_URL, EXAM_ANSWER),
])
@pytest.mark.parametrize("suffix", ["#section%20one", "<draft>", "#2#2#2", "#section%gg"])
def test_official_web_references_keep_only_java_uri_compatible_urls(
    query: str, url: str, content: str, suffix: str,
) -> None:
    """Preserve valid official anchors and reject invalid URLs via the citation-count rule."""
    candidate = public_subquestion(query)
    assert candidate is not None
    question = project_web_question(candidate)
    assert question is not None
    reference_url = url + suffix
    message = native_message(reference_url, content)
    if suffix == "#section%20one":
        answer = verified_web_answer(message, ReferenceSourcePolicy(), question)
        assert all(JAVA_HTTPS_URI.fullmatch(ref.url) for ref in answer.references)
        assert [ref.url for ref in answer.references] == [reference_url]
    else:
        with pytest.raises(InvalidModelOutput, match="^web_citation_count$"):
            verified_web_answer(message, ReferenceSourcePolicy(), question)


@pytest.mark.parametrize("question,answer,snippet,expected", [
    ("南京大学2027年招生简章是否发布？", "南京大学2027年招生简章已经发布。",
     "南京大学2027年招生简章还没有正式发布。", "UNSUPPORTED"),
    ("南京大学2027年招生简章是否发布？", "南京大学2027年招生简章已发布。",
     "南京大学2027年招生简章已发布，此说法不正确。", "UNSUPPORTED"),
    ("南京大学2027年招生简章何时发布？", "南京大学2027年招生简章已经发布。",
     "南京大学2027年招生简章已经发布。", "UNSUPPORTED"),
    ("南京大学2027年招生简章何时发布？", "南京大学2027年招生简章于2026年9月10日发布。",
     "南京大学2027年招生简章于2026年9月10日发布。", "COMPLETED"),
])
def test_official_release_status_and_date_are_distinct(question, answer, snippet, expected):
    config = settings()
    model, sent = model_stub(config, native_message(ADMISSION_URL, answer, snippet=snippet))
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, question)).json()["result"]
    assert len(sent) == 1 and result["outcome"] == expected


@pytest.mark.parametrize("extra_url,overlaps_verified", [
    ("https://unapproved.example/unknown", True),
    ("https://unapproved.example/unknown", False),
    ("https://www.408os.cn/analysis", False),
])
def test_public_knowledge_drops_statements_cited_only_by_untrusted_sources(extra_url, overlaps_verified):
    config = settings()
    answer = AURORA_ANSWER + "氧和氮对极光的颜色有不同的贡献。"
    message = native_message(NASA_URL, answer, snippet=AURORA_ANSWER)
    message["annotations"][0]["url_citation"]["end_index"] = len(AURORA_ANSWER)
    message["annotations"].append({"type": "url_citation", "url_citation": {
        "url": extra_url,
        "start_index": 0 if overlaps_verified else len(AURORA_ANSWER), "end_index": len(answer),
    }})
    message["server_tool_calls"][0]["calls"][0]["sources"].append({
        "type": "url", "url": extra_url, "title": "未核实的附加资料", "snippet": "附加摘录",
    })
    model, sent = model_stub(config, message)
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, AURORA)).json()["result"]
    assert len(sent) == 1
    assert result["outcome"] == "COMPLETED" and result["answer"] == WEB_LABEL + "\n\n" + AURORA_ANSWER
    assert [ref["url"] for ref in result["references"]] == [NASA_URL]
    assert result["notice"] == "部分内容未能通过联网核对，已保留核对通过的要点。"


@pytest.mark.parametrize("question", [
    "帮我查我的正确率是多少？",
    "我的准考证号码是123456789，请问怎么查看成绩？",
    "上一问的院校2027年085404专业录取人数是多少？",
    "不要查询南京大学2027年085404招生人数",
    "南京大学的085404专业招生人数是多少？",
    "我上周练了6次后还是不懂什么是DNS？",
    "张三同学上周练了6次后不懂什么是DNS？",
    "张三同学本周刷过6道题仍不懂什么是DNS？",
    "张三本周复习2小时后还是不懂什么是DNS？",
    "不要联网；什么是DNS？",
    "什么是DNS？；只查本地资料",
    "不联网。请讲解RAG",
    "请勿联网。请讲解RAG",
    "不要在线搜索。请讲解RAG",
    "请离线回答。请讲解RAG",
])
def test_private_dependent_negated_and_underspecified_questions_never_search(question):
    config = settings()
    model, sent = model_stub(config)
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, question)).json()["result"]
    assert result["outcome"] != "COMPLETED"
    assert not sent


@pytest.mark.parametrize("question", [
    "为什么林星河拿到318分？",
    "林星河318分为什么不懂RAG？",
    "讲解一下线程与林星河的进程有什么区别",
    "南京大学2027年318123招生人数是多少？",
    "南京大学2027年085404招生人数是多少，统考，不含推免",
    "非全日制，南京大学2027年085404招生人数是多少？",
    "南京大学2027年085404招生人数是多少？计算机学院。",
    "南京大学2027年085404招生人数是多少？学院：计算机学院。",
])
def test_unrecognized_or_incomplete_public_scope_never_becomes_provider_search(question):
    config = settings()
    model, sent = model_stub(config, native_message(NASA_URL, AURORA_ANSWER))
    with TestClient(create_app(config, model=model)) as client:
        request = payload(config, question)
        result = client.post("/internal/rag/chat", headers=AUTH, json=request).json()["result"]
    assert not any(call.get("tools") for call in sent)
    assert not result["references"]


@pytest.mark.asyncio
async def test_model_adapter_rejects_arbitrary_text_and_rebuilds_school_metadata():
    config = settings()
    question = "南京大学2027年招生简章发布了吗？"
    answer = "南京大学2027年招生简章已发布。"
    model, sent = model_stub(config, native_message(ADMISSION_URL, answer))
    try:
        with pytest.raises(ModelUnavailable, match="web_question_not_public"):
            await model.generate_web_answer(PublicQuestion("为什么林星河拿到318分？", "knowledge"))
        assert not sent and model.budget.calls == 0
        result = await model.generate_web_answer(PublicQuestion(
            question, "admission", school="个人档案值", school_hosts=frozenset({"private.invalid"})
        ))
    finally:
        await model.close()
    assert result.answer == answer and len(sent) == model.budget.calls == 1
    assert json.loads(sent[0]["messages"][1]["content"]) == {"input": "请核对南京大学2027年的公开招生简章是否已发布。"}
    system = sent[0]["messages"][0]
    assert system["role"] == "system"
    instruction = system["content"]
    assert "private.invalid" not in instruction
    assert "本轮可引用的原始出处检索范围：" not in instruction
    assert "本轮是公开招生或统考资料查询。仅使用该院校和考试主管机构发布的原文。" in instruction
    assert "按问题逐一核对年份、院校、专业代码、学院、统计口径和数值。" in instruction
    assert "要求原文搜索片段中同时出现这些条件和所答事实。" in instruction
    assert "答案只保留能核实的短句，每句话带覆盖该句的原生引用。" in instruction
    assert "是否已发布之类的问题只用一句带院校和年份的完整句回答，省去未问到的招生人数或日期。" in instruction
    assert "数字用阿拉伯数字，保留原文统计口径。" in instruction
    assert "查不到就说明未能核实，禁止猜测。" in instruction
    assert "先把搜索限定在这些学校官网域名：" in instruction


@pytest.mark.parametrize("query,expected", [
    ("什么是DNS？请举例", "什么是DNS？请举例"),
    ("请解释什么是DNS，并举例", "请解释什么是DNS，并举例"),
    ("分析我的学情；什么是DNS？什么是TCP？", "什么是DNS？什么是TCP？"),
])
def test_literal_public_part_retains_examples_and_contiguous_questions(query, expected):
    assert public_subquestion(query).text == expected


def test_public_knowledge_keeps_a_translated_explanation_and_uncited_example():
    config = settings()
    principle = "递归查询中，解析器代客户端查询并返回最终结果。迭代查询中，服务器可返回下一站。"
    example = "例子：假设查询 `www.example.com`。本地解析器依次查询根和权威服务器，再把结果返回给客户端。"
    answer = principle + "\n\n" + example
    message = native_message(DNS_RFC_URL, answer, snippet="A server may return a referral when it does not provide recursive service.")
    message["annotations"][0]["url_citation"]["end_index"] = len(principle)
    model, sent = model_stub(config, message)
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, DNS_QUESTION)).json()["result"]
    assert len(sent) == 1 and result["outcome"] == "COMPLETED"
    assert result["answer"] == WEB_LABEL + "\n\n" + answer


@pytest.mark.parametrize("separator", ["，", "、", "和"])
def test_official_metrics_distinguish_regular_and_recommended_admissions(separator):
    config = settings()
    answer = "南京大学2027年085404统考招生人数为27人。"
    snippet = f"南京大学2027年085404招生人数：推免27人{separator}统考35人。"
    model, sent = model_stub(config, native_message(ADMISSION_URL, answer, snippet=snippet))
    with TestClient(create_app(config, model=model)) as client:
        request = payload(config, "南京大学2027年085404统考招生人数是多少？")
        result = client.post("/internal/rag/chat", headers=AUTH, json=request).json()["result"]
    assert len(sent) == 1 and result["outcome"] == "UNSUPPORTED"
    assert not result["references"]


def test_public_parts_that_cannot_be_sent_together_get_a_clarification():
    config = settings()
    model, sent = model_stub(config)
    with TestClient(create_app(config, model=model)) as client:
        request = payload(config, "什么是DNS？；分析我的学情；什么是TCP？") | {"taskType": "CHAT"}
        plan = client.post("/internal/rag/conversation/plan", headers=AUTH, json=request).json()
    assert plan["action"] == "CHAT" and "先选一个" in plan["clarification"]
    assert not sent


@pytest.mark.parametrize("proposed,wants_example,expected_literal", [
    ("TCP重传的适用条件是什么？", False, True),
    ("未出现在原文中的推断问题是什么？", False, False),
    # A literal fragment without its topic cannot be projected; keep the full public question.
    ("适用条件是什么？", False, False),
    ("TCP重传的适用条件是什么？", True, False),
])
def test_partial_search_keeps_the_example_requirement_when_narrowing(proposed, wants_example, expected_literal):
    config = settings()
    query = (
        "请用具体例子讲解：TCP 的可靠传输机制。TCP重传的适用条件是什么？"
        if wants_example else "TCP 如何保证可靠传输？TCP重传的适用条件是什么？"
    )
    local = "TCP向应用提供可靠且按序交付的字节流服务。"
    answer = {"role": "assistant", "content": json.dumps({
        "answer": local, "sourceIds": ["real-knowledge-6acf9aa564af#0"],
        "missingCoverage": True, "missingQuestion": proposed,
    })}
    web = "例子：假设序号100的数据段丢失，发送方超时后重新发送该段。"
    model, sent = model_stub(config, answer, native_message(RFC_URL, web))
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, query)).json()["result"]
    assert len(sent) == 2
    projection = "TCP 重传的适用条件" if expected_literal else "TCP 的可靠传输机制；TCP 重传的适用条件"
    prefix = "请用具体例子讲解" if wants_example else "请讲解"
    assert json.loads(sent[-1]["messages"][1]["content"]) == {"input": f"{prefix}：{projection}。"}
    assert local in result["answer"] and web in result["answer"]


@pytest.mark.asyncio
async def test_disconnected_sync_caller_cancels_retrieval_before_it_can_start_search(monkeypatch):
    config = settings()
    model, sent = model_stub(config)
    app = create_app(config, model=model)
    retrieval_started = asyncio.Event()
    retrieval_closed = asyncio.Event()
    request = json.dumps(payload(config, AURORA)).encode()
    first_event = True

    async def slow_search(_):
        retrieval_started.set()
        try:
            await asyncio.Future()
        finally:
            retrieval_closed.set()

    async def receive():
        nonlocal first_event
        if first_event:
            first_event = False
            return {"type": "http.request", "body": request, "more_body": False}
        await retrieval_started.wait()
        return {"type": "http.disconnect"}

    async def send(_):
        pass

    monkeypatch.setattr(app.state.engine.knowledge_search, "ainvoke", slow_search)
    try:
        await asyncio.wait_for(app({
            "type": "http", "http_version": "1.1", "method": "POST", "path": "/internal/rag/chat",
            "query_string": b"",
            "headers": [(b"content-type", b"application/json"), (b"x-internal-key", AUTH["X-Internal-Key"].encode())],
        }, receive, send), timeout=2)
    finally:
        await model.close()
    assert retrieval_closed.is_set() and not sent


def test_retrieval_failure_can_use_search(monkeypatch):
    config = settings()
    model, sent = model_stub(config, native_message(NASA_URL, AURORA_ANSWER))
    app = create_app(config, model=model)
    with TestClient(app) as client:
        monkeypatch.setattr(app.state.engine.knowledge_search, "ainvoke", AsyncMock(side_effect=ToolUnavailable))
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, AURORA)).json()["result"]
    assert result["answer"].startswith(WEB_LABEL) and len(sent) == 1


@pytest.mark.parametrize("partial", [False, True])
def test_supported_local_answer_searches_only_for_missing_coverage(partial):
    config = settings()
    local = "TCP向应用提供可靠且按序交付的字节流服务。"
    propositional = {"role": "assistant", "content": json.dumps({
        "answer": local, "sourceIds": ["real-knowledge-6acf9aa564af#0"], "missingCoverage": partial,
    })}
    online = "接收方用确认告知已经收到的数据，发送方可以重传。"
    model, sent = model_stub(config, propositional, native_message(RFC_URL, online))
    with TestClient(create_app(config, model=model)) as client:
        request = payload(config, "TCP 如何保证可靠传输？")
        result = client.post("/internal/rag/chat", headers=AUTH, json=request).json()["result"]
    assert local in result["answer"]
    assert (online in result["answer"]) == partial
    assert len(sent) == 1 + partial


@pytest.mark.parametrize("entry", ["sync", "single", "compound"])
@pytest.mark.parametrize("narrowed", [False, True])
def test_failed_knowledge_search_reflects_the_local_coverage_gap(entry: str, narrowed: bool) -> None:
    """Keep verified local evidence and report the failed gap at its actual scope."""
    config = settings()
    gap = "TCP重传的适用条件是什么？"
    query = "TCP 如何保证可靠传输？" + gap
    local = "TCP向应用提供可靠且按序交付的字节流服务。"
    source = "real-knowledge-6acf9aa564af#0"
    local_message = {"role": "assistant", "content": json.dumps({
        "answer": local, "sourceIds": [source], "missingCoverage": True,
        "missingQuestion": gap if narrowed else query,
    })}
    model, sent = model_stub(config, local_message, {"role": "assistant", "content": "未执行搜索。"})
    request = payload(config, "分析我的学情；" + query if entry == "compound" else query)
    with TestClient(create_app(config, model=model)) as client:
        result = _entry_result(client, request, entry)

    assert len(sent) == 2 and sent[-1]["tools"]
    assert local in result["answer"]
    reference_ids = [ref["id"] for ref in result["references"]]
    assert source in reference_ids
    knowledge = result
    if entry == "compound":
        knowledge = next(section for section in result["sections"] if section["agent"] == "KNOWLEDGE")
        assert result["outcome"] == "COMPLETED"
        assert result["partial"] is not narrowed
    else:
        assert reference_ids == [source]
    assert knowledge["outcome"] == ("COMPLETED" if narrowed else "UNSUPPORTED")
    assert (gap if narrowed else "本地资料未直接覆盖所问内容") in knowledge["notice"]
    assert "本轮搜索未返回结果" in knowledge["notice"]


@pytest.mark.parametrize(("reported_gap", "unanswered_part"), [
    pytest.param("怎么判断安全状态", "怎么判断安全状态", id="unprojectable-fragment"),
    pytest.param("  怎么判断安全状态  ", "怎么判断安全状态", id="padded-fragment"),
    pytest.param("银行家算法，怎么判断安全状态？", None, id="whole-question"),
    pytest.param("银行家算法，怎么判断安全状态", None, id="whole-without-question-mark"),
    pytest.param("", None, id="empty-gap"),
    pytest.param("资源回收的流程", None, id="nonliteral-gap"),
])
def test_failed_banker_search_uses_reported_gap_independently_of_projection(
    reported_gap: str, unanswered_part: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep the original public search scope while reporting the actual coverage gap."""
    query = "银行家算法，怎么判断安全状态？"
    local = "死锁避免利用预先掌握的资源需求，决定哪些任务可以一起推进。"
    source = "lecture-os-deadlock-avoidance#0"
    lectures = json.loads((ROOT / "knowledge/reviewed-knowledge-lectures-20261202.json").read_text(encoding="utf-8"))
    lecture = next(row for row in lectures if row["id"] + "#0" == source)
    lecture["keywords"].append("安全状态")
    corpus_path = tmp_path / "banker.json"
    corpus_path.write_text(json.dumps([lecture], ensure_ascii=False), encoding="utf-8")
    config = settings(RAG_DATA=corpus_path)
    local_message = {"role": "assistant", "content": json.dumps({
        "answer": local, "sourceIds": [source], "missingCoverage": True, "missingQuestion": reported_gap,
    })}
    model, sent = model_stub(config, local_message, {"role": "assistant", "content": "未执行搜索。"})
    monkeypatch.setattr("llm_client.AsyncOpenAI", lambda **kwargs: model.client)
    with TestClient(create_app(config)) as client:
        result = _entry_result(client, payload(config, query), "sync")

    assert len(sent) == 2 and sent[-1]["tools"]
    assert json.loads(sent[-1]["messages"][1]["content"]) == {"input": "请讲解：银行家算法；安全状态。"}
    assert result["answer"] == local
    assert [ref["id"] for ref in result["references"]] == [source]
    assert "本轮搜索未返回结果" in result["notice"]
    if unanswered_part:
        assert result["outcome"] == "COMPLETED"
        assert result["notice"].startswith(f"“{unanswered_part}”这一部分未能解答。")
    else:
        assert result["outcome"] == "UNSUPPORTED"
        assert "本地资料未直接覆盖所问内容" in result["notice"]


@pytest.mark.parametrize(("error", "reason_text"), [
    (ModelBudgetExceeded(), "额度"),
    (TimeoutError(), "超时"),
    (ModelUnavailable("web_question_not_public"), "未能匹配公开补查范围"),
])
def test_failed_web_gates_keep_related_local_evidence(
    error: Exception, reason_text: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Apply the same whole-question outcome to alternate failed search paths."""
    config = settings()
    local = "TCP向应用提供可靠且按序交付的字节流服务。"
    source = "real-knowledge-6acf9aa564af#0"
    message = {"role": "assistant", "content": json.dumps({
        "answer": local, "sourceIds": [source], "missingCoverage": True,
    })}
    model, sent = model_stub(config, message)
    generate_web = AsyncMock(side_effect=error)
    monkeypatch.setattr(model, "generate_web_answer", generate_web)
    with TestClient(create_app(config, model=model)) as client:
        result = _entry_result(client, payload(config, "TCP 如何保证可靠传输？"), "sync")
    generate_web.assert_awaited_once()
    assert len(sent) == 1
    assert result["outcome"] == "UNSUPPORTED"
    assert result["answer"] == local
    assert [ref["id"] for ref in result["references"]] == [source]
    assert "本地资料未直接覆盖所问内容" in result["notice"] and reason_text in result["notice"]


@pytest.mark.asyncio
@pytest.mark.parametrize("gate", ["budget", "time"])
async def test_web_attempt_respects_shared_budget_and_remaining_phase_time(gate):
    from agents.knowledge import KnowledgeAgent
    from schemas import ChatRequest

    config = settings()
    model, sent = model_stub(config)
    app = create_app(config, model=model)
    budget = execution_budget.set(CallBudget(1, used=int(gate == "budget")))
    deadline = model_start_deadline.set(monotonic() - 1 if gate == "time" else None)
    try:
        result = await KnowledgeAgent(app.state.engine).handle(ChatRequest(**payload(config, AURORA)))
    finally:
        model_start_deadline.reset(deadline)
        execution_budget.reset(budget)
        await model.close()
    assert result["outcome"] == "UNSUPPORTED"
    assert ("额度" if gate == "budget" else "时间") in result["notice"]
    assert not sent


@pytest.mark.parametrize("backend", ["lexical", "bm25"])
def test_reviewed_release_replaces_statistics_and_covers_both_concepts(tmp_path, backend):
    script = Path(ROOT.parent, "scripts", "build-reviewed-concept-corpus.py")
    build = runpy.run_path(str(script))["build"]
    path = build(BASE, tmp_path)
    assert build(path, tmp_path) == path
    corpus = Corpus(path)
    assert path.stem.endswith(corpus.release_id.removeprefix("rag-v1-"))
    assert all(not row.archived_exam_statistics for row in corpus.documents)
    assert {row.id for row in corpus.documents if row.domain == "school"} == {
        row.id for row in Corpus(BASE).documents if row.domain == "school"
    }
    config = settings(RAG_DATA=path, LLM_ENABLED=False, RAG_BACKEND=backend)
    with TestClient(create_app(config)) as client:
        for question, label in ((TCP, "RFC 官方原文"), (LLM, "作者原始论文")):
            result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, question)).json()["result"]
            assert result["outcome"] == "COMPLETED" and len(result["references"]) == 1
            assert label in result["references"][0]["title"]


BANKER_QUESTION = "请讲解：银行家算法；安全状态。"
NYU_COURSE_URL = "https://cims.nyu.edu/~gottlieb/courses/2000s/2009-10-fall/os2250/class-notes.htm"
CMU_HTTP_URL = "http://www.cs.cmu.edu/~410-f03/lectures/Lxx_Deadlock2.text"


def cite(message: dict, url: str, content: str, text: str, *, actual_url: str | None = None) -> None:
    """Append a citation whose span covers one statement, replayed from a real response."""
    extra = native_message(url, content, actual_url=actual_url)
    start = content.index(text)
    extra["annotations"][0]["url_citation"].update(start_index=start, end_index=start + len(text))
    message["annotations"] += extra["annotations"]
    message["server_tool_calls"] += extra["server_tool_calls"]


def test_removed_statement_takes_later_statements_of_its_line() -> None:
    """Replay 2026-12-04: '这样的序列' must not survive the sentence defining it."""
    intro = "银行家算法是一种死锁避免算法。"
    safe = "**安全状态**指系统能找到一个安全序列。"
    unsafe = "若找不到这样的序列，就是不安全状态。"
    example = "例子（假设数值）：可用资源不足时该状态不安全。"
    content = f"{intro}\n\n{safe}{unsafe}\n\n{example}"
    message = native_message(PKU_COURSE_URL, content)
    message["annotations"] = []
    cite(message, NYU_COURSE_URL, content, intro)
    cite(message, CORNELL_TA_URL, content, safe)
    cite(message, NYU_COURSE_URL, content, unsafe)

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(BANKER_QUESTION, "knowledge"))

    assert answer.answer == f"{intro}\n\n{example}"
    assert answer.partial is True
    assert [ref.url for ref in answer.references] == [NYU_COURSE_URL]


def test_reference_supporting_only_removed_statements_is_withdrawn() -> None:
    """A source left without any retained statement must not be listed."""
    intro = "银行家算法是一种死锁避免算法。"
    safe = "安全状态指系统能找到一个安全序列。"
    unsafe = "若找不到这样的序列，就是不安全状态。"
    content = f"{intro}\n\n{safe}{unsafe}"
    message = native_message(NYU_COURSE_URL, content)
    message["annotations"] = []
    cite(message, NYU_COURSE_URL, content, intro)
    cite(message, CORNELL_TA_URL, content, safe)
    cite(message, CORNELL_COURSE_URL, content, unsafe)

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(BANKER_QUESTION, "knowledge"))

    assert answer.answer == intro
    assert [ref.url for ref in answer.references] == [NYU_COURSE_URL]


def test_http_course_result_is_upgraded_to_https() -> None:
    """Replay 2026-12-04: the search returned CMU's course page over plain HTTP."""
    content = "安全状态指系统能找到一个安全序列。"
    message = native_message(CMU_HTTP_URL, content)
    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(BANKER_QUESTION, "knowledge"))
    expected = "https://www.cs.cmu.edu/~410-f03/lectures/Lxx_Deadlock2.text"
    assert [ref.url for ref in answer.references] == [expected]
    assert answer.references[0].id == "web-" + hashlib.sha256(expected.encode()).hexdigest()[:20]
    assert answer.partial is False


@pytest.mark.parametrize("url", [
    "http://www.math.pku.edu.cn/teachers/sunm/ds2017/slides/lecture6.pdf",
    PKU_COURSE_URL,
    "https://math.pku.edu.cn/teachers/sunm/ds2017/slides/lecture6.pdf",
])
def test_pku_course_reference_uses_the_host_its_certificate_covers(url: str) -> None:
    """*.pku.edu.cn does not cover www.math.pku.edu.cn, so browsers must open math.pku.edu.cn."""
    content = "线索二叉树利用空链指针记录遍历的前驱或后继。"
    message = native_message(url, content)
    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion("什么是线索二叉树？", "knowledge"))
    expected = "https://math.pku.edu.cn/teachers/sunm/ds2017/slides/lecture6.pdf"
    assert [ref.url for ref in answer.references] == [expected]
    ReferenceSourcePolicy().validate_url(expected)


@pytest.mark.parametrize("https_url", [
    NASA_URL,
    "https://github.com/krahets/hello-algo/blob/main/README.md",
    DNS_RFC_INFO_URL,
    "https://cloudatlas.wmo.int/zh-hans/clouds.html",
    CMU_HTTP_URL.replace("http:", "https:", 1),
    PKU_COURSE_URL.replace("www.math.", "math.", 1),
])
@pytest.mark.parametrize("http_on_search_result", [True, False])
def test_knowledge_http_and_https_match_in_citations(https_url: str, http_on_search_result: bool) -> None:
    """Apply the same regularization to the search result and the annotation."""
    http_url = (PKU_COURSE_URL if "math.pku.edu.cn" in https_url else https_url).replace("https:", "http:", 1)
    url, actual_url = (https_url, http_url) if http_on_search_result else (http_url, https_url)
    message = native_message(url, AURORA_ANSWER, actual_url=actual_url)
    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))
    assert [ref.url for ref in answer.references] == [https_url]


@pytest.mark.parametrize("url", [
    "http://unapproved.example/courses/fixture.pdf",
    "http://www.neea.edu.cn/fixture",
    "http://www.cs.cmu.edu:8080/~410-f03/lectures/fixture.pdf",
    "http://www.cs.cmu.edu:443/~410-f03/lectures/fixture.pdf",
    "http://www.cs.cmu.edu:/~410-f03/lectures/fixture.pdf",
    "http://reader@www.cs.cmu.edu/~410-f03/lectures/fixture.pdf",
    "http://www.math.pku.edu.cn:443/teachers/sunm/ds2017/slides/lecture6.pdf",
    "http://www.cs.cmu.edu/~bryant/fixture.pdf",
    "http://www.math.pku.edu.cn/teachers/sunm/ds2017/notes/lecture6.pdf",
])
def test_knowledge_http_rejects_ineligible_hosts_authorities_and_paths(url: str) -> None:
    """HTTP normalization still requires a known publisher and an eligible page."""
    message = native_message(url, AURORA_ANSWER)
    with pytest.raises(InvalidModelOutput, match="^web_citation_not_supported$"):
        verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))


@pytest.mark.parametrize(("kind", "query", "url", "content"), [
    ("admission", ADMISSION, ADMISSION_URL, ADMISSION_ANSWER),
    ("exam", EXAM_QUESTION, EXAM_URL, EXAM_ANSWER),
])
def test_official_web_rejects_http_results(kind: str, query: str, url: str, content: str) -> None:
    """Official HTTPS sources work and the equivalent HTTP citations fail."""
    question = project_web_question(PublicQuestion(query, kind))
    assert question is not None
    policy = ReferenceSourcePolicy()
    assert verified_web_answer(native_message(url, content), policy, question).answer == content
    http_url = url.replace("https:", "http:", 1)
    with pytest.raises(InvalidModelOutput, match="^web_citation_count$"):
        verified_web_answer(native_message(http_url, content), policy, question)


@pytest.mark.parametrize("at_line_start", [False, True], ids=["line-end", "line-start"])
def test_removal_preserves_adjacent_lines_and_their_spacing(at_line_start: bool) -> None:
    """Keep surrounding lines and remove the entire middle line when its first statement fails."""
    intro = "银行家算法会检查安全状态。"
    removed = "这句只有个人主页上的来源。"
    dependent = "同一行的后一条推论。"
    following = "  下一行保留  原来的空格。"
    gap = "\n\n" if at_line_start else "\n"
    middle = removed + dependent if at_line_start else removed
    content = f"{intro}{gap if at_line_start else ''}{middle}\n{following}"
    message = native_message(NYU_COURSE_URL, content)
    message["annotations"] = []
    cite(message, NYU_COURSE_URL, content, intro)
    cite(message, CORNELL_TA_URL, content, removed)
    cite(message, CORNELL_COURSE_URL, content, dependent if at_line_start else following)
    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(BANKER_QUESTION, "knowledge"))
    assert answer.answer == f"{intro}{gap}{following}"
    assert answer.partial is True
    assert [ref.url for ref in answer.references] == (
        [NYU_COURSE_URL] if at_line_start else [NYU_COURSE_URL, CORNELL_COURSE_URL]
    )


@pytest.mark.parametrize(("following", "reason"), [
    ("", "web_citation_not_supported"),
    ("\n下一行没有引用。", "web_citation_count"),
])
def test_cascading_removal_reports_empty_answers_and_withdrawn_sources(following: str, reason: str) -> None:
    """Preserve the distinct failure reasons after cascading removal and reference withdrawal."""
    removed = "这句只有个人主页上的来源。"
    dependent = "这句虽有合格来源，也会连带删除。"
    content = removed + dependent + following
    message = native_message(CORNELL_TA_URL, content)
    message["annotations"][0]["url_citation"]["end_index"] = len(removed)
    cite(message, NYU_COURSE_URL, content, dependent)
    with pytest.raises(InvalidModelOutput, match=f"^{reason}$"):
        verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(BANKER_QUESTION, "knowledge"))


def test_remaining_references_are_backfilled_in_annotation_order() -> None:
    """Preserve eligible citations without offsets and fill the slot opened by a withdrawn source."""
    kept = AURORA_ANSWER
    removed = "这一句只有不合格来源。"
    dependent = "这句有合格来源，也会连带删除。"
    content = f"{kept}\n{removed}{dependent}"
    message = native_message(CORNELL_TA_URL, content)
    message["annotations"] = []
    cite(message, CORNELL_COURSE_URL, content, dependent)
    cite(message, NASA_URL, content, kept)
    cite(message, RFC_URL, content, dependent)
    citation = message["annotations"][-1]["url_citation"]
    del citation["start_index"], citation["end_index"]
    cite(message, CORNELL_TA_URL, content, removed)
    cite(message, DNS_RFC_INFO_URL, content, kept)
    cite(message, NYU_COURSE_URL, content, kept)

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(AURORA, "knowledge"))

    assert answer.answer == kept and answer.partial is True
    assert [ref.url for ref in answer.references] == [NASA_URL, RFC_URL, DNS_RFC_INFO_URL]


@pytest.mark.asyncio
async def test_web_cache_reuses_the_projection_without_spending_budget_or_sharing_references() -> None:
    """Equivalent public questions share a cache entry with independent references on each call."""
    message = native_message(NASA_URL, AURORA_ANSWER)
    model, sent = model_stub(settings(MAX_MODEL_CALLS_PER_DAY=1), message)
    budget = CallBudget(1)
    token = execution_budget.set(budget)
    try:
        question = PublicQuestion(AURORA, "knowledge")
        first = await model.generate_web_answer(question)
        second = await model.generate_web_answer(question)
        assert second == first and second is not first
        assert second.references is not first.references
        assert second.references[0] is not first.references[0]
        first.references[0].title = "自行修改的标题"
        second.references.clear()
        matching_projection = PublicQuestion("请讲解极光", "knowledge")
        third = await model.generate_web_answer(matching_projection)
        assert [ref.title for ref in third.references] == ["【NASA 官方资料 · 联网来源】原始文件"]
        assert len(sent) == budget.used == model.budget.calls == 1
    finally:
        execution_budget.reset(token)
        await model.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("ttl", [10, 0], ids=["expires", "disabled"])
async def test_web_cache_ttl(ttl: float) -> None:
    """A hit leaves expiration unchanged and a zero TTL always requests fresh results."""
    now = 100.0
    first = native_message(NASA_URL, AURORA_ANSWER)
    fresh_answer = "不同气体发光时可以呈现不同颜色。"
    second = native_message(NASA_URL, fresh_answer)
    model, sent = model_stub(settings(KNOWLEDGE_WEB_CACHE_TTL_SECONDS=ttl), first, second, clock=lambda: now)
    question = PublicQuestion(AURORA, "knowledge")
    try:
        assert (await model.generate_web_answer(question)).answer == AURORA_ANSWER
        if ttl:
            now += ttl / 2
            assert (await model.generate_web_answer(question)).answer == AURORA_ANSWER
            assert len(sent) == 1
            now += ttl / 2
        assert (await model.generate_web_answer(question)).answer == fresh_answer
        assert len(sent) == 2
    finally:
        await model.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["prompt", "sites", "model"])
async def test_web_cache_uses_current_instruction_and_model(
    change: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Changing a component of the cache fingerprint requires a new verified answer."""
    message = native_message(NASA_URL, AURORA_ANSWER)
    model, sent = model_stub(settings(), message, message)
    question = PublicQuestion(AURORA, "knowledge")
    try:
        await model.generate_web_answer(question)
        if change == "prompt":
            monkeypatch.setattr("core.model.get", lambda name: "新的联网核对指令")
        elif change == "sites":
            policy_path = tmp_path / "reference-hosts.json"
            policy_path.write_text('{"allowedHosts":["science.nasa.gov"]}', encoding="utf-8")
            model.web_source_policy = ReferenceSourcePolicy(policy_path)
        else:
            model.settings.LLM_MODEL_MAIN = "another-model"
        await model.generate_web_answer(question)
        assert len(sent) == 2
        changed_field = "model" if change == "model" else "messages"
        assert sent[0][changed_field] != sent[1][changed_field]
    finally:
        await model.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [InvalidModelOutput, APITimeoutError, asyncio.CancelledError])
async def test_web_cache_skips_failed_attempts(failure: type[BaseException]) -> None:
    """Retrying the same question after a rejected, timed-out or cancelled request needs the provider."""
    def unsuccessful(body: dict) -> dict:
        if failure is APITimeoutError:
            raise httpx.ReadTimeout("synthetic timeout")
        if failure is asyncio.CancelledError:
            raise asyncio.CancelledError
        return native_message(CORNELL_TA_URL, AURORA_ANSWER)

    model, sent = model_stub(settings(), unsuccessful, native_message(NASA_URL, AURORA_ANSWER))
    question = PublicQuestion(AURORA, "knowledge")
    try:
        with pytest.raises(failure):
            await model.generate_web_answer(question)
        assert (await model.generate_web_answer(question)).answer == AURORA_ANSWER
        assert len(sent) == 2
    finally:
        await model.close()


@pytest.mark.asyncio
async def test_web_cache_checks_step_model_permission_before_hit() -> None:
    """A cached answer still requires authorization on the current step."""
    model, sent = model_stub(settings(), native_message(NASA_URL, AURORA_ANSWER))
    question = PublicQuestion(AURORA, "knowledge")
    try:
        await model.generate_web_answer(question)
        token = step_model_allowed.set(False)
        try:
            with pytest.raises(ModelUnavailable, match="^web_search_disabled$"):
                await model.generate_web_answer(question)
        finally:
            step_model_allowed.reset(token)
        assert len(sent) == model.budget.calls == 1
    finally:
        await model.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "query", "url", "content"), [
    ("admission", ADMISSION, ADMISSION_URL, ADMISSION_ANSWER),
    ("exam", EXAM_QUESTION, EXAM_URL, EXAM_ANSWER),
])
async def test_web_cache_excludes_official_questions(kind: str, query: str, url: str, content: str) -> None:
    """Each successful official search checks fresh evidence."""
    message = native_message(url, content)
    model, sent = model_stub(settings(), message, message)
    question = PublicQuestion(query, kind)
    try:
        assert (await model.generate_web_answer(question)).answer == content
        assert (await model.generate_web_answer(question)).answer == content
        assert len(sent) == model.budget.calls == 2
    finally:
        await model.close()


@pytest.mark.asyncio
async def test_web_cache_evicts_the_least_recently_used_entry() -> None:
    """After 256 unique entries, touching the oldest entry saves it from the next eviction."""
    topics = ("TCP", "DNS", "RAG", "自注意力", "神经网络", "二分查找", "Cache", "极光")
    questions = [
        PublicQuestion("请讲解：" + "；".join(triple), "knowledge")
        for triple in list(permutations(topics, 3))[:257]
    ]
    message = native_message(NASA_URL, AURORA_ANSWER)
    model, sent = model_stub(settings(MAX_MODEL_CALLS_PER_DAY=300), *[message] * 258)
    try:
        for question in questions[:-1]:
            await model.generate_web_answer(question)
        assert len(sent) == 256
        await model.generate_web_answer(questions[0])
        assert len(sent) == 256
        await model.generate_web_answer(questions[-1])
        await model.generate_web_answer(questions[0])
        assert len(sent) == 257
        await model.generate_web_answer(questions[1])
        assert len(sent) == 258
    finally:
        await model.close()


def test_eligible_citation_overlapping_no_statement_survives_removal() -> None:
    """A span over punctuation only keeps its source whether or not another sentence is removed."""
    intro = "银行家算法是一种死锁避免算法。"
    safe = "安全状态指系统能找到一个安全序列。"
    content = f"{intro}\n\n{safe}"
    message = native_message(NYU_COURSE_URL, content)
    message["annotations"] = []
    cite(message, NYU_COURSE_URL, content, intro)
    cite(message, CORNELL_TA_URL, content, safe)
    cite(message, CORNELL_COURSE_URL, content, "。")

    answer = verified_web_answer(message, ReferenceSourcePolicy(), PublicQuestion(BANKER_QUESTION, "knowledge"))

    assert answer.answer == intro
    assert [ref.url for ref in answer.references] == [NYU_COURSE_URL, CORNELL_COURSE_URL]
