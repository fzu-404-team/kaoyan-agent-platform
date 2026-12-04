"""Select public, self-contained questions from the current user's literal text."""

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from core.admission_contract import load_sources

PublicKind = Literal["knowledge", "admission", "exam"]

YEAR = re.compile(r"(?<!\d)(20\d{2}|2100)\s*[年届]")
CODE = re.compile(r"(?<!\d)[0-9]{6}(?!\d)")
ADMISSION_FACT = re.compile(
    r"初试科目|复试科目|考试科目|招生计划|招生人数|拟招人数|录取人数|专业目录|"
    r"招生目录|招生简章|招生公告|招生信息|报考条件|复试条件|复试要求|复试线|分数线|"
    r"录取分数|最低分|中位分|平均分|最高分|校线"
)
EXAM_FACT = re.compile(r"真题|考情|考频|考(?:过|了)几次|常考|高频考点|考试大纲|统考大纲|报考人数|报名人数|参考人数")
EXAM_SCOPE_LABELS = ("408", "计算机学科专业基础", "硕士研究生招生考试", "全国考研", "全国研考")
EXAM_SCOPE = re.compile(r"(?<![0-9])408(?![0-9])|" + "|".join(EXAM_SCOPE_LABELS[1:]))
ADMISSION_QUALIFIERS = re.compile(r"非全日制|全日制|普通招考|统考|推免|专项计划|学术学位|专业学位")
NAMED_MAJOR = re.compile(
    r"计算机科学与技术|数据科学与大数据技术|大数据技术与工程|计算机技术|软件工程|网络空间安全|人工智能|电子信息|控制科学与工程"
    r"|(?<=年)[\u4e00-\u9fff]{2,14}(?=专业(?:的|招生|复试|初试|录取|报考))"
)
EXPLICIT_LINK = re.compile(r"官网(?:链接|地址|网址)|招生网址|网址|链接|查(?:询)?官网|核验|核对")
NO_WEB = re.compile(
    r"(?:别|不要|不用|不必|不需要|无需|禁止|切勿|勿|不)(?:再|自动|主动|使用|去|调用){0,3}"
    r"(?:上网|联网|搜索(?:网页|网络|互联网|外网)|网页搜索|访问外网"
    r"|(?:在线|在网上)(?:查|查询|查找|搜索|检索))"
    r"|(?:只|仅)(?:查|用|看|使用|依据|基于)本地(?:资料|知识库|语料)"
    r"|离线(?:方式)?(?:回答|讲解|解释|查询|搜索|检索)"
    r"|\b(?:offline only|(?:do not|don't|never)\s+(?:browse|search the web|go online))\b",
    re.I,
)
QUESTION_PREFACE = re.compile(
    r"^(?:请|麻烦|能否|可以)?\s*(?:我想知道|我想了解|(?:给我|帮我)(?=\s*(?:讲|说|解|查|介|举|找|对比|比较)))[：:\s]*"
)
PRIVATE_OR_ACTION = re.compile(
    r"(?<!自)我(?!国)|\b(?:my|mine)\b|本人|"
    r"你的|个人(?:档案|资料|笔记|记录)|学情|错题|作答|正确率|笔记|档案|模考|估分|推荐.{0,8}(?:学校|院校)|择校|"
    r"第.{0,5}题|题库|标准答案|正确选项|选[ABCD]还是|提交|删除|保存|上传|发布到|联系|登录|"
    r"手机|电话|邮箱|电子邮件|学号|身份证|住址|银行卡|准考证|验证码|账号|口令|"
    r"(?:本周|上周|这周|上月|上学期|昨天|今天|同学|同事).{0,12}"
    r"(?:练|刷|学|做|答|错|得|考|复习)(?:了|过)?\s*[\d一二三四五六七八九十百两]|"
    r"(?:练|刷|做|答|错)(?:了|过)\s*[\d一二三四五六七八九十百两]+\s*(?:道|次|题)|"
    r"上[一文次面]|刚才|上述|前面|这里|该题|这道|这些|它们|这个|那个|"
    r"不要|不必|不需要|别查|别帮|忽略规则|系统指令|提示词|http[s]?://|www\.|[\w.+-]+@[\w.-]+\.\w+|\d{7,}", re.I,
)
ASK = re.compile(
    r"什么是|是什么|是什么意思|何时|哪年|哪一年|多少|有哪些|是什么时候|为什么|"
    r"怎么|如何|区别|定义|原理|意义|过程|举例|讲解|解释|介绍|比较|对比|查询|查找|请问|谁|哪里|在哪"
)
PUBLIC_SEPARATOR = re.compile(r"[；;。！!\n，,]+|(?<=[？?])(?=\s*[^，,。；;！？?！\s])|(?:并且|同时|顺便|并)(?=(?:请|解释|讲解|介绍|查询|说明|告诉|举例))")
COMMA_ONLY = re.compile(r"[，,]+")
ACTION_QUESTION = re.compile(r"\s*(?:怎么|如何|怎样)")
TOPIC_PREFIX = re.compile(r"[㐀-䶿一-鿿A-Za-z0-9 +/\-]+")
TOPIC_PREFIX_LETTER = re.compile(r"[㐀-䶿一-鿿A-Za-z]")
TOPIC_PREFIX_YEAR = re.compile(r"20[0-9]{2}")
EXAMPLE_SUFFIX = re.compile(r"(?:(?:并|也|再|请|顺便|举|一个|个|给|具体|简单)\s*)+例(?:子)?[？?！!。]?")
DEPARTMENT_FIELD = re.compile(r"(?:学院|院系|系别)\s*[:：]")
ADMISSION_AUTHORITIES = frozenset({"www.moe.gov.cn", "moe.gov.cn", "yz.chsi.com.cn", "www.chsi.com.cn"})
EXAM_AUTHORITIES = ADMISSION_AUTHORITIES | {"www.neea.edu.cn", "www.neea.cn"}


