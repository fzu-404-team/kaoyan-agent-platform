"""Validate lecture drafts and their offline retrieval fixture."""

from datetime import date
import json
from pathlib import Path
import re
import runpy
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
BASE_PATH = ROOT / ".cache/corpus-cleanup-20261201/reviewed-concept-corpus-6d48abc9af68cd0b.json"
# A clean checkout has no local release build; these tracked files hold exactly its 40 knowledge rows.
BASE_KNOWLEDGE_SOURCES = (
    "kaoyan-agent/knowledge/real-corpus-20261024-a476bf509577d904.json",
    "kaoyan-agent/knowledge/reviewed-concept-sources.json",
    "kaoyan-agent/knowledge/reviewed-knowledge-expansion-20261201.json",
)
LECTURE_IDS = set(range(25, 45))
DRAFTS = json.loads((ROOT / "outputs/knowledge-lectures-20261202/drafts.json").read_text(encoding="utf-8"))
OSTEP_LICENSE = "作者免费公开，未采用开放许可；仅依据原文自行撰写中文摘要，不复制原文"
SOURCE_PATHS = {
    "pages.cs.wisc.edu": r"/~remzi/OSTEP/.+",
    "github.com": r"/krahets/hello-algo/blob/[0-9a-f]{40}/docs/.+",
    "ocw.mit.edu": r"/courses/.+",
    "www.rfc-editor.org": r"/rfc/rfc[0-9]+\.html",
}


def test_draft_fields_chapters_and_unique_ids() -> None:
    """Confirm the draft schema and check IDs against the 6d48 release or its tracked sources."""
    template = json.loads((ROOT / "outputs/knowledge-expansion-20261201/drafts.json").read_text(encoding="utf-8"))[0]
    chapters = json.loads((ROOT / "config/exam-408-chapter-map.json").read_text(encoding="utf-8"))["chapters"]
    valid_chapters = {(entry["subject"], entry["chapter"]) for entry in chapters}
    if BASE_PATH.exists():
        base = json.loads(BASE_PATH.read_text(encoding="utf-8"))
    else:
        # Reviewed concept sources replace two same-ID rows of the older corpus, as in the release build.
        base = list({
            row["id"]: row for source in BASE_KNOWLEDGE_SOURCES
            for row in json.loads((ROOT / source).read_text(encoding="utf-8"))
            if row.get("domain") == "knowledge"
        }.values())
    assert sum(row["domain"] == "knowledge" for row in base) == 40
    identifiers = {row["id"] for row in base}
    assert len(DRAFTS) <= 45
    assert {row["metadata"]["lectureDocumentId"] for row in DRAFTS} == LECTURE_IDS

    for row in DRAFTS:
        assert set(row) == set(template)
        for key in set(template) - {"metadata", "keywords"}:
            assert isinstance(row[key], str) and row[key].strip(), (row["id"], key)
        assert row["domain"] == "knowledge" and row["reviewStatus"] == "draft"
        assert isinstance(row["keywords"], list) and row["keywords"]
        assert all(isinstance(word, str) and word.strip() for word in row["keywords"])
        metadata = row["metadata"]
        assert set(metadata) == set(template["metadata"]) | {"lectureDocumentId"}
        for key in template["metadata"]:
            assert isinstance(metadata[key], str) and metadata[key].strip()
        document_id = metadata["lectureDocumentId"]
        assert type(document_id) is int
        subject, abbreviation = ("操作系统", "os") if document_id <= 34 else ("数据结构", "ds")
        assert row["subject"] == subject and (subject, metadata["chapter"]) in valid_chapters
        assert re.fullmatch(rf"lecture-{abbreviation}-[a-z0-9]+(?:-[a-z0-9]+)*", row["id"])
        assert row["id"] not in identifiers
        identifiers.add(row["id"])
        assert date.fromisoformat(row["retrievedAt"]).isoformat() == row["retrievedAt"]
        assert 200 <= len(row["content"]) <= 400
        assert len(re.findall(r"[\u3400-\u9fff0-9，。；]", row["content"])) >= 200


