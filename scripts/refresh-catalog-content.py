#!/usr/bin/env python3
"""Rewrite only the summary text of catalog records in an existing corpus release.

The active corpus layers score statistics, the V17 status unification and
reviewed concepts on top of the catalog copy, so rebuilding from the public
snapshot would drop those layers. This tool keeps every other record and field
unchanged, re-renders catalog ``content`` with the shared template from
``build-school-catalog-corpus.py`` and writes a new content-addressed file.
"""

import argparse
import hashlib
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[1]
CATALOG = runpy.run_path(str(ROOT / "scripts/build-school-catalog-corpus.py"))
Admission = CATALOG["Admission"]
catalog_content = CATALOG["catalog_content"]


def is_catalog(row: dict) -> bool:
    """Catalog copies keep ``catalog_approved`` either directly or as the original status."""
    status = row.get("originalReviewStatus") or row.get("reviewStatus")
    return row.get("domain") == "school" and status == "catalog_approved"


def refresh(records: list[dict]) -> tuple[list[dict], int]:
    """Return records with re-rendered catalog text and the number of changed rows."""
    changed = 0
    refreshed = []
    for row in records:
        if is_catalog(row):
            text = catalog_content(Admission(**row["metadata"]))
            if text != row["content"]:
                row = {**row, "content": text}
                changed += 1
        refreshed.append(row)
    return refreshed, changed


def write_release(records: list[dict], output_dir: Path) -> Path:
    """Write a content-addressed file; an existing same-name file must be identical."""
    canonical = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"catalog-text-corpus-{checksum}.json"
    if target.exists():
        if json.loads(target.read_text(encoding="utf-8")) != records:
            raise ValueError("同名版本内容不一致")
        return target
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(records, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return target


def main() -> None:
    """Refresh catalog summaries from ``--base`` into ``--out-dir``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()
    records = json.loads(args.base.read_text(encoding="utf-8"))
    refreshed, changed = refresh(records)
    target = write_release(refreshed, args.out_dir)
    print(json.dumps({"file": str(target.resolve()), "catalogRecords": sum(map(is_catalog, refreshed)),
                      "changed": changed, "total": len(refreshed)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
