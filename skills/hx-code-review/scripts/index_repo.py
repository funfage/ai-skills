#!/usr/bin/env python3
"""构建仓库索引：类、方法、注解、路由、调用、SQL 与配置键。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from common import DEFAULT_EXCLUDES, LANGUAGE_MAP, now_iso, run_git
from rule_engine import parse_java_methods

INDEX_VERSION = 1
DEFAULT_EXTENSIONS = [".java", ".xml", ".sql", ".yml", ".yaml", ".properties"]
CALL_EXCLUDE = {
    "if",
    "for",
    "while",
    "switch",
    "catch",
    "return",
    "new",
    "throw",
    "assert",
    "synchronized",
    "try",
    "else",
    "super",
    "this",
    "println",
    "print",
    "format",
    "valueOf",
    "equals",
    "toString",
}
ROLE_RULES = [
    ("controller", re.compile(r"(controller|api)$|controller/", re.I)),
    ("service", re.compile(r"(service|manager)$|service/", re.I)),
    ("repository", re.compile(r"(mapper|repository|dao)$|(mapper|repository|dao)/", re.I)),
    ("client", re.compile(r"(client|feign|gateway)$|(client|feign|gateway)/", re.I)),
    ("job", re.compile(r"(job|task|schedule)$|(job|task|schedule)/", re.I)),
    ("config", re.compile(r"(config|configuration)$|(config|resources)/", re.I)),
    ("sql", re.compile(r"\.(sql|xml)$", re.I)),
    ("data", re.compile(r"(entity|dto|vo|po|model|request|response)$", re.I)),
    ("util", re.compile(r"(util|utils|helper|common|constant|constants)$", re.I)),
    ("test", re.compile(r"(^|/)test/|test$", re.I)),
]


def repo_files(repo: Path, extensions: list[str]) -> list[str]:
    listed = run_git(repo, ["ls-files"], check=False)
    paths = listed.splitlines() if listed else []
    if not paths:
        paths = [
            str(path.relative_to(repo))
            for path in repo.rglob("*")
            if path.is_file() and ".git" not in path.parts
        ]
    allowed = {ext.lower() for ext in extensions}
    return sorted(
        path
        for path in paths
        if Path(path).suffix.lower() in allowed
        and not any(_match_exclude(path, pattern) for pattern in DEFAULT_EXCLUDES)
    )


def _match_exclude(path: str, pattern: str) -> bool:
    import fnmatch

    return fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(Path(path).name, pattern)


def classify_role(path: str) -> str:
    normalized = path.replace("\\", "/")
    if normalized.lower().endswith(".sql"):
        return "sql"
    if normalized.lower().endswith(".xml") and re.search(
        r"(mapper|mybatis|sqlmap)", normalized, re.I
    ):
        return "sql"
    for role, pattern in ROLE_RULES:
        if pattern.search(normalized):
            return role
    return "other"


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _class_fields(lines: list[str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in lines:
        match = re.match(
            r"\s*(?:private|protected|public)?\s*(?:static\s+)?(?:final\s+)?"
            r"([A-Z]\w*)\s+([a-z_]\w*)\s*(?:=|;)",
            line,
        )
        if match:
            fields.setdefault(match.group(2), match.group(1))
    return fields


def _extract_calls(
    lines: list[str], method: dict[str, Any], class_fields: dict[str, str] | None = None
) -> list[str]:
    variables = dict(class_fields or {})
    variables.update(method.get("variables") or {})
    body = "\n".join(lines[method.get("start_line", 1) - 1 : method.get("end_line", 0)])
    body = re.sub(r"//.*", "", body)
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.DOTALL)
    calls: list[str] = []
    for match in re.finditer(r"\b([A-Za-z_]\w*)\.([A-Za-z_]\w*)\s*\(", body):
        owner, name = match.group(1), match.group(2)
        if name in CALL_EXCLUDE:
            continue
        owner_type = variables.get(owner, owner)
        calls.append(f"{owner_type}.{name}")
    for match in re.finditer(r"(?<![\w.])([a-zA-Z_]\w*)\s*\(", body):
        name = match.group(1)
        if name in CALL_EXCLUDE or name == method.get("name"):
            continue
        calls.append(f"{method.get('class')}.{name}")
    return sorted(set(calls))


def _class_annotations(method: dict[str, Any]) -> list[str]:
    return [
        item.strip()
        for item in method.get("class_annotations") or []
        if item.strip().startswith("@")
    ]


def _method_annotations(method: dict[str, Any]) -> list[str]:
    return [item.strip() for item in method.get("annotations") or [] if item.strip()]


def _mapping(annotations: list[str], base: str = "") -> list[dict[str, str]]:
    endpoints = []
    for annotation in annotations:
        match = re.search(r"@(Get|Post|Put|Delete|Patch|Request)Mapping\s*(?:\((.*?)\))?", annotation)
        if not match:
            continue
        method = match.group(1).upper()
        if method == "REQUEST":
            method = "ANY"
        path_match = re.search(r'"([^"]*)"', match.group(2) or "")
        path = path_match.group(1) if path_match else ""
        if base and path:
            path = f"{base.rstrip('/')}/{path.lstrip('/')}"
        endpoints.append({"http_method": method, "path": path or base, "raw": annotation})
    return endpoints


def _auth_annotations(annotations: list[str]) -> list[str]:
    pattern = re.compile(
        r"@(PreAuthorize|PostAuthorize|Secured|RolesAllowed|RequiresPermissions|RequiresRoles|SaCheck\w+)"
    )
    return [item for item in annotations if pattern.search(item)]


def _parse_config(path: str, lines: list[str]) -> dict[str, Any]:
    keys = []
    for number, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "!")):
            continue
        match = re.match(r"([A-Za-z0-9_.-]+)\s*[:=]\s*(.*)$", stripped)
        if match:
            keys.append({"key": match.group(1), "value": match.group(2)[:120], "line": number})
        if len(keys) >= 500:
            break
    return {"config_keys": keys}


def _parse_sql(path: str, lines: list[str]) -> dict[str, Any]:
    text = "\n".join(lines)
    if path.lower().endswith(".xml"):
        tags = re.findall(r"<(select|insert|update|delete)\b", text, re.I)
        return {"sql_statements": len(tags)}
    statements = sum(
        1
        for line in lines
        if line.strip().endswith(";") and not line.strip().startswith("--")
    )
    return {"sql_statements": statements}


def parse_file(repo: Path, rel: str) -> dict[str, Any]:
    path = repo / rel
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    entry: dict[str, Any] = {
        "path": rel,
        "hash": _file_hash(path),
        "lines": len(lines),
        "language": LANGUAGE_MAP.get(path.suffix.lower(), path.suffix.lstrip(".")),
        "role": classify_role(rel),
    }
    if path.suffix.lower() == ".java":
        methods = parse_java_methods(lines)
        class_fields = _class_fields(lines)
        classes: dict[str, dict[str, Any]] = {}
        endpoints = []
        for method in methods:
            class_name = method.get("class") or "Unknown"
            class_entry = classes.setdefault(
                class_name,
                {
                    "name": class_name,
                    "extends": method.get("class_extends") or [],
                    "implements": method.get("class_implements") or [],
                    "annotations": _class_annotations(method),
                    "fields": class_fields,
                    "methods": [],
                },
            )
            annotations = _method_annotations(method)
            class_entry["methods"].append(
                {
                    "name": method.get("name"),
                    "line": method.get("start_line"),
                    "end_line": method.get("end_line"),
                    "annotations": annotations,
                    "params": [param.get("type") for param in method.get("params", [])],
                    "calls": _extract_calls(lines, method, class_fields),
                }
            )
            base_path = ""
            for class_annotation in class_entry["annotations"]:
                base_match = re.search(r"@RequestMapping\s*\((.*?)\)", class_annotation)
                if base_match:
                    quoted = re.search(r'"([^"]*)"', base_match.group(1))
                    if quoted:
                        base_path = quoted.group(1)
                        break
            for endpoint in _mapping(annotations, base_path):
                endpoints.append(
                    {
                        "controller": class_name,
                        "method": method.get("name"),
                        "line": method.get("start_line"),
                        **endpoint,
                        "auth": _auth_annotations(
                            annotations + class_entry["annotations"]
                        ),
                    }
                )
        entry["classes"] = list(classes.values())
        entry["endpoints"] = endpoints
    elif path.suffix.lower() in {".yml", ".yaml", ".properties"}:
        entry.update(_parse_config(rel, lines))
    elif path.suffix.lower() in {".sql", ".xml"}:
        entry.update(_parse_sql(rel, lines))
    return entry


def build_index(
    repo: Path,
    extensions: list[str] | None = None,
    head: str = "HEAD",
    since: str | None = None,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    extensions = extensions or DEFAULT_EXTENSIONS
    files = repo_files(repo, extensions)
    changed: set[str] | None = None
    if since and previous:
        listed = run_git(
            repo, ["diff", "--name-only", f"{since}..{head}"], check=False
        )
        changed = {item for item in listed.splitlines() if item.strip()}
    entries: dict[str, Any] = {}
    errors: list[dict[str, str]] = []
    for rel in files:
        if changed is not None and rel not in changed:
            cached = (previous or {}).get("files", {}).get(rel)
            if cached:
                entries[rel] = cached
                continue
        try:
            entries[rel] = parse_file(repo, rel)
        except Exception as exc:
            errors.append({"file": rel, "error": str(exc)})
    stats = {
        "files": len(entries),
        "java_files": sum(1 for item in entries.values() if item["language"] == "Java"),
        "classes": sum(len(item.get("classes") or []) for item in entries.values()),
        "methods": sum(
            len(cls.get("methods") or [])
            for item in entries.values()
            for cls in item.get("classes") or []
        ),
        "endpoints": sum(len(item.get("endpoints") or []) for item in entries.values()),
        "sql_statements": sum(int(item.get("sql_statements") or 0) for item in entries.values()),
        "config_keys": sum(len(item.get("config_keys") or []) for item in entries.values()),
    }
    return {
        "version": INDEX_VERSION,
        "generated_at": now_iso(),
        "repo": str(repo),
        "head": head,
        "since": since or "",
        "stats": stats,
        "files": entries,
        "errors": errors,
    }


def load_index(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="构建 Java 仓库索引")
    parser.add_argument("--repo", default=".", help="仓库目录")
    parser.add_argument("--out", default=None, help="索引输出路径")
    parser.add_argument("--head", default="HEAD", help="当前分支或提交")
    parser.add_argument("--since", default=None, help="增量基线")
    parser.add_argument("--extensions", default=None, help="逗号分隔的扩展名")
    parser.add_argument("--json", action="store_true", help="只输出统计 JSON")
    args = parser.parse_args()

    repo = Path(args.repo).expanduser().resolve()
    out = Path(args.out).expanduser() if args.out else repo / ".hx-review-cache" / "index.json"
    extensions = (
        [item.strip() for item in args.extensions.split(",") if item.strip()]
        if args.extensions
        else DEFAULT_EXTENSIONS
    )
    previous = load_index(out) if args.since and out.exists() else None
    index = build_index(repo, extensions, args.head, args.since, previous)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(index["stats"], ensure_ascii=False))
    else:
        stats = index["stats"]
        print(f"索引完成：{out}")
        print(
            f"文件 {stats['files']} / Java {stats['java_files']} / 类 {stats['classes']} / "
            f"方法 {stats['methods']} / 路由 {stats['endpoints']} / "
            f"SQL 语句 {stats['sql_statements']} / 配置键 {stats['config_keys']}"
        )
        if index["errors"]:
            print(f"解析失败 {len(index['errors'])} 个文件，详见索引 errors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
