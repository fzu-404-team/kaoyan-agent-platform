"""Catalog summary text: shared template and in-place refresh of an existing release."""

import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[2]
REFRESH = runpy.run_path(str(ROOT / "scripts/refresh-catalog-content.py"))


def catalog_row(identifier: str, **metadata: object) -> dict:
    """Return a minimal V17-style catalog record with overridable metadata."""
    fields = {
        "programId": identifier, "school": "示例大学", "college": "计算机学院", "major": "计算机技术",
        "majorCode": "085404", "year": 2027, "degreeType": "professional", "region": "北京",
        "studyMode": "full_time", "examSubjects": ["101", "204", "302", "408"], "updatedAt": "2026-10-29",
        "track": "00  不区分研究方向", "admissionCategory": "ordinary", "catalogReview": "USER_APPROVED",
        **metadata,
    }
    return {
        "id": identifier, "domain": "school", "title": "示例", "url": "https://example.edu.cn/a.pdf",
        "locator": "第1页", "version": "collection-v1", "retrievedAt": "2026-10-29", "license": "示例",
        "content": "旧正文", "reviewStatus": "verified", "originalReviewStatus": "catalog_approved",
        "metadata": fields,
    }


def test_template_distinguishes_mode_category_and_language() -> None:
    rows = [
        catalog_row("a"),
        catalog_row("b", studyMode="part_time"),
        catalog_row("c", admissionCategory="special"),
        catalog_row("d", examSubjects=["101", "202", "302", "408"]),
    ]
    refreshed, changed = REFRESH["refresh"](rows)
    texts = [row["content"] for row in refreshed]
    assert changed == 4 and len(set(texts)) == 4
    assert "全日制" in texts[0] and "非全日制" in texts[1] and "专项计划" in texts[2]
    assert "初试101、202、302、408" in texts[3]
    assert "  " not in texts[0] and "方向00 不区分研究方向" in texts[0]
    assert "用户批准接入，原登记待官网核实" in texts[0]
    # Metadata, including the original whitespace used as identity, is untouched.
    assert refreshed[0]["metadata"] == rows[0]["metadata"]


def test_unknown_values_and_reviewed_status() -> None:
    row = catalog_row("x", studyMode="unknown", examSubjects=[], catalogReview="CATALOG_CHECKED")
    text = REFRESH["refresh"]([row])[0][0]["content"]
    assert "学习方式未登记" in text and "初试科目未登记" in text
    assert "此前核对过官方目录" in text


def test_other_records_are_kept_and_output_is_content_addressed(tmp_path: Path) -> None:
    score = {"id": "s", "domain": "school", "content": "分数  统计", "reviewStatus": "verified",
             "originalReviewStatus": "user_approved", "metadata": {"kind": "score_statistics"}}
    knowledge = {"id": "k", "domain": "knowledge", "content": "栈  后进先出", "reviewStatus": "verified"}
    official = {**catalog_row("o"), "reviewStatus": "verified"}
    official.pop("originalReviewStatus")
    records = [score, knowledge, official, catalog_row("c")]
    refreshed, changed = REFRESH["refresh"](records)
    assert changed == 1
    assert refreshed[:3] == records[:3]
    first = REFRESH["write_release"](refreshed, tmp_path)
    assert REFRESH["write_release"](refreshed, tmp_path) == first
    assert json.loads(first.read_text(encoding="utf-8")) == refreshed
