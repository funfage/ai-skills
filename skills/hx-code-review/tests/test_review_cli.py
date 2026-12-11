from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


class ReviewCliTest(unittest.TestCase):
    def test_end_to_end_branch_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "demo"
            repo.mkdir()
            _git(repo, "init", "-b", "master")
            _git(repo, "config", "user.email", "review@example.com")
            _git(repo, "config", "user.name", "Review Test")

            source = repo / "src/main/java/com/example/Demo.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "public class Demo {\n  public void run() { work(); }\n}\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            _git(repo, "checkout", "-b", "feature")
            source.write_text(
                "\n".join(
                    [
                        "public class Demo {",
                        "  public void run() {",
                        "    try {",
                        "      work();",
                        "    } catch (Exception e) {",
                        "      e.printStackTrace();",
                        "    }",
                        "    System.out.println(\"done\");",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "feature")

            out = Path(tmp) / "out"
            cmd = [
                sys.executable,
                str(ROOT / "scripts" / "review.py"),
                "--repo",
                str(repo),
                "--base",
                "master",
                "--head",
                "feature",
                "--out",
                str(out),
                "--formats",
                "md,xlsx,html",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            findings_path = out / "findings.json"
            self.assertTrue(findings_path.exists())
            data = json.loads(findings_path.read_text(encoding="utf-8"))
            rule_ids = {item.get("rule_id") for item in data["findings"]}
            self.assertIn("JS-001", rule_ids)
            # 低危日志规范属于次要问题，diff 模式不再占据正文
            self.assertIn(
                "JS-002", {item.get("rule_id") for item in data["secondary_findings"]}
            )
            self.assertIn("本次变更涉及", data["change_summary"]["summary"])
            report_md = (out / "review-report.md").read_text(encoding="utf-8")
            self.assertIn("## 2. 改动说明", report_md)
            self.assertTrue((out / "review-report.md").exists())
            self.assertTrue((out / "review-report.html").exists())
            self.assertTrue((out / "review-findings.xlsx").exists())
            self.assertTrue((out / "change-context.json").exists())
            self.assertTrue((out / "diff.patch").exists())


    def test_full_scope_scan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "demo"
            repo.mkdir()
            _git(repo, "init", "-b", "master")
            _git(repo, "config", "user.email", "review@example.com")
            _git(repo, "config", "user.name", "Review Test")
            source = repo / "src/main/java/com/example/Demo.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "public class Demo {\n  public void run() {\n    e.printStackTrace();\n  }\n}\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            out = Path(tmp) / "out"
            cmd = [
                sys.executable,
                str(ROOT / "scripts" / "review.py"),
                "--repo",
                str(repo),
                "--head",
                "master",
                "--scope",
                "full",
                "--since",
                "master",
                "--out",
                str(out),
                "--formats",
                "md",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            data = json.loads((out / "findings.json").read_text(encoding="utf-8"))
            self.assertEqual(data["meta"]["review_mode"], "full")
            self.assertIn("JS-001", {item.get("rule_id") for item in data["findings"]})
            context = json.loads((out / "change-context.json").read_text(encoding="utf-8"))
            self.assertEqual(context["scan_scope"], "full")
            self.assertTrue(context["incremental"])
            self.assertTrue((out / "diff.patch").exists())
            self.assertTrue(any("增量基线" in note for note in data["meta"]["notes"]))

    def test_doctor_reports_environment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "demo"
            repo.mkdir()
            _git(repo, "init", "-b", "master")
            _git(repo, "config", "user.email", "review@example.com")
            _git(repo, "config", "user.name", "Review Test")
            (repo / "Demo.java").write_text("public class Demo {}\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            cmd = [
                sys.executable,
                str(ROOT / "scripts" / "doctor.py"),
                "--repo",
                str(repo),
                "--head",
                "master",
                "--out",
                str(Path(tmp) / "out"),
                "--json",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            result = json.loads(proc.stdout)
            self.assertTrue(result["ok"])
            self.assertEqual(result["errors"], [])

    def test_diff_scope_suppresses_context_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "demo"
            repo.mkdir()
            _git(repo, "init", "-b", "master")
            _git(repo, "config", "user.email", "review@example.com")
            _git(repo, "config", "user.name", "Review Test")
            source = repo / "src/main/java/com/example/Remote.java"
            source.parent.mkdir(parents=True)
            source.write_text("public class Remote {\n}\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            _git(repo, "checkout", "-b", "feature")
            source.write_text(
                "\n".join(
                    [
                        "public class Remote {",
                        "  public String fetch(String url) {",
                        "    return restTemplate.getForObject(url, String.class);",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "feature")

            out = Path(tmp) / "out"
            cmd = [
                sys.executable,
                str(ROOT / "scripts" / "review.py"),
                "--repo",
                str(repo),
                "--base",
                "master",
                "--head",
                "feature",
                "--out",
                str(out),
                "--formats",
                "md",
                "--rules-profile",
                "strict",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            data = json.loads((out / "findings.json").read_text(encoding="utf-8"))
            self.assertNotIn("SEC-022", {item.get("rule_id") for item in data["findings"]})
            self.assertTrue(any("已隐藏" in note for note in data["meta"]["notes"]))


    def test_hint_rules_go_to_appendix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "demo"
            repo.mkdir()
            _git(repo, "init", "-b", "master")
            _git(repo, "config", "user.email", "review@example.com")
            _git(repo, "config", "user.name", "Review Test")
            source = repo / "src/main/java/com/example/AmountService.java"
            source.parent.mkdir(parents=True)
            source.write_text("public class AmountService {\n}\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            _git(repo, "checkout", "-b", "feature")
            source.write_text(
                "\n".join(
                    [
                        "public class AmountService {",
                        "  public boolean same(BigDecimal amount, BigDecimal limit) {",
                        "    return amount == limit;",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "feature")

            out = Path(tmp) / "out"
            base_cmd = [
                sys.executable,
                str(ROOT / "scripts" / "review.py"),
                "--repo",
                str(repo),
                "--base",
                "master",
                "--head",
                "feature",
                "--out",
                str(out),
                "--formats",
                "md",
            ]
            proc = subprocess.run(base_cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads((out / "findings.json").read_text(encoding="utf-8"))
            self.assertNotIn("BM-002", {item.get("rule_id") for item in data["findings"]})
            self.assertEqual(data.get("rule_hints"), [])
            self.assertTrue(any("ai-first" in note for note in data["meta"]["notes"]))

            proc = subprocess.run(
                base_cmd + ["--enable-rules", "BM-002"], capture_output=True, text=True
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads((out / "findings.json").read_text(encoding="utf-8"))
            self.assertNotIn("BM-002", {item.get("rule_id") for item in data["findings"]})
            self.assertIn("BM-002", {item.get("rule_id") for item in data["rule_hints"]})
            self.assertTrue(any("启发式规则线索" in note for note in data["meta"]["notes"]))
            report_md = (out / "review-report.md").read_text(encoding="utf-8")
            self.assertIn("规则线索", report_md)


    def test_diff_mode_excludes_historical_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "demo"
            repo.mkdir()
            _git(repo, "init", "-b", "master")
            _git(repo, "config", "user.email", "review@example.com")
            _git(repo, "config", "user.name", "Review Test")
            source = repo / "src/main/java/com/example/Demo.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class Demo {",
                        "  public void old() {",
                        "    System.out.println(\"old\");",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            _git(repo, "checkout", "-b", "feature")
            source.write_text(
                "\n".join(
                    [
                        "public class Demo {",
                        "  public void old() {",
                        "    System.out.println(\"old\");",
                        "  }",
                        "  public void added() {",
                        "    int x = 1;",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "feature")

            ai_path = Path(tmp) / "ai.json"
            ai_path.write_text(
                json.dumps(
                    {
                        "findings": [
                            {
                                "severity": "low",
                                "category": "日志规范",
                                "module": "demo",
                                "file": "src/main/java/com/example/Demo.java",
                                "line": 3,
                                "issue": "历史遗留的 System.out",
                                "evidence": "System.out.println(\"old\");",
                                "suggestion": "改用日志框架",
                                "confidence": "high",
                            },
                            {
                                "severity": "high",
                                "category": "正确性",
                                "module": "demo",
                                "file": "src/main/java/com/example/Demo.java",
                                "line": 6,
                                "issue": "新增方法缺少业务处理",
                                "evidence": "int x = 1;",
                                "suggestion": "补齐实现",
                                "confidence": "high",
                            },
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            out = Path(tmp) / "out"
            cmd = [
                sys.executable,
                str(ROOT / "scripts" / "review.py"),
                "--repo",
                str(repo),
                "--base",
                "master",
                "--head",
                "feature",
                "--ai-findings",
                str(ai_path),
                "--out",
                str(out),
                "--formats",
                "md",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            data = json.loads((out / "findings.json").read_text(encoding="utf-8"))
            self.assertEqual([item["line"] for item in data["findings"]], [6])
            self.assertTrue(
                any("已排除 1 条历史遗留" in note for note in data["meta"]["notes"])
            )


    def test_method_level_finding_anchored_to_changed_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "demo"
            repo.mkdir()
            _git(repo, "init", "-b", "master")
            _git(repo, "config", "user.email", "review@example.com")
            _git(repo, "config", "user.name", "Review Test")
            source = repo / "src/main/java/com/example/Demo.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "public class Demo {\n  public void run() {\n  }\n}\n", encoding="utf-8"
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "init")

            _git(repo, "checkout", "-b", "feature")
            source.write_text(
                "public class Demo {\n  public void run() {\n    int x = 1;\n  }\n}\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "feature")

            ai_path = Path(tmp) / "ai.json"
            ai_path.write_text(
                json.dumps(
                    {
                        "changes": {"summary": "run 方法新增处理逻辑"},
                        "findings": [
                            {
                                "severity": "high",
                                "category": "并发",
                                "module": "demo",
                                "file": "src/main/java/com/example/Demo.java",
                                "line": 2,
                                "issue": "方法级问题：变更后缺少幂等保护",
                                "evidence": "public void run() {",
                                "suggestion": "增加幂等键",
                                "confidence": "high",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            out = Path(tmp) / "out"
            cmd = [
                sys.executable,
                str(ROOT / "scripts" / "review.py"),
                "--repo",
                str(repo),
                "--base",
                "master",
                "--head",
                "feature",
                "--ai-findings",
                str(ai_path),
                "--out",
                str(out),
                "--formats",
                "md",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            data = json.loads((out / "findings.json").read_text(encoding="utf-8"))
            self.assertEqual([item["line"] for item in data["findings"]], [2])
            self.assertFalse(
                any("已排除" in note for note in data["meta"]["notes"])
            )


if __name__ == "__main__":
    unittest.main()