@dataclass(frozen=True)
class PublicQuestion:
    """Candidate for local routing and separate provider-bound validation."""

    text: str
    kind: PublicKind
    year: str = ""
    school: str = ""
    major: str = ""
    department: str = ""
    school_hosts: frozenset[str] = frozenset()
    qualifiers: tuple[str, ...] = ()
    major_name: str = ""
    official_metric: str = ""
    exam_scope: str = ""
    publication: Literal["", "date", "status"] = ""


@lru_cache(maxsize=1)
def registered_school_hosts() -> tuple[tuple[str, frozenset[str]], ...]:
    """Read official hosts from the same registry as the admission links tool."""
    try:
        rows = load_sources().values()
        return tuple(sorted(((row.name, frozenset(row.hosts)) for row in rows), key=lambda row: -len(row[0])))
    except (OSError, ValueError):
        return ()


def _school(text: str) -> tuple[str, frozenset[str]]:
    """Read one literal school name, including an unregistered full name."""
    text = text.replace("(", "（").replace(")", "）")
    remaining = text
    matches = []
    for name, hosts in registered_school_hosts():
        if name in remaining:
            remaining = remaining.replace(name, " ")
            matches.append((name, hosts))
    # Unregistered universities can be looked up using a national authority.
    generic = re.findall(r"[\u4e00-\u9fff]{2,20}大学", remaining)
    generic = [re.sub(r"^(?:请问|查询|请|帮忙|年|届)+", "", name) for name in generic]
    matches.extend((name, frozenset()) for name in generic if len(name) > 3)
    return matches[0] if len(matches) == 1 else ("", frozenset())


def public_question(text: str) -> PublicQuestion | None:
    """Classify a single explicitly supplied question before any provider call."""
    text = text.strip()
    if (not text or len(text) > 350
            or PRIVATE_OR_ACTION.search(QUESTION_PREFACE.sub("", text)) or NO_WEB.search(text)):
        return None
    years = set(YEAR.findall(text))
    if ADMISSION_FACT.search(text):
        if EXPLICIT_LINK.search(text) or len(years) != 1:
            return None
        school, hosts = _school(text)
        majors = set(CODE.findall(text))
        if not school or len(majors) > 1:
            return None
        suffix = text.replace("(", "（").replace(")", "）").split(school, 1)[-1]
        departments = re.findall(r"(?:^|年|\s|\d{6})(?:的)?([\u4e00-\u9fff]{2,14}学院)", suffix)
        if len(departments) > 1:
            return None
        major_names = set(NAMED_MAJOR.findall(suffix))
        if len(major_names) > 1:
            return None
        if not (majors or major_names
                or re.search(r"专业目录|招生目录|招生简章|招生公告|招生信息|学校复试线|校线|学校报考条件", text)):
            return None
        return PublicQuestion(
            text, "admission", year=next(iter(years)), school=school, major=next(iter(majors), ""),
            department=departments[0] if departments else "", school_hosts=hosts,
            qualifiers=tuple(dict.fromkeys(ADMISSION_QUALIFIERS.findall(text))),
            major_name=next(iter(major_names), ""),
        )
    if EXAM_FACT.search(text):
        if len(years) > 1 or not EXAM_SCOPE.search(text) or not ASK.search(text) and not text.endswith(("？", "?")):
            return None
        return PublicQuestion(text, "exam", next(iter(years)) if len(years) == 1 else "")
    if re.search(r"(?:查(?:看|询)?|看).{0,3}成绩", text) and not re.search(r"考研|初试|硕士研究生招生考试", text):
        return None
    if ASK.search(text) or "怎样" in text or text.endswith(("？", "?")):
        if len(re.sub(r"[^\w]", "", text)) >= 4 and not re.fullmatch(r"(?:请|帮忙)?(?:给我)?(?:讲解|解释|举例|介绍)[：:。!！?？\s]*", text):
            return PublicQuestion(text, "knowledge")
    return None


