"""Exercise native web fallback through the pinned SDK on both task entry points."""

import asyncio
import json
import runpy
from collections.abc import Callable
from pathlib import Path
from time import monotonic
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import AsyncOpenAI

from agents.knowledge import NO_COVERAGE, WEB_LABEL
from config import ROOT, Settings, provider_identifier
from core.errors import ModelUnavailable, ToolUnavailable
from core.model import ModelClient
from core.public_questions import PublicQuestion, public_subquestion
from core.runtime import CallBudget, execution_budget, model_start_deadline
from main import create_app
from retrieval import Corpus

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
ADMISSION = "南京大学2027年085404招生人数是多少？"
ADMISSION_URL = "https://yzb.nju.edu.cn/fixture.htm"
ADMISSION_ANSWER = "南京大学2027年085404招生人数为27人。"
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


def model_stub(config: Settings, *messages: dict | Callable[[dict], dict]) -> tuple[ModelClient, list[dict]]:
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

    model = ModelClient(config)
    model.client = AsyncOpenAI(
        base_url=config.LLM_BASE_URL, api_key="synthetic", max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(provider)),
    )
    return model, sent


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
    assert [reference["url"] for reference in result["references"]] == [url]
    assert result["references"][0]["title"].endswith("联网来源】原始文件")
    assert "citationSupport" not in result
    assert len(sent) == model.budget.calls == 1
    assert sent[0]["tools"] == [{"type": "deepseek_web_search"}]
    assert sent[0]["thinking"] == {"type": "disabled"}
    assert not sent[0]["stream"] and "response_format" not in sent[0]
    assert len(sent[0]["messages"]) == 2
    assert json.loads(sent[0]["messages"][1]["content"]) == {"input": PUBLIC_INPUTS[question]}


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
])
def test_untrusted_or_unmatched_web_sources_are_never_published(url, actual, response_text):
    config = settings()
    model, sent = model_stub(config, native_message(url, response_text, actual_url=actual))
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, TCP)).json()["result"]
    assert result["outcome"] == "UNSUPPORTED" and result["answer"] == NO_COVERAGE
    assert "联网解答未能完成" in result["notice"]
    assert result["references"] == [] and len(sent) == 1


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


@pytest.mark.parametrize("extra_url,same_span", [
    ("https://unapproved.example/unknown", True),
    ("https://unapproved.example/unknown", False),
    ("https://www.408os.cn/analysis", False),
])
def test_public_knowledge_keeps_full_answer_with_one_trusted_source(extra_url, same_span):
    config = settings()
    answer = AURORA_ANSWER + "氧和氮对极光的颜色有不同的贡献。"
    message = native_message(NASA_URL, answer, snippet=AURORA_ANSWER)
    message["annotations"][0]["url_citation"]["end_index"] = len(AURORA_ANSWER)
    message["annotations"].append({"type": "url_citation", "url_citation": {
        "url": extra_url,
        "start_index": 0 if same_span else len(AURORA_ANSWER), "end_index": len(answer),
    }})
    message["server_tool_calls"][0]["calls"][0]["sources"].append({
        "type": "url", "url": extra_url, "title": "未核实的附加资料", "snippet": "附加摘录",
    })
    model, sent = model_stub(config, message)
    with TestClient(create_app(config, model=model)) as client:
        result = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, AURORA)).json()["result"]
    assert len(sent) == 1
    assert result["outcome"] == "COMPLETED" and result["answer"] == WEB_LABEL + "\n\n" + answer
    assert [ref["url"] for ref in result["references"]] == [NASA_URL]
    assert not result.get("notice")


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
    assert "private.invalid" not in sent[0]["messages"][0]["content"]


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
