#!/usr/bin/env python3
"""规则基准回归：用带标准答案的银行场景验证规则覆盖与误报。

用法：
    python3 scripts/benchmark.py
    python3 scripts/benchmark.py --profiles ai-first
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

from rule_engine import scan  # noqa: E402

TEXT_EXTS = {".java", ".xml", ".yml", ".yaml", ".properties"}


def load_context(repo: Path) -> dict:
    files = []
    for path in sorted(repo.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_EXTS:
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        files.append(
            {
                "path": str(path.relative_to(repo)),
                "added_lines": list(range(1, len(lines) + 1)),
            }
        )
    return {"files": files}


def match_issues(issues: list[dict], hits: list[dict]) -> tuple[list[str], list[dict]]:
    """优先按规则 ID + 文件 + 行号容差匹配，行号不匹配时退化为规则 ID + 文件。

    同一规则在同一文件的重复命中不算未标注命中，避免把重复提示当成误报。
    """
    matched: list[str] = []
    used: set[int] = set()
    for issue in issues:
        if not issue.get("rule_ids"):
            continue
        chosen = None
        for index, hit in enumerate(hits):
            if index in used:
                continue
            if hit["rule_id"] not in issue["rule_ids"]:
                continue
            if not hit["file"].endswith(issue.get("file", "")):
                continue
            if issue.get("line") and abs(int(hit["line"]) - int(issue["line"])) <= 3:
                chosen = index
                break
            if chosen is None:
                chosen = index
        if chosen is not None:
            used.add(chosen)
            matched.append(issue["id"])

    claimed = {(hits[index]["rule_id"], hits[index]["file"]) for index in used}
    unexpected = [
        hit for hit in hits if (hit["rule_id"], hit["file"]) not in claimed
    ]
    return matched, unexpected


def main() -> int:
    parser = argparse.ArgumentParser(description="规则基准回归")
    parser.add_argument("--cases", default=str(SKILL_DIR / "tests/benchmark/cases"))
    parser.add_argument("--rules", default=str(SKILL_DIR / "rules"))
    parser.add_argument("--profiles", default="ai-first,strict")
    args = parser.parse_args()

    cases_root = Path(args.cases)
    rules_dir = Path(args.rules)
    profiles = [item.strip() for item in args.profiles.split(",") if item.strip()]
    failed = False

    for case_dir in sorted(path for path in cases_root.iterdir() if path.is_dir()):
        expected = json.loads((case_dir / "expected.json").read_text(encoding="utf-8"))
        issues = expected.get("issues") or []
        rule_issues = [issue for issue in issues if issue.get("rule_ids")]
        print(f"\n## {expected.get('name') or case_dir.name}")
        print(
            f"来源：{expected.get('source', '-')}；"
            f"标准答案 {len(issues)} 条，其中规则应覆盖 {len(rule_issues)} 条"
        )
        for profile in profiles:
            repo = case_dir / "repo"
            hits = scan(repo, load_context(repo), rules_dir, profile=profile)
            matched, unexpected = match_issues(rule_issues, hits)
            rate = f"{len(matched)}/{len(rule_issues)}" if rule_issues else "-"
            print(
                f"- `{profile}`：命中 {len(hits)} 条，规则覆盖 {rate}，"
                f"未标注命中 {len(unexpected)} 条"
            )
            for issue in rule_issues:
                mark = "命中" if issue["id"] in matched else "未命中"
                print(f"  - {issue['id']} {issue['title']} [{', '.join(issue['rule_ids'])}] -> {mark}")
            for hit in unexpected[:5]:
                print(f"  - 未标注：{hit['rule_id']} {hit['file']}:{hit['line']} {hit['issue']}")
            if profile == "strict" and rule_issues and len(matched) < len(rule_issues):
                failed = True
            if expected.get("expect_no_rule_findings") and profile == "ai-first" and hits:
                failed = True

    print("\n基准回归" + ("失败" if failed else "通过"))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
