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


def build(base: Path, output_dir: Path) -> Path:
    """Create a content-addressed corpus while preserving the input release."""
    original = json.loads(base.read_text(encoding="utf-8"))
    concepts = json.loads(CONCEPTS.read_text(encoding="utf-8"))
    concept_ids = {row["id"] for row in concepts}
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
    args = parser.parse_args()
    print(build(args.base, args.out_dir).resolve())


if __name__ == "__main__":
    main()
