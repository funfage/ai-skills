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
    preflight,
    write_text,
)
from extract_changes import extract_changes
from render_html import render_html
from render_excel import render_excel
from render_markdown import render_markdown


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="分析 Java/Spring/MyBatis 变更的影响范围")
    parser.add_argument("--repo", default=".", help="项目根目录")
    parser.add_argument("--base", default="origin/master", help="基线分支/提交")
    parser.add_argument("--head", default="HEAD", help="当前分支/提交")
    parser.add_argument("--out", default="impact-output", help="输出目录")
    parser.add_argument("--project", default="", help="报告项目名")
    parser.add_argument("--max-refs", type=int, default=30, help="每个符号最多保留引用数")
    parser.add_argument("--formats", default="md,xlsx,html", help="输出格式，逗号分隔")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    repo = Path(args.repo).resolve()
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = repo / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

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
    report = analyze(context, changes, repo, max_refs=args.max_refs)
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
