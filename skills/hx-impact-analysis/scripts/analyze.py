"""hx-impact-analysis 入口：预检、收集 diff、提取变更、分析影响、输出报告。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from analyze_impact import analyze
from common import (
    SCHEMA_VERSION,
    SKILL_VERSION,
    TEMPLATE_VERSION,
    PreflightError,
    collect_diff,
    dump_json,
    load_yaml,
    preflight,
    write_text,
)
from extract_changes import extract_changes
from flow_compare import build_flow_report, render_ai_context
from render_html import render_html
from render_excel import render_excel, render_flow_excel
from render_markdown import render_markdown


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="分析 Java/Spring/MyBatis 变更的影响范围")
    parser.add_argument("--mode", choices=["diff", "flow-compare"], default="diff", help="分析模式")
    parser.add_argument("--flow", default="", help="flow-compare 模式的流程配置文件（flow.yaml）")
    parser.add_argument("--repo", default=".", help="项目根目录")
    parser.add_argument("--base", default="origin/master", help="基线分支/提交")
    parser.add_argument("--head", default="HEAD", help="当前分支/提交")
    parser.add_argument("--out", default="impact-output", help="输出目录")
    parser.add_argument("--project", default="", help="报告项目名")
    parser.add_argument("--max-refs", type=int, default=30, help="每个符号最多保留引用数")
    parser.add_argument("--detail", choices=["concise", "full"], default="concise", help="报告详细程度，默认精简")
    parser.add_argument("--formats", default="md,xlsx,html", help="输出格式，逗号分隔")
    return parser.parse_args()


def _parse_formats(value: str) -> set[str]:
    return {part.strip().lower() for part in value.split(",") if part.strip()}


def _resolve_flow_path(value: str, repo: Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    for candidate in (Path.cwd() / path, repo / path):
        if candidate.exists():
            return candidate.resolve()
    return (repo / path).resolve()


def run_flow_compare(args: argparse.Namespace, repo: Path, out_dir: Path) -> int:
    if not args.flow:
        print("flow-compare 模式需要 --flow 指定流程配置文件", file=sys.stderr)
        return 2
    flow_path = _resolve_flow_path(args.flow, repo)
    if not flow_path.exists():
        print(f"流程配置文件不存在：{flow_path}", file=sys.stderr)
        return 2
    try:
        flow_config = load_yaml(flow_path)
        report = build_flow_report(
            repo,
            flow_config,
            project_name=args.project,
            flow_file=str(flow_path),
            detail=args.detail,
        )
    except PreflightError as exc:
        print(f"预检失败：{exc}", file=sys.stderr)
        return 2

    dump_json(out_dir / "flow-compare.json", report)

    skill_dir = Path(__file__).resolve().parents[1]
    formats = _parse_formats(args.formats)
    outputs: list[str] = []
    if "md" in formats:
        render_markdown(
            report,
            skill_dir / "templates/markdown/flow-compare-report.md.j2",
            out_dir / "flow-compare-report.md",
        )
        outputs.append("flow-compare-report.md")
    if "html" in formats:
        render_html(
            report,
            skill_dir / "templates/html/flow-compare-report.html.j2",
            out_dir / "flow-compare-report.html",
            asset_dir=skill_dir / "templates/html/assets",
        )
        outputs.append("flow-compare-report.html")
        outputs.append("assets/mermaid.min.js")
    if "xlsx" in formats:
        render_flow_excel(
            report,
            out_dir / "flow-compare-findings.xlsx",
            skill_dir / "templates/excel/excel_style.yaml",
        )
        outputs.append("flow-compare-findings.xlsx")

    (out_dir / "flow-compare-ai-context.md").write_text(render_ai_context(report), encoding="utf-8")
    outputs.append("flow-compare-ai-context.md")

    manifest = {
        "skill": "hx-impact-analysis",
        "mode": "flow-compare",
        "skill_version": SKILL_VERSION,
        "schema_version": SCHEMA_VERSION,
        "template_version": TEMPLATE_VERSION,
        "project_name": report["meta"]["project_name"],
        "flow_file": str(flow_path),
        "detail": args.detail,
        "head_ref": report["meta"]["head_ref"],
        "head_sha": report["meta"]["head_sha"],
        "summary": report["summary"],
        "outputs": outputs,
    }
    dump_json(out_dir / "manifest.json", manifest)

    summary = report["summary"]
    print(json.dumps({
        "ok": True,
        "mode": "flow-compare",
        "out_dir": str(out_dir),
        "risk": summary["risk"],
        "key_differences": summary["key_differences"],
        "shared_risk": summary["shared_risk"],
        "issues": summary["issues"],
        "outputs": outputs,
    }, ensure_ascii=False))
    return 0



def main() -> int:
    args = parse_args()
    repo = Path(args.repo).resolve()
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = repo / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.mode == "flow-compare":
        return run_flow_compare(args, repo, out_dir)

    try:
        info = preflight(repo, args.base, args.head)
    except PreflightError as exc:
        print(f"预检失败：{exc}", file=sys.stderr)
        return 2

    info["project_name"] = args.project or repo.name
    context_path = out_dir / "change-context.json"
    context = collect_diff(repo, info, context_path)
    write_text(out_dir / "diff.patch", context.get("diff", ""))

    changes = extract_changes(context)
    report = analyze(context, changes, repo, max_refs=args.max_refs, detail=args.detail)
    report["meta"]["project_name"] = info["project_name"]
    report["meta"].update({
        "skill_version": SKILL_VERSION,
        "schema_version": SCHEMA_VERSION,
        "template_version": TEMPLATE_VERSION,
    })
    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    report["impacts"].sort(key=lambda item: (priority_order.get(item["priority"], 9), item["id"]))
    dump_json(out_dir / "impact.json", report)

    skill_dir = Path(__file__).resolve().parents[1]
    formats = {part.strip().lower() for part in args.formats.split(",") if part.strip()}
    outputs: list[str] = []
    if "md" in formats:
        render_markdown(report, skill_dir / "templates/markdown/impact-report.md.j2", out_dir / "impact-report.md")
        outputs.append("impact-report.md")
    if "html" in formats:
        render_html(report, skill_dir / "templates/html/impact-report.html.j2", out_dir / "impact-report.html")
        outputs.append("impact-report.html")
    if "xlsx" in formats:
        style_path = skill_dir / "templates/excel/excel_style.yaml"
        render_excel(report, out_dir / "impact-findings.xlsx", style_path)
        outputs.append("impact-findings.xlsx")

    manifest = {
        "skill": "hx-impact-analysis",
        "skill_version": SKILL_VERSION,
        "schema_version": SCHEMA_VERSION,
        "template_version": TEMPLATE_VERSION,
        "project_name": info["project_name"],
        "base_ref": info["base_ref"],
        "head_ref": info["head_ref"],
        "merge_base": info["merge_base"],
        "summary": report["summary"],
        "outputs": outputs,
    }
    dump_json(out_dir / "manifest.json", manifest)

    print(json.dumps({
        "ok": True,
        "out_dir": str(out_dir),
        "risk": report["summary"]["risk"],
        "impacts": report["summary"]["impacts"],
        "p0": report["summary"]["p0"],
        "outputs": outputs,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
