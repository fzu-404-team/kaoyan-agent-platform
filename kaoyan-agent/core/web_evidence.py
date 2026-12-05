"""Validate the sources actually cited by DeepSeek's native textual search."""

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

from core.errors import InvalidModelOutput, ModelUnavailable
from core.public_questions import (
    ADMISSION_AUTHORITIES, ADMISSION_QUALIFIERS, CODE, EXAM_AUTHORITIES, EXAM_SCOPE,
    EXAM_SCOPE_LABELS, PublicQuestion,
)
from grounding import sentences
from schemas import Reference
from source_policy import ReferenceSourcePolicy, exam_statistics_url, knowledge_source_label

# RFC 2606 reserves these hostnames for examples. A scheme, path or Markdown
# link still makes the same hostname ineligible for answer prose.
EXAMPLE_DNS_HOST = r"(?:[a-z0-9-]+\.)*(?:example\.(?:com|net|org)|example)\.?"
RAW_LINK = re.compile(
    rf"https?://|www\.(?!{EXAMPLE_DNS_HOST}(?![a-z0-9_.:/?#@%\-]))|408os\s*\.\s*cn|\]\s*\(",
    re.I,
)
REFERENCE_HEADINGS = "参考资料|参考文献|参考来源|资料来源|引用来源"
REFERENCE_FOOTER = re.compile(
    rf"(?m)^[ \t]*(?:#{{1,6}}[ \t]+)?(?:\*\*)?(?:{REFERENCE_HEADINGS})"
    r"(?:\*\*)?[：:]?(?:\*\*)?[ \t]*$"
)
PARAGRAPH_BREAK = re.compile(r"\r?\n(?:[ \t]*\r?\n)+")
MARKDOWN_REFERENCE_LINK = r"\[[^\[\]\r\n]+\]\(https?://(?:[^\s()<>]|\([^\s()<>]*\))+\)"
REFERENCE_LABEL = rf"(?:{REFERENCE_HEADINGS}|参考出处|出处|来源)"
REFERENCE_LABEL_END = r"[ \t]*(?:[：:]|\r?\n)"
REFERENCE_SEPARATOR = r"[；;、，,。\s]"
REFERENCE_LINK_PARAGRAPH = re.compile(
    rf"(?:[ \t]*(?:#{{1,6}}[ \t]+)?(?:{REFERENCE_LABEL}{REFERENCE_LABEL_END}"
    rf"|\*\*{REFERENCE_LABEL}(?:\*\*{REFERENCE_LABEL_END}|[ \t]*[：:]\*\*)))?"
    rf"(?:{REFERENCE_SEPARATOR}*(?:(?:[0-9]+\.|[-*])[ \t]*)?{MARKDOWN_REFERENCE_LINK})+"
    rf"{REFERENCE_SEPARATOR}*",
    re.I,
)
TITLE_TEXT = re.compile(r"[A-Za-z]+|[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002fa1f]")
TITLE_CODE = re.compile(r"[=;{}]|\b[A-Za-z_]\w*\([^()\n]*\)")
RECORD_YEAR = re.compile(r"(?<!\d)(20\d{2}|2100)\s*(?:届|级|年(?!\s*\d{1,2}\s*月))")
OFFICIAL_NUMBER_METRICS = frozenset((
    "招生计划", "招生人数", "拟招人数", "录取人数", "复试线", "分数线",
    "录取分数", "最低分", "中位分", "平均分", "最高分", "校线",
    "报名人数", "报考人数", "参考人数",
))
UNVERIFIED_RECORD = re.compile(
    r"网传|传闻|误传|未经证实|未予证实|尚未确定|待核实|暂无公布|不实|仅(?:作|供)示例|假设|此说法不正确"
)
PUBLICATION_DATE = re.compile(r"(?:20[0-9]{2}|2100)(?:年[0-9]{1,2}月[0-9]{1,2}[日号]|[-/][0-9]{1,2}[-/][0-9]{1,2})")
CHSI_CATALOG_QUERY = re.compile(r"(?:schCode=[0-9]{5}&zsgsId=[0-9]{1,15}|zsgsId=[0-9]{1,15}&schCode=[0-9]{5})")


