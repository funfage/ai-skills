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
TYPE_DECL_RE = re.compile(r"\b(class|interface|enum)\s+(\w+)")
METHOD_DECL_RE = re.compile(
    r"(?m)^[ \t]*(?:(?:@\w+(?:\([^)]*\))?[ \t]*)*)"
    r"(?:(?:public|protected|private|static|final|synchronized|abstract|default|native|strictfp)\s+)*"
    r"(?:(?:<[^>{}]+>)\s*)?"
    r"(?P<ret>[\w.$]+(?:\s*<[^;{}]*?>)?(?:\s*\[\s*\])?)\s+"
    r"(?P<name>[A-Za-z_$]\w*)\s*\((?P<args>[^;{}]*)\)\s*"
    r"(?:throws\s+[^{]+)?\{"
)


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


def _comment_lines(lines: list[str]) -> set[int]:
    """标记注释行，避免在注释里的示例地址或代码片段上误报。"""
    result: set[int] = set()
    in_block = False
    for line_no, line in enumerate(lines, 1):
        stripped = line.strip()
        if in_block:
            result.add(line_no)
            if "*/" in stripped:
                in_block = False
            continue
        if stripped.startswith("//"):
            result.add(line_no)
        elif stripped.startswith("/*"):
            result.add(line_no)
            if "*/" not in stripped:
                in_block = True
    return result


def _sanitize_java(text: str) -> str:
    """把注释和字符串替换为空格，保留换行，避免括号和关键字误判。"""
    chars = list(text)
    index = 0
    size = len(text)
    while index < size:
        if text.startswith("//", index):
            end = text.find("\n", index)
            end = size if end < 0 else end
            for pos in range(index, end):
                chars[pos] = " "
            index = end
        elif text.startswith("/*", index):
            end = text.find("*/", index + 2)
            end = size if end < 0 else end + 2
            for pos in range(index, end):
                if chars[pos] != "\n":
                    chars[pos] = " "
            index = end
        elif text.startswith('"""', index):
            end = text.find('"""', index + 3)
            end = size if end < 0 else end + 3
            for pos in range(index, end):
                if chars[pos] != "\n":
                    chars[pos] = " "
            index = end
        elif text[index] in "\"'":
            quote = text[index]
            end = index + 1
            while end < size:
                if text[end] == "\\":
                    end += 2
                    continue
                if text[end] == quote:
                    end += 1
                    break
                end += 1
            for pos in range(index, end):
                if chars[pos] != "\n":
                    chars[pos] = " "
            index = end
        else:
            index += 1
    return "".join(chars)


def _line_of(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def _brace_end(text: str, open_pos: int) -> int:
    depth = 0
    for index in range(open_pos, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _annotations_before(lines: list[str], decl_line: int) -> list[str]:
    annotations: list[str] = []
    index = decl_line - 2
    while index >= 0:
        stripped = lines[index].strip()
        if stripped.startswith("@"):
            annotations.append(stripped)
            index -= 1
        else:
            break
    return list(reversed(annotations))


def parse_java_methods(lines: list[str]) -> list[dict[str, Any]]:
    """提取 Java 方法范围、注解和所属类，用于方法级规则判断。"""
    text = "\n".join(lines)
    sanitized = _sanitize_java(text)
    methods: list[dict[str, Any]] = []
    for type_match in TYPE_DECL_RE.finditer(sanitized):
        class_name = type_match.group(2)
        class_brace = sanitized.find("{", type_match.end())
        if class_brace < 0:
            continue
        class_end = _brace_end(sanitized, class_brace)
        if class_end < 0:
            continue
        class_line = _line_of(text, type_match.start())
        class_annotations = _annotations_before(lines, class_line)
        for method_match in METHOD_DECL_RE.finditer(sanitized, class_brace, class_end):
            method_brace = method_match.end() - 1
            method_end = _brace_end(sanitized, method_brace)
            if method_end < 0 or method_end > class_end:
                continue
            method_line = _line_of(text, method_match.start())
            annotations = _annotations_before(lines, method_line)
            methods.append(
                {
                    "class": class_name,
                    "name": method_match.group("name"),
                    "decl_line": method_line,
                    "start_line": max(1, method_line - len(annotations)),
                    "end_line": _line_of(text, method_end),
                    "annotations": annotations,
                    "class_annotations": class_annotations,
                }
            )
    # 同一方法可能被外层类和内层类各解析一次，按范围去重并保留最内层
    unique: dict[tuple[int, int, str], dict[str, Any]] = {}
    for method in methods:
        key = (method["start_line"], method["end_line"], method["name"])
        current = unique.get(key)
        if current is None or len(method["class_annotations"]) >= len(current["class_annotations"]):
            unique[key] = method
    return sorted(unique.values(), key=lambda item: (item["start_line"], item["end_line"]))


def _enclosing_method(methods: list[dict[str, Any]], line_no: int) -> dict[str, Any] | None:
    candidates = [
        method for method in methods
        if method["start_line"] <= line_no <= method["end_line"]
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda item: (item["end_line"] - item["start_line"], -item["start_line"]))


def _method_allowed(rule: dict[str, Any], method: dict[str, Any]) -> bool:
    name_pattern = rule.get("method_name")
    if name_pattern and not re.search(str(name_pattern), method["name"]):
        return False
    annotations = " ".join(method["annotations"] + method["class_annotations"])
    present = rule.get("method_annotations_present") or []
    absent = rule.get("method_annotations_absent") or []
    if present and not all(re.search(str(item), annotations) for item in present):
        return False
    if absent and any(re.search(str(item), annotations) for item in absent):
        return False
    return True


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

        is_java = path.lower().endswith(".java")
        methods = parse_java_methods(lines) if is_java else []
        added -= _comment_lines(lines)
        if not added:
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
            exclude_pattern = rule.get("exclude_pattern")
            near_regex = re.compile(near_pattern) if near_pattern else None
            absent_regex = re.compile(absent_pattern) if absent_pattern else None
            exclude_regex = re.compile(exclude_pattern) if exclude_pattern else None
            scope = str(rule.get("scope") or "auto").lower()
            min_occurrences = int(rule.get("min_occurrences", 0) or 0)
            hit_lines: list[int] = []

            for line_no in sorted(added):
                method = _enclosing_method(methods, line_no) if is_java and scope != "line" else None
                if scope == "method" and not method:
                    continue
                if method and not _method_allowed(rule, method):
                    continue
                if min_occurrences:
                    if not method:
                        continue
                    body = lines[method["decl_line"]:method["end_line"]]
                    count = sum(
                        1 for item in body
                        if regex.search(item) and not (exclude_regex and exclude_regex.search(item))
                    )
                    if count < min_occurrences:
                        continue

                if method:
                    window_start = method["start_line"]
                    window_end = method["end_line"]
                else:
                    window_start = 1
                    window_end = len(lines)
                start = max(window_start, line_no - context_lines)
                end = min(window_end, line_no + context_lines)
                for candidate in range(start, end + 1):
                    if method and candidate == method["decl_line"] and not rule.get("include_declaration"):
                        continue
                    text = lines[candidate - 1]
                    if not regex.search(text):
                        continue
                    if exclude_regex and exclude_regex.search(text):
                        continue
                    if method:
                        near_start, near_end = method["start_line"], method["end_line"]
                    else:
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
