"""Shared, explicit source policy. Never infer trust from corpus contents."""
import json
import os
import re
from pathlib import Path
from string import ascii_letters, digits
from urllib.parse import parse_qsl, urlsplit

DEFAULT_SOURCE_POLICY = Path(__file__).resolve().parent.parent / "config/reference-hosts.json"
HOST_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*", re.ASCII)

PRIMARY_KNOWLEDGE_SOURCES = {
    "www.rfc-editor.org": ("/rfc/", "RFC 官方原文"),
    "docs.python.org": ("/", "Python 官方文档"),
    "ocw.mit.edu": ("/courses/", "MIT 原始课程"),
    "pages.cs.wisc.edu": ("/~remzi/OSTEP/", "作者原版教材"),
    "arxiv.org": ("/abs/", "作者原始论文"),
    "cdn.openai.com": ("/better-language-models/", "作者原始论文"),
    "science.nasa.gov": ("/", "NASA 官方资料"),
    "spaceplace.nasa.gov": ("/", "NASA 官方资料"),
    "svs.gsfc.nasa.gov": ("/vis/", "NASA 官方资料"),
    "cloudatlas.wmo.int": ("/en/", "世界气象组织原始资料"),
    "www.noaa.gov": ("/", "NOAA 官方资料"),
    "www.spaceweather.gov": ("/phenomena/", "NOAA 官方资料"),
    "www.cco.cma.cn": ("/kpkt/", "中国气象局原始资料"),
    "www.nesdis.noaa.gov": ("/about/", "NOAA 官方资料"),
    "www.swpc.noaa.gov": ("/", "NOAA 官方资料"),
    "developer.mozilla.org": ("/", "MDN 原始文档"),
    "learn.microsoft.com": ("/", "微软官方文档"),
    "docs.oracle.com": ("/", "Oracle 官方文档"),
}
PKU_COURSE_HOST = "math.pku.edu.cn"
PKU_COURSE_SEARCH_HOST = "www.math.pku.edu.cn"
KNOWLEDGE_RESULT_HOST_ALIASES = {
    PKU_COURSE_SEARCH_HOST: PKU_COURSE_HOST,
    "www.ocw.mit.edu": "ocw.mit.edu",
}
CMU_TERM_AND_YEAR = r"(?:su|s|f|m|n)[0-9]{2}"
# Each entry pairs a literal search prefix with the stricter citation path.
UNIVERSITY_COURSE_SOURCES = {
    "www.cs.cmu.edu": ("", re.compile(
        rf"(?:/~(?:[0-9]{{2}}-?)?[0-9]{{3}}(?:-{CMU_TERM_AND_YEAR})?/"
        rf"|/afs/(?:cs|cs\.cmu\.edu)/academic/class/[0-9]{{5}}-{CMU_TERM_AND_YEAR}/www/)"
    )),
    "www.cs.cornell.edu": ("/courses", re.compile(r"/courses/")),
    "cims.nyu.edu": ("", re.compile(r"/~[^/]+/courses/")),
    "lass.cs.umass.edu": ("", re.compile(r"/~[^/]+/courses/")),
    "www.cs.colostate.edu": ("", re.compile(r"/~cs[0-9]+/")),
    PKU_COURSE_HOST: ("/teachers", re.compile(r"/teachers/[^/]+/[^/]+/(?:slides|courseware)/")),
}
KNOWLEDGE_RESULT_HOSTS = PRIMARY_KNOWLEDGE_SOURCES.keys() | UNIVERSITY_COURSE_SOURCES.keys() | {"github.com"}
LOCALE_PATH = r"(?:/[a-z]{2,3}(?:-[a-z0-9]{2,8})*)?"
NON_PRIMARY_KNOWLEDGE_PATHS = {
    "learn.microsoft.com": re.compile(rf"{LOCALE_PATH}/(?:archive|answers|community|users)(?:/|$)"),
    "developer.mozilla.org": re.compile(rf"{LOCALE_PATH}/(?:blog|community)(?:/|$)"),
    "science.nasa.gov": re.compile(r"/(?:blog|blogs|science-blogs)(?:/|$)"),
    "spaceplace.nasa.gov": re.compile(r"/art-challenge(?:/|$)"),
    "www.noaa.gov": re.compile(
        r"/office-education/(?:outreach-communication/eppmsi-and-hollings-scholar-blog"
        r"|hollings-scholarship/(?:eppmsi-and-hollings-scholar-blog-2024-intern-posts"
        r"|stories/guest-post-how-my-internship-in-department-of-commerce-allowed-me-to-learn-about-and-gain-interest))"
        r"(?:/|$)"
    ),
}
AUTHOR_REPOSITORIES = ("/krahets/hello-algo/blob/", "/SystemsApproach/book/blob/")
RFC_PUBLICATION_PREFIX = "/info/rfc"
RFC_PUBLICATION_PATH = re.compile(rf"{RFC_PUBLICATION_PREFIX}[0-9]+/?")
WMO_CHINESE_PATH = "/zh-hans/"
MS_LEARN_PAGE_PARAMETERS = frozenset({"ns-enrollment-id", "ns-enrollment-type", "pivots", "tabs", "wt.mc_id", "trk"})
MS_LEARN_DISPLAY_VALUE = re.compile(r"[A-Za-z0-9._-]{1,120}")
INVALID_URI_SYNTAX = re.compile(r'[\s\x00-\x1f\x7f-\x9f<>"{}|\\^`]|%(?![0-9A-Fa-f]{2})')
PERCENT_ENCODED_BYTE = re.compile(r"%[0-9A-Fa-f]{2}")
UNRESERVED_PATH_CHARACTERS = frozenset(ascii_letters + digits + "-._~")


