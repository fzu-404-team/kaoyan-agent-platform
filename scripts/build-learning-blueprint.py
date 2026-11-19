"""Build a reviewable 408 estimation blueprint (blueprint-rules-v1); never touches a database.

Input is a read-only export of question-bank group counts (subject, knowledge_point,
difficulty, n) for approved, active, single-choice, non-withdrawn questions. Output
is the POST body for /api/learning/admin/blueprints plus a Markdown preview for
the human reviewer. Rules: 考研Agent平台搭建文档.md#四科408估分蓝图发布契约2026-11-19.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

RULE = "blueprint-rules-v1"
SUBJECTS = ("数据结构", "计算机组成原理", "操作系统", "计算机网络")
# 408 syllabus paper structure (out of 150) and the user-approved 20-question split.
SYLLABUS_SCORE = {"数据结构": 45, "计算机组成原理": 45, "操作系统": 35, "计算机网络": 25}
CELLS_PER_SUBJECT = {"数据结构": 6, "计算机组成原理": 6, "操作系统": 5, "计算机网络": 3}
DIFFICULTY_ORDER = ("MEDIUM", "EASY", "HARD")


@dataclass(frozen=True)
class PoolCell:
    """One knowledge point and difficulty with its drawable question count."""

    subject: str
    point: str
    difficulty: str
    count: int
    chapter: str | None


def point_id(subject: str, point: str) -> str:
    """Return the Java-compatible knowledgePointId (SHA-256 prefix of subject:point)."""
    return hashlib.sha256(f"{subject}:{point}".encode("utf-8")).hexdigest()[:24]


def chapter_of(subject: str, point: str, chapters: list[dict]) -> str | None:
    """Map a knowledge point with the existing exam-priority rule: longest keyword wins."""
    best, hits = 0, set()
    for chapter in chapters:
        if chapter["subject"] != subject:
            continue
        for keyword in chapter["keywords"]:
            if keyword.lower() in point.lower():
                if len(keyword) > best:
                    best, hits = len(keyword), {chapter["chapter"]}
                elif len(keyword) == best:
                    hits.add(chapter["chapter"])
    return next(iter(hits)) if len(hits) == 1 else None


def load_pool(path: Path, chapters: list[dict]) -> list[PoolCell]:
    """Read the tab-separated group-count export."""
    with path.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    return [
        PoolCell(row["subject"], row["knowledge_point"], row["difficulty"], int(row["n"]),
                 chapter_of(row["subject"], row["knowledge_point"], chapters))
        for row in rows
        if row["subject"] in SUBJECTS and row["difficulty"] in DIFFICULTY_ORDER and int(row["n"]) > 0
    ]


def pick_cell(candidates: list[PoolCell], used: set[tuple[str, str]], avoid: str | None) -> PoolCell:
    """Prefer ≥2 drawable questions, then MEDIUM/EASY/HARD (a new difficulty first), then name."""
    free = [cell for cell in candidates if (cell.point, cell.difficulty) not in used]

    def key(cell: PoolCell) -> tuple:
        return (cell.count < 2, cell.difficulty == avoid, DIFFICULTY_ORDER.index(cell.difficulty), cell.point)

    return min(free, key=key)


def build(pool: list[PoolCell], chapter_map: list[dict], analysis: dict) -> list[dict]:
    """Apply blueprint-rules-v1 and return the cells with weights summing to 1."""
    order = {(c["subject"], c["chapter"]): index for index, c in enumerate(chapter_map)}
    cells: list[dict] = []
    for subject in SUBJECTS:
        scores = {row["name"]: row["totalScore"] for row in analysis["chapters"][subject]}
        available = sorted(
            {cell.chapter for cell in pool if cell.subject == subject and cell.chapter},
            key=lambda name: (-scores[name], order[(subject, name)]),
        )
        size = CELLS_PER_SUBJECT[subject]
        slots = list(available[:size])
        index = 0
        while len(slots) < size:
            chapter = available[index % len(available)]
            if sum(1 for cell in pool if cell.subject == subject and cell.chapter == chapter) > slots.count(chapter):
                slots.append(chapter)
            index += 1
            if index > 10 * size:
                raise SystemExit(f"{subject}: 题库格子不足 {size} 个")
        total = sum(scores[name] for name in set(slots))
        used: set[tuple[str, str]] = set()
        chosen: dict[str, list[PoolCell]] = {}
        for chapter in slots:
            candidates = [cell for cell in pool if cell.subject == subject and cell.chapter == chapter]
            previous = chosen.get(chapter, [])
            cell = pick_cell(candidates, used, previous[0].difficulty if previous else None)
            used.add((cell.point, cell.difficulty))
            chosen.setdefault(chapter, []).append(cell)
        for chapter in dict.fromkeys(slots):  # each chapter once, in slot order
            share = SYLLABUS_SCORE[subject] / 150 * scores[chapter] / total
            for cell in chosen[chapter]:
                cells.append({
                    "subject": subject,
                    "knowledgePoint": cell.point,
                    "knowledgePointId": point_id(subject, cell.point),
                    "difficulty": cell.difficulty,
                    "count": 1,
                    "weight": share / len(chosen[chapter]),
                    "_chapter": chapter,
                    "_chapterScore": scores[chapter],
                    "_pool": cell.count,
                })
    for cell in cells:
        cell["weight"] = round(cell["weight"], 6)
    largest = max(cells, key=lambda cell: cell["weight"])
    largest["weight"] = round(largest["weight"] + 1 - sum(cell["weight"] for cell in cells), 6)
    return cells


def validate(cells: list[dict]) -> None:
    """Mirror LearningProfiles.publish() so the reviewed file cannot be rejected later."""
    if {cell["subject"] for cell in cells} != set(SUBJECTS):
        raise SystemExit("必须覆盖四科")
    if abs(sum(cell["weight"] for cell in cells) - 1) > 1e-6:
        raise SystemExit("权重和必须为1")
    if sum(cell["count"] for cell in cells) > 50 or len(cells) > 200:
        raise SystemExit("题数或格子数超限")
    keys = {(cell["knowledgePointId"], cell["difficulty"]) for cell in cells}
    if len(keys) != len(cells) or any(cell["weight"] <= 0 for cell in cells):
        raise SystemExit("格子重复或权重非正")
    if any(cell["knowledgePointId"] != point_id(cell["subject"], cell["knowledgePoint"]) for cell in cells):
        raise SystemExit("知识点编号不一致")


def digest(path: Path) -> str:
    """SHA-256 of an input file, recorded in the preview."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def preview(blueprint: dict, cells: list[dict], inputs: dict[str, Path]) -> str:
    """Render the reviewer table."""
    labels = {"EASY": "易", "MEDIUM": "中", "HARD": "难"}
    lines = [
        f"# 408估分蓝图审核表 `{blueprint['id']}` v{blueprint['version']}",
        "",
        f"规则 `{RULE}`，见[搭建文档](../../考研Agent平台搭建文档.md#四科408估分蓝图发布契约2026-11-19)。"
        "科目权重按大纲 45:45:35:25，科内按第三方章节累计分的相对高低（口径未公开，仅作相对比较）。",
        "",
        "| # | 科目 | 章节（累计分） | 知识点（题库原文） | 难度 | 可抽题数 | 权重 | 折合分（×150） |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for index, cell in enumerate(cells, 1):
        lines.append(
            f"| {index} | {cell['subject']} | {cell['_chapter']}（{cell['_chapterScore']}） | {cell['knowledgePoint']} | "
            f"{labels[cell['difficulty']]} | {cell['_pool']} | {cell['weight']:.6f} | {cell['weight'] * 150:.1f} |"
        )
    lines += ["", "| 科目 | 格数 | 权重合计 |", "| --- | --- | --- |"]
    for subject in SUBJECTS:
        part = [cell for cell in cells if cell["subject"] == subject]
        lines.append(f"| {subject} | {len(part)} | {sum(c['weight'] for c in part):.6f} |")
    lines += ["", "输入文件 SHA-256："]
    lines += [f"- `{name}`：`{digest(path)}`" for name, path in inputs.items()]
    return "\n".join(lines) + "\n"


def main() -> None:
    """Parse arguments, build, validate and write the blueprint and preview."""
    parser = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parents[1]
    parser.add_argument("--pool", type=Path, required=True, help="题库分组计数导出（TSV）")
    parser.add_argument("--chapter-map", type=Path, default=root / "config/exam-408-chapter-map.json")
    parser.add_argument("--exam-analysis", type=Path, default=root / "config/exam-analysis-408.json")
    parser.add_argument("--id", required=True)
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    chapter_map = json.loads(args.chapter_map.read_text(encoding="utf-8"))["chapters"]
    analysis = json.loads(args.exam_analysis.read_text(encoding="utf-8"))
    cells = build(load_pool(args.pool, chapter_map), chapter_map, analysis)
    validate(cells)
    blueprint = {
        "id": args.id,
        "version": args.version,
        "cells": [{k: v for k, v in cell.items() if not k.startswith("_")} for cell in cells],
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "blueprint.json").write_text(
        json.dumps(blueprint, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    inputs = {"pool": args.pool, "chapter-map": args.chapter_map, "exam-analysis": args.exam_analysis}
    (args.output_dir / "preview.md").write_text(preview(blueprint, cells, inputs), encoding="utf-8")
    print(f"cells={len(cells)} weightSum={sum(c['weight'] for c in cells):.6f} -> {args.output_dir}")


if __name__ == "__main__":
    main()
