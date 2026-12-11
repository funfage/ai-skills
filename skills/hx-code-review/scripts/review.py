#!/usr/bin/env python3
"""hx-code-review 主入口：预检、收集 diff、规则检查、合并 AI 结果、渲染报告。"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

from common import (
    DEFAULT_EXCLUDES,
    SCHEMA_VERSION,
    SKILL_VERSION,
    TEMPLATE_VERSION,
    SkillError,
    apply_ai_verdicts,
    build_change_summary,
    build_checklist,
    clean_findings,
    compute_summary,
    default_uncovered,
    load_json,
    normalize_change_summary,
    now_iso,
    read_skill_meta,
    reid,
    resolve_introduced_by_blame,
    split_by_focus,
    validate_report,
    write_json,
)
from cache import FileCache
from collect_diff import collect, collect_full
from preflight import preflight
from rule_engine import load_rules, parse_java_methods, rules_cache_key, scan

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


def _load_ai_payload(path: str | None) -> tuple[list, list, list, list, Any, str | None]:
    if not path:
        return [], [], [], [], None, None

    payload = load_json(Path(path).expanduser().resolve())
    if isinstance(payload, list):
        return payload, [], [], [], None, None
    if not isinstance(payload, dict):
        raise SkillError("ai-findings 必须是数组，或包含 findings 的对象")

    return (
        payload.get("findings", []),
        payload.get("impact", []) or [],
        payload.get("uncovered", []) or [],
        payload.get("checklist", []) or [],
        payload.get("changes"),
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


def _anchor_method_findings(
    repo: Path,
    findings: list[dict[str, Any]],
    context: dict[str, Any],
) -> None:
    """方法级问题锚在未变更的签名行时，改用方法内第一个新增行做 blame。"""
    added_by_file: dict[str, set[int]] = {}
    for entry in context.get("files") or []:
        added = {int(line) for line in entry.get("added_lines") or []}
        if added:
            added_by_file[str(entry.get("path"))] = added

    methods_by_file: dict[str, list[dict[str, Any]]] = {}
    for path in added_by_file:
        if not path.endswith(".java"):
            continue
        try:
            source = (repo / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        methods_by_file[path] = parse_java_methods(source.splitlines())

    for item in findings:
        path = str(item.get("file") or "")
        added = added_by_file.get(path)
        methods = methods_by_file.get(path)
        line = int(item.get("line") or 0)
        if not added or not methods or line in added:
            continue
        for method in methods:
            start = int(method.get("start_line") or 0)
            end = int(method.get("end_line") or 0)
            decl = int(method.get("decl_line") or start)
            # 只有方法签名/注解行才锚定到方法内首个新增行；方法体里的未变更行仍按历史处理
            if not start <= line <= decl:
                continue
            inside = [candidate for candidate in added if start <= candidate <= end]
            if inside:
                item["blame_line"] = min(inside)
            break


def main() -> int:
    parser = argparse.ArgumentParser(description="hx-code-review：基于分支 diff 的代码评审")
    parser.add_argument("--repo", default=".", help="代码仓库目录")
    parser.add_argument("--base", default=None, help="基线分支，默认 origin/master")
    parser.add_argument("--head", default="HEAD", help="当前分支或提交")
    parser.add_argument(
        "--scope",
        choices=["diff", "full"],
        default="diff",
        help="扫描范围：diff=仅本次变更；full=当前分支全库",
    )
    parser.add_argument("--out", default="review-output", help="输出目录")
    parser.add_argument("--formats", default="md,xlsx,html", help="输出格式，逗号分隔")
    parser.add_argument("--ai-findings", default=None, help="AI 语义评审结果 JSON")
    parser.add_argument("--project-name", default=None, help="报告中的项目名")
    parser.add_argument("--strict", action="store_true", help="高危问题输出阻断结论")
    parser.add_argument("--since", default=None, help="全库增量基线：只重扫该提交之后的文件")
    parser.add_argument("--keep-going", action="store_true", help="单文件/单阶段失败时继续")
    parser.add_argument("--fail-fast", action="store_true", help="遇到错误立即终止")
    parser.add_argument("--exclude", action="append", default=[], help="额外排除路径")
    parser.add_argument(
        "--rules-profile",
        choices=["ai-first", "strict", "off"],
        default="ai-first",
        help="规则档位：ai-first=只跑确定性规则（默认）；strict=全部规则；off=只做 AI 语义评审",
    )
    parser.add_argument("--enable-rules", default="", help="强制启用的规则 ID，逗号分隔")
    parser.add_argument("--disable-rules", default="", help="强制关闭的规则 ID，逗号分隔")
    args = parser.parse_args()

    repo = Path(args.repo).expanduser().resolve()
    out_dir = Path(args.out).expanduser().resolve()
    formats = _parse_formats(args.formats)
    excludes = [*DEFAULT_EXCLUDES, *args.exclude]
    enable_rules = [item.strip() for item in args.enable_rules.split(",") if item.strip()]
    disable_rules = [item.strip() for item in args.disable_rules.split(",") if item.strip()]

    if args.since and args.scope != "full":
        print("[ERROR] --since 只能与 --scope full 一起使用", file=sys.stderr)
        return 2

    started = time.perf_counter()
    last_phase = started
    timings: dict[str, float] = {}

    def mark(name: str) -> None:
        nonlocal last_phase
        current = time.perf_counter()
        timings[name] = round(current - last_phase, 3)
        last_phase = current

    try:
        checks = preflight(repo, args.base, args.head, args.scope)
        if not checks["ok"]:
            for error in checks["errors"]:
                print(f"[ERROR] {error}", file=sys.stderr)
            return 2
        mark("preflight")

        skill_meta = read_skill_meta(SKILL_DIR)
        automated, manual = load_rules(
            SKILL_DIR / "rules", args.rules_profile, enable_rules, disable_rules
        )
        if args.scope == "full":
            extensions = sorted(
                {
                    str(ext).lower()
                    for rule in automated
                    for ext in (rule.get("applies_to") or [".java"])
                }
            )
            if not extensions:
                # off 档位没有规则可提供扩展名，全库收集仍需覆盖源码与配置
                extensions = [".java", ".xml", ".yml", ".yaml", ".properties"]
            context = collect_full(
                repo,
                checks["head_ref"],
                checks["head_commit"] or checks["head_ref"],
                out_dir,
                excludes,
                extensions,
                args.since,
            )
        else:
            context = collect(repo, checks["base_ref"], checks["head_ref"], out_dir, excludes)
        mark("collect")

        code_stats = {
            "files": 0,
            "java_files": 0,
            "classes": 0,
            "sql_files": 0,
            "sql_statements": 0,
            "config_files": 0,
            "lines": 0,
        }
        scan_errors: list[dict[str, str]] = []
        rules_dir = SKILL_DIR / "rules"
        cache = FileCache(repo) if args.scope == "full" else None
        changed_paths = context.get("changed_paths")
        try:
            rule_findings = scan(
                repo,
                context,
                rules_dir,
                scope=args.scope,
                stats_out=code_stats,
                errors_out=scan_errors,
                cache=cache,
                rules_hash=rules_cache_key(
                    rules_dir, args.rules_profile, enable_rules, disable_rules
                )
                if cache
                else "",
                incremental_paths=set(changed_paths) if changed_paths is not None else None,
                profile=args.rules_profile,
                enable_rules=enable_rules,
                disable_rules=disable_rules,
            )
        except Exception as exc:
            if args.fail_fast:
                raise
            scan_errors.append({"file": "*", "error": f"规则扫描失败：{exc}"})
            rule_findings = []
        mark("rules")
        suppressed = 0
        if args.scope == "diff":
            pending = [item for item in rule_findings if item.get("needs_context")]
            suppressed = len(pending)
            rule_findings = [item for item in rule_findings if not item.get("needs_context")]

        # 启发式规则（hint）命中只作排查线索，放附录，不计入问题总数
        rule_hints = [item for item in rule_findings if item.get("rule_mode") == "hint"]
        rule_findings = [item for item in rule_findings if item.get("rule_mode") != "hint"]
        for index, item in enumerate(rule_hints, start=1):
            item["id"] = f"H-{index:02d}"

        ai_raw, ai_impact_raw, ai_uncovered_raw, ai_checklist_raw, ai_changes_raw, ai_note = (
            _load_ai_payload(args.ai_findings)
        )
        ai_findings, invalid_ai = clean_findings(ai_raw, "ai")
        ai_confirmed = 0
        ai_refuted = 0
        if args.ai_findings:
            rule_findings, ai_confirmed, ai_refuted = apply_ai_verdicts(
                rule_findings, ai_findings
            )
        # SEC-031 已覆盖“异常信息返回前端”，避免 AI 对同一文件重复报一次。
        sec031_files = {
            item.get("file")
            for item in rule_findings + rule_hints
            if item.get("rule_id") == "SEC-031"
        }
        if sec031_files:
            ai_findings = [
                item
                for item in ai_findings
                if not (
                    item.get("file") in sec031_files
                    and "异常" in (str(item.get("issue") or "") + str(item.get("title") or ""))
                )
            ]

        findings = rule_findings + ai_findings
        mark("merge")
        from common import dedupe_findings

        findings = dedupe_findings(findings)
        history = None
        if args.scope == "full":
            for finding in findings:
                finding["introduced_by_change"] = False
        else:
            _anchor_method_findings(repo, findings, context)
            history = resolve_introduced_by_blame(
                repo,
                checks["head_commit"] or checks["head_ref"],
                context["merge_base"],
                findings,
            )
        dropped_historical = 0
        if args.scope == "diff":
            kept = [item for item in findings if item.get("introduced_by_change") is not False]
            dropped_historical = len(findings) - len(kept)
            findings = kept

        primary, secondary = split_by_focus(findings, args.scope)
        reid(primary, "P")
        reid(secondary, "S")
        findings = primary
        summary = compute_summary(findings, strict=args.strict)

        change_summary: dict[str, Any] = {}
        if args.scope == "diff":
            change_summary = normalize_change_summary(ai_changes_raw) or build_change_summary(context)
            if not change_summary.get("summary"):
                change_summary["summary"] = build_change_summary(context)["summary"]

        notes = list(checks["warnings"]) + list(context.get("warnings") or [])
        profile_label = {
            "ai-first": "ai-first（只跑确定性规则，启发式规则默认关闭）",
            "strict": "strict（全部规则启用）",
            "off": "off（不做模式规则检查）",
        }[args.rules_profile]
        notes.append(f"规则档位：{profile_label}")
        if enable_rules:
            notes.append("定向启用规则：" + "、".join(enable_rules))
        if disable_rules:
            notes.append("定向关闭规则：" + "、".join(disable_rules))
        if rule_hints:
            notes.append(
                f"启发式规则线索 {len(rule_hints)} 条，仅作排查参考，见报告附录，不计入问题总数"
            )
        if args.ai_findings and (ai_confirmed or ai_refuted):
            notes.append(
                f"AI 复核规则命中：确认 {ai_confirmed} 条，判定误报 {ai_refuted} 条（已移除）"
            )
        if dropped_historical:
            notes.append(
                f"diff 模式只保留本次增量，已排除 {dropped_historical} 条历史遗留问题"
            )
        if secondary:
            notes.append(
                f"{len(secondary)} 条非重点问题（低危/低置信或非 bug 安全类）见附录“其他建议”，"
                "不计入问题总数"
            )
        if change_summary:
            notes.append(
                "改动说明来源："
                + ("AI 语义评审" if change_summary.get("source") == "ai" else "git diff 统计")
            )
        if args.scope == "full":
            since_note = f"；增量基线 {args.since}，未变更文件命中缓存" if args.since else ""
            notes.append(
                f"全库扫描：当前分支共 {context['changed_files']} 个文件，"
                "未按 diff 做增量归属，全部问题按存量处理；"
                f"单个规则最多输出 20 条，避免同类问题刷屏{since_note}"
            )
            notes.append("全库扫描正文只展示 bug 与安全类问题，规范、性能、配置建议见附录")
        elif history and history["resolved"]:
            notes.append(
                "历史缺陷判定：按 git blame 定位行所属提交，"
                f"本次引入 {history['introduced']} 条，历史遗留 {history['historical']} 条"
            )
        if history and history["unresolved"]:
            notes.append(
                f"{history['unresolved']} 条问题无法定位引入提交，沿用评审结果中的标记"
            )
        if suppressed:
            notes.append(
                f"diff 模式已隐藏 {suppressed} 条缺少调用链/上下文的安全线索；"
                "如需查看请使用 --scope full"
            )
        if scan_errors:
            notes.append(
                f"有 {len(scan_errors)} 个文件或阶段处理失败，已跳过；详情见 manifest.json 的 errors"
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
                "base_ref": checks["base_ref"] or "全库扫描",
                "head_ref": checks["head_ref"],
                "merge_base": context["merge_base"],
                "commits": len(context["commits"]),
                "changed_files": context["changed_files"],
                "generated_at": now_iso(),
                "skill_version": str(skill_meta.get("version") or SKILL_VERSION),
                "template_version": str(skill_meta.get("template_version") or TEMPLATE_VERSION),
                "review_mode": "full" if args.scope == "full" else "branch",
                "scan_scope": args.scope,
                "excluded": excludes,
                "tool": f"hx-code-review {SKILL_VERSION}",
                "notes": notes,
            },
            "summary": summary,
            "stats": code_stats,
            "findings": findings,
            "rule_hints": rule_hints,
            "secondary_findings": secondary,
            "change_summary": change_summary,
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
        mark("render")
        timings["total"] = round(time.perf_counter() - started, 3)
        write_json(out_dir / "timing.json", timings)

        manifest = {
            "skill": "hx-code-review",
            "skill_version": SKILL_VERSION,
            "schema_version": SCHEMA_VERSION,
            "template_version": TEMPLATE_VERSION,
            "generated_at": now_iso(),
            "base_ref": checks["base_ref"] or "全库扫描",
            "head_ref": checks["head_ref"],
            "merge_base": context["merge_base"],
            "scan_scope": args.scope,
            "rules_profile": args.rules_profile,
            "summary": summary,
            "secondary_findings": len(secondary),
            "rule_hints": len(rule_hints),
            "historical_excluded": dropped_historical,
            "stats": code_stats,
            "errors": scan_errors,
            "warnings": notes,
            "timing": timings,
            "outputs": [str(findings_path), *rendered, str(out_dir / "change-context.json"), str(out_dir / "diff.patch")],
            "render_errors": render_errors,
        }
        write_json(out_dir / "manifest.json", manifest)

        print(f"结论：{summary['conclusion']}")
        print(
            f"问题：{summary['total']} 条（高 {summary['high']} / 中 {summary['medium']} / 低 {summary['low']}）"
        )
        if dropped_historical:
            print(f"已排除历史遗留：{dropped_historical} 条（diff 模式只保留本次增量）")
        if secondary:
            print(f"其他建议：{len(secondary)} 条（见附录，未计入问题总数）")
        if ai_refuted:
            print(f"AI 复核移除误报：{ai_refuted} 条规则命中")
        print(
            f"范围：Java 文件 {code_stats['java_files']} / 类 {code_stats['classes']}，"
            f"SQL 文件 {code_stats['sql_files']} / 语句 {code_stats['sql_statements']}，"
            f"配置 {code_stats['config_files']}，代码 {code_stats['lines']} 行"
        )
        print(f"输出目录：{out_dir}")
        if rule_hints:
            print(f"规则线索：{len(rule_hints)} 条（见报告附录，未计入问题总数）")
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
