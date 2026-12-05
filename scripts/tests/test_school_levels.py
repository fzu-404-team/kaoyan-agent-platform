"""Check the level-only manifest, optimistic update guard and CLI confirmation."""
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest
from pydantic import ValidationError

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))


@pytest.fixture
def importer() -> ModuleType:
    """Load the CLI with no live database connection."""
    spec = importlib.util.spec_from_file_location("test_school_levels_importer", SCRIPTS / "import-school-levels.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_manifest(importer: ModuleType, directory: Path, **overrides: object) -> Path:
    """Write a checksum-matched fixture, with optional changes to its review row."""
    row = {
        "schoolId": 42,
        "name": "测试大学",
        "oldLevel": None,
        "level": "双一流",
        "evidenceNote": "测试资料",
        "sources": [{
            "title": "教育部双一流高校名单",
            "url": "https://www.moe.gov.cn/test",
            "locator": "测试位置",
            "retrievedAt": "2026-11-01",
            "sourceType": "OFFICIAL",
        }],
        **overrides,
    }
    reviewed = json.dumps([row], ensure_ascii=False).encode()
    (directory / "reviewed-levels.json").write_bytes(reviewed)
    manifest = directory / "manifest.json"
    manifest.write_text(json.dumps({
        "format": "school-levels-v1",
        "database": "kaoyan_dev",
        "reviewedLevelsSha256": importer.sha256(reviewed).hexdigest(),
    }), encoding="utf-8")
    return manifest


@pytest.mark.parametrize(
    ("overrides", "error"),
    [({"level": "一本"}, "普通本科"), ({"oldLevel": "211"}, "oldLevel 必须为 NULL")],
)
def test_manifest_rejects_unsupported_level_or_non_null_old_level(
    importer: ModuleType, tmp_path: Path, overrides: dict[str, object], error: str,
) -> None:
    path = write_manifest(importer, tmp_path, **overrides)
    with pytest.raises(ValidationError, match=error):
        importer.load_manifest(path, path.read_bytes())


def test_manifest_rejects_changed_reviewed_bytes(importer: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(importer, tmp_path)
    reviewed = path.with_name("reviewed-levels.json")
    reviewed.write_bytes(reviewed.read_bytes() + b"\n")
    with pytest.raises(RuntimeError, match="SHA-256 不符"):
        importer.load_manifest(path, path.read_bytes())


def test_update_requires_an_exact_target_and_one_changed_null_row(importer: ModuleType, tmp_path: Path) -> None:
    path = write_manifest(importer, tmp_path)
    changes = importer.load_manifest(path, path.read_bytes())
    lines = importer.statement(changes).splitlines()
    (index,) = [i for i, line in enumerate(lines) if line.startswith("UPDATE ")]
    assert lines[index] == (
        f"UPDATE school SET level={importer.sql('双一流')}, updated_at=updated_at "
        f"WHERE id=42 AND CAST(name AS BINARY)=CAST({importer.sql('测试大学')} AS BINARY) AND level IS NULL;"
    )
    assert lines[index + 1] == "INSERT INTO school_level_guard VALUES(ROW_COUNT()=1);"
    assert lines.index("START TRANSACTION;") < index < index + 1 < lines.index("COMMIT;")


@pytest.mark.parametrize("saved_level", ["211", "双一流", ""])
def test_preview_rejects_changed_old_value(importer: ModuleType, tmp_path: Path, saved_level: str) -> None:
    path = write_manifest(importer, tmp_path)
    changes = importer.load_manifest(path, path.read_bytes())
    db = SimpleNamespace(
        name="kaoyan_dev",
        query=lambda query: "InnoDB" if query == importer.SCHOOL_ENGINE else "0",
        rows=lambda _: [{"id": 42, "name": "测试大学", "level": saved_level}],
    )
    with pytest.raises(RuntimeError, match="旧层次已改变"):
        importer.inspect(db, changes)


@pytest.mark.parametrize(
    ("sha_args", "message"),
    [([], "必须提供 --expected-sha"), (["--expected-sha", "0" * 64], "SHA-256 不符")],
)
def test_apply_requires_the_exact_manifest_sha_before_connecting(
    importer: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture,
    sha_args: list[str], message: str,
) -> None:
    path = write_manifest(importer, tmp_path)

    def reject_connection() -> None:
        pytest.fail("缺少有效 SHA 的 apply 不得连接数据库")

    monkeypatch.setattr(importer, "Database", reject_connection)
    monkeypatch.setattr(sys, "argv", ["import-school-levels.py", "--manifest", str(path), "--apply", *sha_args])
    with pytest.raises(SystemExit) as error:
        importer.main()
    assert error.value.code == 2
    assert message in capsys.readouterr().err
