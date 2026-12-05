"""Exercise the public vocabulary and the exact provider-bound projection."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.public_questions import PublicQuestion, public_subquestion
from core.public_search import _topic_labels, project_web_question
from main import create_app
from retrieval import Corpus
from tests.test_knowledge_web_fallback import AUTH, model_stub, native_message, payload, settings
from tests.test_page_links import question_record, write_corpus

EXCLUDED_LABELS = (
    "过长" * 11, "2026调度算法", "南京大学调度算法", "真题调度算法", "招生人数算法",
    "12345", "123-45", "栈;队列", "呀", "错题私有名称", "个人笔记算法", "不要联网算法",
)
BANKER_QUESTION = "银行家算法怎么判断安全状态？"
BANKER_OUTPUT = "请讲解：银行家算法；安全状态。"


def _stem(point: str, number: int) -> dict:
    row = question_record(number)
    row["metadata"]["knowledgePoint"] = point
    row["keywords"] = ["题干关键词专用"]
    return row


@pytest.fixture
def public_corpus(tmp_path: Path) -> Corpus:
    """Load synthetic published metadata with the production corpus validator."""
    points = ("银行家算法", "安全状态", "虚拟机中间层", "tcp三次握手", "偏移", "R D", *EXCLUDED_LABELS)
    rows = [_stem(point, number) for number, point in enumerate(points, start=321)]
    prose = "的方法，可以用，之后再，运行、数据、方法、时间、结构。将关键字序列；一棵二叉树；4周期；III。"
    knowledge = {
        **rows[0], "id": "lecture-test", "domain": "knowledge", "metadata": {},
        "url": "https://pages.cs.wisc.edu/~remzi/OSTEP/fixture.pdf", "title": "哈希映射",
        "content": "散列表使用索引查找键。应选择淘汰页。独有试验术语；独有试验术语。归档辅助术语。" + prose,
        "keywords": ["页面置换算法", "B+  Tree / Map", "死 锁", "运 行", "DF", "Belady异常"],
    }
    rows[1]["content"] += "\n该算法淘汰页的次序为。" + prose
    rows[1]["keywords"].append("回写缓冲区")
    rows[1]["content"] += "\nA. 回写缓冲区"
    rows[2]["title"] = "预读窗口"
    archived = {**knowledge, "id": "stats408-test", "keywords": ["归档主题专用"], "content": "归档辅助术语。"}
    school = {**knowledge, "id": "school-test", "domain": "school", "keywords": ["院校关键词专用"],
              "reviewStatus": "user_approved", "url": "", "metadata": {"kind": "score_statistics"}}
    return Corpus(write_corpus(tmp_path / "public.json", [*rows, knowledge, archived, school]))


@pytest.mark.parametrize(("question", "expected"), [
    (BANKER_QUESTION, BANKER_OUTPUT),
    ("银行家算法怎样判断安全状态", BANKER_OUTPUT),
    ("银行家算法如何判断安全状态的呢？", BANKER_OUTPUT),
    ("银行家算法中的安全状态是什么？", BANKER_OUTPUT),
    ("银行家算法里安全状态是什么呢？", BANKER_OUTPUT),
    ("虚拟机中间层里的安全状态是什么？", "请讲解：虚拟机中间层；安全状态。"),
    ("银行家算法如何实现银行家算法？", "请讲解：银行家算法。"),
    ("请用具体例子讲解：银行家算法怎么判断安全状态", "请用具体例子讲解：银行家算法；安全状态。"),
    ("什么是银行家算法？", "请讲解：银行家算法。"),
    ("讲解一下页面置换算法", "请讲解：页面置换算法。"),
    ("什么是b+tree/map？", "请讲解：B+ Tree / Map。"),
    ("什么是死锁？", "请讲解：死锁。"),
    ("页面置换是什么？", "请讲解：页面置换。"),
    ("页面置换中的Belady异常是什么", "请讲解：页面置换；Belady异常。"),
    ("什么是TCP三次握手？", "请讲解：TCP 三次握手。"),
    ("银行家算法，怎么判断安全状态？", "请讲解：银行家算法；安全状态。"),
    ("银行家算法, 如何避免死锁", "请讲解：银行家算法；死锁。"),
    ("页面置换，如何选择淘汰页？", "请讲解：页面置换；淘汰页。"),
    ("什么是淘汰页？", "请讲解：淘汰页。"),
    ("什么是哈希映射？", "请讲解：哈希映射。"),
    ("什么是预读窗口？", "请讲解：预读窗口。"),
    ("什么是回写缓冲区？", "请讲解：回写缓冲区。"),
])
def test_only_standard_names_are_projected(public_corpus: Corpus, question: str, expected: str) -> None:
    """Route real user forms and project a fully matched, ordered list of public names."""
    candidate = public_subquestion(question)
    assert candidate is not None
    projected = project_web_question(candidate, corpus=public_corpus)
    assert projected == PublicQuestion(expected, "knowledge")
    assert "怎么判断" not in projected.text


@pytest.mark.parametrize("question", [
    "未登记方法怎么判断安全状态？", "银行家算法怎么判断未登记状态？", "银行家算法怎么推测安全状态？",
    "银行家算法怎么判断安全状态的适用条件？", "未登记方法中的安全状态是什么？",
    "银行家算法里的未登记状态是什么？", "银行家算法怎么判断我的错题？",
    "张三318分的银行家算法怎么判断安全状态？", "不要联网；银行家算法怎么判断安全状态？",
    "银行家算法怎么判断安全状态？；什么是未登记状态？",
])
def test_incomplete_or_private_questions_are_refused(public_corpus: Corpus, question: str) -> None:
    """Reject an unmatched part even if a caller marks the question as public."""
    assert project_web_question(PublicQuestion(question, "knowledge"), corpus=public_corpus) is None


@pytest.mark.parametrize("question", [
    "运行是什么", "偏移是什么", "运行与偏移有什么区别？", "页面置换和偏移有什么区别？",
    "页面置换是什么？偏移是什么？", "运行中的运行是什么？",
    "DF是什么", "页面置换中的RD是什么？", "页面置换怎么处理DF？",
    "数据是什么", "什么是方法", "时间是什么", "结构是什么",
    "的方法是什么", "可以用是什么", "之后再是什么",
])
def test_rejects_short_corpus_labels_outside_allowed_pairs(public_corpus: Corpus, question: str) -> None:
    """Reject standalone and comparison uses, and short ASCII terms even in a pair."""
    candidate = public_subquestion(question)
    assert candidate is not None
    assert project_web_question(candidate, corpus=public_corpus) is None


@pytest.mark.parametrize(("question", "expected"), [
    ("页面置换中的偏移是什么？", "请讲解：页面置换；偏移。"),
    ("运行中安全状态是什么？", "请讲解：运 行；安全状态。"),
    ("页面置换怎么处理偏移？", "请讲解：页面置换；偏移。"),
    ("运行如何保证安全状态？", "请讲解：运 行；安全状态。"),
])
def test_allows_short_corpus_labels_in_whitelisted_pairs(
    public_corpus: Corpus, question: str, expected: str,
) -> None:
    """Keep short Chinese terms on either side of both supported pair forms."""
    candidate = public_subquestion(question)
    assert candidate is not None
    assert project_web_question(candidate, corpus=public_corpus) == PublicQuestion(expected, "knowledge")


def test_filters_corpus_labels(public_corpus: Corpus) -> None:
    """Admit only approved metadata and exclude terms that fail outbound checks."""
    excluded = (*EXCLUDED_LABELS, "题干关键词专用", "归档主题专用", "院校关键词专用",
                "独有试验术语", "归档辅助术语", "的方法", "可以用", "之后再", "将关键字序列", "一棵二叉树",
                "4周期", "iii", "df", "rd")
    labels = _topic_labels(public_corpus)
    assert all(label.casefold() not in labels for label in excluded)


def test_loaded_releases_keep_separate_vocabularies(public_corpus: Corpus, tmp_path: Path) -> None:
    """Switch releases without reusing the prior release's names."""
    other = Corpus(write_corpus(tmp_path / "other.json", [_stem("另一版调度方法", 321)]))
    assert other.release_id != public_corpus.release_id
    query = PublicQuestion("什么是银行家算法？", "knowledge")
    assert project_web_question(query, corpus=public_corpus) is not None
    assert project_web_question(query, corpus=other) is None
    assert project_web_question(query, corpus=public_corpus) is not None


