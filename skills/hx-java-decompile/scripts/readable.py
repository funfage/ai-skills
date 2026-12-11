#!/usr/bin/env python3
"""可读性后处理：规则命名、护栏校验、LLM 请求导出与导入。"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

VERSION = "0.4.0"
AUTO_NAME = re.compile(r"^(var|arg)\d+$")
IDENT_PATTERN = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
KEYWORDS = {
    "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char", "class",
    "const", "continue", "default", "do", "double", "else", "enum", "extends", "final",
    "finally", "float", "for", "goto", "if", "implements", "import", "instanceof", "int",
    "interface", "long", "native", "new", "package", "private", "protected", "public",
    "return", "short", "static", "strictfp", "super", "switch", "synchronized", "this",
    "throw", "throws", "transient", "try", "void", "volatile", "while", "true", "false",
    "null", "var", "record", "yield", "sealed", "permits", "non", "open", "module",
}

TYPE_NAMES = {
    "Iterator": "it",
    "Iterable": "it",
    "StringBuilder": "sb",
    "StringBuffer": "sb",
    "Entry": "entry",
    "Throwable": "ex",
    "Exception": "ex",
    "RuntimeException": "ex",
    "InputStream": "in",
    "OutputStream": "out",
    "Reader": "reader",
    "Writer": "writer",
    "BufferedReader": "reader",
    "BufferedWriter": "writer",
    "Scanner": "scanner",
    "Connection": "conn",
    "ResultSet": "rs",
    "PreparedStatement": "ps",
    "Statement": "stmt",
    "Pattern": "pattern",
    "Matcher": "matcher",
    "Optional": "opt",
    "List": "list",
    "Set": "set",
    "Map": "map",
    "Collection": "collection",
}

MAX_METHODS_PER_REQUEST = 200
MAX_USAGES = 3


@dataclass
class Token:
    kind: str
    text: str
    start: int
    end: int


@dataclass
class Rename:
    start: int
    end: int
    old: str
    new: str
    reason: str
    line: int


@dataclass
class Candidate:
    name: str
    type_name: str
    scope: tuple[int, int]
    decl_index: int
    usages: list[str] = field(default_factory=list)


def tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char in " \t\r\n\f":
            index += 1
            continue
        if text.startswith("//", index):
            end = text.find("\n", index)
            index = length if end < 0 else end
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            index = length if end < 0 else end + 2
            continue
        if text.startswith('"""', index):
            end = text.find('"""', index + 3)
            end = length if end < 0 else end + 3
            tokens.append(Token("TEXT", text[index:end], index, end))
            index = end
            continue
        if char == '"':
            end = index + 1
            while end < length:
                if text[end] == "\\":
                    end += 2
                    continue
                if text[end] == '"':
                    end += 1
                    break
                end += 1
            tokens.append(Token("STRING", text[index:end], index, end))
            index = end
            continue
        if char == "'":
            end = index + 1
            while end < length:
                if text[end] == "\\":
                    end += 2
                    continue
                if text[end] == "'":
                    end += 1
                    break
                end += 1
            tokens.append(Token("CHAR", text[index:end], index, end))
            index = end
            continue
        if char.isdigit():
            end = index + 1
            while end < length and (text[end].isalnum() or text[end] in "._"):
                end += 1
            tokens.append(Token("NUMBER", text[index:end], index, end))
            index = end
            continue
        if char.isalpha() or char in "_$":
            end = index + 1
            while end < length and (text[end].isalnum() or text[end] in "_$"):
                end += 1
            tokens.append(Token("IDENT", text[index:end], index, end))
            index = end
            continue
        tokens.append(Token("PUNCT", char, index, index + 1))
        index += 1
    return tokens


def block_structure(tokens: list[Token]) -> tuple[dict[int, int], list[int | None]]:
    pairs: dict[int, int] = {}
    enclosing: list[int | None] = [None] * len(tokens)
    stack: list[int] = []
    for i, token in enumerate(tokens):
        if token.text == "}":
            enclosing[i] = stack[-1] if stack else None
            if stack:
                pairs[stack.pop()] = i
            continue
        enclosing[i] = stack[-1] if stack else None
        if token.text == "{":
            stack.append(i)
    return pairs, enclosing


