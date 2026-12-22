#!/usr/bin/env python3
"""反编译结果可读性优化：合并 CFR 生成的 blockN 标签块。

只处理两种可证明等价的结构：
1. 纯标签块（块内没有 break blockN）：去掉标签和多余的花括号；
   块顶层有局部变量声明时保留花括号，避免变量泄漏到外层作用域；
2. 单个 `if (cond) break blockN;` 守卫：反转为 `if (!cond) { 剩余代码 }`，
   同行内还能去掉外层多余花括号。

其余情况（多个 break、break 嵌套在 try/if/循环里、块内出现文本块）原样保留，
计入 skipped，避免误改控制流。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

LABEL_RE = re.compile(r"^(?P<indent>\s*)(?P<label>block\d+)\s*:\s*\{\s*$")

# 类型 + 变量名 + (`=`/`;`/`:`/`,`)：用于判断块顶层是否有局部变量声明
_DECL_RE = re.compile(
    r"^\s*(?P<type>(?:final\s+)?[A-Za-z_$][\w$.]*(?:\s*<[^;=]*?>)?(?:\[\])*)\s+"
    r"(?P<name>[A-Za-z_$][\w$]*)\s*(?:=|;|:|,)"
)
_KEYWORDS = {
    "return", "throw", "break", "continue", "if", "else", "for", "while",
    "switch", "case", "catch", "new", "try", "do", "assert", "yield",
    "this", "super", "synchronized",
}


def _negate(condition: str) -> str:
    condition = condition.strip()
    for left, right in (
        (" == ", " != "),
        (" != ", " == "),
    ):
        if left in condition:
            return condition.replace(left, right, 1)
    return f"!({condition})"


def _code_only(line: str) -> str:
    """去掉字符串、字符字面量和行注释，避免其中的花括号干扰配平。"""
    result = []
    quote = ""
    index = 0
    while index < len(line):
        char = line[index]
        if quote:
            if char == "\\":
                index += 2
                continue
            if char == quote:
                quote = ""
            index += 1
            continue
        if char in "\"'":
            quote = char
            index += 1
            continue
        if char == "/" and index + 1 < len(line) and line[index + 1] == "/":
            break
        result.append(char)
        index += 1
    return "".join(result)


def _block_end(lines: list[str], start: int) -> int | None:
    depth = 0
    for index in range(start, len(lines)):
        code = _code_only(lines[index])
        depth += code.count("{") - code.count("}")
        if depth == 0 and index > start:
            return index
    return None


def _declared_names(lines: list[str]) -> set[str]:
    """收集若干行里声明的局部变量名（含嵌套块内的声明）。"""
    names: set[str] = set()
    for line in lines:
        matched = _DECL_RE.match(_code_only(line))
        if matched and matched.group("type").split()[0] not in _KEYWORDS:
            names.add(matched.group("name"))
    return names


def _needs_wrapper(body: list[str], scope: list[str]) -> bool:
    """块内有局部变量声明、且外层同名声明会冲突时才保留花括号。"""
    return bool(_declared_names(body) & _declared_names(scope))


def _block_scopes(lines: list[str]) -> tuple[list[tuple[int, ...]], dict[int, int]]:
    """返回每行之前的花括号栈，以及每个块起始行到结束行的映射。"""
    stacks: list[tuple[int, ...]] = []
    stack: list[int] = []
    ends: dict[int, int] = {}
    for index, line in enumerate(lines):
        stacks.append(tuple(stack))
        code = _code_only(line)
        opens = code.count("{")
        closes = code.count("}")
        for _ in range(opens):
            stack.append(index)
        for _ in range(closes):
            if stack:
                ends[stack.pop()] = index
    return stacks, ends


def _outer_scope(
    lines: list[str],
    stacks: list[tuple[int, ...]],
    ends: dict[int, int],
    index: int,
    block_end: int,
) -> list[str]:
    """标签块外层作用域中、块之外的代码行，用于判断变量名是否冲突。"""
    outer = stacks[index]
    if not outer:
        return lines[:index] + lines[block_end + 1 :]
    start = outer[-1]
    stop = ends.get(start, len(lines) - 1)
    return lines[start + 1 : index] + lines[block_end + 1 : stop]


def _has_text_block(lines: list[str]) -> bool:
    """块内出现文本块时不做缩进调整，避免改动字符串内容。"""
    return any('"""' in line for line in lines)


