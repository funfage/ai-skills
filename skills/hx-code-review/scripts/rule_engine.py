#!/usr/bin/env python3
"""轻量规则引擎：只扫描本次变更行，输出带证据的候选问题。"""
from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path
from typing import Any, Iterable

from cache import CACHE_VERSION
from common import (
    CLASS_DECL_RE,
    JAVA_SQL_ANN_RE,
    SEVERITY_LABEL,
    SQL_TAG_RE,
    load_json,
    load_yaml,
    module_for,
    severity_value,
    write_json,
)

TEST_MARKERS = ("/src/test/", "/test/", "\\src\\test\\", "\\test\\")
TYPE_DECL_RE = re.compile(
    r"\b(class|interface|enum)\s+(\w+)"
    r"(?:\s+extends\s+([\w.,\s<>]+?))?"
    r"(?:\s+implements\s+([\w.,\s<>]+?))?\s*\{"
)
METHOD_DECL_RE = re.compile(
    r"(?m)^[ \t]*(?P<mods>(?:(?:public|protected|private|static|final|synchronized|abstract|default|native|strictfp)\s+)*)"
    r"(?P<ret>(?!if\b|for\b|while\b|switch\b|catch\b|new\b|return\b|throw\b|else\b|try\b)"
    r"[\w.$]+(?:\s*<[^;{}]*>)?(?:\s*\[\s*\])?)\s+"
    r"(?P<name>[A-Za-z_$]\w*)\s*\((?P<args>[^;{}]*)\)\s*"
    r"(?:throws\s+[^{]+)?\{"
)
LOCAL_DECL_RE = re.compile(
    r"\b(?:final\s+)?"
    r"(?P<type>[A-Za-z_$][\w.$]*(?:\s*<[^;=(){}]*>)?(?:\s*\[\s*\])?)\s+"
    r"(?P<name>[a-z_$]\w*)\s*(?:=|;)"
)
JAVA_KEYWORDS = {
    "if", "for", "while", "switch", "catch", "new", "return", "throw", "else",
    "try", "do", "synchronized", "assert", "case", "break", "continue",
}


REGEX_FIELDS = {
    "pattern": re.MULTILINE,
    "near_pattern": 0,
    "absent_pattern": 0,
    "exclude_pattern": 0,
    "method_name": 0,
    "return_type_pattern": 0,
    "param_type_pattern": 0,
    "variable_type_pattern": 0,
    "class_extends_pattern": 0,
    "class_implements_pattern": 0,
    "path_pattern": 0,
    "exclude_path_pattern": 0,
}
REGEX_LIST_FIELDS = ("method_annotations_present", "method_annotations_absent")


def _compile_rule(rule: dict[str, Any]) -> None:
    """预编译规则中的正则，避免每个文件重复编译。"""
    for field, flags in REGEX_FIELDS.items():
        value = rule.get(field)
        if not value:
            continue
        field_flags = flags | (re.DOTALL if field == "pattern" and rule.get("dotall") else 0)
        try:
            rule[f"_{field}_re"] = re.compile(str(value), field_flags)
        except re.error:
            rule["_invalid_regex"] = field
    for field in REGEX_LIST_FIELDS:
        compiled = []
        for value in rule.get(field) or []:
            try:
                compiled.append(re.compile(str(value)))
            except re.error:
                rule["_invalid_regex"] = field
        rule[f"_{field}_re"] = compiled


def load_hint_rules(rule_dir: Path) -> set[str]:
    """读取 profiles.yaml 中的 hint 规则 ID；文件缺失时视为没有启发式规则。"""
    path = rule_dir / "profiles.yaml"
    if not path.exists():
        return set()
    data = load_yaml(path) or {}
    return {str(item) for item in data.get("hint_rules") or []}


def _rule_allowed(
    rule: dict[str, Any],
    profile: str,
    enable: set[str],
    disable: set[str],
) -> bool:
    rule_id = str(rule.get("id") or "")
    if rule_id in disable:
        return False
    if not rule.get("enabled", True):
        return False
    if rule_id in enable:
        return True
    if profile == "off":
        return False
    if profile == "ai-first" and rule.get("_mode") == "hint":
        return False
    return True