def _upgrade_knowledge_result_url(page: str) -> str:
    """Upgrade known HTTP sources and resolve aliases for bare authorities."""
    try:
        parsed = urlsplit(page)
    except ValueError:
        raise ValueError("INVALID_SOURCE_URL") from None
    host = parsed.hostname
    # Require a bare hostname so rewriting cannot discard userinfo or a port.
    if host is None or parsed.netloc.lower() != host:
        return page
    canonical_host = KNOWLEDGE_RESULT_HOST_ALIASES.get(host, host)
    upgrade = parsed.scheme == "http" and canonical_host in KNOWLEDGE_RESULT_HOSTS
    if upgrade or (parsed.scheme == "https" and canonical_host != host):
        netloc = parsed.netloc if canonical_host == host else canonical_host
        return parsed._replace(scheme="https", netloc=netloc).geturl()
    return page


def _decode_unreserved_path_escape(match: re.Match[str]) -> str:
    """Decode an RFC 3986 unreserved byte and leave all other escapes intact."""
    escape = match[0]
    character = chr(int(escape[1:], 16))
    return character if character in UNRESERVED_PATH_CHARACTERS else escape


def normalize_knowledge_result_url(url: str) -> str:
    """Remove fragments and recognized Microsoft Learn navigation and tracking.

    Leave unsupported query strings for the existing publisher check to reject.
    """
    url = url.partition("#")[0]
    try:
        parsed = urlsplit(url)
        if parsed.hostname != "learn.microsoft.com":
            return url
        parameters = parse_qsl(parsed.query, strict_parsing=True, max_num_fields=len(MS_LEARN_PAGE_PARAMETERS))
    except ValueError:
        return url
    keys = {key.lower() for key, _ in parameters}
    if (len(keys) != len(parameters) or not keys <= MS_LEARN_PAGE_PARAMETERS
            or any(not MS_LEARN_DISPLAY_VALUE.fullmatch(value) for _, value in parameters)):
        return url
    return parsed._replace(query="").geturl()


def knowledge_source_label(url: str) -> str | None:
    """Recognize original knowledge sources by host and publisher-owned path."""
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.port not in (None, 443)
                or parsed.username is not None or parsed.password is not None or parsed.query
                or "%" in parsed.path or "\\" in parsed.path
                or any(part in {".", ".."} for part in parsed.path.split("/"))):
            return None
    except ValueError:
        return None
    if parsed.hostname == "github.com" and parsed.path.startswith(AUTHOR_REPOSITORIES):
        return "作者原版教材"
    if parsed.hostname == "www.rfc-editor.org" and RFC_PUBLICATION_PATH.fullmatch(parsed.path):
        return "RFC 官方发布页"
    if parsed.hostname == "cloudatlas.wmo.int" and parsed.path.startswith(WMO_CHINESE_PATH):
        return "世界气象组织原始资料"
    excluded = NON_PRIMARY_KNOWLEDGE_PATHS.get(parsed.hostname)
    if excluded and excluded.match(re.sub(r"/+", "/", parsed.path).casefold()):
        return None
    course = UNIVERSITY_COURSE_SOURCES.get(parsed.hostname)
    if course:
        # The exact authority also rules out explicit ports, including :443.
        if parsed.netloc.lower() == parsed.hostname and course[1].match(parsed.path):
            return "高校课程资料"
        return None
    source = PRIMARY_KNOWLEDGE_SOURCES.get(parsed.hostname)
    return source[1] if source and parsed.path.startswith(source[0]) else None


