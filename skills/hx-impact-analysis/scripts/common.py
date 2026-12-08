"""hx-impact-analysis 公共工具：git、预检、diff、文件与元数据。"""

from __future__ import annotations

import fnmatch
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

SKILL_VERSION = "0.2.0"
SCHEMA_VERSION = "1.0"
TEMPLATE_VERSION = "0.2.0"

EXCLUDE_DIRS = {".git", "target", "build", "out", "dist", "node_modules", ".idea", ".venv", "__pycache__"}
EXCLUDE_PATTERNS = ["*.lock", "*.log", "*.min.js", "*.min.css", "*.class", "*.jar", "*.war"]


class PreflightError(RuntimeError):
    pass


def run(args: list[str], cwd: Path, check: bool = True) -> str:
    proc = subprocess.run(args, cwd=str(cwd), text=True, capture_output=True)
    if check and proc.returncode != 0:
        raise PreflightError(f"命令失败：{' '.join(args)}\n{proc.stderr.strip()}")
    return proc.stdout.strip()


def git(repo: Path, *args: str, check: bool = True) -> str:
    return run(["git", *args], repo, check=check)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(read_text(path))


def dump_json(path: Path, data: Any) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(read_text(path)) or {}


def read_skill_meta(skill_dir: Path) -> dict[str, Any]:
    """平台只要求 SKILL.md，元数据从 Markdown 的 YAML front matter 读取。"""
    text = read_text(skill_dir / "SKILL.md")
    if text.startswith("---"):
        end = text.find("\n---", 4)
        if end != -1:
            try:
                data = yaml.safe_load(text[4:end]) or {}
                if isinstance(data, dict):
                    return data
            except yaml.YAMLError:
                pass
    return {"name": skill_dir.name or "hx-impact-analysis", "version": SKILL_VERSION}


def is_excluded(path: str) -> bool:
    parts = Path(path).parts
    if any(part in EXCLUDE_DIRS for part in parts):
        return True
    return any(fnmatch.fnmatch(path, pattern) for pattern in EXCLUDE_PATTERNS)


def module_of(path: str) -> str:
    parts = Path(path).parts
    if len(parts) > 2 and parts[1] == "src":
        return parts[0]
    return parts[0] if len(parts) > 1 else "."


def preflight(repo: Path, base_ref: str, head_ref: str) -> dict[str, Any]:
    if not (repo / ".git").exists():
        raise PreflightError(f"{repo} 不是 git 仓库（缺少 .git）")
    git(repo, "rev-parse", "--is-inside-work-tree")
    shallow = git(repo, "rev-parse", "--is-shallow-repository") == "true"

    head = git(repo, "rev-parse", head_ref)
    base = git(repo, "rev-parse", base_ref, check=False)
    if not base:
        raise PreflightError(f"base_ref 不存在：{base_ref}")
    merge_base = git(repo, "merge-base", base, head, check=False)
    if not merge_base:
        raise PreflightError(f"{base_ref} 与 {head_ref} 没有共同祖先，无法比较")
    branch = git(repo, "rev-parse", "--abbrev-ref", head_ref, check=False)
    status = git(repo, "status", "--porcelain", check=False)
    return {
        "repo": str(repo),
        "base_ref": base_ref,
        "head_ref": head_ref,
        "base_sha": base,
        "head_sha": head,
        "merge_base": merge_base,
        "branch": branch,
        "is_shallow": shallow,
        "dirty": bool(status),
        "dirty_files": status.splitlines()[:50],
    }


def _parse_diff(diff_text: str) -> dict[str, dict[str, Any]]:
    files: dict[str, dict[str, Any]] = {}
    current: str | None = None
    new_line = 0
    for raw in diff_text.splitlines():
        if raw.startswith("diff --git "):
            current = None
            continue
        if raw.startswith("+++ b/"):
            current = raw[6:]
            files.setdefault(current, {"path": current, "added_lines": [], "removed_lines": []})
            continue
        if raw.startswith("@@ "):
            match = re.search(r"\+(\d+)(?:,(\d+))?", raw)
            new_line = int(match.group(1)) if match else 0
            continue
        if current is None:
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            files[current]["added_lines"].append(new_line)
            new_line += 1
        elif raw.startswith("-") and not raw.startswith("---"):
            files[current]["removed_lines"].append(new_line)
        else:
            new_line += 1
    return files


def collect_diff(repo: Path, info: dict[str, Any], context_path: Path | None = None) -> dict[str, Any]:
    base = info["merge_base"]
    head = info["head_sha"]
    commits = git(repo, "log", "--oneline", f"{base}..{head}", check=False).splitlines()
    name_status = git(repo, "diff", "--name-status", f"{base}..{head}", check=False).splitlines()
    diff_text = git(repo, "diff", "--unified=30", f"{base}..{head}", "--", ".", check=False)
    parsed = _parse_diff(diff_text)

    files: list[dict[str, Any]] = []
    for line in name_status:
        if not line.strip():
            continue
        cols = line.split("\t")
        if len(cols) < 2:
            continue
        status, path = cols[0], cols[-1]
        if is_excluded(path):
            continue
        added = parsed.get(path, {}).get("added_lines", [])
        head_text = git(repo, "show", f"{head}:{path}", check=False)
        base_text = git(repo, "show", f"{base}:{path}", check=False)
        if len(head_text) > 1_000_000 or len(base_text) > 1_000_000:
            continue
        files.append({
            "path": path,
            "status": status,
            "module": module_of(path),
            "added_lines": added,
            "removed_lines": parsed.get(path, {}).get("removed_lines", []),
            "head_text": head_text,
            "base_text": base_text,
        })

    context = {
        "meta": {
            **info,
            "commit_count": len(commits),
            "commits": commits,
            "changed_files": len(files),
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        },
        "files": files,
        "diff": diff_text,
    }
    if context_path:
        dump_json(context_path, context)
    return context


def iter_source_files(repo: Path, max_size: int = 1_000_000):
    suffixes = {".java", ".xml", ".yml", ".yaml", ".properties", ".sql"}
    for path in repo.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in suffixes:
            continue
        rel = path.relative_to(repo).as_posix()
        if is_excluded(rel):
            continue
        try:
            if path.stat().st_size > max_size:
                continue
            yield rel, read_text(path)
        except OSError:
            continue
