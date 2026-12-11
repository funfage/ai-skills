#!/usr/bin/env python3
"""hx-code-review skill 公共工具。"""
from __future__ import annotations

import fnmatch
import json
import re
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import yaml

SKILL_VERSION = "1.11.1"
TEMPLATE_VERSION = "1.1.0"
SCHEMA_VERSION = "1.0"

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
SEVERITY_LABEL = {"high": "高", "medium": "中", "low": "低"}
CONFIDENCE_LABEL = {"high": "高", "medium": "中", "low": "低"}
STATUS_LABEL = {
    "pending": "待确认",
    "confirmed": "已确认",
    "adopted": "采纳",
    "rejected": "不采纳",
}

DEFAULT_EXCLUDES = [
    "target/**",
    "build/**",
    "out/**",
    "dist/**",
    "generated/**",
    "**/generated/**",
    "**/__pycache__/**",
    ".git/**",
    ".hx-review-cache/**",
    "*.lock",
    "*.min.js",
    "*.class",
    "*.jar",
    "*.war",
    "*.zip",
]

LANGUAGE_MAP = {
    ".java": "Java",
    ".xml": "XML",
    ".sql": "SQL",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".properties": "Properties",
    ".json": "JSON",
    ".md": "Markdown",
    ".html": "HTML",
    ".css": "CSS",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".vue": "Vue",
    ".py": "Python",
    ".sh": "Shell",
}


class SkillError(RuntimeError):
    """可预期的 skill 执行错误。"""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def run_command(
    cmd: list[str],
    cwd: Path | None = None,
    timeout: int = 60,
    retries: int = 1,
    check: bool = False,
) -> dict[str, Any]:
    """统一的命令执行：超时、重试、结构化结果，避免单次失败拖垮分析。"""
    env = dict(os.environ)
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    env.setdefault("LC_ALL", "C")
    env.setdefault("LANG", "C")
    last_error = ""
    attempts = 0
    for attempt in range(retries + 1):
        attempts = attempt + 1
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(cwd) if cwd else None,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            last_error = f"命令超时（{timeout}s）"
            continue
        except OSError as exc:
            last_error = f"命令无法执行：{exc}"
            break
        ok = proc.returncode == 0
        result = {
            "ok": ok,
            "code": proc.returncode,
            "stdout": (proc.stdout or "").strip(),
            "stderr": (proc.stderr or "").strip(),
            "attempts": attempts,
            "error": "" if ok else ((proc.stderr or proc.stdout or "").strip() or last_error),
        }
        if check and not ok:
            raise SkillError(f"{' '.join(cmd)} 失败：{result['error']}")
        return result
    result = {
        "ok": False,
        "code": -1,
        "stdout": "",
        "stderr": last_error,
        "attempts": attempts,
        "error": last_error,
    }
    if check:
        raise SkillError(f"{' '.join(cmd)} 失败：{last_error}")
    return result


def run_git(repo: Path, args: list[str], check: bool = True, timeout: int = 120) -> str:
    """在 repo 下执行 git，返回 stdout；超时或失败时给出结构化错误。"""
    cmd = ["git", "-C", str(repo), *args]
    result = run_command(cmd, timeout=timeout, retries=1, check=check)
    return str(result.get("stdout") or "")


def git_ok(repo: Path) -> bool:
    try:
        return run_git(repo, ["rev-parse", "--is-inside-work-tree"]) == "true"
    except Exception:
        return False


BLAME_HEADER_RE = re.compile(r"^\^?([0-9a-f]{40}) \d+ (\d+)(?: \d+)?$")


def _is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo), "merge-base", "--is-ancestor", ancestor, descendant],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode == 0


def _blame_line_commits(repo: Path, revision: str, file: str) -> dict[int, str]:
    """返回文件每个行号最后一次修改它的提交。"""
    out = run_git(repo, ["blame", "--line-porcelain", revision, "--", file], check=False)
    mapping: dict[int, str] = {}
    for raw in out.splitlines():
        match = BLAME_HEADER_RE.match(raw)
        if match:
            mapping[int(match.group(2))] = match.group(1)
    return mapping


