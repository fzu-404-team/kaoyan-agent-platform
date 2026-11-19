#!/usr/bin/env python3
"""Append deterministic 408 exam-analysis records to a versioned RAG corpus.

The records summarise third-party aggregate statistics stored in
config/exam-analysis-408.json. They contain numbers and knowledge-point /
chapter names only; no exam question, answer or explanation is written.
The base corpus file is never modified; a new release file is written next to it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "config/exam-analysis-408.json"
# "stats" sorts after "real-" so equal lexical scores keep concept material first.
ID_PREFIX = "stats408-"
SUBJECT_SLUGS = {"数据结构": "ds", "计算机组成原理": "co", "操作系统": "os", "计算机网络": "cn"}
TIER_LABELS = {"high": "高频（考察≥10年）", "medium": "中频（考察5—9年）", "low": "低频（考察2—4年）", "rare": "极少（仅考察1年）"}
# Same thresholds as kaoyan-frontend/src/utils/exam-analysis.ts TREND_RULES.
TREND_RULES = {
    "earlyYears": 9,
    "recentYears": 5,
    "changeRatio": 0.2,
    "minChange": 1,
    "intermittentZeroYears": 3,
    "highFrequencyYears": 15,
    "minorTotalScore": 40,
}
RULE_VERSION = "exam-trend-rules-v1"


def _mean(values: list[int]) -> float:
    """Return the arithmetic mean, or 0 for an empty list."""
    return sum(values) / len(values) if values else 0.0


def _fmt(value: float) -> str:
    """Format a number with at most one decimal place."""
    rounded = round(value + 1e-9, 1)
    return str(int(rounded)) if rounded == int(rounded) else f"{rounded:.1f}"


def chapter_trend(scores: list[int], total: int) -> dict[str, Any]:
    """Compute the project-defined trend tags for one chapter's yearly scores."""
    rules = TREND_RULES
    early = _mean(scores[: rules["earlyYears"]])
    recent = _mean(scores[-rules["recentYears"]:])
    zero_years = sum(1 for score in scores if score == 0)
    present_years = len(scores) - zero_years
    tags: list[str] = []
    if present_years >= rules["highFrequencyYears"]:
        tags.append("高频必考")
    diff = recent - early
    if diff >= rules["minChange"] and recent >= early * (1 + rules["changeRatio"]):
        tags.append("近年上升")
    elif -diff >= rules["minChange"] and recent <= early * (1 - rules["changeRatio"]):
        tags.append("近年下降")
    if zero_years >= rules["intermittentZeroYears"]:
        tags.append("间歇考察")
    if total < rules["minorTotalScore"]:
        tags.append("分值较少")
    if not tags:
        tags.append("相对稳定")
    return {
        "average": _mean(scores),
        "early": early,
        "recent": recent,
        "zeroYears": zero_years,
        "presentYears": present_years,
        "tags": tags,
    }


def chapter_keywords(subject: str, chapter: str) -> list[str]:
    """Keywords for a chapter record; short chapter names ("图", "串", "算法") are too generic alone."""
    words = ["408", "真题", "考情", "考频", "分值", subject, f"{chapter}章节"]
    if len(chapter) >= 3:
        words.append(chapter)
    return words


def _validate(data: dict[str, Any]) -> None:
    """Reject a data file whose shape would make generated numbers misleading."""
    years = data["years"]
    if len(years) != len(set(years)) or years != sorted(years):
        raise ValueError("years must be unique and ascending")
    if list(data["subjects"]) != list(SUBJECT_SLUGS):
        raise ValueError("subjects must be the four 408 subjects in fixed order")
    for subject in data["subjects"]:
        for chapter in data["chapters"][subject]:
            if len(chapter["scores"]) != len(years) or sum(chapter["scores"]) != chapter["totalScore"]:
                raise ValueError(f"chapter scores inconsistent: {subject}/{chapter['name']}")
    source = data["source"]
    for key in ("title", "url", "locator", "version", "retrievedAt", "permissionNote", "contentSha256"):
        if not source.get(key):
            raise ValueError(f"source.{key} missing")