def test_draft_sources_and_versions() -> None:
    """Run the repository policy and check the narrower source paths and snapshot formats."""
    module = runpy.run_path(str(ROOT / "kaoyan-agent/source_policy.py"))
    policy = module["ReferenceSourcePolicy"](ROOT / "config/reference-hosts.json")
    for row in DRAFTS:
        url = urlsplit(row["url"])
        policy.validate_url(row["url"])
        assert module["knowledge_source_label"](row["url"])
        assert url.scheme == "https" and "?" not in row["url"]
        assert url.hostname in SOURCE_PATHS and re.fullmatch(SOURCE_PATHS[url.hostname], url.path)
        if url.hostname == "github.com":
            assert re.fullmatch(r"git-blob-[0-9a-f]{40}", row["version"])
            assert url.path.endswith("/" + row["metadata"]["sourcePath"])
        else:
            assert re.fullmatch(r"sha256-[0-9a-f]{64}", row["version"])
            assert url.path == row["metadata"]["sourcePath"]
        if url.hostname == "pages.cs.wisc.edu":
            assert row["license"] == OSTEP_LICENSE
        if url.hostname in {"github.com", "ocw.mit.edu"}:
            assert "CC BY-NC-SA 4.0" in row["license"]
        if url.hostname == "www.rfc-editor.org":
            assert url.fragment.startswith("section-")


def test_technical_quantities_use_arabic_digits() -> None:
    """Apply the approved quantity rule with OS units, allowing ordinary counts."""
    technical = re.compile(
        r"(?<![哪每这同另某])[零〇一二两三四五六七八九十百千万亿]+"
        r"(?=\s*(?:比特|字节|位|倍|周期|毫秒|微秒|纳秒|页号|帧号|块号|扇区号"
        r"|(?:个)?(?:页框|页帧|帧|物理块|资源实例)))"
    )
    assert technical.search("三个页框")
    assert technical.search("四毫秒")
    assert technical.search("十六字节")
    assert not technical.search("两个进程执行第一步")
    assert not technical.search("访问 3 个页框")
    for row in DRAFTS:
        match = technical.search(row["content"])
        assert match is None, f"{row['id']}：技术数值应使用阿拉伯数字，发现 {match.group()!r}"


def test_retrieval_cases_cover_all_lectures() -> None:
    """Require a draft-targeting knowledge question for each lecture, including deadlock."""
    cases_path = ROOT / "scripts/fixtures/knowledge-lecture-cases.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    by_id = {row["id"]: row["metadata"]["lectureDocumentId"] for row in DRAFTS}
    assert len({case["id"] for case in cases}) == len(cases)
    assert len({case["userInput"] for case in cases}) == len(cases)
    for case in cases:
        assert set(case) == {"id", "taskType", "userInput", "expect"}
        assert case["taskType"] == "KNOWLEDGE_QA" and case["userInput"].strip()
        assert case["expect"]["outcome"] == "COMPLETED"
    assert {by_id[case["expect"]["referencePrefix"]] for case in cases} == LECTURE_IDS
    assert any(
        case["userInput"] == "什么是死锁"
        and case["expect"]["referencePrefix"] == "lecture-os-deadlock-conditions"
        for case in cases
    )


def test_approved_release_only_flips_review_status() -> None:
    """The user approved every draft on 2026-12-02 without textual edits."""
    approved = json.loads(
        (ROOT / "kaoyan-agent/knowledge/reviewed-knowledge-lectures-20261202.json").read_text(encoding="utf-8")
    )
    assert [row["id"] for row in approved] == [row["id"] for row in DRAFTS]
    for row, draft in zip(approved, DRAFTS, strict=True):
        assert row["reviewStatus"] == "verified"
        assert {key: value for key, value in row.items() if key != "reviewStatus"} == {
            key: value for key, value in draft.items() if key != "reviewStatus"
        }
