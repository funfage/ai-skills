from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import load_json  # noqa: E402
from render_excel import render as render_excel  # noqa: E402
from render_html import render as render_html  # noqa: E402
from render_markdown import render as render_markdown  # noqa: E402


class RendererTest(unittest.TestCase):
    def setUp(self) -> None:
        self.report = load_json(ROOT / "tests" / "fixtures" / "findings.sample.json")
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_markdown(self) -> None:
        path = render_markdown(self.report, ROOT / "templates", self.out / "report.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("建议修改", text)
        self.assertIn("P-01", text)
        self.assertIn("ORDER BY ${tradeCode}", text)
        self.assertIn("未覆盖与待确认", text)

    def test_html(self) -> None:
        path = render_html(self.report, ROOT / "templates", self.out / "report.html")
        text = path.read_text(encoding="utf-8")
        self.assertIn("<!doctype html>", text)
        self.assertIn("P-01", text)
        self.assertIn("filter-severity", text)
        self.assertIn("打印 / 导出 PDF", text)

    def test_excel(self) -> None:
        path = render_excel(self.report, ROOT / "templates", self.out / "report.xlsx")
        wb = load_workbook(path)
        self.assertEqual(
            wb.sheetnames,
            [
                "概览",
                "改动说明",
                "问题清单",
                "重点问题",
                "规则线索",
                "其他建议",
                "影响面",
                "未覆盖与检查项",
            ],
        )

        ws = wb["问题清单"]
        self.assertEqual(ws["A1"].value, "ID")
        self.assertEqual(ws.max_row, 6)
        self.assertEqual(ws.freeze_panes, "A2")
        self.assertIsNotNone(ws.auto_filter.ref)
        self.assertTrue(ws.column_dimensions["E"].width >= 40)
        self.assertTrue(ws["G2"].alignment.wrap_text)
        self.assertIn("1F4E79", str(ws["A1"].fill.fgColor.rgb))
        self.assertGreaterEqual(len(ws.data_validations.dataValidation), 1)

        overview = wb["概览"]
        self.assertIn("代码评审报告", str(overview["A1"].value))


if __name__ == "__main__":
    unittest.main()