@dataclass(frozen=True)
class WebKnowledgeAnswer:
    """Complete prose accompanied by checked original-source references."""

    answer: str
    references: list[Reference]
    partial: bool = False


def _source_label(url: str, question: PublicQuestion) -> str | None:
    """Use original publishers and the exact school or national authority."""
    if question.kind == "knowledge":
        return knowledge_source_label(url)
    try:
        parsed = urlsplit(url)
        public_catalog = (parsed.hostname == "yz.chsi.com.cn"
                          and parsed.path == "/zsgs/zsjz/detail.action"
                          and CHSI_CATALOG_QUERY.fullmatch(parsed.query))
        if (parsed.port not in (443, None) or not parsed.path.strip("/")
                or (parsed.query and not public_catalog) or "%" in parsed.path or "\\" in parsed.path or any(
            part in {".", ".."} for part in parsed.path.split("/")
        )):
            return None
    except ValueError:
        return None
    if question.kind == "exam":
        return "考试机构公开资料" if parsed.hostname in EXAM_AUTHORITIES else None
    return "招生单位公开资料" if parsed.hostname in ADMISSION_AUTHORITIES | question.school_hosts else None


def _exam_scopes(text: str) -> set[str]:
    return {"408" if term in {"408", "计算机学科专业基础"} else "全国研考" for term in EXAM_SCOPE.findall(text)}


def _normalized_statement(text: str) -> str:
    return re.sub(r"\s+", "", text).rstrip("。.!！?？;；")


def _is_number_statement(question: PublicQuestion, claim: str) -> bool:
    metric = re.escape(question.official_metric)
    exam_names = [label for label in EXAM_SCOPE_LABELS if _exam_scopes(label) == _exam_scopes(question.exam_scope)]
    prefix_fields = [question.school, question.department, question.major, question.major_name,
                     *question.qualifiers, *exam_names, "的", "专业", "总"]
    if question.year:
        prefix_fields.extend((question.year + "年", question.year + "届", question.year + "级"))
    prefix = "|".join(re.escape(_normalized_statement(field)) for field in prefix_fields if field)
    return bool(re.fullmatch(
        rf"(?:{prefix})*{metric}(?:为|是|共计|合计|计|[:：])?[0-9]+(?:\.[0-9]+)?(?:万?人|分)", claim,
    ))


def _supports_official_fact(question: PublicQuestion, claim: str, title: str, snippet: str) -> bool:
    """Require a complete observed statement and an independently matching public scope."""
    claim_text = _normalized_statement(claim)
    exam_scope = _exam_scopes(question.exam_scope)
    # A detached qualifier or correction can follow a period. The entire
    # search excerpt must support the short statement before it is published.
    if (not question.official_metric or question.official_metric not in claim
            or _normalized_statement(snippet) != claim_text or UNVERIFIED_RECORD.search(title + "\n" + snippet)):
        return False
    if question.publication:
        if not re.search(r"发布|公布", claim_text):
            return False
        if question.publication == "date" and not PUBLICATION_DATE.search(claim_text):
            return False
    elif question.official_metric in OFFICIAL_NUMBER_METRICS and not _is_number_statement(question, claim_text):
        return False
    years = set(RECORD_YEAR.findall(snippet)) or set(RECORD_YEAR.findall(title))
    majors = set(CODE.findall(snippet)) or set(CODE.findall(title))
    if question.year and years != {question.year} or question.major and majors != {question.major}:
        return False
    evidence = title + "\n" + snippet
    if any(name and name not in evidence for name in (question.school, question.department, question.major_name)):
        return False
    if question.kind == "admission":
        return set(ADMISSION_QUALIFIERS.findall(evidence)) == set(question.qualifiers)
    return bool(exam_scope) and _exam_scopes(evidence) == exam_scope