def paren_pairs(tokens: list[Token]) -> dict[int, int]:
    pairs: dict[int, int] = {}
    stack: list[int] = []
    for i, token in enumerate(tokens):
        if token.text == "(":
            stack.append(i)
        elif token.text == ")" and stack:
            pairs[stack.pop()] = i
    return pairs


def type_before(tokens: list[Token], index: int) -> str | None:
    cursor = index - 1
    if cursor < 0:
        return None
    if tokens[cursor].text == ">":
        depth = 1
        cursor -= 1
        while cursor >= 0 and depth:
            if tokens[cursor].text == ">":
                depth += 1
            elif tokens[cursor].text == "<":
                depth -= 1
            cursor -= 1
    while cursor >= 0 and tokens[cursor].text == "]":
        cursor -= 1
        while cursor >= 0 and tokens[cursor].text != "[":
            cursor -= 1
        cursor -= 1
    if cursor >= 0 and tokens[cursor].kind == "IDENT":
        return tokens[cursor].text
    return None


def is_declaration(tokens: list[Token], index: int) -> bool:
    if index + 1 >= len(tokens):
        return False
    following = tokens[index + 1].text
    if following not in {"=", ";", ",", ")", ":", "["}:
        return False
    previous = tokens[index - 1] if index > 0 else None
    if previous is None:
        return False
    if previous.kind == "IDENT":
        return previous.text not in KEYWORDS or previous.text in {"var"}
    if previous.text in {">", "]", "?"}:
        return True
    return False


def usage_candidate(tokens: list[Token], name: str, scope: tuple[int, int]) -> str | None:
    start, end = scope
    occurrences = [
        i for i in range(start, min(end, len(tokens))) if tokens[i].kind == "IDENT" and tokens[i].text == name
    ]
    if len(occurrences) != 2:
        return None
    use = occurrences[1]
    if use - 2 >= 0 and tokens[use - 1].text == "(" and tokens[use + 1].text == ")":
        method = tokens[use - 2]
        if method.kind == "IDENT" and len(method.text) > 3 and method.text[:3] in {"set", "add", "put"}:
            return method.text[3:4].lower() + method.text[4:]
    if use - 4 >= 0 and tokens[use - 1].text == "=" and tokens[use - 2].kind == "IDENT":
        if tokens[use - 3].text == "." and tokens[use - 4].text == "this":
            return tokens[use - 2].text
    return None


def build_candidates(tokens: list[Token], enclosing: list[int | None], blocks: dict[int, int], parens: dict[int, int]) -> list[Candidate]:
    candidates: list[Candidate] = []
    handled: set[int] = set()

    for open_paren, close_paren in parens.items():
        following = close_paren + 1
        body_start = None
        while following < len(tokens) and tokens[following].text not in {"{", ";", "}"}:
            following += 1
        if following < len(tokens) and tokens[following].text == "{":
            body_start = following
        if body_start is not None:
            scope = (body_start, blocks.get(body_start, len(tokens)))
        else:
            scope = (open_paren, close_paren + 1)
        for i in range(open_paren + 1, close_paren):
            token = tokens[i]
            if token.kind != "IDENT" or not AUTO_NAME.match(token.text) or i in handled:
                continue
            if tokens[i + 1].text not in {",", ")"}:
                continue
            type_name = type_before(tokens, i)
            if not type_name:
                continue
            handled.add(i)
            candidates.append(Candidate(token.text, type_name, scope, i))

    for i, token in enumerate(tokens):
        if token.kind != "IDENT" or not AUTO_NAME.match(token.text) or i in handled:
            continue
        if not is_declaration(tokens, i):
            continue
        block = enclosing[i]
        if block is None or block not in blocks:
            continue
        scope = (block, blocks[block])
        body = False
        cursor = block
        while cursor is not None:
            if cursor > 0 and tokens[cursor - 1].text == ")":
                body = True
                break
            cursor = enclosing[cursor]
        if not body:
            continue
        type_name = type_before(tokens, i)
        if not type_name:
            continue
        handled.add(i)
        candidate = Candidate(token.text, type_name, scope, i)
        candidate.usages = usage_snippets(tokens, token.text, scope)
        candidates.append(candidate)
    return candidates


