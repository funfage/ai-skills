"""编译驱动修复：只处理反编译后泛型擦除导致的、可机械验证的类型错误。"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

ERROR_RE = re.compile(r"^\[ERROR\] (?P<file>/[^:\n]+\.java):\[(?P<line>\d+),(?P<col>\d+)\] (?P<msg>.+)$")
DETAIL_RE = re.compile(r"^\[ERROR\]\s+(?P<msg>.+)$")
CAST_RE = re.compile(r"(?:cannot be converted to|无法转换为)\s*(?P<type>[A-Za-z_$][\w$.]*(?:<[^<>]*>)?)")
BOUND_RE = re.compile(r"(?:equality constraints|等式约束条件)\s*[:：]\s*(?P<type>\S+)")
LOWER_RE = re.compile(r"(?:lower bounds|下限)\s*[:：]\s*(?P<type>\S+)")


@dataclass
class Diagnostic:
    file: str
    line: int
    column: int
    message: str
    details: list[str] = field(default_factory=list)

    @property
    def key(self) -> tuple[str, int, str]:
        return self.file, self.line, self.message


@dataclass
class Fix:
    file: str
    line: int
    rule: str
    before: str
    after: str
    risk: str


def run_compile(project_dir: Path, timeout: int = 300) -> tuple[int, str]:
    cmd = [
        "mvn",
        "-q",
        "-Duser.language=en",
        "-Duser.country=US",
        "compile",
    ]
    env = dict(__import__("os").environ)
    env["MAVEN_OPTS"] = (env.get("MAVEN_OPTS", "") + " -Duser.language=en -Duser.country=US").strip()
    try:
        proc = subprocess.run(
            cmd,
            cwd=project_dir,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, f"[ERROR] mvn 执行失败：{exc}"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def parse_diagnostics(log: str) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    seen: set[tuple[str, int, str]] = set()
    current: Diagnostic | None = None
    bound_line = re.compile(r"(?:equality constraints|lower bounds|等式约束条件|下限)\s*[:：]")
    for raw in log.splitlines():
        text = raw.strip()
        matched = ERROR_RE.match(text)
        if matched:
            item = Diagnostic(
                file=matched.group("file"),
                line=int(matched.group("line")),
                column=int(matched.group("col")),
                message=matched.group("msg").strip(),
            )
            current = item
            if item.key not in seen:
                seen.add(item.key)
                diagnostics.append(item)
            continue
        detail = DETAIL_RE.match(text)
        content = detail.group("msg").strip() if detail else text
        if current is not None and bound_line.match(content):
            if content not in current.details:
                current.details.append(content)
            continue
        if not text:
            current = None
    return diagnostics


def _read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def _write_lines(path: Path, lines: list[str]) -> None:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _cast_target(message: str) -> str | None:
    matched = CAST_RE.search(message)
    return matched.group("type") if matched else None


def plan_fixes(diagnostics: list[Diagnostic]) -> list[Fix]:
    fixes: list[Fix] = []
    for item in diagnostics:
        path = Path(item.file)
        if not path.is_file():
            continue
        lines = _read_lines(path)
        if item.line < 1 or item.line > len(lines):
            continue
        if "inference" in item.message or "推论变量" in item.message:
            planned = _plan_widen(item, lines)
            if planned:
                index, before, after = planned
                fixes.append(Fix(item.file, index + 1, "widen-collection-args", before, after, "safe"))
                lines[index] = after
            continue
        before = lines[item.line - 1]
        fixed = _fix_line(item, before)
        if fixed and fixed != before:
            risk = "unchecked" if ("incompatible" in item.message or "不兼容" in item.message) else "safe"
            fixes.append(Fix(item.file, item.line, _rule_name(item), before, fixed, risk))
            lines[item.line - 1] = fixed
    return fixes


def _rule_name(item: Diagnostic) -> str:
    target = _cast_target(item.message)
    if target and "ApiResponse" in item.message and re.search(r"<(?:java\.lang\.)?Object>", item.message):
        return "generic-object-to-t"
    if target == "T":
        return "object-cast-to-t"
    simple = target.split("<", 1)[0].rsplit(".", 1)[-1] if target else ""
    if simple == "Map":
        return "tomap-cast"
    return "unknown"


def _fix_line(item: Diagnostic, line: str) -> str | None:
    # 规则 1：new Wrapper<Object> 出现在返回 Wrapper<T> 的方法里
    matched = re.search(r"new\s+([A-Za-z_$][\w$]*)\s*<Object>\s*\(", line)
    if matched and re.search(
        rf"{re.escape(matched.group(1))}<(?:java\.lang\.)?Object>", item.message
    ):
        return line.replace(f"{matched.group(1)}<Object>", f"{matched.group(1)}<T>", 1)

    # 规则 2：T name = <表达式>; 补 (T) 转型
    if _cast_target(item.message) == "T":
        casted = re.match(r"^(\s*T\s+[\w$]+\s*=\s*)(.+?);\s*$", line)
        if casted:
            return f"{casted.group(1)}(T){casted.group(2)};"

    # 规则 3：Collectors.toMap 结果转型为声明的 Map 类型
    target = _cast_target(item.message)
    simple = target.split("<", 1)[0].rsplit(".", 1)[-1] if target else ""
    if simple == "Map" and "Collectors.toMap" in line:
        if re.search(r"\breturn\s+", line):
            return re.sub(r"(\breturn\s+)", rf"\1({target})", line, count=1)
        assigned = re.search(r"(\s=\s+)(?=.*Collectors\.toMap)", line)
        if assigned:
            return line[: assigned.start(1)] + f" = ({target})" + line[assigned.end(1) :]
    return None


def _plan_widen(item: Diagnostic, lines: list[str]) -> tuple[int, str, str] | None:
    expected = None
    lower = None
    for detail in item.details:
        bound = BOUND_RE.search(detail)
        if bound:
            expected = bound.group("type")
        low = LOWER_RE.search(detail)
        if low:
            lower = low.group("type")
    if not expected or not lower:
        return None
    expected_args = re.search(r"<(.+)>$", expected)
    lower_name = re.match(r"^(?:[a-z][\w$]*\.)*([A-Za-z_$][\w$]*)<", lower)
    var = re.search(r"\.\w+\(\s*([A-Za-z_$][\w$]*)\s*\)", lines[item.line - 1])
    if not expected_args or not lower_name or not var:
        return None
    args = ", ".join(part.strip() for part in expected_args.group(1).split(","))
    args = args.replace("java.lang.", "")
    pattern = re.compile(
        rf"(\b{re.escape(lower_name.group(1))}\s*)<[^<>]*>(\s+{re.escape(var.group(1))}\s*=\s*new\s+"
        rf"{re.escape(lower_name.group(1))}\s*)<[^<>]*>"
    )
    for index, candidate in enumerate(lines):
        replaced = pattern.sub(rf"\1<{args}>\2<{args}>", candidate)
        if replaced != candidate:
            return index, candidate, replaced
    return None


def _apply(fixes: list[Fix], source_root: Path) -> list[str]:
    changed: list[str] = []
    for fix in fixes:
        path = Path(fix.file)
        lines = _read_lines(path)
        if 0 < fix.line <= len(lines) and lines[fix.line - 1] == fix.before:
            lines[fix.line - 1] = fix.after
            _write_lines(path, lines)
            changed.append(str(path.relative_to(source_root)) if source_root in path.parents else str(path))
    return changed


def fix_compile(project_dir: Path, source_root: Path, dry_run: bool = False) -> dict:
    if shutil.which("mvn") is None:
        return {"status": "skipped", "reason": "未找到 mvn", "before": 0, "after": 0, "fixes": []}

    code, log = run_compile(project_dir)
    diagnostics = parse_diagnostics(log)
    before = len(diagnostics)
    if not diagnostics:
        return {
            "status": "clean" if code == 0 else "unknown",
            "before": 0,
            "after": 0,
            "fixes": [],
        }

    fixes = plan_fixes(diagnostics)
    if dry_run:
        return {
            "status": "dry-run",
            "before": before,
            "after": before,
            "fixes": [fix.__dict__ for fix in fixes],
        }

    _apply(fixes, source_root)
    _code, new_log = run_compile(project_dir)
    remaining = parse_diagnostics(new_log)
    if len(remaining) > before:
        for fix in reversed(fixes):
            path = Path(fix.file)
            lines = _read_lines(path)
            if 0 < fix.line <= len(lines) and lines[fix.line - 1] == fix.after:
                lines[fix.line - 1] = fix.before
                _write_lines(path, lines)
        return {
            "status": "reverted",
            "before": before,
            "after": before,
            "fixes": [],
            "reason": "修复后错误增加，已全部回滚",
        }

    return {
        "status": "fixed" if not remaining else "partial",
        "before": before,
        "after": len(remaining),
        "fixes": [fix.__dict__ for fix in fixes],
        "unresolved": [
            {"file": item.file, "line": item.line, "message": item.message} for item in remaining
        ],
    }


def write_report(out_dir: Path, result: dict) -> Path:
    path = out_dir / "compile-fixes.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
