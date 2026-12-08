#!/usr/bin/env python3
"""hx-code-review 主入口：预检、收集 diff、规则检查、合并 AI 结果、渲染报告。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from common import (
    DEFAULT_EXCLUDES,
    SCHEMA_VERSION,
    SKILL_VERSION,
    TEMPLATE_VERSION,
    SkillError,
    build_checklist,
    clean_findings,
    compute_summary,
    default_uncovered,
    load_json,
    now_iso,
    read_skill_meta,
    resolve_introduced_by_blame,
    validate_report,
    write_json,
)
from collect_diff import collect
from preflight import preflight
from rule_engine import load_rules, scan

SKILL_DIR = Path(__file__).resolve().parent.parent


def _parse_formats(raw: str) -> list[str]:
    mapping = {"markdown": "md", "excel": "xlsx"}
    result: list[str] = []
    for item in raw.split(","):
        value = item.strip().lower()
        if not value:
            continue
        value = mapping.get(value, value)
        if value not in {"md", "xlsx", "html"}:
            raise SkillError(f"不支持的输出格式：{item}")
        if value not in result:
            result.append(value)
    return result or ["md", "xlsx", "html"]


def _load_ai_payload(path: str | None) -> tuple[list, list, list, list, str | None]:
    if not path:
        return [], [], [], [], None

    payload = load_json(Path(path).expanduser().resolve())
    if isinstance(payload, list):
        return payload, [], [], [], None
    if not isinstance(payload, dict):
        raise SkillError("ai-findings 必须是数组，或包含 findings 的对象")

    return (
        payload.get("findings", []),
        payload.get("impact", []) or [],
        payload.get("uncovered", []) or [],
        payload.get("checklist", []) or [],
        str(payload.get("notes")) if payload.get("notes") else None,
    )


def _impact_items(raw: list) -> list[dict]:
    result = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("type") or not item.get("object"):
            continue
        result.append(
            {
                "type": str(item["type"]),
                "object": str(item["object"]),
                "impact": str(item.get("impact") or ""),
                "confidence": str(item.get("confidence") or "medium"),
                "needs_confirm": bool(item.get("needs_confirm", True)),
            }
        )
    return result


def _uncovered_items(raw: list) -> list[dict]:
    result = []
    for item in raw:
        if isinstance(item, str):
            result.append({"item": item, "reason": "", "action": ""})
        elif isinstance(item, dict) and item.get("item"):
            result.append(
                {
                    "item": str(item["item"]),
                    "reason": str(item.get("reason") or ""),
                    "action": str(item.get("action") or ""),
                }
            )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="hx-code-review：基于分支 diff 的代码评审")
    parser.add_argument("--repo", default=".", help="代码仓库目录")
    parser.add_argument("--base", default=None, help="基线分支，默认 origin/master")
    parser.add_argument("--head", default="HEAD", help="当前分支或提交")
    parser.add_argument("--out", default="review-output", help="输出目录")
    parser.add_argument("--formats", default="md,xlsx,html", help="输出格式，逗号分隔")
    parser.add_argument("--ai-findings", default=None, help="AI 语义评审结果 JSON")
    parser.add_argument("--project-name", default=None, help="报告中的项目名")
    parser.add_argument("--strict", action="store_true", help="高危问题输出阻断结论")
    parser.add_argument("--exclude", action="append", default=[], help="额外排除路径")
    args = parser.parse_args()

    repo = Path(args.repo).expanduser().resolve()
    out_dir = Path(args.out).expanduser().resolve()
    formats = _parse_formats(args.formats)
    excludes = [*DEFAULT_EXCLUDES, *args.exclude]

    try:
        checks = preflight(repo, args.base, args.head)
        if not checks["ok"]:
            for error in checks["errors"]:
                print(f"[ERROR] {error}", file=sys.stderr)
            return 2

        skill_meta = read_skill_meta(SKILL_DIR)
        context = collect(repo, checks["base_ref"], checks["head_ref"], out_dir, excludes)

        automated, manual = load_rules(SKILL_DIR / "rules")
        rule_findings = scan(repo, context, SKILL_DIR / "rules")

        ai_raw, ai_impact_raw, ai_uncovered_raw, ai_checklist_raw, ai_note = _load_ai_payload(
            args.ai_findings
        )
        ai_findings, invalid_ai = clean_findings(ai_raw, "ai")

        findings = rule_findings + ai_findings
        from common import dedupe_findings

        findings = dedupe_findings(findings)
        history = resolve_introduced_by_blame(
            repo,
            checks["head_commit"] or checks["head_ref"],
            context["merge_base"],
            findings,
        )
        summary = compute_summary(findings, strict=args.strict)

        notes = list(checks["warnings"])
        if history["resolved"]:
            notes.append(
                "历史缺陷判定：按 git blame 定位行所属提交，"
                f"本次引入 {history['introduced']} 条，历史遗留 {history['historical']} 条"
            )
        if history["unresolved"]:
            notes.append(
                f"{history['unresolved']} 条问题无法定位引入提交，沿用评审结果中的标记"
            )
        if not args.ai_findings:
            notes.append("语义评审未执行：仅包含确定性规则结果")
        elif invalid_ai:
            notes.append(f"AI 结果中有 {len(invalid_ai)} 条缺少 file/line/issue/suggestion，已忽略")
        if ai_note:
            notes.append(ai_note)
        if not context["files"]:
            notes.append("本次没有可评审的业务文件变更")

        uncovered = default_uncovered() + _uncovered_items(ai_uncovered_raw)
        if invalid_ai:
            uncovered.append(
                {
                    "item": f"AI 结果格式无效：{len(invalid_ai)} 条",
                    "reason": "缺少 file/line/issue/suggestion 等必填字段",
                    "action": "检查 ai-findings.json，补齐证据后重跑",
                }
            )

        checklist = build_checklist(manual)
        for item in ai_checklist_raw:
            if isinstance(item, dict) and item.get("layer") and item.get("item"):
                checklist.append(
                    {
                        "layer": str(item["layer"]),
                        "item": str(item["item"]),
                        "result": str(item.get("result") or "待人工确认"),
                        "note": str(item.get("note") or ""),
                        "rule_id": str(item.get("rule_id") or ""),
                    }
                )

        report = {
            "schema_version": SCHEMA_VERSION,
            "meta": {
                "project": args.project_name or repo.name,
                "repo": str(repo),
                "base_ref": checks["base_ref"],
                "head_ref": checks["head_ref"],
                "merge_base": context["merge_base"],
                "commits": len(context["commits"]),
                "changed_files": context["changed_files"],
                "generated_at": now_iso(),
                "skill_version": str(skill_meta.get("version") or SKILL_VERSION),
                "template_version": str(skill_meta.get("template_version") or TEMPLATE_VERSION),
                "review_mode": "branch",
                "excluded": excludes,
                "tool": f"hx-code-review {SKILL_VERSION}",
                "notes": notes,
            },
            "summary": summary,
            "findings": findings,
            "impact": _impact_items(ai_impact_raw),
            "uncovered": uncovered,
            "checklist": checklist,
        }

        report_errors = validate_report(report)
        if report_errors:
            raise SkillError("报告校验失败：" + "；".join(report_errors[:5]))

        findings_path = out_dir / "findings.json"
        write_json(findings_path, report)

        rendered: list[str] = []
        render_errors: list[str] = []
        for fmt in formats:
            try:
                if fmt == "md":
                    from render_markdown import render as render_md

                    path = render_md(report, SKILL_DIR / "templates", out_dir / "review-report.md")
                elif fmt == "html":
                    from render_html import render as render_html

                    path = render_html(report, SKILL_DIR / "templates", out_dir / "review-report.html")
                elif fmt == "xlsx":
                    from render_excel import render as render_xlsx

                    path = render_xlsx(report, SKILL_DIR / "templates", out_dir / "review-findings.xlsx")
                else:
                    continue
                rendered.append(str(path))
            except ImportError as exc:
                render_errors.append(f"{fmt} 渲染缺少依赖：{exc}")
            except Exception as exc:  # 渲染失败不阻断 findings.json
                render_errors.append(f"{fmt} 渲染失败：{exc}")

        manifest = {
            "skill": "hx-code-review",
            "skill_version": SKILL_VERSION,
            "schema_version": SCHEMA_VERSION,
            "template_version": TEMPLATE_VERSION,
            "generated_at": now_iso(),
            "base_ref": checks["base_ref"],
            "head_ref": checks["head_ref"],
            "merge_base": context["merge_base"],
            "summary": summary,
            "outputs": [str(findings_path), *rendered, str(out_dir / "change-context.json"), str(out_dir / "diff.patch")],
            "render_errors": render_errors,
        }
        write_json(out_dir / "manifest.json", manifest)

        print(f"结论：{summary['conclusion']}")
        print(
            f"问题：{summary['total']} 条（高 {summary['high']} / 中 {summary['medium']} / 低 {summary['low']}）"
        )
        print(f"输出目录：{out_dir}")
        for path in manifest["outputs"]:
            print(f"  - {path}")
        for error in render_errors:
            print(f"[WARN] {error}", file=sys.stderr)

        return 0
    except SkillError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
