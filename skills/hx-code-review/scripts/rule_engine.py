#!/usr/bin/env python3
"""轻量规则引擎：只扫描本次变更行，输出带证据的候选问题。"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any, Iterable

from common import (
    SEVERITY_LABEL,
    load_json,
    load_yaml,
    module_for,
    severity_value,
    write_json,
)

TEST_MARKERS = ("/src/test/", "/test/", "\\src\\test\\", "\\test\\")


def load_rules(rule_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    automated: list[dict[str, Any]] = []
    manual: list[dict[str, Any]] = []
    for path in sorted(rule_dir.glob("*.yaml")):
        data = load_yaml(path)
        for rule in data.get("rules", []) or []:
            if not isinstance(rule, dict):
                continue
            rule["_file"] = path.name
            if rule.get("manual"):
                manual.append(rule)
            else:
                automated.append(rule)
    return automated, manual


def _is_test_path(path: str) -> bool:
    normalized = path.replace("\\", "/")
    return any(marker.replace("\\", "/") in normalized for marker in TEST_MARKERS)


def _matches_extension(path: str, extensions: Iterable[str]) -> bool:
    suffix = Path(path).suffix.lower()
    return not extensions or suffix in {e.lower() for e in extensions}


def scan(repo: Path, context: dict[str, Any], rule_dir: Path) -> list[dict[str, Any]]:
    automated, _ = load_rules(rule_dir)
    findings: list[dict[str, Any]] = []

    for file_info in context.get("files", []):
        path = file_info.get("path", "")
        if not path or _is_test_path(path):
            continue
        added = set(int(n) for n in file_info.get("added_lines", []))
        if not added:
            continue

        target = repo / path
        if not target.exists() or target.stat().st_size > 2 * 1024 * 1024:
            continue

        try:
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue

        for rule in automated:
            if not rule.get("enabled", True):
                continue
            if not _matches_extension(path, rule.get("applies_to", [])):
                continue
            pattern = rule.get("pattern")
            if not pattern:
                continue
            try:
                regex = re.compile(pattern)
            except re.error:
                continue

            context_lines = int(rule.get("context_lines", 0) or 0)
            near_pattern = rule.get("near_pattern")
            near_lines = int(rule.get("near_lines", 5) or 5)
            absent_pattern = rule.get("absent_pattern")
            near_regex = re.compile(near_pattern) if near_pattern else None
            absent_regex = re.compile(absent_pattern) if absent_pattern else None
            hit_lines: list[int] = []
            for line_no in sorted(added):
                start = max(1, line_no - context_lines)
                end = min(len(lines), line_no + context_lines)
                for candidate in range(start, end + 1):
                    text = lines[candidate - 1]
                    if not regex.search(text):
                        continue
                    near_start = max(1, candidate - near_lines)
                    near_end = min(len(lines), candidate + near_lines)
                    window = lines[near_start - 1:near_end]
                    if near_regex and not any(near_regex.search(item) for item in window):
                        continue
                    if absent_regex and any(absent_regex.search(item) for item in window):
                        continue
                    hit_lines.append(candidate)

            # 同一规则、同一文件最多保留 5 条，避免刷屏
            for line_no in sorted(set(hit_lines))[:5]:
                evidence = lines[line_no - 1].strip()
                findings.append(
                    {
                        "severity": severity_value(rule.get("severity")),
                        "category": str(rule.get("category") or "规则"),
                        "module": module_for(path),
                        "file": path,
                        "line": line_no,
                        "issue": str(rule.get("title") or rule.get("message") or "规则命中"),
                        "evidence": evidence,
                        "impact": str(rule.get("impact") or ""),
                        "suggestion": str(rule.get("suggestion") or rule.get("message") or ""),
                        "confidence": str(rule.get("confidence") or "medium"),
                        "status": "待确认",
                        "introduced_by_change": line_no in added,
                        "rule_id": str(rule.get("id") or ""),
                        "source": "rule",
                    }
                )

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="运行确定性规则")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--context", default="review-output/change-context.json")
    parser.add_argument("--rules", default="rules")
    parser.add_argument("--out", default="review-output/findings.rules.json")
    args = parser.parse_args()

    repo = Path(args.repo).expanduser().resolve()
    context = load_json(Path(args.context))
    findings = scan(repo, context, Path(args.rules))
    write_json(Path(args.out), findings)

    counts = {label: 0 for label in SEVERITY_LABEL.values()}
    for finding in findings:
        counts[SEVERITY_LABEL[finding["severity"]]] += 1
    print(f"规则命中：{len(findings)} 条（高 {counts['高']} / 中 {counts['中']} / 低 {counts['低']}）")
    print(f"输出：{Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
