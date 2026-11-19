"""Exam-analysis corpus generator: deterministic, idempotent, numbers only."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("build_exam_corpus", ROOT / "scripts/build-exam-analysis-corpus.py")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)
DATA = json.loads((ROOT / "config/exam-analysis-408.json").read_text(encoding="utf-8"))
BASE = ROOT / "kaoyan-agent/knowledge/real-corpus-20261024-a476bf509577d904.json"


def chapter(subject, name):
    return next(c for c in DATA["chapters"][subject] if c["name"] == name)


def test_generation_is_deterministic_and_idempotent():
    base = json.loads(BASE.read_text(encoding="utf-8"))
    first = builder.merge(base, builder.build_records(DATA))
    again = builder.merge(first, builder.build_records(copy.deepcopy(DATA)))
    assert builder.checksum(first) == builder.checksum(again)
    assert first[: len(base)] == base
    stats = [r for r in first if r["id"].startswith(builder.ID_PREFIX)]
    assert len(stats) == 1 + 4 + 27 + 4
    assert len({r["id"] for r in first}) == len(first)


def test_records_hold_statistics_only_with_full_provenance():
    for record in builder.build_records(DATA):
        assert set(record) <= {"id", "domain", "title", "url", "locator", "version", "retrievedAt",
                               "license", "content", "reviewStatus", "keywords", "metadata", "subject"}
        assert record["domain"] == "knowledge" and record["url"] == DATA["source"]["url"]
        assert record["metadata"]["importMode"] == "SYSTEM_IMPORT_NO_REVIEW"
        assert "口径说明" in record["content"] and len(record["keywords"]) <= 30
        for generic in ("图", "串", "算法"):
            assert generic not in record["keywords"]


def test_chapter_numbers_match_data_file():
    records = {r["id"]: r for r in builder.build_records(DATA)}
    tree = chapter("数据结构", "树与二叉树")
    text = records["stats408-chapter-ds-06"]["content"]
    assert f"累计{tree['questions']}题、{tree['totalScore']}分" in text
    assert "2014年22分" in text and "每年均有考察" in text


def test_trend_rules_match_frontend_thresholds():
    sort = chapter("数据结构", "排序")
    assert builder.chapter_trend(sort["scores"], sort["totalScore"])["tags"] == ["高频必考", "近年上升"]
    string = chapter("数据结构", "串")
    assert builder.chapter_trend(string["scores"], string["totalScore"])["tags"] == ["间歇考察", "分值较少"]
    linear = chapter("数据结构", "线性表")
    assert "近年下降" in builder.chapter_trend(linear["scores"], linear["totalScore"])["tags"]


def test_inconsistent_data_is_rejected():
    broken = copy.deepcopy(DATA)
    broken["chapters"]["数据结构"][0]["scores"][0] += 1
    with pytest.raises(ValueError, match="chapter scores inconsistent"):
        builder.build_records(broken)
    broken = copy.deepcopy(DATA)
    broken["source"]["permissionNote"] = ""
    with pytest.raises(ValueError, match="permissionNote"):
        builder.build_records(broken)
