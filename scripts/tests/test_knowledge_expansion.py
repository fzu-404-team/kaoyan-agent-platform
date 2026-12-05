"""Offline checks for the approved knowledge release and document tools."""

from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
CORPUS_SCRIPT = SCRIPTS / "build-reviewed-concept-corpus.py"
IMPORT_SCRIPT = SCRIPTS / "import-knowledge-documents.py"
AGENT = ROOT / "kaoyan-agent"
DRAFTS_PATH = ROOT / "outputs/knowledge-expansion-20261201/drafts.json"
DRAFTS = json.loads(DRAFTS_PATH.read_text(encoding="utf-8"))
ORIGINAL = json.loads((AGENT / "knowledge/reviewed-concept-sources.json").read_text(encoding="utf-8"))
EXPANSION_CHAPTERS = {
    "数据结构": {"图", "排序"},
    "计算机组成原理": {"指令系统", "总线"},
    "操作系统": {"文件管理", "输入输出管理"},
    "计算机网络": {"物理层", "数据链路层", "网络层", "应用层"},
}


def write_json(path: Path, records: list[dict[str, object]]) -> Path:
    """Write an independent JSON fixture and return its path."""
    path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.mark.parametrize("case", ["draft", "school", "base_collision", "repeated"])
def test_explicit_concepts_reject_unapproved_nonknowledge_and_collisions(tmp_path: Path, case: str) -> None:
    base = write_json(tmp_path / "base.json", [ORIGINAL[0]])
    approved = dict(DRAFTS[0], reviewStatus="verified")
    row = {
        "draft": DRAFTS[0],
        "school": dict(approved, domain="school"),
        "base_collision": ORIGINAL[0],
        "repeated": approved,
    }[case]
    concepts = write_json(tmp_path / "concepts.json", [row])
    output = tmp_path / "out"
    command = [sys.executable, str(CORPUS_SCRIPT), "--base", str(base), "--out-dir", str(output),
               "--concepts", str(concepts)]
    if case == "repeated":
        other = write_json(tmp_path / "other.json", [approved])
        command.extend(["--concepts", str(other)])
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert ("id 重复" if case in {"base_collision", "repeated"} else "verified 的 knowledge") in result.stderr
    assert not output.exists()


def test_default_concepts_keep_refresh_filtering_and_idempotence(tmp_path: Path) -> None:
    build = runpy.run_path(str(CORPUS_SCRIPT))["build"]
    school = {"id": "school", "domain": "school", "url": "https://example.edu/test"}
    statistics = [
        {"id": "stats408-test", "url": "https://example.edu/test"},
        {"id": "old-stats", "url": "https://stats.408os.cn/test"},
    ]
    old_concept = dict(ORIGINAL[0], content="旧版本")
    base = write_json(tmp_path / "base.json", [old_concept, school, *statistics])
    output = build(base, tmp_path)
    assert json.loads(output.read_text()) == [school, *ORIGINAL]
    assert json.loads(base.read_text()) == [old_concept, school, *statistics]
    assert build(output, tmp_path) == output


def test_explicit_concepts_append_two_files_without_refreshing_base(tmp_path: Path) -> None:
    build = runpy.run_path(str(CORPUS_SCRIPT))["build"]
    base = write_json(tmp_path / "base.json", [ORIGINAL[0]])
    additions = [dict(row, reviewStatus="verified") for row in DRAFTS[:2]]
    concept_paths = [write_json(tmp_path / f"part-{i}.json", [row]) for i, row in enumerate(additions)]
    output = build(base, tmp_path, concept_paths)
    assert json.loads(output.read_text()) == [ORIGINAL[0], *additions]
    assert build(base, tmp_path, concept_paths) == output