def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip())


def _reindent(lines: list[str], delta: int) -> list[str]:
    """整段代码平移 delta 个空格，只调整行首缩进。"""
    if delta == 0:
        return lines
    result = []
    for line in lines:
        if not line.strip():
            result.append(line)
            continue
        result.append(" " * max(_indent_of(line) + delta, 0) + line.lstrip())
    return result


def _indent_step(indent: str, body: list[str]) -> int:
    """块体相对标签多缩进多少（正常是 4）。"""
    widths = [_indent_of(line) for line in body if line.strip()]
    if not widths:
        return 0
    return min(widths) - len(indent)


def _simplify_file(path: Path) -> tuple[list[str], list[str], int, int]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    stacks, ends = _block_scopes(lines)
    output: list[str] = []
    actions: list[str] = []
    rewritten = 0
    skipped = 0
    index = 0
    while index < len(lines):
        matched = LABEL_RE.match(lines[index])
        if not matched:
            output.append(lines[index])
            index += 1
            continue
        label = matched.group("label")
        end = _block_end(lines, index)
        if end is None:
            output.append(lines[index])
            index += 1
            continue
        indent = matched.group("indent")
        step = _indent_step(indent, lines[index + 1 : end])
        step = step if step > 0 else 4
        body = lines[index + 1 : end]
        scope = _outer_scope(lines, stacks, ends, index, end)
        breaks = []
        depths = []
        depth = 0
        for offset, line in enumerate(body):
            code = _code_only(line)
            if re.search(rf"\bbreak\s+{re.escape(label)}\s*;", code):
                breaks.append(offset)
                depths.append(depth)
            depth += code.count("{") - code.count("}")
        if not breaks:
            if _needs_wrapper(body, scope) or _has_text_block(body):
                output.append(f"{indent}{{")
                output.extend(body)
                output.append(lines[end])
            else:
                output.extend(_reindent(body, -step))
            actions.append(f"{path.name}: {label} 去掉纯标签")
            index = end + 1
            continue
        guard = re.match(
            rf"^\s*if\s*\((?P<cond>.*)\)\s*break\s+{re.escape(label)}\s*;\s*$",
            body[breaks[0]],
        )
        if len(breaks) == 1 and depths[0] == 0 and guard and not _has_text_block(body):
            head = body[: breaks[0]]
            tail = body[breaks[0] + 1 :]
            negated = _negate(guard.group("cond"))
            if _needs_wrapper(head + tail, scope):
                output.append(f"{indent}{{")
                output.extend(head)
                output.append(f"{indent}{' ' * step}if ({negated}) {{")
                output.extend(_reindent(tail, step))
                output.append(f"{indent}{' ' * step}}}")
                output.append(lines[end])
            else:
                output.extend(_reindent(head, -step))
                output.append(f"{indent}if ({negated}) {{")
                output.extend(tail)
                output.append(f"{indent}}}")
            actions.append(f"{path.name}: {label} 守卫跳转改为 if")
            rewritten += 1
            index = end + 1
            continue
        output.append(lines[index])
        output.extend(body)
        output.append(lines[end])
        skipped += 1
        index = end + 1
    return output, actions, rewritten, skipped


def process(root: Path, dry_run: bool = False, report_path: Path | None = None) -> dict:
    stats = {"files": 0, "labels": 0, "rewritten": 0, "skipped": 0, "dry_run": dry_run}
    actions: list[str] = []
    for path in sorted(root.rglob("*.java")):
        original = path.read_text(encoding="utf-8", errors="replace")
        if not any(LABEL_RE.match(line) for line in original.splitlines()):
            continue
        lines, file_actions, rewritten, skipped = _simplify_file(path)
        stats["files"] += 1
        stats["labels"] += len(file_actions) + skipped
        stats["rewritten"] += rewritten
        stats["skipped"] += skipped
        actions.extend(file_actions[:20])
        if file_actions and not dry_run:
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    stats["actions"] = actions[:50]
    if report_path is not None:
        report_path.write_text(
            json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return stats