def resolve_introduced_by_blame(
    repo: Path,
    head_commit: str,
    merge_base_commit: str,
    findings: list[dict],
) -> dict[str, int]:
    """按问题所在行最后一次修改的提交，判定本次引入或历史遗留。

    提交在 merge-base 及更早 → 历史遗留；在 merge-base..head 之间 → 本次引入。
    无法定位（行号越界、文件缺失、浅克隆缺提交）时保留原标记并记入 unresolved。
    """
    stats = {"resolved": 0, "introduced": 0, "historical": 0, "unresolved": 0}
    by_file: dict[str, list[dict]] = {}
    for finding in findings:
        file = str(finding.get("file") or "")
        line = finding.get("blame_line") or finding.get("line")
        if file and isinstance(line, int) and line > 0:
            by_file.setdefault(file, []).append(finding)

    verdict_cache: dict[str, str] = {}
    for file, items in by_file.items():
        mapping = _blame_line_commits(repo, head_commit, file)
        for item in items:
            commit = mapping.get(int(item.get("blame_line") or item["line"]))
            if not commit:
                item["introduced_source"] = "unresolved"
                stats["unresolved"] += 1
                continue

            verdict = verdict_cache.get(commit)
            if verdict is None:
                if commit == merge_base_commit or _is_ancestor(repo, commit, merge_base_commit):
                    verdict = "historical"
                elif _is_ancestor(repo, commit, head_commit):
                    verdict = "introduced"
                else:
                    verdict = "unknown"
                verdict_cache[commit] = verdict

            if verdict == "unknown":
                item["introduced_source"] = "unresolved"
                stats["unresolved"] += 1
                continue

            item["introduced_by_change"] = verdict == "introduced"
            item["blame_commit"] = commit[:8]
            item["introduced_source"] = "blame"
            stats[verdict] += 1
            stats["resolved"] += 1

    return stats