def test_document_import_gate_rejects_draft_mixed_with_verified_and_missing_sha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    importer = runpy.run_path(str(IMPORT_SCRIPT))
    approved = dict(DRAFTS[0], reviewStatus="verified")
    mixed = write_json(tmp_path / "mixed.json", [approved, DRAFTS[1]])
    with pytest.raises(ValueError, match="第 2 条须为 verified"):
        importer["load_manifest"](mixed)
    manifest_path = write_json(tmp_path / "approved.json", [approved])
    manifest = importer["load_manifest"](manifest_path)
    for expected in (None, "0" * 64):
        with pytest.raises(ValueError, match="--expected-sha"):
            importer["verify_approval"](manifest, expected)
    importer["verify_approval"](manifest, hashlib.sha256(manifest_path.read_bytes()).hexdigest())
    main = importer["main"]
    monkeypatch.setitem(main.__globals__, "helpers", lambda: pytest.fail("审批检查通过前不应加载数据库助手"))
    monkeypatch.setattr(sys, "argv", [str(IMPORT_SCRIPT), "--manifest", str(manifest_path), "--apply"])
    with pytest.raises(SystemExit) as blocked:
        main()
    assert blocked.value.code == 1 and "--expected-sha" in capsys.readouterr().err


def test_document_preview_and_insert_skip_matching_title_and_subject(tmp_path: Path) -> None:
    importer = runpy.run_path(str(IMPORT_SCRIPT))
    helper = importer["helpers"]()
    first, second = [dict(row, reviewStatus="verified") for row in DRAFTS[:2]]
    other_subject = dict(first, id="different-subject", subject="操作系统")
    same_pair = dict(second, id="same-pair")
    path = write_json(tmp_path / "approved.json", [first, second, other_subject, same_pair])
    manifest = importer["load_manifest"](path)

    class LocalDatabaseStub:
        """Record the database contract without reading a configured database."""

        name = "test-stub"

        def rows(self, statement: str) -> list[dict[str, str]]:
            """Return only title and subject for one existing manual document."""
            assert statement == "SELECT JSON_OBJECT('title', title, 'subject', subject) FROM document;"
            return [{"title": first["title"], "subject": first["subject"]}]

        def query(self, statement: str, timeout: int = 90) -> str:
            """Check the guarded statement and simulate the per-insert MySQL row counts."""
            if "information_schema" in statement:
                return "InnoDB"
            assert timeout == 120
            assert "ORDER BY id FOR UPDATE;" in statement
            assert statement.count("SELECT EXISTS (SELECT 1 FROM document WHERE") == 4
            assert statement.count("WHERE @existing_document=0;") == 4
            assert statement.count("CAST(`title` AS BINARY)=") == statement.count("CAST(`subject` AS BINARY)=") == 4
            assert "UPDATE document" not in statement and "DELETE FROM document" not in statement
            for row in (first, second, other_subject):
                values = helper.document_values(row)
                assert helper.sql(values["content"]) in statement
                assert f'使用许可：{row["license"]}' in values["content"]
                assert f'来源：{row["url"]}' in values["content"]
                assert values["status"] == "PUBLISHED"
            return "17\ninserted:0\ninserted:1\ninserted:1\ninserted:0"

    db = LocalDatabaseStub()
    preview = importer["preview"](db, manifest)
    inserted = importer["_apply_documents"](db, manifest, helper)
    assert [row["id"] for row in preview["skipped"]] == [first["id"], same_pair["id"]]
    assert [row["id"] for row in preview["toInsert"]] == [second["id"], other_subject["id"]]
    assert inserted["skipped"] == preview["skipped"]
    assert inserted["inserted"] == preview["toInsert"]


def test_draft_fields_chapter_coverage_and_source_policy() -> None:
    policy_module = runpy.run_path(str(AGENT / "source_policy.py"))
    policy = policy_module["ReferenceSourcePolicy"](ROOT / "config/reference-hosts.json")
    required = set(ORIGINAL[0])
    mapped = json.loads((ROOT / "config/exam-408-chapter-map.json").read_text())["chapters"]
    wanted = {(row["subject"], row["chapter"]) for row in mapped
              if row["chapter"] in EXPANSION_CHAPTERS.get(row["subject"], set())}
    ids = set()
    chapters = Counter()
    for row in DRAFTS:
        assert set(row) == required
        assert row["reviewStatus"] == "draft"
        assert row["domain"] == "knowledge"
        assert row["id"].startswith("expansion-") and row["id"] not in ids
        ids.add(row["id"])
        for field in required - {"metadata", "keywords"}:
            assert isinstance(row[field], str) and row[field].strip()
        assert isinstance(row["keywords"], list) and row["keywords"]
        assert all(isinstance(keyword, str) and keyword.strip() for keyword in row["keywords"])
        assert isinstance(row["metadata"], dict)
        assert row["metadata"]["author"] and row["metadata"]["sourcePath"]
        chapters[row["subject"], row["metadata"]["chapter"]] += 1
        assert 200 <= len(row["content"]) <= 400
        assert len(re.findall(r"[\u3400-\u9fff0-9，。；]", row["content"])) >= 200
        assert date.fromisoformat(row["retrievedAt"]).isoformat() == row["retrievedAt"]
        url = urlsplit(row["url"])
        assert url.scheme == "https" and not url.query
        assert policy_module["knowledge_source_label"](row["url"])
        policy.validate_url(row["url"])
        if url.hostname == "github.com":
            assert re.fullmatch(r"git-blob-[0-9a-f]{40}", row["version"])
        elif url.hostname in {"ocw.mit.edu", "pages.cs.wisc.edu"}:
            assert re.fullmatch(r"sha256-[0-9a-f]{64}", row["version"])
        elif url.hostname == "www.rfc-editor.org":
            assert url.fragment.startswith("section-")
            assert f"RFC {Path(url.path).stem[3:]}" in row["version"]
    assert set(chapters) == wanted and min(chapters.values()) >= 2
    assert 20 <= len(DRAFTS) <= 25


