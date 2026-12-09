"""生成带样式的 Excel 影响清单。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

from common import load_yaml


def _style_header(ws, row: int, columns: int, style: dict[str, Any]) -> None:
    fill = PatternFill("solid", fgColor=style["header"]["fill"])
    font = Font(color=style["header"]["font_color"], bold=True, name="Microsoft YaHei", size=10)
    for col in range(1, columns + 1):
        cell = ws.cell(row=row, column=col)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = style["header"]["height"]


def _border(style: dict[str, Any]) -> Border:
    side = Side(style=style["border"]["style"], color=style["border"]["color"])
    return Border(left=side, right=side, top=side, bottom=side)


def _apply_body(ws, start_row: int, columns: int, style: dict[str, Any], widths: dict[int, int]) -> None:
    border = _border(style)
    font = Font(name=style["body"]["font"], size=style["body"]["font_size"])
    for row in ws.iter_rows(min_row=start_row, max_row=ws.max_row, min_col=1, max_col=columns):
        for cell in row:
            cell.border = border
            cell.font = font
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    for idx, width in widths.items():
        ws.column_dimensions[chr(64 + idx)].width = width


def _sheet_title(ws, title: str, columns: int, style: dict[str, Any]) -> None:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=columns)
    cell = ws.cell(row=1, column=1, value=title)
    cell.font = Font(name="Microsoft YaHei", size=14, bold=True, color="1F4E79")
    cell.alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 28
    ws.sheet_view.showGridLines = False


def _join(items: list[str], limit: int = 20) -> str:
    if not items:
        return ""
    shown = items[:limit]
    text = "、".join(shown)
    if len(items) > limit:
        text += f" 等 {len(items)} 项"
    return text


def render_flow_excel(report: dict[str, Any], output: Path, style_path: Path) -> None:
    """渲染精简版新旧流程对比 Excel：概览、关键差异、风险、维度、问题、回归。"""
    style = load_yaml(style_path) if style_path.exists() else {
        "header": {"fill": "1F4E79", "font_color": "FFFFFF", "bold": True, "height": 26},
        "body": {"font": "Microsoft YaHei", "font_size": 10},
        "border": {"color": "D9D9D9", "style": "thin"},
        "columns": {},
        "severity_colors": {"P0": "F8CBAD", "P1": "FFE699", "P2": "E7E6E6"},
    }
    wb = Workbook()
    wb.remove(wb.active)
    meta = report["meta"]
    old = report["flows"]["old"]
    new = report["flows"]["new"]
    summary = report["summary"]
    executive = report["executive"]

    # 概览
    ws = wb.create_sheet("概览")
    _sheet_title(ws, f"{meta.get('project_name', '')} 新旧流程对比分析", 2, style)
    rows = [
        ("风险等级", summary["risk"]),
        ("并存判断", executive["coexistence"]),
        ("总体结论", executive["conclusion"]),
        ("旧流程", f"{old['name']}（{summary['old_files']} 文件 / {summary['old_symbols']} 符号）"),
        ("新流程", f"{new['name']}（{summary['new_files']} 文件 / {summary['new_symbols']} 符号）"),
        ("关键差异", summary["key_differences"]),
        ("风险共享依赖", summary["shared_risk"]),
        ("合理复用（未展开）", summary["shared_benign"]),
        ("待处理问题", summary["issues"]),
        ("未识别维度", _join(summary.get("skipped_dimensions", [])) or "-"),
        ("flow.yaml", meta.get("flow_file") or "-"),
        ("HEAD", f"{meta.get('head_ref', 'HEAD')} ({str(meta.get('head_sha', ''))[:8]})"),
        ("生成时间", meta.get("generated_at")),
        ("skill 版本", meta.get("skill_version")),
    ]
    for row_idx, (key, value) in enumerate(rows, start=3):
        ws.cell(row=row_idx, column=1, value=key).font = Font(name="Microsoft YaHei", bold=True, size=10)
        ws.cell(row=row_idx, column=2, value=value).font = Font(name="Microsoft YaHei", size=10)
        for col in (1, 2):
            ws.cell(row=row_idx, column=col).border = _border(style)
            ws.cell(row=row_idx, column=col).alignment = Alignment(vertical="top", wrap_text=True)
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 88

    # 关键差异
    ws = wb.create_sheet("关键差异")
    headers = ["差异", "类型", "名称", "旧流程", "新流程", "影响判断"]
    _sheet_title(ws, "关键结构差异", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report["key_differences"], start=3):
        values = [item["change"], item["kind"], item["name"], item["old"], item["new"], item["impact"]]
        for col, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col, value=value)
    _apply_body(ws, 3, len(headers), style, {1: 10, 2: 10, 3: 34, 4: 44, 5: 44, 6: 52})
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:F{max(2, ws.max_row)}"

    # 共享风险
    ws = wb.create_sheet("共享风险")
    headers = ["风险", "类型", "名称", "旧流程证据", "新流程证据", "影响", "建议"]
    _sheet_title(ws, "共享依赖与并存风险", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report["shared_dependencies"], start=3):
        values = [item["risk"], item["kind"], item["name"], item["old_evidence"], item["new_evidence"], item["impact"], item["action"]]
        for col, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col, value=value)
        ws.cell(row=row_idx, column=1).fill = PatternFill(
            "solid", fgColor=style["severity_colors"].get(item["risk"], "FFFFFF")
        )
    _apply_body(ws, 3, len(headers), style, {1: 7, 2: 13, 3: 34, 4: 40, 5: 40, 6: 48, 7: 48})
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:G{max(2, ws.max_row)}"
    if summary["shared_benign"]:
        note_row = ws.max_row + 2
        ws.cell(row=note_row, column=1, value=f"另有 {summary['shared_benign']} 项实体/DTO/工具类等合理复用未展开").font = Font(name="Microsoft YaHei", italic=True, color="6B7280")

    # 维度对比
    ws = wb.create_sheet("维度对比")
    headers = ["维度", "旧流程", "新流程", "差异", "评价"]
    _sheet_title(ws, "关键维度对比", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report["dimensions"], start=3):
        values = [item["name"], item["old"], item["new"], item["difference"], item["assessment"]]
        for col, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col, value=value)
        ws.row_dimensions[row_idx].height = max(30, min(110, 15 * (1 + len(item["assessment"]) // 28)))
    _apply_body(ws, 3, len(headers), style, {1: 14, 2: 42, 3: 42, 4: 36, 5: 56})
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:E{max(2, ws.max_row)}"

    # 问题清单
    ws = wb.create_sheet("问题清单")
    headers = ["编号", "级别", "事项", "位置", "影响", "建议", "需确认"]
    _sheet_title(ws, "问题与优化清单", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report["issues"], start=3):
        values = [item["id"], item["level"], item["item"], item["location"], item["impact"], item["action"], "是"]
        for col, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col, value=value)
        ws.cell(row=row_idx, column=2).fill = PatternFill(
            "solid", fgColor=style["severity_colors"].get(item["level"], "FFFFFF")
        )
    _apply_body(ws, 3, len(headers), style, {1: 8, 2: 8, 3: 32, 4: 42, 5: 48, 6: 48, 7: 8})
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:G{max(2, ws.max_row)}"

    # 回归建议
    ws = wb.create_sheet("回归建议")
    headers = ["优先级", "范围", "原因", "建议用例"]
    _sheet_title(ws, "回归与验证建议", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report["regression"], start=3):
        values = [item["priority"], item["scope"], item["reason"], "；".join(item["cases"])]
        for col, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col, value=value)
        ws.cell(row=row_idx, column=1).fill = PatternFill(
            "solid", fgColor=style["severity_colors"].get(item["priority"], "FFFFFF")
        )
    _apply_body(ws, 3, len(headers), style, {1: 8, 2: 60, 3: 42, 4: 66})
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:D{max(2, ws.max_row)}"

    # 未覆盖
    ws = wb.create_sheet("未覆盖")
    headers = ["事项", "原因"]
    _sheet_title(ws, "未覆盖与待确认", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report["uncovered"], start=3):
        ws.cell(row=row_idx, column=1, value=item["item"])
        ws.cell(row=row_idx, column=2, value=item["reason"])
    _apply_body(ws, 3, len(headers), style, {1: 30, 2: 92})
    ws.freeze_panes = "A3"

    for sheet in wb.worksheets:
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.print_title_rows = "1:2"

    wb.save(output)


def render_excel(report: dict[str, Any], output: Path, style_path: Path) -> None:
    style = load_yaml(style_path) if style_path.exists() else {
        "header": {"fill": "1F4E79", "font_color": "FFFFFF", "bold": True, "height": 26},
        "body": {"font": "Microsoft YaHei", "font_size": 10},
        "border": {"color": "D9D9D9", "style": "thin"},
        "columns": {},
        "severity_colors": {"P0": "F8CBAD", "P1": "FFE699", "P2": "E7E6E6"},
    }
    wb = Workbook()
    wb.remove(wb.active)

    # 概览
    ws = wb.create_sheet("概览")
    _sheet_title(ws, f"{report['meta'].get('project_name', '')} 影响范围分析", 2, style)
    rows = [
        ("风险等级", report["summary"]["risk"]),
        ("影响点", report["summary"]["impacts"]),
        ("P0 / P1 / P2", f"{report['summary']['p0']} / {report['summary']['p1']} / {report['summary']['p2']}"),
        ("关键变更 / 方法变更", f"{report['summary'].get('key_changes', 0)} / {report['summary'].get('method_changes', 0)}"),
        ("已确认 / 疑似", f"{report['summary']['confirmed']} / {report['summary']['suspected']}"),
        ("base", f"{report['meta']['base_ref']} ({report['meta']['base_sha'][:8]})"),
        ("head", f"{report['meta']['head_ref']} ({report['meta']['head_sha'][:8]})"),
        ("merge-base", report["meta"]["merge_base"][:8]),
        ("提交数", report["meta"]["commit_count"]),
        ("变更文件", report["meta"]["changed_files"]),
        ("生成时间", report["meta"]["generated_at"]),
        ("skill 版本", report["meta"]["skill_version"]),
    ]
    for row_idx, (key, value) in enumerate(rows, start=3):
        ws.cell(row=row_idx, column=1, value=key).font = Font(name="Microsoft YaHei", bold=True, size=10)
        ws.cell(row=row_idx, column=2, value=value).font = Font(name="Microsoft YaHei", size=10)
        for col in (1, 2):
            ws.cell(row=row_idx, column=col).border = _border(style)
            ws.cell(row=row_idx, column=col).alignment = Alignment(vertical="top", wrap_text=True)
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 78

    # 关键变更
    ws = wb.create_sheet("关键变更")
    headers = ["类型", "名称", "文件", "行号", "影响"]
    _sheet_title(ws, "关键变更", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report.get("key_changes", []), start=3):
        values = [item["type"], item["name"], item["file"], item["line"], item.get("impact", "")]
        for col, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col, value=value)
    _apply_body(ws, 3, len(headers), style, {1: 12, 2: 32, 3: 52, 4: 8, 5: 48})
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:E{max(2, ws.max_row)}"

    # 重点影响
    ws = wb.create_sheet("重点影响")
    headers = ["ID", "类型", "对象", "方向", "优先级", "位置", "影响说明"]
    _sheet_title(ws, "重点影响", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report.get("key_impacts", []), start=3):
        values = [item["id"], item["type"], item["object"], item["direction"], item["priority"], f"{item['file']}:{item['line']}", item["impact"]]
        for col, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col, value=value)
        ws.cell(row=row_idx, column=5).fill = PatternFill(
            "solid", fgColor=style["severity_colors"].get(item["priority"], "FFFFFF")
        )
    _apply_body(ws, 3, len(headers), style, {1: 7, 2: 12, 3: 28, 4: 8, 5: 8, 6: 42, 7: 52})
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:G{max(2, ws.max_row)}"

    # 全部影响清单
    ws = wb.create_sheet("全部影响")
    headers = ["ID", "类型", "对象", "方向", "优先级", "置信度", "位置", "影响说明", "证据", "需确认"]
    _sheet_title(ws, "全部影响清单", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report["impacts"], start=3):
        values = [
            item["id"], item["type"], item["object"], item["direction"], item["priority"],
            item["confidence"], f"{item['file']}:{item['line']}", item["impact"],
            item.get("evidence", ""), "是" if item.get("needs_confirm") else "否",
        ]
        for col, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col, value=value)
        ws.row_dimensions[row_idx].height = max(24, min(90, 15 * (1 + len(item.get("impact", "")) // 30)))
        priority_cell = ws.cell(row=row_idx, column=5)
        priority_cell.fill = PatternFill("solid", fgColor=style["severity_colors"].get(item["priority"], "FFFFFF"))
    widths = [8, 14, 28, 8, 8, 8, 42, 48, 42, 9]
    _apply_body(ws, 3, len(headers), style, {i + 1: w for i, w in enumerate(widths)})
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:J{max(2, ws.max_row)}"
    dv = DataValidation(type="list", formula1='"是,否"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"J3:J{max(3, ws.max_row)}")

    # 回归范围
    ws = wb.create_sheet("回归范围")
    headers = ["优先级", "范围", "原因", "建议用例"]
    _sheet_title(ws, "回归范围", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report["regression"], start=3):
        values = [item["priority"], item["scope"], item["reason"], "；".join(item["cases"])]
        for col, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col, value=value)
        ws.cell(row=row_idx, column=1).fill = PatternFill(
            "solid", fgColor=style["severity_colors"].get(item["priority"], "FFFFFF")
        )
    _apply_body(ws, 3, len(headers), style, {1: 8, 2: 60, 3: 42, 4: 60})
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:D{max(2, ws.max_row)}"

    # 变更符号
    ws = wb.create_sheet("变更符号")
    headers = ["类型", "名称", "文件", "行号", "模块", "说明"]
    _sheet_title(ws, "变更符号", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, change in enumerate(report["changes"], start=3):
        values = [change["type"], change["name"], change["file"], change["line"], change.get("module", ""), change.get("detail", "")]
        for col, value in enumerate(values, 1):
            ws.cell(row=row_idx, column=col, value=value)
    _apply_body(ws, 3, len(headers), style, {1: 14, 2: 28, 3: 48, 4: 8, 5: 18, 6: 60})
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:F{max(2, ws.max_row)}"

    # 未覆盖
    ws = wb.create_sheet("未覆盖")
    headers = ["事项", "原因"]
    _sheet_title(ws, "未覆盖与待确认", len(headers), style)
    for col, header in enumerate(headers, 1):
        ws.cell(row=2, column=col, value=header)
    _style_header(ws, 2, len(headers), style)
    for row_idx, item in enumerate(report["uncovered"], start=3):
        ws.cell(row=row_idx, column=1, value=item["item"])
        ws.cell(row=row_idx, column=2, value=item["reason"])
    _apply_body(ws, 3, len(headers), style, {1: 30, 2: 90})
    ws.freeze_panes = "A3"

    for sheet in wb.worksheets:
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.print_title_rows = "1:2"

    wb.save(output)