def resolve_commit(repo: Path, ref: str) -> str:
    return run_git(repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"])


def merge_base(repo: Path, base: str, head: str) -> str:
    out = run_git(repo, ["merge-base", base, head], check=False)
    if not out:
        raise SkillError(f"无法计算 {base} 与 {head} 的共同祖先，请确认分支关系")
    return out


def detect_default_base(repo: Path) -> str | None:
    """优先 origin/HEAD，其次 origin/master、origin/main，最后本地 master/main。"""
    try:
        ref = run_git(repo, ["symbolic-ref", "refs/remotes/origin/HEAD", "--short"], check=False)
        if ref:
            return ref
    except Exception:
        pass

    candidates = ["origin/master", "origin/main", "master", "main"]
    for ref in candidates:
        if run_git(repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"], check=False):
            return ref
    return None


def is_shallow(repo: Path) -> bool:
    return run_git(repo, ["rev-parse", "--is-shallow-repository"], check=False) == "true"


def working_tree_dirty(repo: Path) -> bool:
    return bool(run_git(repo, ["status", "--porcelain"], check=False))


def list_refs(repo: Path) -> list[str]:
    out = run_git(repo, ["branch", "-a", "--format=%(refname:short)"], check=False)
    return [line.strip() for line in out.splitlines() if line.strip()]


def is_excluded(path: str, patterns: Iterable[str]) -> bool:
    p = path.replace("\\", "/").lstrip("./")
    for raw in patterns:
        pat = raw.replace("\\", "/").lstrip("./")
        if fnmatch.fnmatch(p, pat):
            return True
        # target/** 兼容 target 本身
        if pat.endswith("/**") and p == pat[:-3]:
            return True
        if fnmatch.fnmatch(Path(p).name, pat):
            return True
    return False


CLASS_DECL_RE = re.compile(r"\b(?:class|interface|enum|record)\s+[A-Za-z_$]\w*")
SQL_TAG_RE = re.compile(r"(?i)<(select|insert|update|delete)\b")
JAVA_SQL_ANN_RE = re.compile(r"(?i)@(Select|Insert|Update|Delete)\s*\(")


def compute_code_stats(repo: Path, files: Iterable[dict[str, Any]]) -> dict[str, int]:
    """统计扫描范围内的 Java 类、SQL、配置文件和代码行数。"""
    stats = {
        "files": 0,
        "java_files": 0,
        "classes": 0,
        "sql_files": 0,
        "sql_statements": 0,
        "config_files": 0,
        "lines": 0,
    }
    for item in files:
        path = str(item.get("path") or "")
        if not path:
            continue
        target = repo / path
        try:
            if not target.exists() or target.stat().st_size > 2 * 1024 * 1024:
                continue
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        suffix = Path(path).suffix.lower()
        stats["files"] += 1
        stats["lines"] += len(text.splitlines())
        if suffix == ".java":
            stats["java_files"] += 1
            stats["classes"] += len(CLASS_DECL_RE.findall(text))
            stats["sql_statements"] += len(JAVA_SQL_ANN_RE.findall(text))
        elif suffix == ".sql":
            stats["sql_files"] += 1
            stats["sql_statements"] += sum(
                1
                for line in text.splitlines()
                if line.strip().endswith(";") and not line.strip().startswith("--")
            )
        elif suffix == ".xml" and (
            "mapper" in path.lower() or "mybatis" in path.lower() or "<mapper" in text[:4000]
        ):
            stats["sql_files"] += 1
            stats["sql_statements"] += len(SQL_TAG_RE.findall(text))
        if suffix in {".yml", ".yaml", ".properties"}:
            stats["config_files"] += 1
    return stats


def language_for(path: str) -> str:
    return LANGUAGE_MAP.get(Path(path).suffix.lower(), "Other")


def module_for(path: str) -> str:
    parts = [p for p in path.replace("\\", "/").split("/") if p]
    if len(parts) >= 3 and parts[0] in {"src", "app"}:
        return parts[2]
    if len(parts) >= 2:
        return parts[-2]
    return "root"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def load_yaml(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def read_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return default


def severity_value(raw: Any) -> str:
    value = str(raw or "low").strip().lower()
    aliases = {
        "critical": "high",
        "blocker": "high",
        "error": "high",
        "warning": "medium",
        "warn": "medium",
        "info": "low",
        "suggestion": "low",
    }
    value = aliases.get(value, value)
    return value if value in SEVERITY_ORDER else "low"


def normalize_finding(raw: dict[str, Any], source: str) -> dict[str, Any] | None:
    """校验并标准化单条问题；缺关键字段返回 None。"""
    if not isinstance(raw, dict):
        return None

    file = str(raw.get("file") or raw.get("path") or "").strip().replace("\\", "/")
    issue = str(raw.get("issue") or raw.get("title") or raw.get("message") or "").strip()
    suggestion = str(raw.get("suggestion") or raw.get("fix") or "").strip()
    line_raw = raw.get("line") or raw.get("line_number") or 0
    try:
        line = int(line_raw)
    except (TypeError, ValueError):
        line = 0

    verdict = str(raw.get("verdict") or "").strip().lower()
    if verdict == "false_positive" and not suggestion:
        suggestion = "规则误报，无需处理"

    if not file or not issue or not suggestion or line <= 0:
        return None

    evidence = str(raw.get("evidence") or raw.get("code") or "").strip()
    category = str(raw.get("category") or "未分类").strip()
    severity = severity_value(raw.get("severity"))
    confidence = str(raw.get("confidence") or "medium").strip().lower()
    if confidence not in SEVERITY_ORDER:
        confidence = "medium"

    introduced = raw.get("introduced_by_change")
    if introduced is None:
        introduced = True

    return {
        "id": str(raw.get("id") or ""),
        "severity": severity,
        "category": category,
        "module": str(raw.get("module") or module_for(file)),
        "file": file,
        "line": line,
        "issue": issue,
        "evidence": evidence,
        "impact": str(raw.get("impact") or "").strip(),
        "suggestion": suggestion,
        "confidence": confidence,
        "status": str(raw.get("status") or "待确认"),
        "introduced_by_change": bool(introduced),
        "rule_id": str(raw.get("rule_id") or ""),
        "verdict": verdict,
        "source": str(raw.get("source") or source),
    }


def clean_findings(items: Any, source: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if isinstance(items, dict):
        items = items.get("findings") or items.get("items") or []
    if not isinstance(items, list):
        return [], [{"reason": "findings 不是数组", "raw": items}]

    valid: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    for raw in items:
        finding = normalize_finding(raw, source)
        if finding:
            valid.append(finding)
        else:
            invalid.append({"reason": "缺少 file/line/issue/suggestion", "raw": raw})
    return valid, invalid


def _score(finding: dict[str, Any]) -> tuple[int, int, int]:
    return (
        -SEVERITY_ORDER.get(finding["severity"], 9),
        len(finding.get("evidence", "")) + len(finding.get("suggestion", "")),
        1 if finding.get("introduced_by_change") else 0,
    )


def apply_ai_verdicts(
    rule_findings: list[dict[str, Any]],
    ai_findings: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int, int]:
    """用 AI 复核结果收敛规则命中：refute 的移除，其余标记复核状态。

    AI finding 可带 `verdict: false_positive` 表示规则误报；带 `rule_id` 时按
    (rule_id, file, line) 精确匹配，否则按 (file, line) 匹配。
    """
    refuted_exact: set[tuple[str, str, int]] = set()
    refuted_loose: set[tuple[str, int]] = set()
    confirmed_exact: set[tuple[str, str, int]] = set()
    confirmed_loose: set[tuple[str, int]] = set()
    for item in ai_findings:
        file = str(item.get("file") or "")
        line = int(item.get("line") or 0)
        rule_id = str(item.get("rule_id") or "")
        if item.get("verdict") == "false_positive":
            if rule_id:
                refuted_exact.add((rule_id, file, line))
            else:
                refuted_loose.add((file, line))
            continue
        if rule_id:
            confirmed_exact.add((rule_id, file, line))
        confirmed_loose.add((file, line))

    kept: list[dict[str, Any]] = []
    confirmed = 0
    refuted = 0
    for item in rule_findings:
        file = str(item.get("file") or "")
        line = int(item.get("line") or 0)
        rule_id = str(item.get("rule_id") or "")
        if (rule_id, file, line) in refuted_exact or (file, line) in refuted_loose:
            refuted += 1
            continue
        checked = (rule_id, file, line) in confirmed_exact or (file, line) in confirmed_loose
        item["ai_checked"] = checked
        if checked:
            item["ai_verdict"] = "confirmed"
            confirmed += 1
        kept.append(item)
    return kept, confirmed, refuted


def dedupe_findings(findings: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[tuple[str, int, str, str], dict[str, Any]] = {}
    for finding in findings:
        key = (
            finding["file"].lower(),
            int(finding["line"]),
            finding["category"].strip().lower(),
            finding["issue"].strip().lower(),
        )
        current = merged.get(key)
        if not current:
            merged[key] = finding
            continue

        if _score(finding) > _score(current):
            winner = dict(finding)
        else:
            winner = dict(current)

        sources = {current.get("source", ""), finding.get("source", "")}
        sources.discard("")
        if "rule" in sources and "ai" in sources:
            winner["source"] = "rule+ai"
        elif sources:
            winner["source"] = "+".join(sorted(sources))

        if len(finding.get("evidence", "")) > len(current.get("evidence", "")):
            winner["evidence"] = finding["evidence"]
        if len(finding.get("suggestion", "")) > len(current.get("suggestion", "")):
            winner["suggestion"] = finding["suggestion"]
        merged[key] = winner

    result = list(merged.values())

    # 同一位置、同一类别下规则命中与 AI 结论合并，以 AI 结论为准
    final: list[dict[str, Any]] = []
    location_index: dict[tuple[str, int, str], int] = {}
    for finding in result:
        key = (
            finding["file"].lower(),
            int(finding["line"]),
            finding["category"].strip().lower(),
        )
        index = location_index.get(key)
        if index is None:
            location_index[key] = len(final)
            final.append(finding)
            continue
        other = final[index]
        sources = {finding.get("source", ""), other.get("source", "")}
        if "rule" in sources and "ai" in sources:
            ai_item = finding if finding.get("source") == "ai" else other
            rule_item = other if ai_item is finding else finding
            winner = dict(ai_item)
            winner["rule_id"] = winner.get("rule_id") or rule_item.get("rule_id", "")
            winner["source"] = "rule+ai"
            winner["ai_verdict"] = "confirmed"
            winner["ai_checked"] = True
            if len(rule_item.get("evidence", "")) > len(winner.get("evidence", "")):
                winner["evidence"] = rule_item["evidence"]
            if len(rule_item.get("suggestion", "")) > len(winner.get("suggestion", "")):
                winner["suggestion"] = rule_item["suggestion"]
            final[index] = winner
            continue
        final.append(finding)
    result = final

    result.sort(
        key=lambda f: (
            SEVERITY_ORDER.get(f["severity"], 9),
            f["file"],
            int(f["line"]),
        )
    )
    for index, finding in enumerate(result, start=1):
        finding["id"] = f"P-{index:02d}"
    return result


def compute_summary(findings: list[dict[str, Any]], strict: bool = False) -> dict[str, Any]:
    high = sum(1 for f in findings if f["severity"] == "high")
    medium = sum(1 for f in findings if f["severity"] == "medium")
    low = sum(1 for f in findings if f["severity"] == "low")
    pending = sum(
        1
        for f in findings
        if f.get("confidence") == "low" or "待确认" in f.get("status", "")
    )
    confirmed = len(findings) - pending
    historical = sum(1 for f in findings if f.get("introduced_by_change") is False)

    if high:
        conclusion = "阻断" if strict else "建议修改"
    elif medium:
        conclusion = "建议修改"
    elif low:
        conclusion = "可通过，有优化项"
    else:
        conclusion = "通过"

    return {
        "conclusion": conclusion,
        "total": len(findings),
        "high": high,
        "medium": medium,
        "low": low,
        "confirmed": confirmed,
        "pending": pending,
        "historical": historical,
        "introduced": len(findings) - historical,
        "adopted": sum(1 for f in findings if f.get("status") in {"采纳", "已采纳"}),
        "rejected": sum(1 for f in findings if f.get("status") in {"不采纳", "已拒绝"}),
    }


BUG_SECURITY_CATEGORIES = {
    "正确性",
    "异常处理",
    "空指针异常",
    "并发",
    "事务",
    "数据一致性",
    "金额精度",
    "SQL注入",
    "数据安全",
    "安全",
    "鉴权",
    "加解密",
    "资源泄漏",
    "缓存",
}

STATUS_LABEL_MAP = {"A": "新增", "M": "修改", "D": "删除", "R": "重命名"}


def split_by_focus(
    findings: list[dict[str, Any]],
    mode: str,
    diff_cap: int = 10,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """按模式拆分正文问题与次要问题。

    full：正文只保留 bug 与安全相关类别，规范/性能/配置建议进次要；
    diff：正文只保留高/中危且置信度非低的重点问题，最多 diff_cap 条。
    """
    primary: list[dict[str, Any]] = []
    secondary: list[dict[str, Any]] = []
    for finding in findings:
        if mode == "full":
            keep = finding.get("category") in BUG_SECURITY_CATEGORIES
        else:
            keep = (
                finding.get("severity") in {"high", "medium"}
                and finding.get("confidence") in {"high", "medium"}
                and len(primary) < diff_cap
            )
        (primary if keep else secondary).append(finding)
    return primary, secondary


def reid(findings: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    """按当前顺序重新编号，保证正文、次要、线索各自连续。"""
    for index, finding in enumerate(findings, start=1):
        finding["id"] = f"{prefix}-{index:02d}"
    return findings


def build_change_summary(context: dict[str, Any]) -> dict[str, Any]:
    """没有 AI 改动说明时，用变更上下文生成兜底版本。"""
    files = context.get("files") or []
    added = sum(len(item.get("added_lines") or []) for item in files)
    deleted = sum(len(item.get("deleted_lines") or []) for item in files)
    modules = sorted({str(item.get("module") or "根目录") for item in files})
    summary = (
        f"本次变更涉及 {len(files)} 个文件，新增 {added} 行、删除 {deleted} 行，"
        f"分布在 {len(modules)} 个模块。"
        if files
        else "本次没有可评审的业务文件变更。"
    )
    items = []
    for item in files[:20]:
        status = STATUS_LABEL_MAP.get(str(item.get("status") or ""), "")
        added_lines = len(item.get("added_lines") or [])
        deleted_lines = len(item.get("deleted_lines") or [])
        change = f"{status}（+{added_lines}/-{deleted_lines}）" if status else f"+{added_lines}/-{deleted_lines}"
        items.append(
            {
                "module": str(item.get("module") or "根目录"),
                "file": str(item.get("path") or ""),
                "method": "",
                "change": change,
                "before": "",
                "after": "",
                "risk": "",
            }
        )
    return {"summary": summary, "items": items, "source": "git"}


def normalize_change_summary(raw: Any) -> dict[str, Any]:
    """把 AI 输出的 changes 统一成 {summary, items, source}。"""
    if not raw:
        return {}
    if isinstance(raw, str):
        return {"summary": raw, "items": [], "source": "ai"}
    if isinstance(raw, list):
        items_raw, summary = raw, ""
    elif isinstance(raw, dict):
        items_raw = raw.get("items") or raw.get("changes") or []
        summary = str(raw.get("summary") or "")
    else:
        return {}
    if isinstance(items_raw, dict):
        items_raw = [items_raw]
    items = []
    for item in items_raw or []:
        if isinstance(item, str):
            items.append({"module": "", "file": "", "change": item, "risk": ""})
            continue
        if not isinstance(item, dict):
            continue
        change = str(item.get("change") or item.get("summary") or item.get("description") or "")
        if not change:
            continue
        items.append(
            {
                "module": str(item.get("module") or ""),
                "file": str(item.get("file") or ""),
                "method": str(item.get("method") or ""),
                "change": change,
                "before": str(item.get("before") or ""),
                "after": str(item.get("after") or ""),
                "risk": str(item.get("risk") or ""),
            }
        )
    if not summary and not items:
        return {}
    return {"summary": summary, "items": items, "source": "ai"}


def validate_report(report: dict[str, Any]) -> list[str]:
    """轻量校验最终报告，避免缺字段导致模板渲染出空报告。"""
    errors: list[str] = []
    for key in ("meta", "summary", "findings"):
        if key not in report:
            errors.append(f"缺少字段：{key}")

    meta = report.get("meta") or {}
    for key in ("project", "base_ref", "head_ref", "generated_at"):
        if not meta.get(key):
            errors.append(f"meta 缺少字段：{key}")

    summary = report.get("summary") or {}
    for key in ("conclusion", "total", "high", "medium", "low"):
        if key not in summary:
            errors.append(f"summary 缺少字段：{key}")

    for index, finding in enumerate(report.get("findings") or [], start=1):
        for key in ("id", "severity", "category", "file", "line", "issue", "suggestion"):
            if key not in finding or finding.get(key) in (None, ""):
                errors.append(f"第 {index} 条问题缺少字段：{key}")
        if finding.get("severity") not in SEVERITY_ORDER:
            errors.append(f"第 {index} 条问题级别非法：{finding.get('severity')}")
        if not isinstance(finding.get("line"), int) or finding.get("line", 0) < 1:
            errors.append(f"第 {index} 条问题行号非法：{finding.get('line')}")
    return errors


def build_checklist(manual_rules: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    checklist = [
        {"layer": "全局", "item": "编译通过", "result": "未执行", "note": "由 CI 或本地 Maven 验证"},
        {"layer": "全局", "item": "单元测试通过", "result": "未执行", "note": "由 CI 或本地 Maven 验证"},
        {"layer": "全局", "item": "静态扫描通过", "result": "未执行", "note": "Checkstyle/PMD/SpotBugs 等"},
    ]
    for rule in manual_rules:
        checklist.append(
            {
                "layer": str(rule.get("layer") or "人工"),
                "item": str(rule.get("title") or rule.get("id") or "人工检查"),
                "result": "待人工确认",
                "note": str(rule.get("check") or ""),
                "rule_id": str(rule.get("id") or ""),
            }
        )
    return checklist


def default_uncovered() -> list[dict[str, str]]:
    return [
        {
            "item": "跨仓调用方",
            "reason": "当前只分析本仓库，其他仓库的调用方未纳入",
            "action": "结合服务依赖清单或调用链平台确认",
        },
        {
            "item": "动态调用 / 反射 / AOP",
            "reason": "静态规则和文本分析可能无法识别运行时绑定",
            "action": "对关键路径做启动验证或集成测试",
        },
        {
            "item": "运行时配置",
            "reason": "配置中心、环境变量和数据库中的实际值未纳入",
            "action": "核对生产/测试配置差异",
        },
        {
            "item": "编译、单测、静态扫描",
            "reason": "当前环境未执行 Maven/测试/扫描工具",
            "action": "在 CI 或本地补齐后再下最终结论",
        },
    ]


def read_skill_meta(skill_dir: Path) -> dict[str, Any]:
    """平台只要求 SKILL.md，元数据从 Markdown 的 YAML front matter 读取。"""
    skill_md = skill_dir / "SKILL.md"
    text = read_text(skill_md)
    if text.startswith("---"):
        end = text.find("\n---", 4)
        if end != -1:
            try:
                data = yaml.safe_load(text[4:end]) or {}
                if isinstance(data, dict):
                    return data
            except yaml.YAMLError:
                pass
    return {"name": skill_dir.name or "hx-code-review", "version": SKILL_VERSION}
