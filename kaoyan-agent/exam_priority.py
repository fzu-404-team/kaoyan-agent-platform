"""408 exam-frequency weighting for learning analysis (rule version exam-priority-rules-v1).

Reads two versioned, read-only files from the shared config directory:
config/exam-analysis-408.json (third-party aggregate statistics, numbers only) and
config/exam-408-chapter-map.json (question knowledge point -> exam chapter keywords).
It never reads the business database, never calls a model and never changes the
rule profile, blueprint or mastery index. The same rules are mirrored in
kaoyan-frontend/src/utils/exam-priority.ts; both sides test the same sample ranking.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)
CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
RULE_VERSION = "exam-priority-rules-v1"
PRIORITY_LIMIT = 5
HOT_LIMIT = 5
HOT_SCORE_RANK = 10
# Shared small-sample threshold for learning analysis (Java LearningProfileEngine.MIN_SAMPLES mirrors it).
# 2026-11-19: lowered from 5 to 1 for classroom demos.
SMALL_SAMPLE = 1
HIGH_FREQUENCY_YEARS = 15
SOURCE_NOTE = "第三方统计，口径未公开，仅宜比较相对高低"


@dataclass(frozen=True)
class ExamChapter:
    """One exam chapter with its third-party yearly scores."""

    subject: str
    name: str
    total_score: int
    scores: tuple[int, ...]

    @property
    def present_years(self) -> int:
        """Number of years in which the chapter scored at least one point."""
        return sum(1 for score in self.scores if score > 0)

    @property
    def high_frequency(self) -> bool:
        """Tested in at least HIGH_FREQUENCY_YEARS of the covered years."""
        return self.present_years >= HIGH_FREQUENCY_YEARS

    @property
    def label(self) -> str:
        """Display label `科目·章节`."""
        return f"{self.subject}·{self.name}"


@dataclass(frozen=True)
class ExamPoint:
    """One named knowledge point with the page's aggregate statistics."""

    subject: str
    name: str
    total_score: int
    present_years: int

    @property
    def high_frequency(self) -> bool:
        """Use the same high-frequency threshold as the chapter trend."""
        return self.present_years >= HIGH_FREQUENCY_YEARS

    @property
    def label(self) -> str:
        """Display the subject and point together."""
        return f"{self.subject}·{self.name}"


@dataclass(frozen=True)
class ChapterPriority:
    """Aggregated interval evidence for one chapter combined with exam frequency."""

    chapter: ExamChapter
    attempts: int
    wrong: int
    points: tuple[str, ...]
    exam_factor: float
    priority: float

    @property
    def small_sample(self) -> bool:
        """Fewer than SMALL_SAMPLE attempts; ranking only, no mastery conclusion."""
        return self.attempts < SMALL_SAMPLE


@dataclass(frozen=True)
class ExamAnalysis:
    """Result of combining one learning snapshot with the exam reference."""

    priorities: tuple[ChapterPriority, ...]
    untouched_hot: tuple[ExamChapter, ...]
    unmapped: tuple[str, ...]
    has_evidence: bool


