"""Preview school.level changes, or rehearse them in an isolated local schema."""

import argparse
from collections import Counter
import fcntl
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import secrets
import tempfile
from types import ModuleType
from typing import Literal, Self

from pydantic import Field, TypeAdapter, model_validator

from school_metrics import SchoolChange, StrictModel

ROOT = Path(__file__).resolve().parents[1]
OPERATIONS = ROOT / ".cache/school-levels-20261201/operations"
LOCK_NAME = "kaoyan_school_metrics_v1"
COLUMNS = ("id", "name", "province", "level", "created_at", "updated_at")
SCHOOL_ENGINE = (
    "SELECT ENGINE FROM information_schema.TABLES "
    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='school'"
)
SCHOOL_TRIGGER_COUNT = (
    "SELECT COUNT(*) FROM information_schema.TRIGGERS "
    "WHERE TRIGGER_SCHEMA=DATABASE() AND EVENT_OBJECT_TABLE='school'"
)
SCHOOL_CHANGES = TypeAdapter(list[SchoolChange])


def helpers() -> ModuleType:
    """Load the existing local MySQL and backup helpers without invoking their CLI."""
    spec = importlib.util.spec_from_file_location("school_levels_helpers", ROOT / "scripts/import-real-data.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载数据库维护工具")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helper = helpers()
require = helper.require
sql = helper.sql


class Database(helper.Database):
    """Use the shared database boundary and ignore client files that could enable --force."""

    def __init__(self, name: str = helper.TARGET) -> None:
        """Connect only to the configured local database or an allowed random clone."""
        super().__init__(name)
        self.options.insert(0, "--no-defaults")


class Manifest(StrictModel):
    """Bind the exact reviewed-levels.json bytes to the manifest."""

    format: Literal["school-levels-v1"]
    database: Literal["kaoyan_dev"]
    reviewed_levels_sha256: str = Field(alias="reviewedLevelsSha256", pattern=r"^[a-f0-9]{64}$")


class Changes(StrictModel):
    """Limit this maintenance batch to distinct schools with reviewed NULL old values."""

    schools: list[SchoolChange] = Field(min_length=1)

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        """Reject repeated IDs and any change whose reviewed old level is non-NULL."""
        if len({school.school_id for school in self.schools}) != len(self.schools):
            raise ValueError("院校ID重复")
        if any(school.old_level is not None for school in self.schools):
            raise ValueError("oldLevel 必须为 NULL")
        return self


def load_manifest(path: Path, raw: bytes) -> Changes:
    """Validate the manifest and its sibling reviewed-levels.json before querying MySQL."""
    manifest = Manifest.model_validate_json(raw)
    reviewed = path.with_name("reviewed-levels.json").read_bytes()
    require(sha256(reviewed).hexdigest() == manifest.reviewed_levels_sha256, "院校清单 SHA-256 不符")
    return Changes(schools=SCHOOL_CHANGES.validate_json(reviewed))


def inspect(db: Database, changes: Changes) -> dict[str, object]:
    """Preview the exact targets and reject rows whose name or old level has changed."""
    require(db.query(SCHOOL_ENGINE) == "InnoDB", "school 必须是 InnoDB 表")
    require(db.query(SCHOOL_TRIGGER_COUNT) == "0", "school 存在触发器，停止导入")
    ids = ",".join(str(school.school_id) for school in changes.schools)
    rows = db.rows(
        "SELECT JSON_OBJECT('id',id,'name',name,'level',level) "
        f"FROM school WHERE id IN ({ids}) ORDER BY id;"
    )
    saved = {row["id"]: (row["name"], row["level"]) for row in rows}
    for school in changes.schools:
        require(
            saved.get(school.school_id) == (school.name, school.old_level),
            f"院校 {school.school_id} 不存在，或名称／旧层次已改变",
        )
    return {
        "database": db.name,
        "schoolLevelsToChange": len(changes.schools),
        "levels": dict(Counter(school.level for school in changes.schools)),
    }


