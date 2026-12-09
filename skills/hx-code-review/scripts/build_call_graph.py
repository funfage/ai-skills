#!/usr/bin/env python3
"""基于索引构建方法级调用图，支持查询调用方与被调方。"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from common import now_iso
from index_repo import build_index, load_index


def build_graph(index: dict[str, Any]) -> dict[str, Any]:
    nodes: dict[str, dict[str, Any]] = {}
    methods_by_name: dict[str, list[str]] = defaultdict(list)
    for path, entry in index.get("files", {}).items():
        for cls in entry.get("classes") or []:
            class_name = cls.get("name") or "Unknown"
            for method in cls.get("methods") or []:
                node_id = f"{class_name}#{method.get('name')}"
                nodes[node_id] = {
                    "id": node_id,
                    "file": path,
                    "line": method.get("line"),
                    "end_line": method.get("end_line"),
                }
                methods_by_name[str(method.get("name"))].append(node_id)

    edges = []
    unresolved = []
    for path, entry in index.get("files", {}).items():
        for cls in entry.get("classes") or []:
            class_name = cls.get("name") or "Unknown"
            for method in cls.get("methods") or []:
                caller = f"{class_name}#{method.get('name')}"
                for call in method.get("calls") or []:
                    callee = _resolve_call(call, class_name, nodes, methods_by_name)
                    if not callee:
                        if len(unresolved) < 500:
                            unresolved.append({"from": caller, "call": call, "file": path})
                        continue
                    edges.append({"from": caller, "to": callee, "file": path, "line": method.get("line")})

    callers: dict[str, list[str]] = defaultdict(list)
    callees: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        callers[edge["to"]].append(edge["from"])
        callees[edge["from"]].append(edge["to"])
    unique_edges = {
        (edge["from"], edge["to"]): edge for edge in edges
    }
    return {
        "generated_at": now_iso(),
        "nodes": list(nodes.values()),
        "edges": list(unique_edges.values()),
        "callers": {key: sorted(set(value)) for key, value in callers.items()},
        "callees": {key: sorted(set(value)) for key, value in callees.items()},
        "unresolved": unresolved,
        "stats": {
            "nodes": len(nodes),
            "edges": len(unique_edges),
            "unresolved": len(unresolved),
        },
    }


def _resolve_call(
    call: str,
    caller_class: str,
    nodes: dict[str, dict[str, Any]],
    methods_by_name: dict[str, list[str]],
) -> str | None:
    if "." not in call:
        return None
    owner, name = call.rsplit(".", 1)
    direct = f"{owner}#{name}"
    if direct in nodes:
        return direct
    same_class = f"{caller_class}#{name}"
    if owner in {caller_class, "this", "super"} and same_class in nodes:
        return same_class
    candidates = methods_by_name.get(name) or []
    if len(candidates) == 1:
        return candidates[0]
    return None


def _query(graph: dict[str, Any], symbol: str, depth: int) -> dict[str, Any]:
    callers = graph.get("callers", {})
    callees = graph.get("callees", {})
    def walk(adjacent: dict[str, list[str]], start: str) -> list[dict[str, Any]]:
        seen = {start}
        queue = deque([(start, 0)])
        result = []
        while queue:
            current, level = queue.popleft()
            if level >= depth:
                continue
            for item in adjacent.get(current, []):
                if item in seen:
                    continue
                seen.add(item)
                result.append({"id": item, "depth": level + 1})
                queue.append((item, level + 1))
        return result
    return {
        "symbol": symbol,
        "callers": walk(callers, symbol),
        "callees": walk(callees, symbol),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="构建或查询方法调用图")
    parser.add_argument("--repo", default=".", help="仓库目录")
    parser.add_argument("--index", default=None, help="索引路径")
    parser.add_argument("--out", default=None, help="调用图输出路径")
    parser.add_argument("--head", default="HEAD", help="当前分支或提交")
    parser.add_argument("--since", default=None, help="增量索引基线")
    parser.add_argument("--symbol", default=None, help="查询 Class#method")
    parser.add_argument("--depth", type=int, default=2, help="查询深度")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出查询结果")
    args = parser.parse_args()

    repo = Path(args.repo).expanduser().resolve()
    index_path = Path(args.index).expanduser() if args.index else repo / ".hx-review-cache" / "index.json"
    index = load_index(index_path)
    if not index:
        index = build_index(repo, head=args.head, since=args.since)
    graph = build_graph(index)

    if args.symbol:
        result = _query(graph, args.symbol, args.depth)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else _format_query(result))
        return 0

    out = Path(args.out).expanduser() if args.out else repo / ".hx-review-cache" / "call-graph.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    stats = graph["stats"]
    print(f"调用图完成：{out}")
    print(f"节点 {stats['nodes']} / 边 {stats['edges']} / 未解析 {stats['unresolved']}")
    return 0


def _format_query(result: dict[str, Any]) -> str:
    lines = [f"符号：{result['symbol']}"]
    for title, key in (("调用方", "callers"), ("被调方", "callees")):
        lines.append(f"{title}：")
        if not result[key]:
            lines.append("  （无）")
        for item in result[key]:
            lines.append(f"  {'  ' * (item['depth'] - 1)}{item['id']} (depth={item['depth']})")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
