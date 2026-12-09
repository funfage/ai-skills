#!/usr/bin/env python3
"""AI 评审分批编排：生成批次、合并结果、断点续跑与结果缓存。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from common import now_iso

AI_CACHE_VERSION = 1


def _load(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _cache_key(item: dict[str, Any]) -> str:
    return f"{item.get('hash') or ''}:v{AI_CACHE_VERSION}"


def plan(args: argparse.Namespace) -> int:
    pack = _load(Path(args.context_pack), {})
    files = pack.get("files") or []
    out = Path(args.out)
    manifest_path = out / "manifest.json"
    previous = _load(manifest_path, {})
    cache = _load(Path(args.cache), {}) if args.cache else {}
    cached_files = cache.get("files") or {}

    cached_findings = []
    pending = []
    for item in files:
        hit = cached_files.get(_cache_key(item))
        if hit is not None:
            for finding in hit:
                finding.setdefault("file", item["path"])
                cached_findings.append(finding)
            continue
        pending.append(item)

    batches = []
    current = []
    current_chars = 0

    def flush() -> None:
        nonlocal current, current_chars
        if not current:
            return
        index = len(batches) + 1
        batch_id = f"batch-{index:03d}"
        batches.append(
            {
                "id": batch_id,
                "files": current,
                "chars": current_chars,
                "output": f"ai-results/{batch_id}.json",
            }
        )
        current = []
        current_chars = 0

    for item in pending:
        content_chars = len(item.get("content") or "")
        if current and (
            len(current) >= args.batch_size
            or current_chars + content_chars > args.max_batch_chars
        ):
            flush()
        current.append(item)
        current_chars += content_chars
    flush()

    done = set(previous.get("checkpoint", {}).get("done") or [])
    for batch in batches:
        _write(out / f"{batch['id']}.json", batch)
    _write(
        manifest_path,
        {
            "generated_at": now_iso(),
            "context_pack": str(Path(args.context_pack).resolve()),
            "batch_size": args.batch_size,
            "max_batch_chars": args.max_batch_chars,
            "batches": [
                {
                    "id": item["id"],
                    "count": len(item["files"]),
                    "chars": item["chars"],
                    "files": [entry["path"] for entry in item["files"]],
                    "done": item["id"] in done,
                }
                for item in batches
            ],
            "cached_findings": len(cached_findings),
            "checkpoint": {"done": sorted(done)},
        },
    )
    _write(out / "cached-findings.json", {"findings": cached_findings})
    print(f"批次完成：{out}")
    print(
        f"待评审 {len(pending)} 个文件 -> {len(batches)} 批；"
        f"缓存命中 {len(files) - len(pending)} 个文件，{len(cached_findings)} 条历史问题"
    )
    return 0


def merge(args: argparse.Namespace) -> int:
    batches_dir = Path(args.batches)
    manifest = _load(batches_dir / "manifest.json", {})
    batch_files = {
        item["id"]: batch
        for item in manifest.get("batches", [])
        if (batch := _load(batches_dir / f"{item['id']}.json", None))
    }
    ai_dir = Path(args.ai_dir)

    file_hashes: dict[str, str] = {}
    batch_for_file: dict[str, str] = {}
    for batch_id, batch in batch_files.items():
        for item in batch.get("files") or []:
            file_hashes[item["path"]] = item.get("hash") or ""
            batch_for_file[item["path"]] = batch_id

    cached_payload = _load(batches_dir / "cached-findings.json", {})
    findings = [dict(item) for item in cached_payload.get("findings") or [] if isinstance(item, dict)]
    covered: dict[str, list[dict[str, Any]]] = {}
    # 只有生成了结果的批次才写入缓存，避免未评审文件被误判为“无问题”。
    available_batches = {path.stem for path in ai_dir.glob("*.json")}
    for path in sorted(ai_dir.glob("*.json")):
        data = _load(path, [])
        if isinstance(data, dict):
            data = data.get("findings") or []
        if not isinstance(data, list):
            continue
        for item in data:
            if not isinstance(item, dict):
                continue
            finding = dict(item)
            finding.setdefault("file", "")
            if not finding["file"] and len(batch_files) == 1:
                only = next(iter(batch_files.values()))
                if len(only.get("files") or []) == 1:
                    finding["file"] = only["files"][0]["path"]
            if not finding["file"]:
                continue
            findings.append(finding)
            covered.setdefault(finding["file"], []).append(finding)

    unique = {}
    for item in findings:
        key = (
            item.get("file"),
            item.get("line"),
            item.get("rule_id") or item.get("id") or "",
            item.get("issue") or item.get("title") or "",
        )
        unique[key] = item
    merged = list(unique.values())

    cache = _load(Path(args.cache), {"version": AI_CACHE_VERSION, "files": {}}) if args.cache else None
    if cache is not None:
        entries = cache.get("files") or {}
        for path, file_hash in file_hashes.items():
            if batch_for_file.get(path) not in available_batches:
                continue
            entries[f"{file_hash}:v{AI_CACHE_VERSION}"] = covered.get(path, [])
        cache.update({"version": AI_CACHE_VERSION, "files": entries, "updated_at": now_iso()})
        _write(Path(args.cache), cache)

    out = Path(args.out)
    _write(
        out,
        {
            "findings": merged,
            "meta": {
                "generated_at": now_iso(),
                "batches": len(batch_files),
                "files": len(file_hashes),
                "findings": len(merged),
            },
        },
    )
    print(f"合并完成：{out}")
    print(f"批次 {len(batch_files)} / 文件 {len(file_hashes)} / 问题 {len(merged)}")
    return 0


def mark(args: argparse.Namespace) -> int:
    manifest_path = Path(args.batches) / "manifest.json"
    manifest = _load(manifest_path, {})
    checkpoint = manifest.setdefault("checkpoint", {"done": []})
    done = set(checkpoint.get("done") or [])
    if args.status == "done":
        done.add(args.batch)
    else:
        done.discard(args.batch)
    checkpoint["done"] = sorted(done)
    _write(manifest_path, manifest)
    print(f"{args.batch} -> {args.status}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AI 评审分批编排")
    sub = parser.add_subparsers(dest="command", required=True)

    plan_parser = sub.add_parser("plan", help="按上下文包生成批次")
    plan_parser.add_argument("--context-pack", required=True)
    plan_parser.add_argument("--out", required=True)
    plan_parser.add_argument("--batch-size", type=int, default=10)
    plan_parser.add_argument("--max-batch-chars", type=int, default=40000)
    plan_parser.add_argument("--cache", default=None, help="AI 结果缓存 JSON")
    plan_parser.set_defaults(func=plan)

    merge_parser = sub.add_parser("merge", help="合并各批次 AI 结果")
    merge_parser.add_argument("--batches", required=True)
    merge_parser.add_argument("--ai-dir", required=True)
    merge_parser.add_argument("--out", required=True)
    merge_parser.add_argument("--cache", default=None)
    merge_parser.set_defaults(func=merge)

    mark_parser = sub.add_parser("mark", help="标记批次完成状态")
    mark_parser.add_argument("--batches", required=True)
    mark_parser.add_argument("--batch", required=True)
    mark_parser.add_argument("--status", choices=["done", "pending"], default="done")
    mark_parser.set_defaults(func=mark)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
