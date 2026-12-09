#!/usr/bin/env python3
"""评审前置检查：git、分支、merge-base、浅克隆、工作区状态。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from common import (
    SkillError,
    detect_default_base,
    git_ok,
    is_shallow,
    list_refs,
    merge_base,
    resolve_commit,
    working_tree_dirty,
)


def preflight(
    repo: Path,
    base_ref: str | None = None,
    head_ref: str = "HEAD",
    scope: str = "diff",
) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    full_scan = str(scope).lower() == "full"

    repo = repo.expanduser().resolve()
    if not repo.exists():
        raise SkillError(f"目录不存在：{repo}")

    if not git_ok(repo):
        raise SkillError(f"不是 git 仓库：{repo}")

    base = ""
    if not full_scan:
        base = base_ref or detect_default_base(repo)
        if not base:
            errors.append("无法识别默认基线分支，请显式指定 --base")
            base = "origin/master"

    base_commit = ""
    head_commit = ""
    common = ""
    if not full_scan:
        try:
            base_commit = resolve_commit(repo, base)
        except SkillError as exc:
            errors.append(str(exc))

    try:
        head_commit = resolve_commit(repo, head_ref)
    except SkillError as exc:
        errors.append(str(exc))

    if base_commit and head_commit and not full_scan:
        try:
            common = merge_base(repo, base, head_ref)
        except SkillError as exc:
            common = base
            warnings.append(f"merge-base 计算失败，降级为 {base}..{head_ref} 比较：{exc}")

    if is_shallow(repo):
        warnings.append("当前是浅克隆，merge-base 和提交历史可能不完整；建议 git fetch --unshallow")
    if working_tree_dirty(repo):
        warnings.append("工作区存在未提交修改；评审结果可能混入未提交内容")
    if base == "master":
        warnings.append("使用的是本地 master，建议优先使用 origin/master，避免基线过期")

    return {
        "ok": not errors,
        "repo": str(repo),
        "base_ref": base,
        "head_ref": head_ref,
        "base_commit": base_commit,
        "head_commit": head_commit,
        "merge_base": common,
        "shallow": is_shallow(repo),
        "dirty": working_tree_dirty(repo),
        "errors": errors,
        "warnings": warnings,
        "refs": list_refs(repo)[:50],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="hx-code-review 前置检查")
    parser.add_argument("--repo", default=".", help="代码仓库目录")
    parser.add_argument("--base", default=None, help="基线分支，默认 origin/master")
    parser.add_argument("--head", default="HEAD", help="当前分支或提交")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    try:
        result = preflight(Path(args.repo), args.base, args.head)
    except SkillError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"repo: {result['repo']}")
        print(f"base: {result['base_ref']} ({result['base_commit'][:12]})")
        print(f"head: {result['head_ref']} ({result['head_commit'][:12]})")
        print(f"merge-base: {result['merge_base'][:12]}")
        for warning in result["warnings"]:
            print(f"[WARN] {warning}")
        for error in result["errors"]:
            print(f"[ERROR] {error}")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