class ExamReference:
    """Validated exam statistics plus the knowledge-point-to-chapter keyword map."""

    def __init__(self, data: dict[str, Any], chapter_map: dict[str, Any]) -> None:
        """Validate both files; raise ValueError instead of guessing on bad data."""
        chapters: dict[tuple[str, str], ExamChapter] = {}
        years = data.get("years")
        if not isinstance(years, list) or not years:
            raise ValueError("EXAM_DATA_INVALID")
        for subject in data.get("subjects", []):
            for row in data["chapters"][subject]:
                scores = tuple(int(value) for value in row["scores"])
                if len(scores) != len(years) or sum(scores) != row["totalScore"]:
                    raise ValueError("EXAM_DATA_INVALID")
                chapters[(subject, row["name"])] = ExamChapter(subject, row["name"], int(row["totalScore"]), scores)
        self.version = str(chapter_map.get("version", ""))
        self.keywords: list[tuple[str, ExamChapter]] = []
        for row in chapter_map.get("chapters", []):
            chapter = chapters.get((row["subject"], row["chapter"]))
            if chapter is None or not row.get("keywords"):
                raise ValueError("EXAM_CHAPTER_MAP_INVALID")
            self.keywords.extend((str(word).lower(), chapter) for word in row["keywords"] if str(word).strip())
        if {chapter for _, chapter in self.keywords} != set(chapters.values()):
            raise ValueError("EXAM_CHAPTER_MAP_INVALID")
        self.chapters = tuple(chapters.values())
        points = []
        for rows in data.get("knowledgePointTiers", {}).values():
            for row in rows:
                count, score = _int(row["yearCount"]), _int(row["score"])
                if count is None or not 1 <= count <= len(years) or score is None:
                    raise ValueError("EXAM_DATA_INVALID")
                points.append(ExamPoint(row["subject"], row["name"], score, count))
        points.extend(ExamPoint(row["subject"], row["name"], 0, 0) for row in data.get("neverTested", []))
        self.points = tuple(points)
        self.max_score = max(chapter.total_score for chapter in self.chapters)
        self.top_scored = self.by_exam_score(HOT_SCORE_RANK)

    def chapter_of(self, knowledge_point: str, subject: str | None = None) -> ExamChapter | None:
        """Longest matching keyword wins; a tie between different chapters is unmapped."""
        text = knowledge_point.lower()
        best = 0
        hits: set[ExamChapter] = set()
        for word, chapter in self.keywords:
            if subject and chapter.subject != subject:
                continue
            if word in text:
                if len(word) > best:
                    best, hits = len(word), {chapter}
                elif len(word) == best:
                    hits.add(chapter)
        return next(iter(hits)) if len(hits) == 1 else None

    def by_exam_score(self, limit: int) -> tuple[ExamChapter, ...]:
        """Chapters with the highest third-party cumulative score."""
        return tuple(sorted(self.chapters, key=lambda c: (-c.total_score, c.subject, c.name))[:limit])

    def exam_focus(self, question: str) -> ExamChapter | ExamPoint | None:
        """Find one named topic, preferring the longest overlapping configured name."""
        hits: dict[tuple[int, int], set[ExamChapter | ExamPoint]] = {}
        for topic in (*self.chapters, *self.points):
            for match in _named_matches(question, topic.name):
                hits.setdefault(match.span(), set()).add(topic)
        spans: set[int] = set()
        topics: set[ExamChapter | ExamPoint] = set()
        # Equal spans can represent names shared by different subjects.
        for start, end in sorted(hits, key=lambda hit: hit[0] - hit[1]):
            if spans.isdisjoint(range(start, end)):
                spans.update(range(start, end))
                topics.update(hits[start, end])
        if topics:
            return next(iter(topics)) if len(topics) == 1 else None
        chapter = self.chapter_of(question)
        if chapter and any(
            mapped == chapter and len(word) > 1 and _named_matches(question, word)
            for word, mapped in self.keywords
        ):
            return chapter
        return None


def _named_matches(question: str, name: str) -> list[re.Match[str]]:
    """Keep short chapter names and ASCII tokens from matching inside other words."""
    pattern = re.escape(name)
    if name[0].isascii():
        pattern = r"(?<![a-z0-9])" + pattern
    if name[-1].isascii():
        pattern += r"(?![a-z0-9])"
    if len(name) == 1:
        pattern += r"(?=\s*(?:在|考|常考|历年|真题|的?(?:考情|考频)|章|累计|高频|[？?]|$))"
    return list(re.finditer(pattern, question, re.I))


@lru_cache(maxsize=1)
def default_reference() -> ExamReference:
    """Load the shared versioned config files once per process (read-only)."""
    data = json.loads((CONFIG_DIR / "exam-analysis-408.json").read_text(encoding="utf-8"))
    chapter_map = json.loads((CONFIG_DIR / "exam-408-chapter-map.json").read_text(encoding="utf-8"))
    return ExamReference(data, chapter_map)


def _int(value: Any) -> int | None:
    """Accept nonnegative integers only (booleans excluded)."""
    return value if type(value) is int and value >= 0 else None


def _point_evidence(row: dict[str, Any]) -> tuple[str, int, int] | None:
    """Return (name, attempts, wrong) for one interval statistics row."""
    name = row.get("knowledgePoint") or row.get("name")
    attempts = _int(row.get("questionCount", row.get("count")))
    correct = _int(row.get("correctCount", row.get("correct")))
    if not isinstance(name, str) or not name or attempts is None or correct is None or correct > attempts:
        return None
    return name, attempts, attempts - correct


