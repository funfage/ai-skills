#!/usr/bin/env python3
"""收集分支 diff、变更文件、新增行号。"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Iterable

from common import (
    DEFAULT_EXCLUDES,
    SkillError,
    is_excluded,
    language_for,
    merge_base,
    module_for,
    now_iso,
    run_git,
    write_json,
)

HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def _parse_name_status(text: str) -> dict[str, str]:
    statuses: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = parts[0]
        if status.startswith("R") or status.startswith("C"):
            if len(parts) >= 3:
                statuses[parts[2]] = status
        else:
            statuses[parts[1]] = status
    return statuses


def _parse_added_lines(patch: str) -> dict[str, dict[str, list[int]]]:
    """从 unified diff 中解析每个文件的新增/删除行号。"""
    result: dict[str, dict[str, list[int]]] = {}
    current: str | None = None
    new_line = 0
    old_line = 0

    for line in patch.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            if path == "/dev/null":
                current = None
            else:
                current = path
                result.setdefault(current, {"added": [], "deleted": []})
            continue

        match = HUNK_RE.match(line)
        if match:
            new_line = int(match.group(1))
            old_line = int(re.match(r"^@@ -(\d+)", line).group(1))  # type: ignore[union-attr]
            continue

        if current is None:
            continue

        if line.startswith("+") and not line.startswith("+++"):
            result[current]["added"].append(new_line)
            new_line += 1
        elif line.startswith("-") and not line.startswith("---"):
            result[current]["deleted"].append(old_line)
            old_line += 1
        elif line.startswith(" "):
            new_line += 1
            old_line += 1

    return result


def _diff_pathspec(excludes: Iterable[str]) -> list[str]:
    args = ["--", "."]
    for pattern in excludes:
        args.append(f":(exclude){pattern}")
    return args


def collect(
    repo: Path,
    base_ref: str,
    head_ref: str,
    out_dir: Path,
    excludes: list[str] | None = None,
) -> dict:
    repo = repo.expanduser().resolve()
    out_dir = out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    excludes = excludes or DEFAULT_EXCLUDES

    warnings: list[str] = []
    try:
        common = merge_base(repo, base_ref, head_ref)
    except SkillError as exc:
        common = base_ref
        warnings.append(f"merge-base 失败，降级为 {base_ref}..{head_ref} 比较：{exc}")
    pathspec = _diff_pathspec(excludes)

    name_status = run_git(
        repo,
        ["diff", "--name-status", "--find-renames", "--no-prefix", f"{common}...{head_ref}", *pathspec],
        check=False,
    )
    statuses = _parse_name_status(name_status)

    patch = run_git(
        repo,
        ["diff", "--unified=0", "--no-color", "--no-ext-diff", "--no-prefix", f"{common}...{head_ref}", *pathspec],
        check=False,
    )
    parsed = _parse_added_lines(patch)

    # 完整 patch 单独保存，供 AI 或人工复核
    full_patch = run_git(
        repo,
        ["diff", "--binary", "--unified=3", "--no-color", "--no-ext-diff", "--no-prefix", f"{common}...{head_ref}", *pathspec],
        check=False,
    )
    (out_dir / "diff.patch").write_text(full_patch + ("\n" if full_patch else ""), encoding="utf-8")

    files: list[dict] = []
    for path, status in sorted(statuses.items()):
        if is_excluded(path, excludes):
            continue
        if status.startswith("D"):
            continue
        lines = parsed.get(path, {"added": [], "deleted": []})
        files.append(
            {
                "path": path,
                "status": status,
                "language": language_for(path),
                "module": module_for(path),
                "added_lines": sorted(set(lines["added"])),
                "deleted_lines": sorted(set(lines["deleted"])),
            }
        )

    commits: list[dict[str, str]] = []
    log_text = run_git(repo, ["log", "--oneline", "--no-decorate", f"{base_ref}..{head_ref}"], check=False)
    for line in log_text.splitlines():
        if not line.strip():
            continue
        parts = line.split(" ", 1)
        commits.append({"hash": parts[0], "subject": parts[1] if len(parts) > 1 else ""})

    diff_stat = run_git(
        repo,
        ["diff", "--stat", f"{common}...{head_ref}", *pathspec],
        check=False,
    )

    context = {
        "repo": str(repo),
        "base_ref": base_ref,
        "head_ref": head_ref,
        "merge_base": common,
        "generated_at": now_iso(),
        "changed_files": len(files),
        "files": files,
        "commits": commits,
        "diff_stat": diff_stat,
        "excluded": excludes,
        "warnings": warnings,
    }
    write_json(out_dir / "change-context.json", context)
    return context


def collect_full(
    repo: Path,
    head_ref: str,
    head_commit: str,
    out_dir: Path,
    excludes: list[str] | None = None,
    extensions: list[str] | None = None,
    since_ref: str | None = None,
) -> dict:
    """收集当前分支全库文件清单，供全库扫描使用。"""
    repo = repo.expanduser().resolve()
    out_dir = out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    excludes = excludes or DEFAULT_EXCLUDES
    suffixes = {item.lower() for item in (extensions or [".java"])}

    listed = run_git(repo, ["ls-files", "-z"], check=False)
    paths = [item for item in listed.split("\0") if item]
    files: list[dict] = []
    for path in sorted(paths):
        if is_excluded(path, excludes):
            continue
        if Path(path).suffix.lower() not in suffixes:
            continue
        target = repo / path
        try:
            if not target.exists() or target.stat().st_size > 2 * 1024 * 1024:
                continue
        except OSError:
            continue
        files.append(
            {
                "path": path,
                "status": "M",
                "language": language_for(path),
                "module": module_for(path),
                "added_lines": [],
                "deleted_lines": [],
                "full_scan": True,
            }
        )

    changed_paths = None
    if since_ref:
        listed_changes = run_git(
            repo, ["diff", "--name-only", f"{since_ref}..{head_ref}"], check=False
        )
        changed_paths = [item for item in listed_changes.splitlines() if item.strip()]

    (out_dir / "diff.patch").write_text("", encoding="utf-8")
    context = {
        "repo": str(repo),
        "base_ref": "",
        "head_ref": head_ref,
        "head_commit": head_commit,
        "merge_base": head_commit,
        "generated_at": now_iso(),
        "scan_scope": "full",
        "incremental": bool(since_ref),
        "since_ref": since_ref or "",
        "changed_paths": changed_paths,
        "changed_files": len(files),
        "files": files,
        "commits": [],
        "diff_stat": f"全库扫描：{len(files)} 个文件",
        "excluded": excludes,
    }
    write_json(out_dir / "change-context.json", context)
    return context


def main() -> int:
    parser = argparse.ArgumentParser(description="收集 git diff 上下文")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--base", default="origin/master")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--out", default="review-output")
    args = parser.parse_args()

    try:
        context = collect(Path(args.repo), args.base, args.head, Path(args.out))
    except SkillError as exc:
        print(f"[ERROR] {exc}")
        return 2

    print(f"变更文件：{context['changed_files']}")
    print(f"提交数：{len(context['commits'])}")
    print(f"输出：{Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
