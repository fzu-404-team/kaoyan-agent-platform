#!/usr/bin/env python3
"""Append reviewed question stems from the local MySQL database to a corpus release."""

import argparse
from datetime import date
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import ModuleType
from typing import Protocol, TypedDict

ROOT = Path(__file__).resolve().parents[1]
QUESTION_COLUMNS = (
    "id", "version", "subject", "knowledge_point", "difficulty", "source_type",
    "content", "option_a", "option_b", "option_c", "option_d",
)
QUESTION_SQL = (
    "SELECT JSON_OBJECT("
    + ", ".join(f"'{column}', `{column}`" for column in QUESTION_COLUMNS)
    + ") FROM question WHERE review_status='APPROVED' AND active=1 ORDER BY id;"
)


class QuestionRow(TypedDict):
    """The explicit projection read from the published question table."""

    id: int
    version: int
    subject: str
    knowledge_point: str | None
    difficulty: str
    source_type: str
    content: str
    option_a: str | None
    option_b: str | None
    option_c: str | None
    option_d: str | None


class QuestionReader(Protocol):
    """Only a read method is needed from the database helper."""

    def rows(self, statement: str) -> list[QuestionRow]:
        """Return decoded JSON rows from the given SELECT statement."""
        ...


def helpers() -> ModuleType:
    """Load the shared local MySQL helper without running its import CLI."""
    spec = importlib.util.spec_from_file_location(
        "question_stem_helpers", ROOT / "scripts/import-real-data.py",
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载数据库维护工具")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_question_stems(db: QuestionReader, retrieved_on: date) -> list[dict[str, object]]:
    """Read approved, active questions and project only the public stem and options."""
    records = []
    for row in db.rows(QUESTION_SQL):
        stem = row["content"].strip()
        if not stem:
            raise ValueError("已发布题目的题干为空")
        point = (row["knowledge_point"] or "").strip()
        token = sha256(f'{row["id"]}:{row["version"]}'.encode("utf-8")).hexdigest()[:12]
        options = (row["option_a"], row["option_b"], row["option_c"], row["option_d"])
        title = stem.splitlines()[0].strip()
        if len(title) > 100:
            title = title[:99] + "…"
        records.append({
            "id": f"question-{token}",
            "domain": "question",
            "title": title,
            "url": "",
            "locator": "本机已审核题库",
            "version": str(row["version"]),
            "retrievedAt": retrieved_on.isoformat(),
            "license": "本机已审核题库，仅供本项目使用",
            "content": "\n".join([stem, *(f"{letter}. {option or ''}" for letter, option in zip("ABCD", options))]),
            "subject": row["subject"],
            "keywords": [point] if point else [],
            "reviewStatus": "verified",
            "metadata": {
                "kind": "question_stem",
                "questionId": row["id"],
                "version": row["version"],
                "subject": row["subject"],
                "knowledgePoint": point,
                "difficulty": row["difficulty"],
                "sourceType": row["source_type"],
            },
        })
    return records


def build_release(db: QuestionReader, base: Path, out_dir: Path, retrieved_on: date) -> dict[str, str | int]:
    """Append stems and exclusively create the content-addressed corpus file."""
    records = json.loads(base.read_text(encoding="utf-8"))
    questions = read_question_stems(db, retrieved_on)
    published = [*records, *questions]
    if len({row["id"] for row in published}) != len(published):
        raise ValueError("语料与题干存在重复编号")
    canonical = json.dumps(published, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    checksum = sha256(canonical.encode("utf-8")).hexdigest()[:16]
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"question-stem-corpus-{checksum}.json"
    content = json.dumps(published, ensure_ascii=False, indent=2) + "\n"
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=out_dir, delete=False,
    ) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.close()
            target.hardlink_to(temporary)
        except FileExistsError:
            if target.read_text(encoding="utf-8") != content:
                raise ValueError("同名版本内容不一致") from None
        finally:
            temporary.unlink()
    return {
        "file": str(target.resolve()),
        "questionRecords": len(questions),
        "total": len(published),
        "releaseId": f"rag-v1-{checksum}",
    }


def main() -> None:
    """Read the local database and write a new release to the requested directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()
    db = helpers().Database()
    db.options.insert(0, "--no-defaults")
    print(json.dumps(build_release(db, args.base, args.out_dir, date.today()), ensure_ascii=False))


if __name__ == "__main__":
    main()
