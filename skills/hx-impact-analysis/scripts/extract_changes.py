"""从变更文件中提取类、方法、接口、SQL、配置等影响分析所需的符号。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

METHOD_RE = re.compile(
    r"^\s*(?:public|protected|private)\s+"
    r"(?:static\s+)?(?:final\s+)?(?:synchronized\s+)?"
    r"[\w<>\[\],\s.?]+\s+(\w+)\s*\([^;]*\)\s*(?:throws\s+[\w.,\s]+)?\{"
)
CLASS_RE = re.compile(r"\b(?:class|interface|enum)\s+(\w+)")
MAPPING_RE = re.compile(r"@(RequestMapping|GetMapping|PostMapping|PutMapping|DeleteMapping)\s*\(([^)]*)\)")
VALUE_RE = re.compile(r"@Value\s*\(\s*[\"']\$\{([^}:]+)")
CONFIG_PROPS_RE = re.compile(r"@ConfigurationProperties\s*\(\s*prefix\s*=\s*[\"']([^\"']+)")
JOB_RE = re.compile(r"@(Scheduled|KafkaListener|RabbitListener|JmsListener|EventListener)\b")
XML_STATEMENT_RE = re.compile(r"<(select|insert|update|delete)\s+[^>]*id=[\"']([^\"']+)")
XML_NAMESPACE_RE = re.compile(r"<mapper\s+[^>]*namespace=[\"']([^\"']+)")
TABLE_RE = re.compile(r"(?i)\b(?:from|join|update|into|delete\s+from)\s+[`\"]?([a-zA-Z_][\w.]*)")
DDL_RE = re.compile(r"(?i)(?:create|alter|drop)\s+table\s+(?:if\s+(?:not\s+)?exists\s+)?[`\"]?([a-zA-Z_][\w.]*)")
CONFIG_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*[:=]")
JAVA_KEYWORDS = {"if", "for", "while", "switch", "catch", "try", "return", "new", "throw", "else"}
IGNORE_METHODS = {"get", "set", "toString", "equals", "hashCode", "main"}


def _norm(name: str) -> str:
    return name.strip().strip("`\"' ").split(".")[-1]


def _snippet(text: str, line: int, limit: int = 240) -> str:
    lines = text.splitlines()
    if 1 <= line <= len(lines):
        return lines[line - 1].strip()[:limit]
    return ""


def _method_ranges(text: str) -> list[tuple[int, int, str]]:
    """粗略解析方法体范围，用于判断变更行是否落在某个方法内。"""
    lines = text.splitlines()
    ranges: list[tuple[int, int, str]] = []
    i = 0
    while i < len(lines):
        match = METHOD_RE.match(lines[i])
        if not match or match.group(1) in JAVA_KEYWORDS:
            i += 1
            continue
        name = match.group(1)
        start = i + 1
        depth = 0
        opened = False
        end = start
        for j in range(i, len(lines)):
            depth += lines[j].count("{") - lines[j].count("}")
            if "{" in lines[j]:
                opened = True
            if opened and depth <= 0:
                end = j + 1
                break
        else:
            end = len(lines)
        ranges.append((start, end, name))
        i = max(i + 1, end)
    return ranges


def _add(changes: list[dict[str, Any]], change: dict[str, Any]) -> None:
    key = (change["type"], change["name"], change["file"], change["line"])
    if not any((c["type"], c["name"], c["file"], c["line"]) == key for c in changes):
        changes.append(change)


def _base(file: dict[str, Any], type_: str, name: str, line: int, detail: str) -> dict[str, Any]:
    return {
        "type": type_,
        "name": name,
        "file": file["path"],
        "line": line,
        "module": file.get("module", "."),
        "detail": detail,
    }


def _extract_java(file: dict[str, Any], changes: list[dict[str, Any]]) -> None:
    text = file.get("head_text", "")
    lines = text.splitlines()
    added = set(file.get("added_lines") or [])
    if not added and file.get("status") == "D":
        return

    stem = Path(file["path"]).stem
    if stem and not stem.endswith("Test"):
        _add(changes, _base(file, "class", stem, 1, "变更文件所属类"))

    ranges = _method_ranges(text)
    for start, end, name in ranges:
        if name in IGNORE_METHODS:
            continue
        if any(start <= line <= end for line in added):
            _add(changes, _base(file, "method", name, start, _snippet(text, start)))

    for line_no in sorted(added):
        if not (1 <= line_no <= len(lines)):
            continue
        line = lines[line_no - 1]
        snippet = line.strip()[:240]

        class_match = CLASS_RE.search(line)
        if class_match:
            _add(changes, _base(file, "class", class_match.group(1), line_no, snippet))

        mapping = MAPPING_RE.search(line)
        if mapping:
            annotation, args = mapping.group(1), mapping.group(2)
            paths = re.findall(r"[\"']([^\"']+)", args)
            path = paths[0] if paths else annotation
            _add(changes, _base(file, "api", f"{annotation} {path}", line_no, snippet))

        value_match = VALUE_RE.search(line)
        if value_match:
            _add(changes, _base(file, "config", value_match.group(1), line_no, snippet))

        props_match = CONFIG_PROPS_RE.search(line)
        if props_match:
            _add(changes, _base(file, "config", props_match.group(1), line_no, snippet))

        job_match = JOB_RE.search(line)
        if job_match:
            kind = "mq" if "Listener" in job_match.group(1) else "job"
            _add(changes, _base(file, kind, job_match.group(1), line_no, snippet))


def _extract_xml(file: dict[str, Any], changes: list[dict[str, Any]]) -> None:
    text = file.get("head_text", "")
    lines = text.splitlines()
    added = set(file.get("added_lines") or [])
    for line_no in sorted(added):
        if not (1 <= line_no <= len(lines)):
            continue
        line = lines[line_no - 1]
        snippet = line.strip()[:240]
        namespace = XML_NAMESPACE_RE.search(line)
        if namespace:
            _add(changes, _base(file, "class", _norm(namespace.group(1)), line_no, snippet))
        statement = XML_STATEMENT_RE.search(line)
        if statement:
            _add(changes, _base(file, "method", statement.group(2), line_no, snippet))
        if not line.lstrip().startswith("<"):
            for table in TABLE_RE.findall(line):
                if table.lower() not in JAVA_KEYWORDS:
                    _add(changes, _base(file, "table", _norm(table), line_no, snippet))


def _extract_sql(file: dict[str, Any], changes: list[dict[str, Any]]) -> None:
    text = file.get("head_text", "")
    lines = text.splitlines()
    added = set(file.get("added_lines") or [])
    for line_no in sorted(added):
        if not (1 <= line_no <= len(lines)):
            continue
        line = lines[line_no - 1]
        snippet = line.strip()[:240]
        for table in DDL_RE.findall(line):
            _add(changes, _base(file, "table", _norm(table), line_no, snippet))


def _extract_config(file: dict[str, Any], changes: list[dict[str, Any]]) -> None:
    text = file.get("head_text", "")
    lines = text.splitlines()
    added = set(file.get("added_lines") or [])
    is_yaml = Path(file["path"]).suffix.lower() in {".yml", ".yaml"}

    if is_yaml:
        stack: list[tuple[int, str]] = []
        for line_no, line in enumerate(lines, 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            match = re.match(r"^(\s*)([A-Za-z0-9_.-]+)\s*:(.*)$", line)
            if not match:
                continue
            indent = len(match.group(1))
            key, value = match.group(2), match.group(3).strip()
            while stack and stack[-1][0] >= indent:
                stack.pop()
            full_key = ".".join([item[1] for item in stack] + [key])
            if line_no in added:
                _add(changes, _base(file, "config", full_key, line_no, line.strip()[:240]))
            stack.append((indent, key))
        return

    for line_no in sorted(added):
        if not (1 <= line_no <= len(lines)):
            continue
        line = lines[line_no - 1]
        if line.lstrip().startswith("#"):
            continue
        match = CONFIG_RE.match(line)
        if match:
            key = match.group(1)
            _add(changes, _base(file, "config", key, line_no, line.strip()[:240]))


def extract_changes(context: dict[str, Any]) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    for file in context.get("files", []):
        path = file["path"]
        suffix = Path(path).suffix.lower()
        if suffix == ".java":
            _extract_java(file, changes)
        elif suffix == ".xml":
            _extract_xml(file, changes)
        elif suffix == ".sql":
            _extract_sql(file, changes)
        elif suffix in {".yml", ".yaml", ".properties"}:
            _extract_config(file, changes)
    return changes
