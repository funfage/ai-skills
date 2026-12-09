#!/usr/bin/env python3
"""汇总评审耗时：读取一个或多个输出目录的 timing.json。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

PHASES = ["preflight", "collect", "rules", "merge", "render", "total"]


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="汇总评审耗时")
    parser.add_argument("paths", nargs="+", help="输出目录或 timing.json")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出")
    args = parser.parse_args()

    rows = []
    for raw in args.paths:
        path = Path(raw).expanduser()
        timing = _load(path / "timing.json") if path.is_dir() else _load(path)
        if not timing:
            continue
        manifest = _load(path / "manifest.json") if path.is_dir() else {}
        summary = manifest.get("summary") or {}
        stats = manifest.get("stats") or {}
        rows.append(
            {
                "path": str(path),
                "timing": timing,
                "findings": summary.get("total"),
                "files": stats.get("files"),
                "lines": stats.get("lines"),
            }
        )

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    if not rows:
        print("未找到 timing.json")
        return 1

    header = ["目录", *PHASES, "问题", "文件", "行数"]
    print(" | ".join(header))
    print(" | ".join(["---"] * len(header)))
    totals = {phase: 0.0 for phase in PHASES}
    for row in rows:
        values = [f"{float(row['timing'].get(phase, 0)):.2f}" for phase in PHASES]
        for phase in PHASES:
            totals[phase] += float(row["timing"].get(phase, 0))
        print(
            " | ".join(
                [
                    Path(row["path"]).name,
                    *values,
                    str(row.get("findings") or 0),
                    str(row.get("files") or 0),
                    str(row.get("lines") or 0),
                ]
            )
        )
    if len(rows) > 1:
        print(
            " | ".join(
                ["平均", *[f"{totals[phase] / len(rows):.2f}" for phase in PHASES], "", "", ""]
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
