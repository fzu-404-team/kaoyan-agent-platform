"""Build native web search requests from server-owned public vocabulary."""

import re
from functools import lru_cache
from typing import Literal

from core.public_questions import (
    ADMISSION_FACT,
    ADMISSION_QUALIFIERS,
    EXAM_SCOPE_LABELS,
    EXAMPLE_SUFFIX,
    NO_WEB,
    PUBLIC_SEPARATOR,
    PublicQuestion,
    registered_school_hosts,
)
from exam_priority import default_reference

TOPICS = {
    "RAG": ("检索增强生成", "RAG基本原理", "RAG如何工作"),
    "大语言模型的基本原理": ("大模型", "大模型基本原理", "大语言模型", "大语言模型基本原理", "LLM"),
    "Transformer 自注意力": ("Transformer", "自注意力", "自注意力机制"),
    "神经网络": ("神经网络基本原理",),
    "TCP": ("TCP协议",),
    "TCP 三次握手": ("三次握手", "TCP三次握手", "TCP3次握手"),
    "TCP 的可靠传输机制": ("TCP如何保证可靠传输", "TCP可靠传输", "TCP可靠传输原理"),
    "TCP 重传的适用条件": ("TCP重传", "TCP重传的适用条件"),
    "DNS": ("域名系统", "DNS协议"),
    "DNS 递归查询与迭代查询的区别": ("DNS递归查询和迭代查询的区别", "DNS递归解析和迭代解析的区别"),
    "Cache 局部性": ("Cache", "缓存局部性"),
    "二分查找": ("折半查找",),
    "极光颜色的成因": ("极光", "极光为什么会有不同颜色"),
}
KNOWLEDGE_QUERY = re.compile(
    r"(?:请问|请帮我|帮我|给我|请|麻烦)?(?P<lead_example>用(?:一个)?(?:具体)?例子)?"
    r"(?:(?:讲解|解释|介绍|说明)(?:一下)?)?(?:什么是)?[:：]?"
    r"(?P<topic>.+?)(?:是什么意思|是什么|怎么工作|的基本原理|的原理)?"
    r"(?P<trailing_example>(?:并|再)?举(?:一个|个)?(?:具体)?例(?:子)?)?"
)
TOPIC_COMPARISON = re.compile(r"(.+)(?:的区别|有(?:什么|何)区别)")
TOPIC_SEPARATOR = re.compile(r"[与和跟]")
YEAR_VALUE = r"(?:20[0-9]{2}|2100)"
MAJORS = {word: word for word in (
    "081200", "085404", "083500", "083900", "085405", "085410", "085411", "085412",
    "计算机科学与技术", "计算机技术", "软件工程", "网络空间安全", "人工智能",
    "电子信息", "大数据技术与工程", "控制科学与工程",
)}
DEPARTMENTS = {word: word for word in (
    "计算机学院", "计算机科学与技术学院", "软件学院", "人工智能学院", "网络空间安全学院",
    "信息学院", "电子信息学院", "信息科学与工程学院", "电子信息工程学院",
)}
ADMISSION_METRICS = {word: word for word in ADMISSION_FACT.pattern.split("|")}
SCOPES = {word: word for word in ADMISSION_QUALIFIERS.pattern.split("|")}
EXAMS = {word: word for word in EXAM_SCOPE_LABELS}
EXAM_METRICS = {word: word for word in (
    "考试大纲", "统考大纲", "报名人数", "报考人数", "参考人数", "真题",
)}
FACT_END = r"(?P<ending>何时发布|什么时候发布|是否已发布|是否发布|已发布了吗|发布了吗|是什么|有哪些|是多少|多少)?"
ADMISSION_QUERY = re.compile(
    rf"(?:请问|请查询|查询|查一下)?"
    rf"(?:(?P<before>{YEAR_VALUE})[年届]@school@|@school@(?:的)?(?P<after>{YEAR_VALUE})[年届])(?:的)?"
    rf"(?:(?P<department>{'|'.join(DEPARTMENTS)})(?:的)?)?"
    rf"(?:(?P<major>{'|'.join(MAJORS)})(?:专业)?(?:的)?)?"
    rf"(?:(?P<scope>{'|'.join(SCOPES)})(?:的)?)?"
    rf"(?P<fact>{'|'.join(ADMISSION_METRICS)}){FACT_END}"
)
EXAM_QUERY = re.compile(
    rf"(?:请问|请查询|查询|查一下)?(?:(?P<year>{YEAR_VALUE})[年届])?"
    rf"(?P<exam>{'|'.join(EXAMS)})(?:的)?(?P<fact>{'|'.join(EXAM_METRICS)}){FACT_END}"
)
SCHOOL_WIDE_FACTS = frozenset(("招生简章", "招生目录", "招生公告", "招生信息", "专业目录"))


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text).rstrip("。?!？！")