def _statements(text: str) -> list[str]:
    """Split English sentence punctuation without splitting decimal numbers."""
    return [claim for part in re.split(r"(?<=\.)(?=\s|[\u4e00-\u9fff])", text)
            for claim in sentences(part)]


def _statement_spans(answer: str) -> list[tuple[int, int, str]]:
    spans = []
    position = 0
    for claim in _statements(answer):
        start = answer.index(claim, position)
        position = start + len(claim)
        if any(char.isalnum() for char in claim):
            end = start + len(claim.rstrip("。.!！?？;；"))
            spans.append((start, end, claim))
    return spans


def _reference_title(url: str, title: str) -> str:
    if sum(map(len, TITLE_TEXT.findall(title))) >= 4 and not TITLE_CODE.search(title):
        return title.strip()
    parsed = urlsplit(url)
    host = parsed.hostname or parsed.netloc
    filename = parsed.path.rsplit("/", 1)[-1]
    return f"{host} · {filename}" if filename else host


def _include_later_statements_on_line(
    answer: str, spans: list[tuple[int, int, str]], removed: set[int],
) -> None:
    previous_end = 0
    for index, (start, _, claim) in enumerate(spans):
        if index - 1 in removed and "\n" not in answer[previous_end:start]:
            removed.add(index)
        previous_end = start + len(claim)


def _remove_statements(answer: str, spans: list[tuple[int, int, str]], removed: set[int]) -> str:
    # Work backwards so every deletion still uses original offsets.
    for index in sorted(removed, reverse=True):
        start, _, claim = spans[index]
        before = answer[:start]
        after = answer[start + len(claim):].lstrip("。.!！?？;；")
        left, right = before.rstrip(), after.lstrip()
        left_gap = before[len(left):]
        right_gap = after[:len(after) - len(right)]
        # Preserve the paragraph break at the join without doubling adjacent gaps.
        gap = max((right_gap, left_gap), key=lambda space: space.count("\n"))
        if "\n" not in gap:
            gap = " " if left_gap or right_gap else ""
        elif "\n" in right_gap:
            # Keep the surviving line's indentation even if the left gap is longer.
            gap = gap[:gap.rfind("\n") + 1] + right_gap.rsplit("\n", 1)[1]
        answer = left + gap + right
    return answer.strip()


def _strip_reference_footer(answer: str) -> str:
    """Remove a final link-only paragraph or a standalone reference heading and its footer."""
    trimmed = answer.rstrip()
    paragraphs = PARAGRAPH_BREAK.split(trimmed)
    footer = paragraphs[-1]
    if len(paragraphs) > 1 and REFERENCE_LINK_PARAGRAPH.fullmatch(footer):
        answer = trimmed.removesuffix(footer)
    return REFERENCE_FOOTER.split(answer, maxsplit=1)[0]


