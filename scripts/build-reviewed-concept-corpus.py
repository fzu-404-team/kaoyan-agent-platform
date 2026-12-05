#!/usr/bin/env python3
"""Publish reviewed concept records and exclude archived third-party statistics."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import mkstemp
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CONCEPTS = ROOT / "kaoyan-agent/knowledge/reviewed-concept-sources.json"


def build(base: Path, output_dir: Path, concept_paths: list[Path] | None = None) -> Path:
    """Build from explicit additions, or refresh the built-in concepts in legacy mode."""
    original = json.loads(base.read_text(encoding="utf-8"))
    base_ids = {row["id"] for row in original}
    concepts = []
    concept_ids = set()
    for path in [CONCEPTS] if concept_paths is None else concept_paths:
        source = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(source, list):
            raise ValueError(f"{path.name}：概念资料须为 JSON 数组")
        for index, row in enumerate(source, 1):
            if (not isinstance(row, dict) or row.get("reviewStatus") != "verified"
                    or row.get("domain") != "knowledge"):
                raise ValueError(f"{path.name} 第 {index} 条须为 verified 的 knowledge 资料")
            identifier = row.get("id")
            if not isinstance(identifier, str) or not identifier.strip():
                raise ValueError(f"{path.name} 第 {index} 条缺少有效 id")
            if identifier in concept_ids or (concept_paths is not None and identifier in base_ids):
                raise ValueError(f"{path.name}：资料 id 重复：{identifier}")
            concept_ids.add(identifier)
            concepts.append(row)
    records = []
    for row in original:
        host = (urlsplit(row["url"]).hostname or "").rstrip(".")
        if (row["id"] in concept_ids or row["id"].startswith("stats408-")
                or host == "408os.cn" or host.endswith(".408os.cn")):
            continue
        records.append(row)
    records.extend(concepts)
    canonical = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    checksum = hashlib.sha256(canonical).hexdigest()[:16]
    target = output_dir / f"reviewed-concept-corpus-{checksum}.json"
    output = json.dumps(records, ensure_ascii=False, indent=2) + "\n"
    if not target.exists():
        output_dir.mkdir(parents=True, exist_ok=True)
        descriptor, name = mkstemp(dir=output_dir)
        staged = Path(name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(output)
            os.link(staged, target)
        except FileExistsError:
            pass
        finally:
            staged.unlink()
    if target.read_text(encoding="utf-8") != output:
        raise ValueError("已有同名语料与本次输出不同")
    return target


def main() -> None:
    """Build from the specified immutable corpus into a separate directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument(
        "--concepts", action="append", type=Path,
        help="追加已批准的概念 JSON，可重复传入且禁止重复 id；省略时刷新内置概念",
    )
    args = parser.parse_args()
    try:
        print(build(args.base, args.out_dir, args.concepts).resolve())
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