def exam_statistics_url(url: str) -> bool:
    """Match the statistics site and its subdomains in archived releases."""
    hostname = (urlsplit(url).hostname or "").rstrip(".").lower()
    return hostname == "408os.cn" or hostname.endswith(".408os.cn")


class ReferenceSourcePolicy:
    def __init__(self, path=None):
        path = Path(path if path is not None else os.environ.get("RAG_SOURCE_POLICY_FILE", DEFAULT_SOURCE_POLICY))
        try:
            if not path.is_absolute():
                raise ValueError()
            value = json.loads(path.read_text(encoding="utf-8"))
            hosts = value.get("allowedHosts") if isinstance(value, dict) else None
            if (set(value) != {"allowedHosts"} or not isinstance(hosts, list) or not hosts
                    or any(not isinstance(host, str) or len(host) > 253
                           or not HOST_PATTERN.fullmatch(host.lower()) for host in hosts)):
                raise ValueError()
            self.allowed_hosts = frozenset(host.lower() for host in hosts)
        except (OSError, ValueError, TypeError, UnicodeError):
            raise ValueError("SOURCE_POLICY_INVALID") from None

    def knowledge_search_sites(self) -> tuple[str, ...]:
        """Return search hints for recognized publishers in this policy."""
        sites = [
            f"site:{host}{prefix if prefix != '/' else ''}"
            for host, (prefix, _) in PRIMARY_KNOWLEDGE_SOURCES.items()
            if host in self.allowed_hosts
        ]
        if "github.com" in self.allowed_hosts:
            sites.extend(f"site:github.com{repository}" for repository in AUTHOR_REPOSITORIES)
        if "www.rfc-editor.org" in self.allowed_hosts:
            sites.append(f"site:www.rfc-editor.org{RFC_PUBLICATION_PREFIX}")
        if "cloudatlas.wmo.int" in self.allowed_hosts:
            sites.append(f"site:cloudatlas.wmo.int{WMO_CHINESE_PATH}")
        sites.extend(
            f"site:{PKU_COURSE_SEARCH_HOST if host == PKU_COURSE_HOST else host}{prefix}"
            for host, (prefix, _) in UNIVERSITY_COURSE_SOURCES.items()
            if host in self.allowed_hosts
        )
        return tuple(sites)

    def validated_knowledge_result_url(self, value: str) -> str:
        """Validate a provider result and return its canonical knowledge citation URL."""
        page, _, fragment = value.partition("#")
        # Redundant '#' delimiters are harmless only in the discarded fragment.
        if INVALID_URI_SYNTAX.search(fragment) or INVALID_URI_SYNTAX.search(page):
            raise ValueError("INVALID_SOURCE_URL")
        page = _upgrade_knowledge_result_url(page)
        parsed = urlsplit(page)
        path = PERCENT_ENCODED_BYTE.sub(_decode_unreserved_path_escape, parsed.path)
        if path != parsed.path:
            page = parsed._replace(path=path).geturl()
        self.validate_url(page)
        return normalize_knowledge_result_url(page)

    def validate_url(self, value: str) -> None:
        """Reject malformed URIs and hosts outside the shared reference policy."""
        try:
            if not isinstance(value, str) or INVALID_URI_SYNTAX.search(value):
                raise ValueError()
            parsed = urlsplit(value)
            # Accessing port also rejects malformed and out-of-range ports.
            port = parsed.port
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                    or parsed.password is not None or port == 0
                    or "#" in parsed.fragment or "[" in parsed.path or "]" in parsed.path):
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError("INVALID_SOURCE_URL") from None
        if exam_statistics_url(value) or parsed.hostname.lower() not in self.allowed_hosts:
            raise ValueError("SOURCE_HOST_NOT_ALLOWED")