def test_body_term_requires_multiple_searchable_documents(public_corpus: Corpus, tmp_path: Path) -> None:
    """Repeated occurrences, copied titles and excluded records cannot corroborate a stem."""
    lecture = next(row for row in public_corpus.records if row["id"] == "lecture-test")
    stem = _stem("单向链表", 651)
    stem.update(title="如何选择淘汰页？", content="怎样选择淘汰页？怎样选择淘汰页？")
    school = next(row for row in public_corpus.records if row["id"] == "school-test")
    archived = next(row for row in public_corpus.records if row["id"] == "stats408-test")
    other = Corpus(write_corpus(tmp_path / "single-body.json", [
        stem, {**school, "content": lecture["content"]}, {**archived, "content": lecture["content"]},
    ]))
    query = PublicQuestion("什么是淘汰页？", "knowledge")
    assert project_web_question(query, corpus=public_corpus) is not None
    assert project_web_question(query, corpus=other) is None


def test_body_term_with_private_clause_or_refusal(public_corpus: Corpus) -> None:
    """Only the public part can be projected, unless the user refuses web search."""
    question = "我的手机尾号是1234；页面置换，如何选择淘汰页？"
    candidate = public_subquestion(question)
    assert candidate is not None
    assert project_web_question(candidate, corpus=public_corpus) == PublicQuestion(
        "请讲解：页面置换；淘汰页。", "knowledge",
    )
    assert public_subquestion(question + "；不要联网") is None


