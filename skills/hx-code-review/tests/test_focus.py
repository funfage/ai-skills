from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import (  # noqa: E402
    apply_ai_verdicts,
    build_change_summary,
    dedupe_findings,
    normalize_change_summary,
    split_by_focus,
)


class FocusTest(unittest.TestCase):
    def test_full_mode_keeps_bug_and_security(self) -> None:
        findings = [
            {"category": "并发", "severity": "high", "confidence": "high"},
            {"category": "SQL性能", "severity": "medium", "confidence": "high"},
            {"category": "日志规范", "severity": "low", "confidence": "high"},
        ]
        primary, secondary = split_by_focus(findings, "full")
        self.assertEqual([item["category"] for item in primary], ["并发"])
        self.assertEqual(len(secondary), 2)

    def test_diff_mode_keeps_key_findings_and_caps(self) -> None:
        findings = [
            {"category": "正确性", "severity": "high", "confidence": "high"}
            for _ in range(12)
        ]
        findings.append({"category": "正确性", "severity": "low", "confidence": "high"})
        findings.append({"category": "正确性", "severity": "high", "confidence": "low"})
        primary, secondary = split_by_focus(findings, "diff", diff_cap=10)
        self.assertEqual(len(primary), 10)
        self.assertEqual(len(secondary), 4)

    def test_build_change_summary_from_context(self) -> None:
        context = {
            "files": [
                {
                    "path": "a/B.java",
                    "module": "a",
                    "status": "M",
                    "added_lines": [1, 2],
                    "deleted_lines": [3],
                }
            ]
        }
        summary = build_change_summary(context)
        self.assertIn("1 个文件", summary["summary"])
        self.assertEqual(summary["source"], "git")
        self.assertEqual(summary["items"][0]["file"], "a/B.java")
        self.assertEqual(summary["items"][0]["change"], "修改（+2/-1）")

    def test_normalize_ai_changes(self) -> None:
        result = normalize_change_summary(
            {
                "summary": "改动集中在支付回调",
                "items": [
                    {
                        "module": "pay",
                        "method": "handleCallback",
                        "change": "新增回调验签",
                        "before": "直接更新状态",
                        "after": "验签后更新状态",
                        "risk": "历史报文兼容",
                    }
                ],
            }
        )
        self.assertEqual(result["source"], "ai")
        self.assertEqual(result["items"][0]["change"], "新增回调验签")
        self.assertEqual(result["items"][0]["method"], "handleCallback")
        self.assertEqual(result["items"][0]["before"], "直接更新状态")
        self.assertEqual(result["items"][0]["after"], "验签后更新状态")
        self.assertEqual(result["items"][0]["risk"], "历史报文兼容")
        self.assertEqual(normalize_change_summary(None), {})
        self.assertEqual(normalize_change_summary([]), {})


    def test_ai_refutes_rule_hit(self) -> None:
        rule = {
            "file": "A.java",
            "line": 10,
            "rule_id": "BM-002",
            "category": "金额精度",
            "issue": "金额使用 ==",
            "suggestion": "compareTo",
            "severity": "high",
            "confidence": "high",
            "source": "rule",
        }
        ai = [
            {
                "file": "A.java",
                "line": 10,
                "rule_id": "BM-002",
                "verdict": "false_positive",
                "issue": "规则误报",
                "suggestion": "无需处理",
            }
        ]
        kept, confirmed, refuted = apply_ai_verdicts([rule], ai)
        self.assertEqual(kept, [])
        self.assertEqual((confirmed, refuted), (0, 1))

    def test_ai_confirms_and_merges_rule_hit(self) -> None:
        rule = {
            "file": "A.java",
            "line": 10,
            "rule_id": "BM-002",
            "category": "金额精度",
            "issue": "金额使用 ==",
            "suggestion": "compareTo",
            "severity": "high",
            "confidence": "high",
            "source": "rule",
        }
        ai = [
            {
                "file": "A.java",
                "line": 10,
                "rule_id": "BM-002",
                "category": "金额精度",
                "issue": "金额比较错误",
                "suggestion": "使用 compareTo 比较数值",
                "severity": "high",
                "confidence": "high",
                "source": "ai",
            }
        ]
        kept, confirmed, refuted = apply_ai_verdicts([rule], ai)
        self.assertEqual((confirmed, refuted), (1, 0))
        merged = dedupe_findings(kept + ai)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["source"], "rule+ai")
        self.assertEqual(merged[0]["rule_id"], "BM-002")
        self.assertEqual(merged[0]["ai_verdict"], "confirmed")


if __name__ == "__main__":
    unittest.main()