def statement(changes: Changes) -> str:
    """Build one transaction that aborts when any NULL-only update misses its row."""
    lines = [
        "SET SESSION sql_mode='STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION';",
        "CREATE TEMPORARY TABLE school_level_guard(ok INT NOT NULL CHECK(ok=1)) ENGINE=InnoDB;",
        f"INSERT INTO school_level_guard VALUES(COALESCE(GET_LOCK('{LOCK_NAME}',10),0));",
        "START TRANSACTION;",
        # Hold the table metadata lock while checking the engine and triggers.
        f"SELECT id FROM school WHERE id={changes.schools[0].school_id} FOR UPDATE;",
        f"INSERT INTO school_level_guard VALUES(COALESCE(({SCHOOL_ENGINE})='InnoDB',0));",
        f"INSERT INTO school_level_guard VALUES(({SCHOOL_TRIGGER_COUNT})=0);",
    ]
    for school in changes.schools:
        # Keep MySQL's automatic updated_at value unchanged.
        lines.append(
            f"UPDATE school SET level={sql(school.level)}, updated_at=updated_at "
            f"WHERE id={school.school_id} AND CAST(name AS BINARY)=CAST({sql(school.name)} AS BINARY) "
            "AND level IS NULL;"
        )
        lines.append("INSERT INTO school_level_guard VALUES(ROW_COUNT()=1);")
    lines.extend(("COMMIT;", f"SELECT RELEASE_LOCK('{LOCK_NAME}');"))
    return "\n".join(lines) + "\n"


def rehearse(db: Database, changes: Changes, output: Path) -> dict[str, object]:
    """Copy just school to a fresh schema, verify backup restore and exercise rollback."""
    before = db.records("school")
    require(set(db.columns("school")) == set(COLUMNS), "school 字段不符，停止预演")
    name = "kaoyan_realdata_verify_" + secrets.token_hex(6)
    clone = Database(name)
    clone.query(f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4;", server=True)
    clone.query(f"CREATE TABLE school LIKE `{db.name}`.school;")
    values = [
        "(" + ",".join(sql(row[key]) if row[key] != "" else "''" for key in COLUMNS) + ")"
        for row in before
    ]
    clone.query("INSERT INTO school (" + ",".join(COLUMNS) + ") VALUES " + ",".join(values) + ";")
    backup = clone.backup(output)
    clone.query(backup.read_text(encoding="utf-8"), timeout=120)
    require(clone.tables() == ["school"] and clone.records("school") == before, "隔离备份回读不一致")
    inspect(clone, changes)

    # Populate the last target first, so a failure must roll back earlier updates.
    last = changes.schools[-1]
    clone.query(f"UPDATE school SET level={sql(last.level)}, updated_at=updated_at WHERE id={last.school_id};")
    stale = clone.records("school")
    transaction = statement(changes)
    try:
        clone.query(transaction)
    except RuntimeError as error:
        require("错误编号 3819；" in str(error), "隔离事务未按预期触发行数约束")
    else:
        raise RuntimeError("隔离事务未拒绝已填层次的目标")
    require(clone.records("school") == stale, "旧值不符时未完整回滚")
    clone.query(f"UPDATE school SET level=NULL, updated_at=updated_at WHERE id={last.school_id};")
    require(clone.records("school") == before, "隔离旧值夹具未恢复")

    clone.query(transaction)
    wanted = {school.school_id: school.level for school in changes.schools}
    expected = [{**row, "level": wanted.get(row["id"], row["level"])} for row in before]
    saved = clone.records("school")
    require(saved == expected, "隔离写入回读与预期不符")
    require(db.records("school") == before, "预演期间日常 school 数据发生变化")
    return {
        "restoreDatabase": clone.name,
        "backup": str(backup.relative_to(ROOT)),
        "backupSha256": sha256(backup.read_bytes()).hexdigest(),
        "backupRestoredTables": ["school"],
        "staleOldLevelRejected": True,
        "failureRollbackVerified": True,
        "schoolsReadBack": len(saved),
        "levelsUpdated": len(wanted),
        "alreadyPopulatedRowsUnchanged": sum(row["level"] is not None for row in before),
        "schoolOtherFieldsUnchanged": True,
        "dailySchoolUnchanged": True,
    }


def run(db: Database, changes: Changes, apply: bool) -> dict[str, object]:
    """Serialize local runs, rehearse and apply only when explicitly requested."""
    OPERATIONS.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (OPERATIONS / "operation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        preview = inspect(db, changes)
        output = Path(tempfile.mkdtemp(dir=OPERATIONS))
        report = {"preview": preview, "applied": False, **rehearse(db, changes, output)}
        if apply:
            inspect(db, changes)
            db.query(statement(changes))
            report["applied"] = True
        return report


def main() -> None:
    """Expose read-only preview, isolated rehearsal and SHA-bound apply."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rehearse", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--expected-sha")
    args = parser.parse_args()
    if args.apply and not args.expected_sha:
        parser.error("--apply 必须提供 --expected-sha")
    raw = args.manifest.read_bytes()
    checksum = sha256(raw).hexdigest()
    if args.apply and args.expected_sha != checksum:
        parser.error("--expected-sha 与导入清单 SHA-256 不符")
    changes = load_manifest(args.manifest, raw)
    db = Database()
    result = run(db, changes, args.apply) if args.rehearse or args.apply else inspect(db, changes)
    print(json.dumps({**result, "manifestSha256": checksum}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