def analyze(points: list[Any], items: list[Any] | None = None,
            reference: ExamReference | None = None) -> ExamAnalysis:
    """Combine interval wrong evidence with exam chapter frequency.

    Interval statistics are used when present; otherwise each authorized wrong-book
    item counts as one attempt with one error. Only chapters with errors are ranked.
    """
    reference = reference or default_reference()
    totals: dict[ExamChapter, list[int]] = {}
    names: dict[ExamChapter, dict[str, int]] = {}
    unmapped: list[str] = []
    evidence: list[tuple[str, str | None, int, int]] = []
    for row in points or []:
        parsed = _point_evidence(row) if isinstance(row, dict) else None
        if parsed:
            evidence.append((parsed[0], None, parsed[1], parsed[2]))
    if not evidence:
        for item in items or []:
            if not isinstance(item, dict) or not isinstance(item.get("knowledgePoint"), str):
                continue
            if item.get("inWrongBook") is True or item.get("correct") in (0, False):
                subject = item.get("subject") if isinstance(item.get("subject"), str) else None
                evidence.append((item["knowledgePoint"], subject, 1, 1))
    for name, subject, attempts, wrong in evidence:
        chapter = reference.chapter_of(name, subject)
        if chapter is None:
            unmapped.append(name)
            continue
        total = totals.setdefault(chapter, [0, 0])
        total[0] += attempts
        total[1] += wrong
        if wrong:
            names.setdefault(chapter, {})
            names[chapter][name] = names[chapter].get(name, 0) + wrong
    priorities = []
    for chapter, (attempts, wrong) in totals.items():
        if wrong <= 0:
            continue
        factor = chapter.total_score / reference.max_score
        priority = round((wrong + 1) / (attempts + 2) * (0.5 + 0.5 * factor), 3)
        top_points = tuple(name for name, _ in sorted(names.get(chapter, {}).items(), key=lambda kv: (-kv[1], kv[0]))[:3])
        priorities.append(ChapterPriority(chapter, attempts, wrong, top_points, round(factor, 3), priority))
    priorities.sort(key=lambda p: (-p.priority, -p.wrong, p.chapter.subject, p.chapter.name))
    practiced = set(totals)
    # Without any mapped evidence we cannot tell which chapters lack attempts.
    hot = [c for c in reference.by_exam_score(len(reference.chapters))
           if c not in practiced and (c.high_frequency or c in reference.top_scored)] if practiced else []
    return ExamAnalysis(tuple(priorities[:PRIORITY_LIMIT]), tuple(hot[:HOT_LIMIT]),
                        tuple(dict.fromkeys(unmapped)), bool(evidence))


def try_analyze(points: list[Any], items: list[Any] | None = None) -> ExamAnalysis | None:
    """Optional enrichment: a missing or invalid exam reference degrades to the old answer."""
    try:
        return analyze(points, items)
    except (OSError, ValueError, KeyError, TypeError) as error:
        log.warning("examReferenceUnavailable=%s", type(error).__name__)
        return None


def model_reference(analysis: ExamAnalysis) -> dict[str, Any]:
    """Read-only structured summary for model context; no instructions, no identifiers."""
    return {
        "ruleVersion": RULE_VERSION,
        "source": SOURCE_NOTE,
        "priorities": [
            {"subject": p.chapter.subject, "chapter": p.chapter.name, "questionCount": p.attempts,
             "wrongAttempts": p.wrong, "examTotalScore": p.chapter.total_score,
             "highFrequency": p.chapter.high_frequency, "smallSample": p.small_sample, "points": list(p.points)}
            for p in analysis.priorities
        ],
        "untouchedHighFrequency": [
            {"subject": c.subject, "chapter": c.name, "examTotalScore": c.total_score}
            for c in analysis.untouched_hot
        ],
        "unmappedCount": len(analysis.unmapped),
    }


def study_topics(analysis: ExamAnalysis, fallback: list[str], limit: int = 10,
                 reference: ExamReference | None = None) -> list[str]:
    """Daily topics: priority chapters, then untouched hot chapters, then original points.

    Use the highest-scoring exam chapters when both personal evidence and fallback topics are absent.
    """
    reference = reference or default_reference()
    ordered = [p.chapter.label for p in analysis.priorities]
    ordered += [c.label for c in analysis.untouched_hot]
    if not analysis.has_evidence and not fallback:
        ordered += [c.label for c in reference.by_exam_score(HOT_LIMIT)]
    ordered += fallback
    return list(dict.fromkeys(topic for topic in ordered if topic))[:limit]
