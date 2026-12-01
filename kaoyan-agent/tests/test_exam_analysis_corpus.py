"""Archived exam releases load locally and keep third-party records out of citations."""
import pytest

from config import ROOT
from retrieval import Corpus
from source_policy import ReferenceSourcePolicy

RELEASE = "real-corpus-20261118-e92bb1489403b84e.json"


@pytest.fixture(scope="module")
def corpus():
    return Corpus(ROOT / "knowledge" / RELEASE)


def top_documents(corpus, query, subject=None):
    seen = []
    for chunk in corpus.lexical(query, "knowledge", 20, subject):
        doc_id = chunk.id.split("#")[0]
        if doc_id not in seen:
            seen.append(doc_id)
    return seen[:5]


def test_release_extends_previous_corpus_with_statistics_only(corpus):
    previous = Corpus(ROOT / "knowledge/real-corpus-20261024-a476bf509577d904.json")
    assert corpus.release_id == "rag-v1-e92bb1489403b84e"
    assert {d.id for d in previous.documents} < {d.id for d in corpus.documents}
    stats = [d for d in corpus.documents if d.id.startswith("stats408-")]
    assert len(stats) == 36
    assert all(d.domain == "knowledge" and d.url == "https://www.408os.cn/analysis" for d in stats)
    assert all(d.metadata["importMode"] == "SYSTEM_IMPORT_NO_REVIEW" for d in stats)


def test_shared_policy_rejects_all_408os_hosts():
    policy = ReferenceSourcePolicy()
    for url in ("https://www.408os.cn/analysis", "https://408os.cn/analysis",
                "https://www.408os.cn.attacker.invalid/x", "https://api.408os.cn/x"):
        with pytest.raises(ValueError, match="^SOURCE_HOST_NOT_ALLOWED$"):
            policy.validate_url(url)


@pytest.mark.parametrize("query,expected", [
    ("什么是栈", "real-knowledge-8dd03a037f13"),
    ("页面置换算法 Belady", "real-knowledge-944b2331372b"),
    ("TCP 三次握手 过程", "real-knowledge-6acf9aa564af"),
])
def test_concept_questions_still_rank_concept_material_first(corpus, query, expected):
    assert top_documents(corpus, query)[0] == expected


@pytest.mark.parametrize("query,subject,expected", [
    ("树与二叉树在408真题里考多少分", "数据结构", "stats408-chapter-ds-06"),
    ("操作系统进程管理考得多吗", "操作系统", "stats408-chapter-os-02"),
    ("408哪些章节考得最多", None, "stats408-overview"),
])
def test_archived_statistics_cannot_be_retrieved_or_cited(corpus, query, subject, expected):
    for search in (corpus.lexical, corpus.bm25):
        assert all(not d.archived_exam_statistics for d in search(query, "knowledge", 20, subject))
    with pytest.raises(ValueError):
        corpus.by_id[expected].reference()