def usage_snippets(tokens: list[Token], name: str, scope: tuple[int, int]) -> list[str]:
    start, end = scope
    snippets: list[str] = []
    for i in range(start, min(end, len(tokens))):
        if tokens[i].kind == "IDENT" and tokens[i].text == name:
            left = max(start, i - 6)
            right = min(end, i + 7)
            snippet = " ".join(token.text for token in tokens[left:right])
            snippets.append(snippet[:160])
            if len(snippets) >= MAX_USAGES:
                break
    return snippets


def existing_names(tokens: list[Token], scope: tuple[int, int], old: str) -> set[str]:
    start, end = scope
    return {
        token.text
        for token in tokens[start:min(end, len(tokens))]
        if token.kind == "IDENT" and token.text != old
    }


def plan_renames(
    tokens: list[Token],
    candidates: list[Candidate],
    llm_map: dict[str, str] | None,
) -> list[Rename]:
    renames: list[Rename] = []
    planned: dict[tuple[int, int], set[str]] = {}
    for candidate in candidates:
        new_name = TYPE_NAMES.get(candidate.type_name)
        reason = "type"
        if llm_map and candidate.name in llm_map:
            new_name = llm_map[candidate.name]
            reason = "llm"
        elif new_name is None:
            new_name = usage_candidate(tokens, candidate.name, candidate.scope)
            reason = "usage"
        if not new_name or not IDENT_PATTERN.match(new_name) or new_name in KEYWORDS:
            continue
        used = existing_names(tokens, candidate.scope, candidate.name)
        if new_name in used:
            continue
        key = candidate.scope
        reserved = planned.setdefault(key, set())
        if new_name in reserved:
            continue
        reserved.add(new_name)
        start, end = candidate.scope
        for i in range(start, min(end, len(tokens))):
            token = tokens[i]
            if token.kind != "IDENT" or token.text != candidate.name:
                continue
            if i > 0 and tokens[i - 1].text == ".":
                continue
            renames.append(Rename(token.start, token.end, candidate.name, new_name, reason, 0))
    return renames


def compute_lines(text: str, offsets: list[int]) -> dict[int, int]:
    result: dict[int, int] = {}
    line = 1
    position = 0
    for offset in sorted(set(offsets)):
        line += text.count("\n", position, offset)
        position = offset
        result[offset] = line
    return result


def apply_renames(text: str, renames: list[Rename]) -> str:
    unique: dict[tuple[int, int], Rename] = {}
    for rename in renames:
        unique[(rename.start, rename.end)] = rename
    ordered = sorted(unique.values(), key=lambda item: item.start, reverse=True)
    for rename in ordered:
        text = text[: rename.start] + rename.new + text[rename.end :]
    return text


def normalized(tokens: list[Token]) -> list[tuple[str, str]]:
    return [("ID", "") if token.kind == "IDENT" else (token.kind, token.text) for token in tokens]


def verify(baseline: str, output: str) -> tuple[bool, str]:
    if normalized(tokenize(baseline)) != normalized(tokenize(output)):
        return False, "token 序列发生变化，超出标识符改名范围"
    return True, ""