def test_builtin_vocabulary_when_corpus_is_unavailable(public_corpus: Corpus) -> None:
    """Without a loaded release, keep the original projection and skip corpus-only names."""
    assert _topic_labels(public_corpus)["银行家算法"] == "银行家算法"
    output = project_web_question(PublicQuestion("什么是死锁？", "knowledge"), corpus=None)
    assert output == PublicQuestion("请讲解：死锁。", "knowledge")
    assert project_web_question(PublicQuestion(BANKER_QUESTION, "knowledge"), corpus=None) is None


@pytest.mark.parametrize(("question", "expected", "projected"), [
    ("银行家算法，怎么判断安全状态？", "银行家算法，怎么判断安全状态？", "请讲解：银行家算法；安全状态。"),
    ("银行家算法 ， 怎样判断安全状态", "银行家算法 ， 怎样判断安全状态", "请讲解：银行家算法；安全状态。"),
    ("整理成笔记；页面置换，如何选择淘汰页？", "页面置换，如何选择淘汰页？", "请讲解：页面置换；淘汰页。"),
    ("我错了好几道题，怎么判断安全状态？", "怎么判断安全状态？", None),
    ("2026年，怎么判断安全状态？", "怎么判断安全状态？", None),
    ("银行家算法。怎么判断安全状态？", "怎么判断安全状态？", None),
    ("Dijkstra 算法，为什么要求边权非负？", "为什么要求边权非负？", None),
    ("什么是死锁，如何避免死锁？", "什么是死锁，如何避免死锁？", None),
    ("清华大学，怎么判断安全状态？", "清华大学，怎么判断安全状态？", None),
])
def test_topic_before_comma_joins_only_an_action_question(
    public_corpus: Corpus, question: str, expected: str, projected: str | None,
) -> None:
    """Keep a literal excerpt; only the projection joins a bare topic to 怎么/如何/怎样."""
    candidate = public_subquestion(question)
    assert candidate == PublicQuestion(expected, "knowledge")
    # Planners cut the public part out of the turn with str.replace.
    assert candidate.text in question
    output = project_web_question(candidate, corpus=public_corpus)
    assert (output.text if output else None) == projected


@pytest.mark.parametrize("question", [BANKER_QUESTION, "银行家算法，怎么判断安全状态？"])
def test_default_app_sends_only_the_projection(
    public_corpus: Corpus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, question: str,
) -> None:
    """Use the same loaded corpus through app assembly, the adapter and the SDK boundary."""
    config = settings(RAG_DATA=write_corpus(tmp_path / "stems.json", public_corpus.records[:2]))
    message = native_message("https://pages.cs.wisc.edu/~remzi/OSTEP/fixture.pdf", "安全状态存在可行的完成顺序。")
    model, sent = model_stub(config, message)
    monkeypatch.setattr("llm_client.AsyncOpenAI", lambda **kwargs: model.client)
    with TestClient(create_app(config)) as client:
        response = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, question))
    assert response.status_code == 200
    assert response.json()["result"]["outcome"] == "COMPLETED"
    assert len(sent) == 1
    assert json.loads(sent[0]["messages"][1]["content"]) == {"input": BANKER_OUTPUT}


def test_unmatched_question_gives_an_actionable_notice() -> None:
    """Surface useful wording from the real adapter rejection before any provider call."""
    config = settings()
    model, sent = model_stub(config)
    with TestClient(create_app(config, model=model)) as client:
        response = client.post("/internal/rag/chat", headers=AUTH, json=payload(config, "什么是未登记的虚拟主题？"))
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["outcome"] == "UNSUPPORTED"
    assert result["notice"] == ("本轮问题未能匹配公开补查范围，暂未联网补查。"
                                "知识问答可以换成‘什么是死锁’这类单一知识点问法。")
    assert not sent
