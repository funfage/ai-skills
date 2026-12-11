#!/usr/bin/env python3
"""Excel 报告渲染：列宽、框线、表头底色、自动换行、冻结、筛选、条件格式、打印设置。"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from common import CONFIDENCE_LABEL, SEVERITY_LABEL, load_yaml

MAX_CELL = 32767


def _safe(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, str):
        value = value[:MAX_CELL]
        if value[:1] in {"=", "+", "-", "@"}:
            value = "'" + value
        return value
    return value


def _column_map(columns: list[dict]) -> dict[str, str]:
    return {col["key"]: get_column_letter(index) for index, col in enumerate(columns, start=1)}


def _value(finding: dict, key: str) -> Any:
    if key == "severity_label":
        return SEVERITY_LABEL.get(finding.get("severity"), finding.get("severity", ""))
    if key == "confidence_label":
        return CONFIDENCE_LABEL.get(finding.get("confidence"), finding.get("confidence", ""))
    if key == "introduced_label":
        return "是" if finding.get("introduced_by_change") else "否"
    if key == "location":
        return f"{finding.get('file', '')}:{finding.get('line', '')}"
    if key == "owner":
        return finding.get("owner", "")
    if key == "note":
        return finding.get("note", "")
    return finding.get(key, "")


def _style_header(ws, row: int, columns: list[dict], style: dict) -> None:
    header = style.get("header", {})
    fill = PatternFill("solid", fgColor=header.get("fill", "1F4E79"))
    font = Font(
        name=style.get("font", "Microsoft YaHei"),
        bold=bool(header.get("bold", True)),
        color=header.get("font_color", "FFFFFF"),
        size=10,
    )
    thin = Side(style=style.get("border", {}).get("style", "thin"), color=style.get("border", {}).get("color", "D9D9D9"))
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for index, col in enumerate(columns, start=1):
        cell = ws.cell(row=row, column=index, value=col["header"])
        cell.fill = fill
        cell.font = font
        cell.alignment = alignment
        cell.border = border
        ws.column_dimensions[get_column_letter(index)].width = col.get("width", 16)
    ws.row_dimensions[row].height = header.get("height", 26)


def _style_data_cell(cell, style: dict, wrap: bool = False) -> None:
    thin = Side(style=style.get("border", {}).get("style", "thin"), color=style.get("border", {}).get("color", "D9D9D9"))
    cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    cell.font = Font(name=style.get("font", "Microsoft YaHei"), size=10)
    cell.alignment = Alignment(
        vertical="top",
        wrap_text=wrap,
        horizontal="center" if not wrap else "left",
    )


def _write_table(ws, start_row: int, columns: list[dict], rows: list[list[Any]], style: dict) -> int:
    _style_header(ws, start_row, columns, style)
    for offset, values in enumerate(rows, start=1):
        excel_row = start_row + offset
        for index, value in enumerate(values, start=1):
            cell = ws.cell(row=excel_row, column=index, value=_safe(value))
            _style_data_cell(cell, style, wrap=bool(columns[index - 1].get("wrap")))

        # 按长文本列估算行高，避免全部挤成一行
        wrap_lengths = [
            len(str(values[index - 1]))
            for index, col in enumerate(columns, start=1)
            if col.get("wrap")
        ]
        if wrap_lengths:
            height = min(96, max(24, 15 * math.ceil(max(wrap_lengths) / 38)))
            ws.row_dimensions[excel_row].height = height
    return start_row + len(rows)


def _problem_rows(findings: list[dict], columns: list[dict]) -> list[list[Any]]:
    return [[_value(finding, col["key"]) for col in columns] for finding in findings]


def _overview(ws, report: dict, style: dict) -> None:
    meta = report.get("meta", {})
    summary = report.get("summary", {})

    ws.merge_cells("A1:D1")
    ws["A1"] = "代码评审报告"
    ws["A1"].fill = PatternFill("solid", fgColor=style.get("title", {}).get("fill", "DDEBF7"))
    ws["A1"].font = Font(
        name=style.get("font", "Microsoft YaHei"),
        bold=True,
        size=16,
        color=style.get("title", {}).get("font_color", "1F4E79"),
    )
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 32
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 20
    ws.column_dimensions["D"].width = 48

    stats = report.get("stats") or {}
    rows = [
        ("项目", meta.get("project", "")),
        ("仓库", meta.get("repo", "")),
        ("扫描范围", f"{meta.get('base_ref', '')} ... {meta.get('head_ref', '')}"),
        ("merge-base", meta.get("merge_base", "")),
        ("提交数", meta.get("commits", 0)),
        ("扫描文件" if meta.get("review_mode") == "full" else "变更文件", meta.get("changed_files", 0)),
        ("Java 文件 / 类", f"{stats.get('java_files', 0)} / {stats.get('classes', 0)}"),
        ("SQL 文件 / 语句", f"{stats.get('sql_files', 0)} / {stats.get('sql_statements', 0)}"),
        ("配置文件", stats.get("config_files", 0)),
        ("代码行数", stats.get("lines", 0)),
        ("生成时间", meta.get("generated_at", "")),
        ("skill 版本", meta.get("skill_version", "")),
        ("模板版本", meta.get("template_version", "")),
        ("评审结论", summary.get("conclusion", "")),
        ("问题总数", summary.get("total", 0)),
        ("高危", summary.get("high", 0)),
        ("中危", summary.get("medium", 0)),
        ("低危", summary.get("low", 0)),
        ("本次引入", summary.get("introduced", 0)),
        ("历史遗留", summary.get("historical", 0)),
        ("已确认", summary.get("confirmed", 0)),
        ("待确认", summary.get("pending", 0)),
    ]
    row = 3
    for label, value in rows:
        ws.cell(row=row, column=1, value=label).font = Font(name=style.get("font"), bold=True, size=10)
        ws.cell(row=row, column=2, value=_safe(value)).font = Font(name=style.get("font"), size=10)
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=4)
        ws.cell(row=row, column=1).fill = PatternFill("solid", fgColor="F2F2F2")
        row += 1

    notes = meta.get("notes", [])
    if notes:
        row += 1
        ws.cell(row=row, column=1, value="说明").font = Font(name=style.get("font"), bold=True, size=10)
        for note in notes:
            row += 1
            ws.cell(row=row, column=1, value="•")
            ws.cell(row=row, column=2, value=_safe(note))
            ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=4)
            ws.cell(row=row, column=2).alignment = Alignment(wrap_text=True, vertical="top")
            ws.row_dimensions[row].height = 28

    ws.freeze_panes = "A3"
    ws.sheet_properties.tabColor = style.get("tab_colors", {}).get("overview", "1F4E79")


def _problems(ws, report: dict, style: dict) -> None:
    columns = style.get("problem_columns", [])
    findings = report.get("findings", [])
    _write_table(ws, 1, columns, _problem_rows(findings, columns), style)

    severity_col = _column_map(columns).get("severity_label")
    status_col = _column_map(columns).get("status")
    if severity_col:
        for row in range(2, len(findings) + 2):
            severity = findings[row - 2].get("severity")
            color = style.get("severity_colors", {}).get(severity)
            if color:
                ws[f"{severity_col}{row}"].fill = PatternFill("solid", fgColor=color)

    if status_col:
        validation = DataValidation(
            type="list",
            formula1='"待确认,采纳,不采纳,误报"',
            allow_blank=True,
        )
        validation.error = "请选择：待确认/采纳/不采纳/误报"
        validation.errorTitle = "状态不合法"
        ws.add_data_validation(validation)
        validation.add(f"{status_col}2:{status_col}{max(2, len(findings) + 1)}")

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(1, len(findings) + 1)}"
    ws.print_title_rows = "1:1"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.oddFooter.center.text = "第 &P 页 / 共 &N 页"
    ws.sheet_properties.tabColor = style.get("tab_colors", {}).get("problems", "C00000")


def _key_findings(ws, report: dict, style: dict) -> None:
    columns = style.get("key_columns", [])
    findings = [
        f
        for f in report.get("findings", [])
        if f.get("severity") in {"high", "medium"}
    ][:8]
    rows = [[_value(finding, col["key"]) for col in columns] for finding in findings]
    if not rows:
        rows = [["-", "-", "-", "暂无高危/中危问题", "", ""]]
    _write_table(ws, 1, columns, rows, style)

    severity_col = _column_map(columns).get("severity_label")
    if severity_col:
        for row in range(2, len(findings) + 2):
            color = style.get("severity_colors", {}).get(findings[row - 2].get("severity"))
            if color:
                ws[f"{severity_col}{row}"].fill = PatternFill("solid", fgColor=color)

    ws.freeze_panes = "A2"
    ws.print_title_rows = "1:1"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_properties.tabColor = style.get("tab_colors", {}).get("key", "ED7D31")


def _rule_hints(ws, report: dict, style: dict) -> None:
    columns = style.get("problem_columns", [])
    hints = report.get("rule_hints", [])
    rows = _problem_rows(hints, columns)
    if not rows:
        rows = [["-"] * len(columns)]
        rows[0][0] = "无启发式规则线索"

    _write_table(ws, 1, columns, rows, style)

    severity_col = _column_map(columns).get("severity_label")
    if severity_col:
        for row in range(2, len(hints) + 2):
            color = style.get("severity_colors", {}).get(hints[row - 2].get("severity"))
            if color:
                ws[f"{severity_col}{row}"].fill = PatternFill("solid", fgColor=color)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(1, len(hints) + 1)}"
    ws.print_title_rows = "1:1"
    ws.sheet_properties.tabColor = style.get("tab_colors", {}).get("hints", "BFBFBF")


def _changes(ws, report: dict, style: dict) -> None:
    change = report.get("change_summary") or {}
    ws.cell(row=1, column=1, value="改动说明").font = Font(
        name=style.get("font"), bold=True, size=12, color="1F4E79"
    )
    ws.cell(row=2, column=1, value=_safe(change.get("summary") or "本次为全库扫描，不生成改动说明。"))
    ws.merge_cells("A2:D2")
    ws.cell(row=2, column=1).alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[2].height = 28

    columns = [
        {"key": "module", "header": "模块", "width": 16},
        {"key": "file", "header": "文件", "width": 44, "wrap": True},
        {"key": "method", "header": "方法", "width": 20, "wrap": True},
        {"key": "change", "header": "改动", "width": 22, "wrap": True},
        {"key": "before", "header": "旧行为", "width": 32, "wrap": True},
        {"key": "after", "header": "新行为", "width": 32, "wrap": True},
        {"key": "risk", "header": "风险点", "width": 32, "wrap": True},
    ]
    rows = [
        [
            item.get("module", ""),
            item.get("file", ""),
            item.get("method", ""),
            item.get("change", ""),
            item.get("before", ""),
            item.get("after", ""),
            item.get("risk", ""),
        ]
        for item in change.get("items") or []
    ]
    if not rows:
        rows = [["-"] * len(columns)]
    _write_table(ws, 4, columns, rows, style)
    ws.freeze_panes = "A5"
    ws.sheet_properties.tabColor = style.get("tab_colors", {}).get("changes", "2E75B6")


def _secondary(ws, report: dict, style: dict) -> None:
    columns = style.get("problem_columns", [])
    items = report.get("secondary_findings", [])
    rows = _problem_rows(items, columns)
    if not rows:
        rows = [["-"] * len(columns)]
        rows[0][0] = "无次要问题"
    _write_table(ws, 1, columns, rows, style)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(1, len(items) + 1)}"
    ws.print_title_rows = "1:1"
    ws.sheet_properties.tabColor = style.get("tab_colors", {}).get("hints", "BFBFBF")


def _impact(ws, report: dict, style: dict) -> None:
    columns = [
        {"key": "type", "header": "类型", "width": 14},
        {"key": "object", "header": "对象", "width": 36, "wrap": True},
        {"key": "impact", "header": "影响说明", "width": 50, "wrap": True},
        {"key": "confidence", "header": "置信度", "width": 10},
        {"key": "needs_confirm", "header": "需确认", "width": 10},
    ]
    rows = []
    for item in report.get("impact", []):
        rows.append(
            [
                item.get("type", ""),
                item.get("object", ""),
                item.get("impact", ""),
                CONFIDENCE_LABEL.get(item.get("confidence"), item.get("confidence", "")),
                "是" if item.get("needs_confirm", True) else "否",
            ]
        )
    if not rows:
        rows = [["-", "-", "暂无影响面数据；跨仓调用、动态调用等见“未覆盖与检查项”", "-", "-"]]

    _write_table(ws, 1, columns, rows, style)
    ws.freeze_panes = "A2"
    ws.sheet_properties.tabColor = style.get("tab_colors", {}).get("impact", "7030A0")


def _coverage(ws, report: dict, style: dict) -> None:
    uncovered_columns = [
        {"key": "item", "header": "未覆盖项", "width": 30, "wrap": True},
        {"key": "reason", "header": "原因", "width": 56, "wrap": True},
        {"key": "action", "header": "建议动作", "width": 44, "wrap": True},
    ]
    uncovered_rows = [
        [item.get("item", ""), item.get("reason", ""), item.get("action", "")]
        for item in report.get("uncovered", [])
    ]
    if not uncovered_rows:
        uncovered_rows = [["-", "无", "-"]]

    row = 1
    ws.cell(row=row, column=1, value="未覆盖项")
    ws.cell(row=row, column=1).font = Font(name=style.get("font"), bold=True, size=12, color="C00000")
    row += 1
    last = _write_table(ws, row, uncovered_columns, uncovered_rows, style)
    row = last + 3

    ws.cell(row=row, column=1, value="检查项")
    ws.cell(row=row, column=1).font = Font(name=style.get("font"), bold=True, size=12, color="1F4E79")
    row += 1
    checklist_columns = [
        {"key": "layer", "header": "层", "width": 14},
        {"key": "item", "header": "检查项", "width": 60, "wrap": True},
        {"key": "result", "header": "结果", "width": 16},
        {"key": "note", "header": "说明", "width": 56, "wrap": True},
        {"key": "rule_id", "header": "规则 ID", "width": 12},
    ]
    checklist_rows = [
        [
            item.get("layer", ""),
            item.get("item", ""),
            item.get("result", ""),
            item.get("note", ""),
            item.get("rule_id", ""),
        ]
        for item in report.get("checklist", [])
    ]
    if not checklist_rows:
        checklist_rows = [["-", "无", "-", "-", "-"]]
    _write_table(ws, row, checklist_columns, checklist_rows, style)

    ws.freeze_panes = "A2"
    ws.sheet_properties.tabColor = style.get("tab_colors", {}).get("coverage", "548235")


def render(report: dict, templates_dir: Path, out_path: Path) -> Path:
    style = load_yaml(templates_dir / "excel" / "excel_style.yaml")
    wb = Workbook()
    ws = wb.active
    ws.title = "概览"
    _overview(ws, report, style)

    _changes(wb.create_sheet("改动说明"), report, style)
    _problems(wb.create_sheet("问题清单"), report, style)
    _key_findings(wb.create_sheet("重点问题"), report, style)
    _rule_hints(wb.create_sheet("规则线索"), report, style)
    _secondary(wb.create_sheet("其他建议"), report, style)
    _impact(wb.create_sheet("影响面"), report, style)
    _coverage(wb.create_sheet("未覆盖与检查项"), report, style)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path