@lru_cache(maxsize=1)
def _topic_labels() -> dict[str, str]:
    labels = {}
    try:
        reference = default_reference()
        labels.update((_compact(word).casefold(), word) for word, _ in reference.keywords)
        labels.update((_compact(chapter.name).casefold(), chapter.name) for chapter in reference.chapters)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    for label, aliases in TOPICS.items():
        labels.update((_compact(name).casefold(), label) for name in (label, *aliases))
    return labels


def _comparison_label(topic: str, labels: dict[str, str]) -> str | None:
    match = TOPIC_COMPARISON.fullmatch(topic)
    if match is None:
        return None
    pair = match[1]
    # A registered term can contain a conjunction, such as 栈和队列.
    for separator in TOPIC_SEPARATOR.finditer(pair):
        left = labels.get(pair[:separator.start()])
        right = labels.get(pair[separator.end():])
        if left and right:
            return f"{left}与{right}的区别"
    return None


def _knowledge_query(text: str) -> PublicQuestion | None:
    topics = []
    example = False
    labels = _topic_labels()
    for part in filter(None, map(_compact, PUBLIC_SEPARATOR.split(text))):
        if topics and EXAMPLE_SUFFIX.fullmatch(part):
            example = True
            continue
        match = KNOWLEDGE_QUERY.fullmatch(part)
        if match is None:
            return None
        topic = match["topic"].casefold()
        label = labels.get(topic) or _comparison_label(topic, labels)
        if label is None:
            return None
        topics.append(label)
        example = example or bool(match["lead_example"] or match["trailing_example"])
    if not topics:
        return None
    target = "；".join(dict.fromkeys(topics))
    prefix = "请用具体例子讲解" if example else "请讲解"
    return PublicQuestion(f"{prefix}：{target}。", "knowledge")


def _publication_mode(ending: str | None) -> Literal["", "date", "status"]:
    if ending in {"何时发布", "什么时候发布"}:
        return "date"
    if ending in {"是否已发布", "是否发布", "已发布了吗", "发布了吗"}:
        return "status"
    return ""


def _public_fact(target: str, fact: str, mode: str) -> str:
    suffix = {"date": "何时发布", "status": "是否已发布", "": ""}[mode]
    return f"请核对{target}的公开{fact}{suffix}。"


def _admission_query(text: str) -> PublicQuestion | None:
    for school, hosts in registered_school_hosts():
        school_key = _compact(school)
        if school_key not in text:
            continue
        match = ADMISSION_QUERY.fullmatch(text.replace(school_key, "@school@", 1))
        if match is None:
            continue
        year = str(int(match["before"] or match["after"]))
        major = MAJORS.get(match["major"] or "", "")
        department = DEPARTMENTS.get(match["department"] or "", "")
        scope = SCOPES.get(match["scope"] or "", "")
        fact = ADMISSION_METRICS[match["fact"]]
        if not major and fact not in SCHOOL_WIDE_FACTS:
            return None
        target = f"{school}{year}年{department}{major}{scope}"
        mode = _publication_mode(match["ending"])
        return PublicQuestion(_public_fact(target, fact, mode), "admission", year=year, school=school,
                              major=major if major.isascii() else "", department=department,
                              school_hosts=hosts, qualifiers=(scope,) if scope else (),
                              major_name=major if not major.isascii() else "", official_metric=fact,
                              publication=mode)
    return None


def _exam_query(text: str) -> PublicQuestion | None:
    match = EXAM_QUERY.fullmatch(text)
    if match is None:
        return None
    year = str(int(match["year"])) if match["year"] else ""
    when = f"{year}年" if year else ""
    exam = EXAMS[match["exam"]]
    fact = EXAM_METRICS[match["fact"]]
    mode = _publication_mode(match["ending"])
    return PublicQuestion(_public_fact(when + exam, fact, mode), "exam", year=year,
                          official_metric=fact, exam_scope=exam, publication=mode)


def project_web_question(question: PublicQuestion) -> PublicQuestion | None:
    """Return one template-built public question or refuse unrecognized input."""
    original = question.text
    if not original or len(original) > 350 or NO_WEB.search(original):
        return None
    if question.kind == "knowledge":
        return _knowledge_query(original)
    if question.kind == "admission":
        return _admission_query(_compact(original))
    if question.kind == "exam":
        return _exam_query(_compact(original))
    return None