def _base_record(data: dict[str, Any], record_id: str, title: str, subject: str | None,
                 locator: str, content: str, keywords: list[str], kind: str) -> dict[str, Any]:
    """Build one knowledge-domain record with full provenance metadata."""
    source = data["source"]
    record: dict[str, Any] = {
        "id": record_id,
        "domain": "knowledge",
        "title": title,
        "url": source["url"],
        "locator": f"{source['title']}·{locator}；第三方统计数值，本项目按{RULE_VERSION}整理",
        "version": source["version"],
        "retrievedAt": source["retrievedAt"],
        "license": source["permissionNote"],
        "content": content,
        "reviewStatus": "verified",
        "keywords": list(dict.fromkeys(keywords))[:30],
        "metadata": {
            "kind": kind,
            "exam": data["exam"],
            "importMode": source.get("importMode", "SYSTEM_IMPORT_NO_REVIEW"),
            "decidedBy": "user 2026-11-18",
            "contentSha256": source["contentSha256"],
            "ruleVersion": RULE_VERSION,
            "dataQuality": data["dataQuality"]["note"],
        },
    }
    if subject:
        record["subject"] = subject
    return record


def build_records(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Generate all exam-analysis records from the validated data file."""
    _validate(data)
    years = data["years"]
    span = f"{years[0]}—{years[-1]}"
    early_span = f"{years[0]}—{years[TREND_RULES['earlyYears'] - 1]}"
    recent_span = f"{years[-TREND_RULES['recentYears']]}—{years[-1]}"
    note = data["dataQuality"]["note"]
    subjects = data["subjects"]
    subject_totals = {s: sum(c["totalScore"] for c in data["chapters"][s]) for s in subjects}
    grand_total = sum(subject_totals.values())
    tiers = data["knowledgePointTiers"]
    points = sorted([p for key in ("high", "medium", "low", "rare") for p in tiers[key]],
                    key=lambda p: (-p["score"], -p["yearCount"], p["name"]))
    records: list[dict[str, Any]] = []

    share_text = "、".join(f"{s}{subject_totals[s]}分（{_fmt(subject_totals[s] / grand_total * 100)}%）" for s in subjects)
    top_text = "、".join(f"{p['name']}（{p['subject']}，{p['score']}分，考察{p['yearCount']}年）" for p in points[:10])
    all_chapters = sorted(((s, c) for s in subjects for c in data["chapters"][s]), key=lambda item: (-item[1]["totalScore"], item[1]["name"]))
    chapter_rank = "、".join(f"{c['name']}（{s}，{c['totalScore']}分）" for s, c in all_chapters[:10])
    overview = (
        f"408统考真题考情总览（{span}，共{len(years)}年，第三方统计）：收录{data['summary']['totalQuestions']}题，"
        f"大纲知识点{data['summary']['totalKnowledgePoints']}个，其中实际考察{data['summary']['testedKnowledgePoints']}个，"
        f"从未考察{len(data['neverTested'])}个。按章节分值合计的四科占比：{share_text}。"
        f"知识点频次分档：高频{len(tiers['high'])}个、中频{len(tiers['medium'])}个、低频{len(tiers['low'])}个、极少{len(tiers['rare'])}个。"
        f"分值最高（考得最多）的10个章节：{chapter_rank}。累计分值最高的10个知识点：{top_text}。口径说明：{note}"
    )
    records.append(_base_record(data, f"{ID_PREFIX}overview", f"408真题考情总览（{span}）", None,
                                "大盘总览", overview, ["408", "真题", "考情", "考频", "分值", "占比", "章节", "真题分析"], "EXAM_OVERVIEW"))

    for subject in subjects:
        slug = SUBJECT_SLUGS[subject]
        chapters = data["chapters"][subject]
        ranked = sorted(chapters, key=lambda c: (-c["totalScore"], c["name"]))
        chapter_text = "；".join(
            f"{c['name']}{c['questions']}题{c['totalScore']}分（{'、'.join(chapter_trend(c['scores'], c['totalScore'])['tags'])}）"
            for c in ranked)
        subject_points = [p for p in points if p["subject"] == subject]
        high_points = [p for p in subject_points if p["yearCount"] >= 10]
        never = [p["name"] for p in data["neverTested"] if p["subject"] == subject]
        yearly = [sum(c["scores"][i] for c in chapters) for i in range(len(years))]
        content = (
            f"408统考{subject}真题考情（{span}，第三方统计）：按章节分值合计{subject_totals[subject]}分，"
            f"占四科章节分值合计的{_fmt(subject_totals[subject] / grand_total * 100)}%；按章节逐年合计，年均{_fmt(_mean(yearly))}分，"
            f"最高{max(yearly)}分、最低{min(yearly)}分。章节按分值排序：{chapter_text}。"
            f"考察≥10年的高频知识点{len(high_points)}个："
            + "、".join(f"{p['name']}（{p['yearCount']}年，{p['score']}分）" for p in high_points)
            + f"。从未考察：{'、'.join(never) if never else '无'}。口径说明：{note}"
        )
        records.append(_base_record(
            data, f"{ID_PREFIX}subject-{slug}", f"408真题{subject}考情（{span}）", subject, f"科目专项·{subject}",
            content, ["408", "真题", "考情", "考频", "分值", subject, "科目专项"], "EXAM_SUBJECT"))

        for index, chapter in enumerate(chapters, start=1):
            trend = chapter_trend(chapter["scores"], chapter["totalScore"])
            rank = [c["name"] for c in ranked].index(chapter["name"]) + 1
            yearly_text = "、".join(f"{year}年{score}分" for year, score in zip(years, chapter["scores"]))
            presence = f"{trend['zeroYears']}年未考察" if trend["zeroYears"] else "每年均有考察"
            content = (
                f"408统考{subject}「{chapter['name']}」章节真题考情（{span}，第三方统计）：累计{chapter['questions']}题、"
                f"{chapter['totalScore']}分，约占全部章节分值合计的{_fmt(chapter['totalScore'] / grand_total * 100)}%，"
                f"在{subject}{len(chapters)}个章节中按分值排第{rank}。年均{_fmt(trend['average'])}分；"
                f"前{TREND_RULES['earlyYears']}年（{early_span}）年均{_fmt(trend['early'])}分，"
                f"近{TREND_RULES['recentYears']}年（{recent_span}）年均{_fmt(trend['recent'])}分；{presence}。"
                f"本项目规则标签：{'、'.join(trend['tags'])}。逐年分值：{yearly_text}。口径说明：{note}"
            )
            records.append(_base_record(
                data, f"{ID_PREFIX}chapter-{slug}-{index:02d}", f"408真题{subject}·{chapter['name']}章节考情",
                subject, f"章节分析·{subject}/{chapter['name']}", content,
                chapter_keywords(subject, chapter["name"]), "EXAM_CHAPTER"))

        tier_parts = []
        for key in ("high", "medium", "low", "rare"):
            items = [p for p in tiers[key] if p["subject"] == subject]
            if not items:
                continue
            if key == "rare":
                listed = "、".join(f"{p['name']}（{'、'.join(map(str, p.get('years', [])))}年，{p['score']}分）" for p in items)
            else:
                listed = "、".join(f"{p['name']}（{p['yearCount']}年，{p['score']}分）" for p in items)
            tier_parts.append(f"{TIER_LABELS[key]}{len(items)}个：{listed}")
        content = (
            f"408统考{subject}知识点考察频次（{span}，第三方统计，括号内为考察年数与累计分值）：" + "；".join(tier_parts)
            + f"。从未考察：{'、'.join(never) if never else '无'}。口径说明：{note}"
        )
        records.append(_base_record(
            data, f"{ID_PREFIX}points-{slug}", f"408真题{subject}知识点考察频次", subject, f"知识点分析·{subject}",
            content, ["408", "真题", "考频", "知识点", "高频考点", subject], "EXAM_POINTS"))
    return records


def merge(base: list[dict[str, Any]], records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace any previous exam-analysis records in the base corpus and append the new ones."""
    kept = [record for record in base if not str(record.get("id", "")).startswith(ID_PREFIX)]
    return kept + records


def checksum(records: list[dict[str, Any]]) -> str:
    """Return the same canonical checksum that kaoyan-agent/retrieval.py uses for release ids."""
    canonical = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def main() -> None:
    """CLI entry: build and write a new corpus release next to the base file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path, help="current corpus JSON (not modified)")
    parser.add_argument("--data", default=DEFAULT_DATA, type=Path)
    parser.add_argument("--date", required=True, help="release date stamp, e.g. 20261118")
    parser.add_argument("--out-dir", type=Path, help="defaults to the base file's directory")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    data = json.loads(args.data.read_text(encoding="utf-8"))
    base = json.loads(args.base.read_text(encoding="utf-8"))
    merged = merge(base, build_records(data))
    digest = checksum(merged)
    out = (args.out_dir or args.base.parent) / f"real-corpus-{args.date}-{digest[:16]}.json"
    print(json.dumps({"records": len(merged), "examRecords": len(merged) - len(merge(base, [])),
                      "releaseId": "rag-v1-" + digest[:16], "output": str(out)}, ensure_ascii=False))
    if not args.dry_run:
        out.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