def load_rules(
    rule_dir: Path,
    profile: str = "strict",
    enable: Iterable[str] | None = None,
    disable: Iterable[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """加载规则。

    profile: strict=全部启用；ai-first=只启用 fact 规则；off=不启用模式规则。
    enable/disable: 按规则 ID 精确覆盖档位，manual 规则始终返回用于人工检查清单。
    """
    hint_ids = load_hint_rules(rule_dir)
    enable_set = {str(item) for item in enable or []}
    disable_set = {str(item) for item in disable or []}
    automated: list[dict[str, Any]] = []
    manual: list[dict[str, Any]] = []
    for path in sorted(rule_dir.glob("*.yaml")):
        if path.name == "profiles.yaml":
            continue
        data = load_yaml(path)
        for rule in data.get("rules", []) or []:
            if not isinstance(rule, dict):
                continue
            rule["_file"] = path.name
            rule["_mode"] = "hint" if str(rule.get("id") or "") in hint_ids else "fact"
            _compile_rule(rule)
            if rule.get("manual"):
                manual.append(rule)
                continue
            if _rule_allowed(rule, profile, enable_set, disable_set):
                automated.append(rule)
    return automated, manual


def rules_fingerprint(rule_dir: Path) -> str:
    """规则文件内容指纹，用于缓存失效。"""
    import hashlib

    digest = hashlib.sha256()
    for path in sorted(rule_dir.glob("*.yaml")):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def rules_cache_key(
    rule_dir: Path,
    profile: str = "strict",
    enable: Iterable[str] | None = None,
    disable: Iterable[str] | None = None,
) -> str:
    """规则指纹 + 档位配置，避免不同档位共用同一份缓存结果。"""
    parts = [
        rules_fingerprint(rule_dir),
        f"profile={profile}",
        "enable=" + ",".join(sorted({str(item) for item in enable or []})),
        "disable=" + ",".join(sorted({str(item) for item in disable or []})),
    ]
    return "|".join(parts)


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
    """收集方法/类声明前连续的注解，支持注解参数跨多行。"""
    index = decl_line - 2
    block: list[str] = []
    while index >= 0 and len(block) < 12:
        stripped = lines[index].strip()
        if not stripped:
            break
        if (
            stripped.startswith("@")
            or stripped.endswith((",", "(", "="))
            or stripped.startswith((")", ","))
            or (block and not stripped.endswith((";", "{", "}")))
        ):
            block.append(stripped)
            index -= 1
            continue
        break
    if not any(item.startswith("@") for item in block):
        return []
    return list(reversed(block))


def _split_top_level(text: str, separator: str = ",") -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    for char in text:
        if char in "<([":
            depth += 1
        elif char in ">)]":
            depth -= 1
        if char == separator and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    tail = "".join(current).strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_params(args: str) -> list[dict[str, str]]:
    cleaned = re.sub(r"@\w+(?:\([^)]*\))?\s*", "", args)
    params: list[dict[str, str]] = []
    for part in _split_top_level(cleaned):
        part = re.sub(r"\bfinal\s+", "", part).strip()
        if not part:
            continue
        match = re.match(r"^(?P<type>.+?)\s+(?P<name>[A-Za-z_$]\w*)$", part)
        if match:
            params.append({"type": match.group("type").strip(), "name": match.group("name")})
    return params


def _method_variables(body_lines: list[str]) -> dict[str, str]:
    """提取方法内局部变量类型，用于类型相关规则。"""
    sanitized = _sanitize_java("\n".join(body_lines))
    variables: dict[str, str] = {}
    for match in LOCAL_DECL_RE.finditer(sanitized):
        type_name = match.group("type").strip()
        if type_name in JAVA_KEYWORDS:
            continue
        variables.setdefault(match.group("name"), type_name)
    return variables


def parse_java_methods(lines: list[str]) -> list[dict[str, Any]]:
    """提取 Java 方法范围、注解、参数类型和所属类，用于复杂规则判断。"""
    text = "\n".join(lines)
    sanitized = _sanitize_java(text)
    methods: list[dict[str, Any]] = []
    for type_match in TYPE_DECL_RE.finditer(sanitized):
        class_name = type_match.group(2)
        class_brace = sanitized.find("{", type_match.end() - 1)
        if class_brace < 0:
            continue
        class_end = _brace_end(sanitized, class_brace)
        if class_end < 0:
            continue
        class_line = _line_of(text, type_match.start())
        class_annotations = _annotations_before(lines, class_line)
        class_extends = [
            item.strip() for item in (type_match.group(3) or "").split(",") if item.strip()
        ]
        class_implements = [
            item.strip() for item in (type_match.group(4) or "").split(",") if item.strip()
        ]
        for method_match in METHOD_DECL_RE.finditer(sanitized, class_brace, class_end):
            method_brace = method_match.end() - 1
            method_end = _brace_end(sanitized, method_brace)
            if method_end < 0 or method_end > class_end:
                continue
            method_line = _line_of(text, method_match.start())
            method_end_line = _line_of(text, method_end)
            annotations = _annotations_before(lines, method_line)
            params = _parse_params(method_match.group("args"))
            variables = _method_variables(lines[method_line:method_end_line])
            for param in params:
                variables.setdefault(param["name"], param["type"])
            methods.append(
                {
                    "class": class_name,
                    "name": method_match.group("name"),
                    "return_type": method_match.group("ret").strip(),
                    "modifiers": method_match.group("mods").strip(),
                    "params": params,
                    "variables": variables,
                    "decl_line": method_line,
                    "start_line": max(1, method_line - len(annotations)),
                    "end_line": method_end_line,
                    "annotations": annotations,
                    "class_annotations": class_annotations,
                    "class_extends": class_extends,
                    "class_implements": class_implements,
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


def _block_end(lines: list[str], start_line: int) -> int:
    """从 start_line 开始按大括号配对，返回代码块结束行（用于循环体范围）。"""
    depth = 0
    seen = False
    for index in range(start_line, len(lines) + 1):
        for char in _sanitize_java(lines[index - 1]):
            if char == "{":
                depth += 1
                seen = True
            elif char == "}" and seen:
                depth -= 1
                if depth == 0:
                    return index
    return len(lines)


def _enclosing_method(methods: list[dict[str, Any]], line_no: int) -> dict[str, Any] | None:
    candidates = [
        method for method in methods
        if method["start_line"] <= line_no <= method["end_line"]
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda item: (item["end_line"] - item["start_line"], -item["start_line"]))


def _rule_search(rule: dict[str, Any], field: str, text: str) -> bool:
    regex = rule.get(f"_{field}_re")
    if regex is not None:
        return bool(regex.search(text))
    value = rule.get(field)
    return bool(value and re.search(str(value), text))


def _method_allowed(rule: dict[str, Any], method: dict[str, Any]) -> bool:
    if rule.get("method_name") and not _rule_search(rule, "method_name", method["name"]):
        return False
    if rule.get("return_type_pattern") and not _rule_search(
        rule, "return_type_pattern", method.get("return_type", "")
    ):
        return False
    if rule.get("param_type_pattern") and not any(
        _rule_search(rule, "param_type_pattern", param.get("type", ""))
        for param in method.get("params", [])
    ):
        return False
    if rule.get("variable_type_pattern") and not any(
        _rule_search(rule, "variable_type_pattern", type_name)
        for type_name in method.get("variables", {}).values()
    ):
        return False
    if rule.get("class_extends_pattern") and not any(
        _rule_search(rule, "class_extends_pattern", item)
        for item in method.get("class_extends", [])
    ):
        return False
    if rule.get("class_implements_pattern") and not any(
        _rule_search(rule, "class_implements_pattern", item)
        for item in method.get("class_implements", [])
    ):
        return False
    annotations = " ".join(method["annotations"] + method["class_annotations"])
    present = rule.get("_method_annotations_present_re")
    absent = rule.get("_method_annotations_absent_re")
    if present is None:
        present = [re.compile(str(item)) for item in rule.get("method_annotations_present") or []]
    if absent is None:
        absent = [re.compile(str(item)) for item in rule.get("method_annotations_absent") or []]
    if present and not all(item.search(annotations) for item in present):
        return False
    if absent and any(item.search(annotations) for item in absent):
        return False
    return True


def _update_stats(stats: dict[str, int], path: str, text: str) -> None:
    suffix = Path(path).suffix.lower()
    stats["files"] = stats.get("files", 0) + 1
    stats["lines"] = stats.get("lines", 0) + len(text.splitlines())
    if suffix == ".java":
        stats["java_files"] = stats.get("java_files", 0) + 1
        stats["classes"] = stats.get("classes", 0) + len(CLASS_DECL_RE.findall(text))
        stats["sql_statements"] = stats.get("sql_statements", 0) + len(
            JAVA_SQL_ANN_RE.findall(text)
        )
    elif suffix == ".sql":
        stats["sql_files"] = stats.get("sql_files", 0) + 1
        stats["sql_statements"] = stats.get("sql_statements", 0) + sum(
            1
            for line in text.splitlines()
            if line.strip().endswith(";") and not line.strip().startswith("--")
        )
    elif suffix == ".xml" and (
        "mapper" in path.lower() or "mybatis" in path.lower() or "<mapper" in text[:4000]
    ):
        stats["sql_files"] = stats.get("sql_files", 0) + 1
        stats["sql_statements"] = stats.get("sql_statements", 0) + len(
            SQL_TAG_RE.findall(text)
        )
    if suffix in {".yml", ".yaml", ".properties"}:
        stats["config_files"] = stats.get("config_files", 0) + 1


def scan(
    repo: Path,
    context: dict[str, Any],
    rule_dir: Path,
    scope: str = "diff",
    stats_out: dict[str, int] | None = None,
    errors_out: list[dict[str, str]] | None = None,
    cache: Any | None = None,
    rules_hash: str = "",
    incremental_paths: set[str] | None = None,
    profile: str = "strict",
    enable_rules: Iterable[str] | None = None,
    disable_rules: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    automated, _ = load_rules(rule_dir, profile, enable_rules, disable_rules)
    findings: list[dict[str, Any]] = []
    full_scan = str(scope).lower() == "full"
    rule_counts: dict[str, int] = {}
    rule_limits = {
        str(rule.get("id") or ""): int(rule.get("full_scan_limit", 20) or 20)
        for rule in automated
    }
    if full_scan and cache is not None and not rules_hash:
        rules_hash = rules_cache_key(rule_dir, profile, enable_rules, disable_rules)

    for file_info in context.get("files", []):
        path = file_info.get("path", "")
        if not path or _is_test_path(path):
            continue
        added = set(int(n) for n in file_info.get("added_lines", []))
        if not added and not full_scan:
            continue

        target = repo / path
        if not target.exists() or target.stat().st_size > 2 * 1024 * 1024:
            continue

        try:
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception as exc:
            if errors_out is not None:
                errors_out.append({"file": path, "error": f"读取失败：{exc}"})
            continue
        if stats_out is not None:
            try:
                _update_stats(stats_out, path, "\n".join(lines))
            except Exception as exc:
                if errors_out is not None:
                    errors_out.append({"file": path, "error": f"统计失败：{exc}"})
        if full_scan:
            added = set(range(1, len(lines) + 1))

        cache_key = ""
        if full_scan and cache is not None:
            file_hash = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
            cache_key = f"findings:{path}:{file_hash}:{rules_hash}:v{CACHE_VERSION}"
            if incremental_paths is None or path not in incremental_paths:
                cached = cache.get(cache_key)
                if isinstance(cached, list):
                    for item in cached:
                        rule_id = str(item.get("rule_id") or "")
                        limit = rule_limits.get(rule_id, 20)
                        if rule_counts.get(rule_id, 0) >= limit:
                            continue
                        item["introduced_by_change"] = False
                        findings.append(item)
                        rule_counts[rule_id] = rule_counts.get(rule_id, 0) + 1
                    continue

        is_java = path.lower().endswith(".java")
        try:
            methods = parse_java_methods(lines) if is_java else []
            comments = _comment_lines(lines)
        except Exception as exc:
            if errors_out is not None:
                errors_out.append({"file": path, "error": f"解析失败：{exc}"})
            continue
        added -= comments
        if not added:
            continue

        file_start = len(findings)
        for rule in automated:
            if not rule.get("enabled", True):
                continue
            if full_scan and rule.get("full_scan") is False:
                continue
            if not _matches_extension(path, rule.get("applies_to", [])):
                continue
            if rule.get("_invalid_regex"):
                continue
            if rule.get("path_pattern") and not _rule_search(rule, "path_pattern", path):
                continue
            if rule.get("exclude_path_pattern") and _rule_search(rule, "exclude_path_pattern", path):
                continue
            if not rule.get("pattern"):
                continue
            regex = rule.get("_pattern_re")
            if regex is None:
                continue

            context_lines = int(rule.get("context_lines", 0) or 0)
            near_pattern = rule.get("near_pattern")
            near_lines = int(rule.get("near_lines", 5) or 5)
            absent_pattern = rule.get("absent_pattern")
            exclude_pattern = rule.get("exclude_pattern")
            near_regex = rule.get("_near_pattern_re")
            absent_regex = rule.get("_absent_pattern_re")
            exclude_regex = rule.get("_exclude_pattern_re")
            scope = str(rule.get("scope") or "auto").lower()
            min_occurrences = int(rule.get("min_occurrences", 0) or 0)
            hit_lines: list[int] = []
            multiline = bool(rule.get("multiline")) and is_java and scope != "line"

            if multiline:
                for method in methods:
                    if not any(
                        method["start_line"] <= line_no <= method["end_line"]
                        for line_no in added
                    ):
                        continue
                    if not _method_allowed(rule, method):
                        continue
                    method_text = "\n".join(
                        lines[method["start_line"] - 1:method["end_line"]]
                    )
                    matches = list(regex.finditer(method_text))
                    if not matches:
                        continue
                    if min_occurrences:
                        count = 0
                        for match in matches:
                            match_line = method["start_line"] + method_text[:match.start()].count("\n")
                            if match_line in comments:
                                continue
                            if exclude_regex and exclude_regex.search(lines[match_line - 1]):
                                continue
                            count += 1
                        if count < min_occurrences:
                            continue
                    for match in matches:
                        start_line = method["start_line"] + method_text[:match.start()].count("\n")
                        end_line = method["start_line"] + method_text[:match.end()].count("\n")
                        if not any(
                            line_no in added for line_no in range(start_line, end_line + 1)
                        ):
                            continue
                        text = lines[start_line - 1]
                        if exclude_regex and exclude_regex.search(text):
                            continue
                        window = lines[method["start_line"] - 1:method["end_line"]]
                        if near_regex and not any(near_regex.search(item) for item in window):
                            continue
                        if absent_regex and any(absent_regex.search(item) for item in window):
                            continue
                        hit_lines.append(start_line)
            else:
                for line_no in sorted(added):
                    method = _enclosing_method(methods, line_no) if is_java and scope != "line" else None
                    if scope == "method" and not method:
                        continue
                    if method and not _method_allowed(rule, method):
                        continue
                    if min_occurrences:
                        if not method:
                            continue
                        count = 0
                        for body_line in range(method["decl_line"] + 1, method["end_line"] + 1):
                            if body_line in comments:
                                continue
                            item = lines[body_line - 1]
                            if exclude_regex and exclude_regex.search(item):
                                continue
                            count += sum(1 for _ in regex.finditer(item))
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
                        near_scope = str(rule.get("near_scope") or "")
                        if near_scope == "loop":
                            near_start, near_end = candidate, _block_end(lines, candidate)
                        elif method and near_scope != "line":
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

            # 同一规则、同一文件最多保留 5 条；全库模式再限制单规则总量，避免刷屏
            rule_id = str(rule.get("id") or "")
            full_limit = int(rule.get("full_scan_limit", 20) or 20)
            remaining = max(0, full_limit - rule_counts.get(rule_id, 0)) if full_scan else 5
            for line_no in sorted(set(hit_lines))[:min(5, remaining)]:
                rule_counts[rule_id] = rule_counts.get(rule_id, 0) + 1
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
                        "needs_context": bool(rule.get("needs_context")),
                        "status": "待确认",
                        "introduced_by_change": False if full_scan else line_no in added,
                        "rule_id": rule_id,
                        "rule_mode": str(rule.get("_mode") or "fact"),
                        "source": "rule",
                    }
                )

        if full_scan and cache is not None and cache_key:
            cache.set(cache_key, findings[file_start:])

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="运行确定性规则")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--context", default="review-output/change-context.json")
    parser.add_argument("--rules", default="rules")
    parser.add_argument("--out", default="review-output/findings.rules.json")
    parser.add_argument(
        "--profile",
        choices=["ai-first", "strict", "off"],
        default="strict",
        help="规则档位：ai-first 只跑确定性规则，strict 全开，off 全部关闭",
    )
    parser.add_argument("--enable-rules", default="", help="强制启用的规则 ID，逗号分隔")
    parser.add_argument("--disable-rules", default="", help="强制关闭的规则 ID，逗号分隔")
    args = parser.parse_args()

    repo = Path(args.repo).expanduser().resolve()
    context = load_json(Path(args.context))
    enable = [item.strip() for item in args.enable_rules.split(",") if item.strip()]
    disable = [item.strip() for item in args.disable_rules.split(",") if item.strip()]
    findings = scan(
        repo,
        context,
        Path(args.rules),
        profile=args.profile,
        enable_rules=enable,
        disable_rules=disable,
    )
    write_json(Path(args.out), findings)

    counts = {label: 0 for label in SEVERITY_LABEL.values()}
    for finding in findings:
        counts[SEVERITY_LABEL[finding["severity"]]] += 1
    print(f"规则命中：{len(findings)} 条（高 {counts['高']} / 中 {counts['中']} / 低 {counts['低']}）")
    print(f"输出：{Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
