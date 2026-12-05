#!/usr/bin/env python3
"""Preview, rehearse or apply an approved knowledge-document JSON manifest."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import secrets
import sys
from types import ModuleType
from typing import Protocol, TypedDict

ROOT = Path(__file__).resolve().parents[1]
OPERATIONS = ROOT / ".cache/knowledge-expansion-20261201/operations"
SUBJECTS = {"数据结构", "计算机组成原理", "操作系统", "计算机网络"}
TEXT_FIELDS = (
    "id", "title", "subject", "url", "locator", "version", "retrievedAt", "license", "content",
)


class DocumentSource(TypedDict):
    """Fields projected to document and its source footer."""

    id: str
    title: str
    subject: str
    url: str
    locator: str
    version: str
    retrievedAt: str
    license: str
    content: str


@dataclass(frozen=True)
class Manifest:
    """Validated document sources and the SHA-256 of the exact approved input bytes."""

    records: tuple[DocumentSource, ...]
    sha256: str


class Database(Protocol):
    """Local MySQL operations supplied by import-real-data.py."""

    name: str

    def query(self, statement: str, server: bool = False, timeout: int = 90) -> str: ...
    def rows(self, statement: str) -> list[dict[str, object]]: ...
    def snapshot(self) -> dict[str, list[str]]: ...
    def backup(self, output: Path) -> Path: ...


def helpers() -> ModuleType:
    """Load the existing local-MySQL and backup helpers without running their CLI."""
    spec = importlib.util.spec_from_file_location("knowledge_import_helpers", ROOT / "scripts/import-real-data.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载数据库维护工具")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_manifest(path: Path) -> Manifest:
    """Read a nonempty JSON array and reject unapproved or invalid records before DB access."""
    raw = path.read_bytes()
    source = json.loads(raw)
    if not isinstance(source, list) or not source:
        raise ValueError("清单须为非空 JSON 数组")
    records = []
    seen = set()
    for index, row in enumerate(source, 1):
        if (not isinstance(row, dict) or row.get("reviewStatus") != "verified"
                or row.get("domain") != "knowledge"):
            raise ValueError(f"清单第 {index} 条须为 verified 的 knowledge 资料")
        if any(not isinstance(row.get(field), str) or not row[field].strip() for field in TEXT_FIELDS):
            raise ValueError(f"清单第 {index} 条缺少必填文本字段")
        if row["id"] in seen:
            raise ValueError(f"清单第 {index} 条 id 重复")
        if row["subject"] not in SUBJECTS or len(row["title"]) > 255 or len(row["url"]) > 500:
            raise ValueError(f"清单第 {index} 条科目、标题或 URL 长度不符合 document 契约")
        seen.add(row["id"])
        records.append(row)
    return Manifest(tuple(records), hashlib.sha256(raw).hexdigest())


def verify_approval(manifest: Manifest, expected_sha: str | None) -> None:
    """Require the full reviewed file SHA before connecting in apply mode."""
    if expected_sha != manifest.sha256:
        raise ValueError("--apply 必须提供与已审阅清单匹配的完整 --expected-sha")


def preview(db: Database, manifest: Manifest) -> dict[str, object]:
    """Read only existing title/subject identities and report the first insert per pair."""
    rows = db.rows("SELECT JSON_OBJECT('title', title, 'subject', subject) FROM document;")
    known = {(row["title"], row["subject"]) for row in rows}
    inserted = []
    skipped = []
    for row in manifest.records:
        key = (row["title"], row["subject"])
        entries = skipped if key in known else inserted
        entries.append({field: row[field] for field in ("id", "title", "subject")})
        known.add(key)
    return {"database": db.name, "manifestSha256": manifest.sha256, "toInsert": inserted, "skipped": skipped}


def _insert_sql(manifest: Manifest, helper: ModuleType) -> str:
    # Lock the full primary-key range, including gaps, so concurrent writers
    # cannot race the title/subject check even without a unique index.
    lines = [
        "SET SESSION sql_mode='STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION';",
        "CREATE TEMPORARY TABLE knowledge_import_guard(ok INT NOT NULL CHECK(ok=1));",
        "INSERT INTO knowledge_import_guard VALUES(IF(GET_LOCK('kaoyan_knowledge_documents_v1',10)=1,1,0));",
        "SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;",
        "START TRANSACTION;",
        "SELECT id FROM document FORCE INDEX (PRIMARY) ORDER BY id FOR UPDATE;",
    ]
    for row in manifest.records:
        values = helper.document_values(row)
        fields = ",".join(f"`{field}`" for field in values)
        literals = ",".join(helper.sql(value) for value in values.values())
        where = " AND ".join(
            f"CAST(`{field}` AS BINARY)=CAST({helper.sql(row[field])} AS BINARY)"
            for field in ("title", "subject")
        )
        lines.append(f"SELECT EXISTS (SELECT 1 FROM document WHERE {where}) INTO @existing_document;")
        lines.append(f"INSERT INTO document ({fields}) SELECT {literals} WHERE @existing_document=0;")
        lines.append("SELECT CONCAT('inserted:', ROW_COUNT());")
    lines.extend(["COMMIT;", "DO RELEASE_LOCK('kaoyan_knowledge_documents_v1');"])
    return "\n".join(lines) + "\n"


def _apply_documents(db: Database, manifest: Manifest, helper: ModuleType) -> dict[str, object]:
    engine = db.query("SELECT ENGINE FROM information_schema.TABLES "
                      "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='document';")
    helper.require(engine == "InnoDB", "document 须为 InnoDB 表")
    result = db.query(_insert_sql(manifest, helper), timeout=120)
    flags = [line.removeprefix("inserted:") for line in result.splitlines() if line.startswith("inserted:")]
    helper.require(len(flags) == len(manifest.records) and set(flags) <= {"0", "1"}, "导入结果行数或状态不符")
    report = {"database": db.name, "manifestSha256": manifest.sha256, "inserted": [], "skipped": []}
    for row, flag in zip(manifest.records, flags):
        report["inserted" if flag == "1" else "skipped"].append(
            {field: row[field] for field in ("id", "title", "subject")}
        )
    return report


def run(manifest: Manifest, helper: ModuleType, *, apply: bool = False) -> dict[str, object]:
    """Back up the local database, verify a random restore, and rehearse before any apply."""
    db = helper.Database()
    OPERATIONS.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (OPERATIONS / "operation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = OPERATIONS / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        output.mkdir(mode=0o700)
        before = db.snapshot()
        backup = db.backup(output)
        helper.require(db.snapshot() == before, "备份期间日常数据变化，停止")
        name = "kaoyan_realdata_verify_" + secrets.token_hex(6)
        db.query(f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4;", server=True)
        clone = helper.Database(name)
        clone.query(backup.read_text(encoding="utf-8"), timeout=120)
        helper.require(clone.snapshot() == before, "隔离库恢复与备份前摘要不符")

        plan = preview(clone, manifest)
        rehearsed = _apply_documents(clone, manifest, helper)
        helper.require(rehearsed["inserted"] == plan["toInsert"] and rehearsed["skipped"] == plan["skipped"],
                       "隔离库导入结果与预览不符")
        after = clone.snapshot()
        helper.require(
            all(fingerprints == after[table] for table, fingerprints in before.items() if table != "document")
            and set(before["document"]) <= set(after["document"])
            and len(after["document"]) == len(before["document"]) + len(plan["toInsert"]),
            "隔离库出现非预期数据变更",
        )
        repeated = _apply_documents(clone, manifest, helper)
        helper.require(not repeated["inserted"] and clone.snapshot() == after, "重复导入改变了已有记录")

        report = {"applied": apply, "rehearsal": rehearsed, "backup": str(backup), "repeatUnchanged": True}
        if apply:
            helper.require(db.snapshot() == before, "预演期间日常数据变化，停止")
            report["result"] = _apply_documents(db, manifest, helper)
        helper.dump(output / "report.json", report)
        return report


def main() -> None:
    """Expose a read-only preview and explicit rehearsal or SHA-bound apply modes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="用户已批准的资料 JSON 数组")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rehearse", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--expected-sha")
    args = parser.parse_args()
    try:
        manifest = load_manifest(args.manifest)
        if args.apply:
            verify_approval(manifest, args.expected_sha)
        helper = helpers()
        result = run(manifest, helper, apply=args.apply) if args.rehearse or args.apply else preview(
            helper.Database(), manifest
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"导入失败：{error}\n")


if __name__ == "__main__":
    main()