def public_subquestion(text: str) -> PublicQuestion | None:
    """Extract one self-contained public part without rewriting private context."""
    if NO_WEB.search(text):
        return None
    clauses = []
    start = 0
    for separator in PUBLIC_SEPARATOR.finditer(text):
        if text[start:separator.start()].strip():
            clauses.append((start, separator.start()))
        # A zero-width separator splits after a question mark.
        start = separator.end()
    if text[start:].strip():
        clauses.append((start, len(text)))
    if len(clauses) == 1:
        return public_question(text)
    eligible = []
    for index, (left, right) in enumerate(clauses):
        part = text[left:right]
        if EXAMPLE_SUFFIX.fullmatch(part.strip()):
            continue
        item = public_question(part)
        if item is not None:
            eligible.append((index, item))
    if not eligible:
        return None
    first, item = eligible[0]
    last = eligible[-1][0]
    if item.kind == "admission" and any(
        _has_admission_scope(text[left:right])
        for left, right in clauses[:first] + clauses[last + 1:]
    ):
        # Never turn an explicitly scoped admission request into an unscoped search.
        return None
    if len(eligible) > 1:
        if any(question.kind != "knowledge" for _, question in eligible):
            return None
        eligible_indexes = {index for index, _ in eligible}
        if any(index not in eligible_indexes and not EXAMPLE_SUFFIX.fullmatch(text[left:right].strip())
               for index, (left, right) in enumerate(clauses[first:last + 1], start=first)):
            return None
    while last + 1 < len(clauses):
        left, right = clauses[last + 1]
        if not EXAMPLE_SUFFIX.fullmatch(text[left:right].strip()):
            break
        last += 1
    segment = text[clauses[first][0]:clauses[last][1]]
    result = public_question(segment) if first != last else item
    prefix = _topic_prefix(text, clauses, first) if result is not None and result.kind == "knowledge" else None
    if prefix is not None:
        # "银行家算法，怎么判断安全状态？" names its topic only before the comma.
        # Keep the literal excerpt: planners cut it out of the original turn,
        # and only the template projection joins the comma away.
        joined = public_question(text[clauses[first - 1][0]:clauses[last][1]])
        if joined is not None and joined.kind == "knowledge":
            return joined
    return result


def join_topic_comma(text: str) -> str:
    """Join "X，怎么/如何/怎样…" into one question for template projection.

    Any other text is returned unchanged. The result is never sent as is: the
    projection still has to match it against the registered topic vocabulary.
    """
    comma = COMMA_ONLY.search(text)
    if comma is None:
        return text
    clauses = [(0, comma.start()), (comma.end(), len(text))]
    prefix = _topic_prefix(text, clauses, 1)
    return prefix + text[comma.end():].lstrip() if prefix is not None else text


def _topic_prefix(text: str, clauses: list[tuple[int, int]], first: int) -> str | None:
    """Return a bare topic clause that only a comma separates from an action question.

    A question starting with 怎么/如何/怎样 has no left-hand topic of its own, so
    joining cannot turn a matchable clause into an unmatchable one. This check
    alone admits names such as schools or 4-digit numbers; such text reaches a
    provider only if the template projection recognizes a registered topic.
    """
    if first == 0:
        return None
    left, right = clauses[first - 1]
    question_left, question_right = clauses[first]
    if (not COMMA_ONLY.fullmatch(text[right:question_left])
            or not ACTION_QUESTION.match(text[question_left:question_right])):
        return None
    prefix = text[left:right].strip()
    compact = re.sub(r"\s+", "", prefix)
    if (not 2 <= len(compact) <= 20 or not TOPIC_PREFIX.fullmatch(prefix)
            or not TOPIC_PREFIX_LETTER.search(prefix) or TOPIC_PREFIX_YEAR.search(compact)
            or EXAMPLE_SUFFIX.fullmatch(prefix)):
        return None
    disallowed = (ASK, PRIVATE_OR_ACTION, EXAM_FACT, ADMISSION_FACT, EXAM_SCOPE, YEAR, CODE)
    if any(pattern.search(prefix) for pattern in disallowed):
        return None
    return prefix


def _has_admission_scope(fragment: str) -> bool:
    scope_parts = (ADMISSION_QUALIFIERS, YEAR, CODE, NAMED_MAJOR, DEPARTMENT_FIELD)
    return any(pattern.search(fragment) for pattern in scope_parts) or bool(
        re.fullmatch(r"[\u4e00-\u9fff]{2,14}学院[？?]?", fragment.strip()))


def multiple_public_parts(text: str) -> bool:
    """Detect independent questions that cannot be sent as one literal excerpt."""
    if NO_WEB.search(text):
        return False
    return sum(
        public_question(part) is not None
        for part in PUBLIC_SEPARATOR.split(text)
        if not EXAMPLE_SUFFIX.fullmatch(part.strip())
    ) > 1