def process(
    sources_dir: Path,
    out_dir: Path,
    *,
    llm_map: dict[str, dict[str, str]] | None = None,
    cache_path: Path | None = None,
    export_path: Path | None = None,
) -> dict:
    sources_dir = sources_dir.resolve()
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cache = load_cache(cache_path) if cache_path else {}
    if llm_map:
        for class_name, mapping in llm_map.items():
            cache.setdefault(class_name, {}).update(mapping)
    report: dict = {
        "version": VERSION,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "stats": {"files": 0, "changed": 0, "reverted": 0, "renamed": 0, "llm_candidates": 0},
        "files": [],
        "llm_status": "disabled",
    }
    request_classes: list[dict] = []
    for path in sorted(sources_dir.rglob("*.java")):
        report["stats"]["files"] += 1
        relative = path.relative_to(sources_dir)
        class_name = relative.with_suffix("").as_posix().replace("/", ".")
        text = path.read_text(encoding="utf-8", errors="replace")
        tokens = tokenize(text)
        blocks, enclosing = block_structure(tokens)
        parens = paren_pairs(tokens)
        candidates = build_candidates(tokens, enclosing, blocks, parens)
        mapping = {
            key: value
            for key, value in cache.get(class_name, {}).items()
            if key in {candidate.name for candidate in candidates}
        }
        if mapping:
            cache[class_name] = mapping
        renames = plan_renames(tokens, candidates, mapping)
        lines = compute_lines(text, [rename.start for rename in renames])
        for rename in renames:
            rename.line = lines.get(rename.start, 0)
        output = apply_renames(text, renames) if renames else text
        ok, error = verify(text, output)
        target = out_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        entry = {"path": relative.as_posix(), "renames": []}
        if not ok:
            report["stats"]["reverted"] += 1
            entry.update({"status": "reverted", "error": error})
            target.write_text(text, encoding="utf-8")
        elif renames:
            report["stats"]["changed"] += 1
            report["stats"]["renamed"] += len(renames)
            entry["status"] = "ok"
            entry["renames"] = [
                {"line": rename.line, "old": rename.old, "new": rename.new, "reason": rename.reason}
                for rename in sorted(renames, key=lambda item: item.start)
            ]
            target.write_text(output, encoding="utf-8")
        else:
            entry["status"] = "unchanged"
            target.write_text(text, encoding="utf-8")
        report["files"].append(entry)

        if export_path:
            pending = pending_candidates(tokens, candidates, mapping)
            if pending:
                request_classes.append(build_request(class_name, tokens, pending, enclosing))
                report["stats"]["llm_candidates"] += len(pending)

    if cache_path:
        save_cache(cache_path, cache)
    if export_path:
        write_requests(export_path, request_classes)
        report["llm_status"] = "exported" if request_classes else "no-candidates"
    if llm_map:
        report["llm_status"] = "imported"
    report_path = out_dir.parent / "readable-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def pending_candidates(tokens: list[Token], candidates: list[Candidate], mapping: dict[str, str]) -> list[Candidate]:
    pending = []
    for candidate in candidates:
        if candidate.name in mapping:
            continue
        planned = TYPE_NAMES.get(candidate.type_name)
        if planned and planned not in existing_names(tokens, candidate.scope, candidate.name):
            continue
        if not candidate.usages:
            candidate.usages = usage_snippets(tokens, candidate.name, candidate.scope)
        pending.append(candidate)
    return pending


def build_request(class_name: str, tokens: list[Token], candidates: list[Candidate], enclosing: list[int | None]) -> dict:
    methods: list[dict] = []
    for candidate in candidates:
        signature = signature_of(tokens, candidate.decl_index, enclosing)
        entry = {
            "signature": signature,
            "vars": [
                {"name": candidate.name, "type": candidate.type_name, "usages": candidate.usages[:MAX_USAGES]}
            ],
        }
        if methods and methods[-1]["signature"] == signature:
            methods[-1]["vars"].extend(entry["vars"])
        else:
            methods.append(entry)
    return {"class": class_name, "methods": methods}


CONTROL_KEYWORDS = {"if", "while", "for", "switch", "catch", "synchronized", "try", "else", "do", "assert"}


def matching_open(tokens: list[Token], close_index: int) -> int | None:
    depth = 0
    for i in range(close_index, -1, -1):
        if tokens[i].text == ")":
            depth += 1
        elif tokens[i].text == "(":
            depth -= 1
            if depth == 0:
                return i
    return None


def signature_of(tokens: list[Token], index: int, enclosing: list[int | None]) -> str:
    block = enclosing[index] if index < len(enclosing) else None
    while block is not None:
        if block > 0 and tokens[block - 1].text == ")":
            open_index = matching_open(tokens, block - 1)
            if open_index and open_index > 0:
                before = tokens[open_index - 1]
                if before.kind == "IDENT" and before.text not in CONTROL_KEYWORDS:
                    break
        block = enclosing[block]
    if block is None:
        start = index
        while start >= 0 and tokens[start].text not in {";", "{", "}"}:
            start -= 1
        parts = [token.text for token in tokens[start + 1 : index]]
        signature = " ".join(parts).replace("( ", "(").replace(" )", ")").replace(" .", ".")
        return signature[:200] if signature else "(unknown)"
    start = block - 1
    while start >= 0 and tokens[start].text not in {";", "}", "{"}:
        start -= 1
    parts = [token.text for token in tokens[start + 1 : block]]
    signature = " ".join(parts).replace("( ", "(").replace(" )", ")").replace(" .", ".")
    return signature[:200] if signature else "(unknown)"


