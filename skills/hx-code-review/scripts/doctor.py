#!/usr/bin/env python3
"""环境自检：在正式评审前发现依赖、git、磁盘和权限问题。"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from pathlib import Path

from common import run_command, run_git


def _check_python() -> tuple[bool, str]:
    version = sys.version_info
    ok = version >= (3, 10)
    return ok, f"Python {version.major}.{version.minor}.{version.micro}"


def _check_imports() -> tuple[list[str], list[str]]:
    required = {"yaml": "PyYAML"}
    optional = {"jinja2": "Jinja2", "openpyxl": "openpyxl"}
    errors = []
    warnings = []
    for module, package in required.items():
        if importlib.util.find_spec(module) is None:
            errors.append(f"缺少依赖 {package}，请先安装 requirements.txt")
    for module, package in optional.items():
        if importlib.util.find_spec(module) is None:
            warnings.append(f"未安装 {package}，对应格式将自动跳过")
    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="hx-code-review 环境自检")
    parser.add_argument("--repo", default=".", help="代码仓库目录")
    parser.add_argument("--base", default=None, help="基线分支")
    parser.add_argument("--head", default="HEAD", help="当前分支或提交")
    parser.add_argument("--out", default="review-output", help="输出目录")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出")
    args = parser.parse_args()

    repo = Path(args.repo).expanduser().resolve()
    out_dir = Path(args.out).expanduser().resolve()
    errors: list[str] = []
    warnings: list[str] = []
    checks: list[dict[str, str]] = []

    def add(name: str, ok: bool, detail: str, level: str = "error") -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})
        if not ok:
            (errors if level == "error" else warnings).append(detail)

    ok, detail = _check_python()
    add("python", ok, detail)

    import_errors, import_warnings = _check_imports()
    for item in import_errors:
        errors.append(item)
    for item in import_warnings:
        warnings.append(item)
    checks.append({"name": "dependencies", "ok": not import_errors, "detail": f"{len(import_errors)} 个缺失"})

    add("repo", repo.exists(), f"仓库目录：{repo}")
    git_version = run_command(["git", "--version"], timeout=10, retries=0)
    add("git", bool(git_version.get("ok")), str(git_version.get("stdout") or git_version.get("error")))

    if repo.exists() and git_version.get("ok"):
        inside = run_git(repo, ["rev-parse", "--is-inside-work-tree"], check=False)
        add("git_repo", inside == "true", f"git 仓库：{inside or '否'}")

        if inside == "true":
            head = run_git(repo, ["rev-parse", args.head], check=False)
            add("head", bool(head), f"head：{args.head} -> {head or '无法解析'}")

            if args.base:
                base = run_git(repo, ["rev-parse", args.base], check=False)
                add("base", bool(base), f"base：{args.base} -> {base or '无法解析'}")

            shallow = run_git(repo, ["rev-parse", "--is-shallow-repository"], check=False)
            if shallow == "true":
                warnings.append("当前是浅克隆，merge-base 和 blame 可能不完整；建议 git fetch --unshallow")
                checks.append({"name": "shallow", "ok": True, "detail": "浅克隆"})

            dirty = run_git(repo, ["status", "--porcelain"], check=False)
            if dirty:
                warnings.append("工作区存在未提交修改，评审会混入未提交内容")
                checks.append({"name": "worktree", "ok": True, "detail": "存在未提交修改"})

            cache_dir = repo / ".hx-review-cache"
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                probe = cache_dir / ".write-test"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink()
                add("cache", True, f"缓存目录可写：{cache_dir}")
            except OSError as exc:
                add("cache", False, f"缓存目录不可写：{exc}", level="warning")

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        probe = out_dir / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        add("output", True, f"输出目录可写：{out_dir}")
    except OSError as exc:
        add("output", False, f"输出目录不可写：{exc}")

    try:
        usage = shutil.disk_usage(out_dir if out_dir.exists() else repo)
        free_mb = usage.free // (1024 * 1024)
        add("disk", free_mb >= 100, f"剩余磁盘：{free_mb} MB", level="warning")
    except OSError as exc:
        warnings.append(f"无法读取磁盘空间：{exc}")

    java = run_command(["java", "-version"], timeout=10, retries=0)
    java_text = (java.get("stderr") or java.get("stdout") or "").splitlines()
    if java.get("ok") and java_text:
        checks.append({"name": "java", "ok": True, "detail": java_text[0]})
    else:
        warnings.append("未检测到 java，判题/依赖编译相关分析可能不可用")

    result = {
        "ok": not errors,
        "repo": str(repo),
        "out": str(out_dir),
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"环境自检：{'通过' if result['ok'] else '失败'}")
        for item in checks:
            mark = "OK" if item["ok"] else "FAIL"
            print(f"[{mark}] {item['name']}: {item['detail']}")
        for item in warnings:
            print(f"[WARN] {item}")
        for item in errors:
            print(f"[ERROR] {item}")
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