def verified_web_answer(message: dict, policy: ReferenceSourcePolicy, question: PublicQuestion) -> WebKnowledgeAnswer:
    """Check source provenance, ordinary citation coverage and official facts."""
    answer = message.get("content")
    check_official_facts = question.kind != "knowledge"
    if not isinstance(answer, str):
        raise InvalidModelOutput("web_answer_invalid")
    content_length = len(answer)
    if not check_official_facts:
        answer = _strip_reference_footer(answer)
    answer_length = len(answer) if check_official_facts else len(answer.strip())
    if not answer.strip() or answer_length > 3000 or RAW_LINK.search(answer):
        raise InvalidModelOutput("web_answer_invalid")
    sources = {}
    completed_search = False
    for step in _objects(message.get("server_tool_calls")):
        for call in _objects(step.get("calls")):
            if (call.get("status"), call.get("type"), call.get("kind")) != (
                "completed", "deepseek_web_search", "search",
            ):
                continue
            completed_search = True
            for item in _objects(call.get("sources")):
                url, title, snippet = (item.get(field) for field in ("url", "title", "snippet"))
                if (item.get("type") != "url" or not isinstance(url, str)
                        or not isinstance(snippet, str) or not snippet.strip()
                        or not isinstance(title, str) or (check_official_facts and not title.strip())
                        or RAW_LINK.search(title)):
                    continue
                try:
                    if check_official_facts:
                        policy.validate_url(url)
                    else:
                        url = policy.validated_knowledge_result_url(url)
                except ValueError:
                    continue
                label = _source_label(url, question)
                if label:
                    sources[url] = (title, snippet, label)
    if not completed_search:
        raise ModelUnavailable("web_search_not_performed")
    cited = {}
    citation_coverage: dict[str, set[int] | None] = {}
    statements = _statement_spans(answer)
    covered: set[int] = set()
    ineligible: set[int] = set()
    for annotation in _objects(message.get("annotations")):
        citation = annotation.get("url_citation")
        if annotation.get("type") != "url_citation":
            if check_official_facts:
                raise InvalidModelOutput("web_citation_invalid")
            continue
        if not isinstance(citation, dict):
            raise InvalidModelOutput("web_citation_invalid" if check_official_facts else "web_citation_not_supported")
        url, start, end = (citation.get(field) for field in ("url", "start_index", "end_index"))
        valid_span = type(start) is int and type(end) is int and 0 <= start < end <= content_length
        if check_official_facts:
            if not isinstance(url, str) or not valid_span:
                raise InvalidModelOutput("web_citation_not_supported")
            try:
                forbidden = exam_statistics_url(url)
            except ValueError as error:
                raise InvalidModelOutput("web_citation_not_supported") from error
            if forbidden:
                raise InvalidModelOutput("web_source_forbidden")
        else:
            if isinstance(url, str):
                try:
                    url = policy.validated_knowledge_result_url(url)
                except ValueError:
                    url = None
            else:
                url = None
            eligible = url in sources
            if valid_span:
                # Ordinary citations can point to a phrase within the statement.
                matched = {
                    index for index, (left, right, _) in enumerate(statements)
                    if start < right and left < end
                }
                (covered if eligible else ineligible).update(matched)
                if eligible:
                    coverage = citation_coverage.setdefault(url, set())
                    if coverage is not None:
                        coverage.update(matched)
            elif eligible:
                # An eligible annotation without offsets survives sentence removal.
                citation_coverage[url] = None
            else:
                raise InvalidModelOutput("web_citation_not_supported")
        if url not in sources:
            continue
        title, snippet, label = sources[url]
        if check_official_facts:
            matched = {
                index for index, (left, right, claim) in enumerate(statements)
                if start <= left and right <= end and _supports_official_fact(question, claim, title, snippet)
            }
            if not matched:
                continue
            covered.update(matched)
        cited[url] = Reference(
            id="web-" + hashlib.sha256(url.encode()).hexdigest()[:20],
            title=f"【{label} · 联网来源】{_reference_title(url, title)[:180]}",
            url=url, locator="本次网页检索与引用匹配", version="live-web",
            retrievedAt=datetime.now(timezone.utc).date().isoformat(), excerpt=snippet.strip()[:400],
        )
    if not check_official_facts:
        removed = ineligible - covered
        if removed:
            _include_later_statements_on_line(answer, statements, removed)
            answer = _remove_statements(answer, statements, removed)
            if not answer:
                raise InvalidModelOutput("web_citation_not_supported")
            for url, coverage in citation_coverage.items():
                # A source whose span matched no statement is kept, as when nothing is removed.
                if coverage and coverage <= removed:
                    del cited[url]
        if not cited:
            raise InvalidModelOutput("web_citation_count")
        return WebKnowledgeAnswer(answer.strip(), list(cited.values())[:3], partial=bool(removed))
    if not 1 <= len(cited) <= 3:
        raise InvalidModelOutput("web_citation_count")
    if len(covered) == len(statements):
        return WebKnowledgeAnswer(answer.strip(), list(cited.values()))
    verified = [claim for index, (_, _, claim) in enumerate(statements) if index in covered]
    return WebKnowledgeAnswer("\n\n".join(verified), list(cited.values()), partial=True)


def _objects(value: object) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []
