"""Build native web search requests from server-owned public vocabulary."""

import re
from collections import Counter
from collections.abc import Iterator
from functools import lru_cache
from typing import Literal

from core.public_questions import (
    ADMISSION_FACT,
    ADMISSION_QUALIFIERS,
    EXAM_FACT,
    EXAM_SCOPE_LABELS,
    EXAMPLE_SUFFIX,
    NO_WEB,
    PRIVATE_OR_ACTION,
    PUBLIC_SEPARATOR,
    PublicQuestion,
    join_topic_comma,
    registered_school_hosts,
)
from exam_priority import default_reference
from retrieval import SEARCHABLE_STATUSES, Corpus, Document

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
KNOWLEDGE_PREFACE = (
    r"(?:请问|请帮我|帮我|给我|请|麻烦)?(?P<lead_example>用(?:一个)?(?:具体)?例子)?"
    r"(?:(?:讲解|解释|介绍|说明)(?:一下)?)?(?:什么是)?[:：]?"
)
KNOWLEDGE_EXAMPLE = r"(?P<trailing_example>(?:并|再)?举(?:一个|个)?(?:具体)?例(?:子)?)?"
KNOWLEDGE_QUERY = re.compile(
    KNOWLEDGE_PREFACE + r"(?P<topic>.+?)(?:是什么意思|是什么|怎么工作|的基本原理|的原理)?"
    + KNOWLEDGE_EXAMPLE
)
TOPIC_PAIR_QUERY = re.compile(
    KNOWLEDGE_PREFACE + r"(?P<pair>.+?)(?P<definition>是什么)?(?:呢)?" + KNOWLEDGE_EXAMPLE
)
TOPIC_ACTION = re.compile(r"(?:怎么|如何|怎样)(?:判断|计算|求|实现|避免|检测|解决|处理|选择|确定|保证|工作)")
TOPIC_LOCATION = re.compile(r"[中里]")
CORPUS_LABEL = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fffA-Za-z0-9 +/\-]+")
CORPUS_LABEL_LETTER = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fffA-Za-z]")
CORPUS_LABEL_YEAR = re.compile(r"20[0-9]{2}")
CORPUS_TEXT_MIN_LENGTH = 3
CORPUS_TEXT_MAX_LENGTH = 12
CORPUS_TEXT_MIN_DOCUMENTS = 2
CORPUS_UNLABELED = frozenset({"待标注", "未标注", "暂无标签"})
CORPUS_TEXT_STOPWORDS = frozenset({
    "运行", "数据", "方法", "时间", "结构", "情况", "问题", "结果", "过程", "系统", "基本操作",
    "以下", "下列", "上述", "下述", "其中", "关于", "所示", "叙述", "描述", "说法", "正确",
    "错误", "选项", "答案", "图所示", "对应", "应用", "实现方式", "实现方法", "操作方法", "处理方法",
    "具体实现", "主要功能", "主要目的", "基本概念", "基本原理", "使用方法", "实验结果", "执行结果",
    "某系统", "某进程", "某计算机", "操作系统中", "计算机系统中", "执行时间", "运行时间",
    "总时间", "所需时间", "处理时间", "时间内", "最长时间", "最短时间",
    "可以用", "之后再", "一般情况下", "执行指令", "以下序列", "操作序列", "计算机网络中",
    "close", "closed", "time",
})
CORPUS_TEXT_BOUNDARY = re.compile(
    r"[^\u3400-\u4dbf\u4e00-\u9fffA-Za-z0-9+/\-]+|"
    r"可以(?:使用|采用|用)?|可(?:用于|以|用来)|需要|必须|应该|不必|无需|不得|不能|"
    r"方法是|分别为|可分为|可以分为|定义为|表示为|称之为|称为|作为|是指|就是|"
    r"之后再|然后|接下来|随后|因此|所以|如果|否则|例如|比如|为了|从而|其中|同时|"
    r"什么是|是什么|为什么|为何|何时|如何|怎样|怎么|哪(?:一|个|项|些|种)|多少|是否|"
    r"使用|采用|选择(?!排序|器|性)|根据|依据|利用|进行|通过|判断(?!条件)|描述|"
    r"发出|对应于|可分配|则该算法|该算法|处于|变为|转为|发生|进入|属于|建立(?=连接)|实现(?!方式|方法|机制)|"
    r"执行(?!时间|阶段|周期|顺序|流程|方式)|访存时|[的了]"
)
CORPUS_TEXT_EDGE = re.compile(
    r"^(?:试问|请问|设一|对于|关于|已知|下列|以下|此时|将(?!来)|当(?!前|量)|是(?!非)|"
    r"在(?!线|途|地)|对(?!称|象|偶|角|等|齐)|(?:计算机(?:主存)?|主存)(?=按)|"
    r"[一两二三四五六七八九十\d]+[个种条张项棵台套]|"
    r"若|则|且|并|应(?!用|答|对)|该|某|各|每)+"
    r"|(?:的是|如下|所示|为|是|时|后|前|吗|呢)+$"
)
CORPUS_TEXT_PROSE = re.compile(
    r"下列|以下|哪项|哪个|哪种|叙述|说法|不正确|不可能|最有可能|正确的是|忽略|"
    r"[一两三四五六七八九十\d][个种]|第[一二三四五六七八九十\d]|[吗呢]$|"
    r"^(?:[条个种项张为]|用(?!户)|下[一两三]|几次|位定长|系统为|(?:增加|减少)\d)|"
    r"^\d+(?:位|字节|页|条|帧|块|周期)$"
)
CORPUS_TEXT_TERM_ENDINGS = (
    "术语", "表", "树", "堆", "栈", "图", "链", "队列", "序列", "排序", "检索", "查找", "遍历",
    "算法", "散列", "映射", "矩阵", "模型", "结构", "码", "编码", "指令", "地址", "指针",
    "位", "位数", "字长", "寄存器", "控制器", "存储器", "运算器", "总线", "接口", "中断",
    "周期", "向量", "缓存", "主存", "外存", "内存", "缓冲区", "页", "页框", "页号", "分区", "编址",
    "文件", "索引", "目录", "磁盘", "簇", "磁道", "扇区", "进程", "线程", "调度", "状态",
    "锁", "信号量", "临界区", "资源", "分配", "回收", "协议", "报文", "分组", "帧", "数据包",
    "端口", "路由", "网关", "网络", "服务", "服务器", "连接", "控制", "窗口", "机制", "模式",
    "异常", "缺页", "命中", "传输", "转发", "传播", "时延", "延迟", "带宽", "速率", "容量",
    "时间", "复杂度", "性能", "计算", "运算", "校验", "标记", "置换", "访问", "同步",
    "系统", "计数器", "机器数", "指令集", "格式", "定律", "定理", "效应", "光谱", "函数",
    "存储", "态", "布局", "拓扑", "策略", "分片",
)
CORPUS_TEXT_ACRONYM = re.compile(
    r"(?![A-F]{3,}$|[IVX]{3,}$|[0-9A-F]{4,}H$|.*[0-9]{3}|.*/[0-9]+$)[A-Z][A-Z0-9+/\-]+"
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
def _builtin_topic_labels() -> dict[str, str]:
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


@lru_cache(maxsize=1)
def _topic_labels(corpus: Corpus | None = None) -> dict[str, str]:
    """Use the loaded release as the cache key and retain built-in label precedence."""
    labels = _builtin_topic_labels().copy()
    if corpus is not None:
        _add_corpus_labels(labels, corpus)
    return labels


def _add_corpus_labels(labels: dict[str, str], corpus: Corpus) -> None:
    schools = tuple(_compact(name).casefold() for name, _ in registered_school_hosts())
    if not schools:
        # An unavailable registry prevents checking newly added names for school references.
        return
    school_pattern = re.compile("|".join(map(re.escape, schools)))
    document_counts: Counter[str] = Counter()
    text_labels: dict[str, str] = {}
    titles: dict[str, str] = {}
    for document in _public_corpus_documents(corpus):
        for candidate in _metadata_candidates(document):
            if term := _corpus_label(candidate, school_pattern):
                labels.setdefault(*term)
        if term := _title_label(document.title, school_pattern):
            titles.setdefault(*term)
        # The title and body of one published item share a single vote.
        terms = dict(
            term for fragment in _text_fragments(document.title + "\n" + document.content)
            if (term := _text_label(fragment, school_pattern))
        )
        document_counts.update(terms.keys())
        for key, label in terms.items():
            text_labels.setdefault(key, label)
    for key, label in titles.items():
        labels.setdefault(key, label)
    for key, label in text_labels.items():
        if document_counts[key] >= CORPUS_TEXT_MIN_DOCUMENTS:
            labels.setdefault(key, label)


def _public_corpus_documents(corpus: Corpus) -> Iterator[Document]:
    return (
        document for document in corpus.documents
        if document.domain in {"knowledge", "question"} and document.source_review_status in SEARCHABLE_STATUSES
        and document.id not in corpus.archived_exam_ids
    )


def _metadata_candidates(document: Document) -> Iterator[str]:
    if document.domain == "question":
        point = document.metadata["knowledgePoint"]
        indexed = "\n".join(_compact(line).casefold() for line in [document.title, *document.content.splitlines()])
        yield point
        yield from (
            word for word in document.keywords
            if word != point and _compact(word).casefold() in indexed
        )
    else:
        yield from document.keywords


def _corpus_label(candidate: str, schools: re.Pattern[str]) -> tuple[str, str] | None:
    label = re.sub(r" +", " ", candidate.strip())
    if not CORPUS_LABEL.fullmatch(label):
        return None
    key = _compact(label).casefold()
    if (not 2 <= len(key) <= 20 or not CORPUS_LABEL_LETTER.search(key)
            or (len(key) < 3 and key.isascii() and key.isalnum())
            or key in CORPUS_UNLABELED or CORPUS_LABEL_YEAR.search(key) or schools.search(key)
            or EXAM_FACT.search(key) or ADMISSION_FACT.search(key)
            or PRIVATE_OR_ACTION.search(label) or PRIVATE_OR_ACTION.search(key)
            or NO_WEB.search(label) or NO_WEB.search(key)):
        return None
    return key, label


def _title_label(title: str, schools: re.Pattern[str]) -> tuple[str, str] | None:
    compact = title.replace(" ", "")
    if (CORPUS_TEXT_BOUNDARY.search(compact) or CORPUS_TEXT_PROSE.search(compact)
            or CORPUS_TEXT_EDGE.search(compact)):
        return None
    term = _corpus_label(title, schools)
    return term if term and term[0] not in CORPUS_TEXT_STOPWORDS else None


def _text_fragments(text: str) -> Iterator[str]:
    for part in CORPUS_TEXT_BOUNDARY.split(text):
        if part:
            yield CORPUS_TEXT_EDGE.sub("", part)


def _text_label(fragment: str, schools: re.Pattern[str]) -> tuple[str, str] | None:
    if (not CORPUS_TEXT_MIN_LENGTH <= len(fragment) <= CORPUS_TEXT_MAX_LENGTH
            or fragment.casefold() in CORPUS_TEXT_STOPWORDS or CORPUS_TEXT_PROSE.search(fragment)
            or not (fragment.endswith(CORPUS_TEXT_TERM_ENDINGS) or CORPUS_TEXT_ACRONYM.fullmatch(fragment))):
        return None
    return _corpus_label(fragment, schools)


def _standalone_label(topic: str, labels: dict[str, str]) -> str | None:
    if len(topic) <= 2:
        return _builtin_topic_labels().get(topic)
    return labels.get(topic)


def _comparison_label(topic: str, labels: dict[str, str]) -> str | None:
    match = TOPIC_COMPARISON.fullmatch(topic)
    if match is None:
        return None
    pair = match[1]
    # A registered term can contain a conjunction, such as 栈和队列.
    for separator in TOPIC_SEPARATOR.finditer(pair):
        left = _standalone_label(pair[:separator.start()], labels)
        right = _standalone_label(pair[separator.end():], labels)
        if left and right:
            return f"{left}与{right}的区别"
    return None


def _pair_labels(match: re.Match[str], labels: dict[str, str]) -> tuple[str, str] | None:
    pair = match["pair"].casefold()
    definition = match["definition"] is not None
    connector = TOPIC_LOCATION if definition else TOPIC_ACTION
    # A registered name can itself contain 中 or 里. Check each split against both names.
    for separator in connector.finditer(pair):
        left_key = pair[:separator.start()]
        left = labels.get(left_key)
        tail = pair[separator.end():]
        right = labels.get(tail) or labels.get(tail.removeprefix("的") if definition else tail.removesuffix("的"))
        # Deduplicating a repeated short corpus label would send it on its own.
        if left and right and (left != right or _standalone_label(left_key, labels)):
            return left, right
    return None


def _knowledge_query(text: str, corpus: Corpus | None = None) -> PublicQuestion | None:
    topics = []
    example = False
    labels = _topic_labels(corpus)
    for part in filter(None, map(_compact, PUBLIC_SEPARATOR.split(text))):
        if topics and EXAMPLE_SUFFIX.fullmatch(part):
            example = True
            continue
        match = KNOWLEDGE_QUERY.fullmatch(part)
        if match is None:
            return None
        topic = match["topic"].casefold()
        label = _standalone_label(topic, labels) or _comparison_label(topic, labels)
        if label is not None:
            topics.append(label)
        else:
            match = TOPIC_PAIR_QUERY.fullmatch(part)
            if match is None or (pair := _pair_labels(match, labels)) is None:
                return None
            topics.extend(pair)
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


def project_web_question(question: PublicQuestion, *, corpus: Corpus | None = None) -> PublicQuestion | None:
    """Return one template-built public question or refuse unrecognized input."""
    original = question.text
    if not original or len(original) > 350 or NO_WEB.search(original):
        return None
    if question.kind == "knowledge":
        return _knowledge_query(join_topic_comma(original), corpus)
    if question.kind == "admission":
        return _admission_query(_compact(original))
    if question.kind == "exam":
        return _exam_query(_compact(original))
    return None