def test_draft_numeric_quantities_use_arabic_digits() -> None:
    """Catch Chinese numerals before units while allowing ordinary expressions."""
    chinese_quantity = re.compile(
        r"(?:[零〇一二两三四五六七八九十百千万亿]{2,}"
        r"|(?<![同另上下这哪唯])一|[零〇二两三四五六七八九十百千万亿])"
        r"(?=\s*(?:比特|字节|位|个|次|层|种|项|条|段|边|端|倍|级|片|半|周期|进制))"
    )
    for row in DRAFTS:
        match = chinese_quantity.search(row["content"])
        assert match is None, f"{row['id']}：数值应使用阿拉伯数字，发现 {match.group()!r}"


def test_approved_release_matches_drafts_and_keeps_technical_values_arabic() -> None:
    """The approved file only flips status and rewords generic counts in Chinese.

    grounding.numbers_supported only recognises Arabic numbers, so measurable
    values (bits, bytes, widths, cycles) must stay Arabic; counts such as
    “两个站”“第一步” are ordinary wording and may use Chinese numerals.
    """
    approved = json.loads(
        (ROOT / "kaoyan-agent/knowledge/reviewed-knowledge-expansion-20261201.json").read_text(encoding="utf-8")
    )
    assert [row["id"] for row in approved] == [row["id"] for row in DRAFTS]
    for row, draft in zip(approved, DRAFTS, strict=True):
        assert row["reviewStatus"] == "verified"
        assert {key: value for key, value in row.items() if key not in {"reviewStatus", "content"}} == {
            key: value for key, value in draft.items() if key not in {"reviewStatus", "content"}
        }
        # Rewording may only drop numbers, never add or change one.
        remaining = iter(re.findall(r"\d+", draft["content"]))
        assert all(value in remaining for value in re.findall(r"\d+", row["content"])), row["id"]
    # “哪一位”“每一位”等是普通措辞，不是数值。
    technical = re.compile(
        r"(?<![哪每这同另])[零〇一二两三四五六七八九十百千万亿]+(?=\s*(?:比特|字节|位|倍|周期))"
    )
    for row in approved:
        match = technical.search(row["content"])
        assert match is None, f"{row['id']}：技术数值应使用阿拉伯数字，发现 {match.group()!r}"
    text = {row["id"]: row["content"] for row in approved}
    assert "最小帧为 64 字节，由 14 字节首部、46 字节数据和 4 字节校验" in text["expansion-net-link-ethernet-collision"]
    assert "-32768～32767" in text["expansion-co-isa-format"]


def test_eval_cases_cover_each_expansion_chapter() -> None:
    cases = json.loads((SCRIPTS / "fixtures/knowledge-expansion-cases.json").read_text(encoding="utf-8"))
    by_id = {row["id"]: (row["subject"], row["metadata"]["chapter"]) for row in DRAFTS}
    assert len({case["id"] for case in cases}) == len(cases)
    assert all(case["taskType"] == "KNOWLEDGE_QA" and case["expect"]["outcome"] == "COMPLETED" for case in cases)
    assert {by_id[case["expect"]["referencePrefix"]] for case in cases} == set(by_id.values())