def write_requests(export_path: Path, classes: list[dict]) -> None:
    export_path = export_path.resolve()
    export_path.parent.mkdir(parents=True, exist_ok=True)
    chunks: list[list[dict]] = []
    current: list[dict] = []
    method_count = 0
    for entry in classes:
        size = len(entry["methods"])
        if current and method_count + size > MAX_METHODS_PER_REQUEST:
            chunks.append(current)
            current = []
            method_count = 0
        current.append(entry)
        method_count += size
    if current:
        chunks.append(current)
    for number, chunk in enumerate(chunks, start=1):
        name = export_path.name if len(chunks) == 1 else f"{export_path.stem}-{number}{export_path.suffix}"
        target = export_path.with_name(name)
        payload = {
            "version": 1,
            "instruction": "只返回 JSON：{类名: {旧变量名: 新变量名}}；不得返回代码或解释。",
            "classes": chunk,
        }
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_llm_map(path: Path) -> dict[str, dict[str, str]]:
    if path.is_dir():
        merged: dict[str, dict[str, str]] = {}
        files = sorted(path.glob("*.json"))
        if not files:
            raise ValueError(f"目录中没有 JSON 文件：{path}")
        for file in files:
            mapping = _load_mapping_file(file, allow_request=True)
            for class_name, values in mapping.items():
                merged.setdefault(class_name, {}).update(values)
        if not merged:
            raise ValueError(f"目录中没有有效的改名映射：{path}")
        return merged
    return _load_mapping_file(path, allow_request=False)


def _load_mapping_file(path: Path, *, allow_request: bool) -> dict[str, dict[str, str]]:
    if not path.is_file():
        raise ValueError(f"映射文件不存在：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(
            f"{path}: JSON 解析失败（第 {error.lineno} 行第 {error.colno} 列）：{error.msg}"
        ) from error
    if isinstance(data, dict) and isinstance(data.get("classes"), list):
        if allow_request:
            return {}
        raise ValueError(f"{path}: 这是导出请求文件，不是映射文件；应导入模型输出的 {{类名: {{旧名: 新名}}}}")
    mapping = load_llm_map_from_dict(data)
    if not mapping:
        raise ValueError(f"{path}: 没有有效的改名条目")
    return mapping


def load_llm_map_from_dict(data: dict) -> dict[str, dict[str, str]]:
    if isinstance(data, dict) and "classes" in data and isinstance(data["classes"], dict):
        data = data["classes"]
    result: dict[str, dict[str, str]] = {}
    for class_name, mapping in data.items():
        if not isinstance(mapping, dict):
            continue
        clean = {
            str(key): str(value)
            for key, value in mapping.items()
            if IDENT_PATTERN.match(str(key)) and IDENT_PATTERN.match(str(value)) and str(value) not in KEYWORDS
        }
        if clean:
            result[str(class_name)] = clean
    return result


def load_cache(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    mapping = data.get("map", data) if isinstance(data, dict) else {}
    return {str(k): dict(v) for k, v in mapping.items() if isinstance(v, dict)}


def save_cache(path: Path, mapping: dict[str, dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "map": mapping}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="hx-java-decompile 可读性后处理")
    parser.add_argument("sources", help="CFR 源码目录")
    parser.add_argument("-o", "--out", default="sources-readable")
    parser.add_argument("--llm-import", default=None)
    parser.add_argument("--llm-export", default=None)
    parser.add_argument("--cache", default=None)
    args = parser.parse_args()
    llm_map = load_llm_map(Path(args.llm_import)) if args.llm_import else None
    report = process(
        Path(args.sources),
        Path(args.out),
        llm_map=llm_map,
        cache_path=Path(args.cache) if args.cache else None,
        export_path=Path(args.llm_export) if args.llm_export else None,
    )
    print(json.dumps(report["stats"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
