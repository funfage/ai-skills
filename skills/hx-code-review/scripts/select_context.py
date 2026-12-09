#!/usr/bin/env python3
"""按风险和变更选择文件，生成受 token 预算约束的评审上下文包。"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from build_call_graph import build_graph
from common import now_iso, run_git
from index_repo import build_index, load_index

ROLE_SCORE = {
    "controller": 50,
    "job": 30,
    "service": 35,
    "repository": 22,
    "client": 20,
    "config": 18,
    "sql": 18,
    "other": 5,
    "data": 0,
    "util": -10,
    "test": -20,
}
RISK_WORDS = re.compile(
    r"auth|login|token|pay|account|judge|risk|security|permission|transfer|settle|card",
    re.I,
)


def _changed_paths(repo: Path, base: str | None, head: str, since: str | None) -> set[str] | None:
    if since:
        listed = run_git(repo, ["diff", "--name-only", f"{since}..{head}"], check=False)
    elif base:
        listed = run_git(repo, ["diff", "--name-only", f"{base}...{head}"], check=False)
    else:
        return None
    return {item.strip() for item in listed.splitlines() if item.strip()}


def _score(path: str, entry: dict[str, Any], changed: bool, findings: dict[str, int]) -> int:
    score = ROLE_SCORE.get(entry.get("role", "other"), 5)
    if changed:
        score += 40
    if entry.get("endpoints"):
        score += 10
    if RISK_WORDS.search(path):
        score += 15
    score += min(findings.get(path, 0) * 4, 20)
    if entry.get("role") in {"data", "util", "test"} and not changed:
        score -= 15
    return score


def _outline(entry: dict[str, Any], limit: int = 60) -> str:
    lines = []
    for cls in (entry.get("classes") or [])[:20]:
        lines.append(f"class {cls.get('name')}")
        for method in (cls.get("methods") or [])[:limit]:
            lines.append(f"  {method.get('name')}() L{method.get('line')}-{method.get('end_line')}")
    for endpoint in (entry.get("endpoints") or [])[:30]:
        lines.append(
            f"endpoint {endpoint.get('http_method')} {endpoint.get('path')} "
            f"-> {endpoint.get('controller')}#{endpoint.get('method')} L{endpoint.get('line')}"
        )
    return "\n".join(lines)


def _diff_text(repo: Path, path: str, base: str | None, head: str, since: str | None) -> str:
    if since:
        spec = f"{since}..{head}"
    elif base:
        spec = f"{base}...{head}"
    else:
        return ""
    return run_git(repo, ["diff", "-U8", spec, "--", path], check=False)


def _snippet(repo: Path, entry: dict[str, Any], limit: int) -> str:
    target = repo / entry["path"]
    try:
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    start = 1
    for cls in entry.get("classes") or []:
        for method in cls.get("methods") or []:
            start = max(1, int(method.get("line") or 1) - 3)
            break
        break
    selected = lines[start - 1 : start - 1 + limit]
    return "\n".join(f"{start + index:>5}  {line}" for index, line in enumerate(selected))


def _related(graph: dict[str, Any], entry: dict[str, Any], limit: int = 12) -> dict[str, list[str]]:
    callers = graph.get("callers", {})
    callees = graph.get("callees", {})
    related = {"callers": [], "callees": []}
    for cls in entry.get("classes") or []:
        for method in cls.get("methods") or []:
            node = f"{cls.get('name')}#{method.get('name')}"
            related["callers"].extend(callers.get(node, []))
            related["callees"].extend(callees.get(node, []))
    for key in related:
        related[key] = sorted(set(related[key]))[:limit]
    return related


def main() -> int:
    parser = argparse.ArgumentParser(description="生成受预算约束的评审上下文包")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--index", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--base", default=None)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--since", default=None)
    parser.add_argument("--call-graph", default=None)
    parser.add_argument("--findings", default=None, help="findings.json，用于提升问题文件优先级")
    parser.add_argument("--max-files", type=int, default=80)
    parser.add_argument("--max-chars", type=int, default=120000)
    parser.add_argument("--per-file-chars", type=int, default=6000)
    args = parser.parse_args()

    repo = Path(args.repo).expanduser().resolve()
    index_path = Path(args.index).expanduser() if args.index else repo / ".hx-review-cache" / "index.json"
    index = load_index(index_path) or build_index(repo, head=args.head)
    graph = None
    if args.call_graph:
        graph = json.loads(Path(args.call_graph).expanduser().read_text(encoding="utf-8"))
    else:
        graph = build_graph(index)

    findings: dict[str, int] = {}
    if args.findings:
        data = json.loads(Path(args.findings).expanduser().read_text(encoding="utf-8"))
        for item in data.get("findings") or data:
            findings[item.get("file", "")] = findings.get(item.get("file", ""), 0) + 1

    changed = _changed_paths(repo, args.base, args.head, args.since)
    candidates = []
    for path, entry in index.get("files", {}).items():
        is_changed = changed is None or path in changed
        if changed is not None and not is_changed:
            continue
        candidates.append((_score(path, entry, is_changed, findings), path, entry, is_changed))
    candidates.sort(key=lambda item: (-item[0], item[1]))

    selected = []
    used = 0
    for score, path, entry, is_changed in candidates[: args.max_files]:
        if used >= args.max_chars:
            break
        remaining = args.max_chars - used
        budget = min(args.per_file_chars, remaining)
        diff = _diff_text(repo, path, args.base, args.head, args.since) if is_changed else ""
        snippet = "" if len(diff) >= budget else _snippet(repo, entry, max(20, budget // 80))
        content = diff or snippet
        content = content[:budget]
        if not content:
            continue
        item = {
            "path": path,
            "role": entry.get("role"),
            "score": score,
            "changed": is_changed,
            "hash": entry.get("hash"),
            "outline": _outline(entry),
            "diff": diff[:budget],
            "snippet": snippet if snippet and snippet not in content else "",
            "content": content,
            "related": _related(graph, entry),
        }
        selected.append(item)
        used += len(content)

    out = Path(args.out).expanduser() if args.out else repo / ".hx-review-cache" / "context-pack.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    pack = {
        "generated_at": now_iso(),
        "repo": str(repo),
        "head": args.head,
        "base": args.base or "",
        "since": args.since or "",
        "max_chars": args.max_chars,
        "used_chars": used,
        "files": selected,
        "skipped": len(candidates) - len(selected),
    }
    out.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path = out.with_suffix(".md")
    md_path.write_text(_render_markdown(pack), encoding="utf-8")
    print(f"上下文包：{out}")
    print(f"选中文件 {len(selected)} / 候选 {len(candidates)} / 字符 {used} / 预算 {args.max_chars}")
    print(f"可读版：{md_path}")
    return 0


def _render_markdown(pack: dict[str, Any]) -> str:
    lines = [
        f"# 评审上下文包",
        "",
        f"- 仓库：{pack['repo']}",
        f"- head：{pack['head']}",
        f"- 使用字符：{pack['used_chars']} / {pack['max_chars']}",
        f"- 文件数：{len(pack['files'])}",
        "",
    ]
    for item in pack["files"]:
        lines.extend(
            [
                f"## {item['path']}",
                f"- 角色：{item['role']}，评分：{item['score']}，变更：{item['changed']}",
                "### 结构",
                "```text",
                item["outline"] or "（无）",
                "```",
            ]
        )
        if item.get("related", {}).get("callers") or item.get("related", {}).get("callees"):
            lines.extend(
                [
                    "### 调用关系",
                    f"- 调用方：{', '.join(item['related'].get('callers') or []) or '无'}",
                    f"- 被调方：{', '.join(item['related'].get('callees') or []) or '无'}",
                ]
            )
        lines.extend(["### 代码", "```java", item["content"], "```", ""])
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
