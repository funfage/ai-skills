from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from rule_engine import scan  # noqa: E402


class RuleEngineTest(unittest.TestCase):
    def test_java_rules_hit_added_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/Demo.java"
            source.parent.mkdir(parents=True)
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
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/Demo.java",
                        "added_lines": [6, 8],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            rule_ids = {f["rule_id"] for f in findings}
            self.assertIn("JS-001", rule_ids)
            self.assertIn("JS-002", rule_ids)
            self.assertTrue(all(f["file"].endswith("Demo.java") for f in findings))

    def test_loop_write_rule_hits_added_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/StockService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class StockService {",
                        "  public void reduce(List<Item> items) {",
                        "    for (Item item : items) {",
                        "      stockMapper.reduceSkuStock(item.getId(), item.getQuantity());",
                        "    }",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/StockService.java",
                        "added_lines": [3, 4],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            self.assertIn("JS-018", {f["rule_id"] for f in findings})

    def test_test_paths_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/test/java/com/example/DemoTest.java"
            source.parent.mkdir(parents=True)
            source.write_text("System.out.println(\"test\");\n", encoding="utf-8")
            context = {
                "files": [
                    {
                        "path": "src/test/java/com/example/DemoTest.java",
                        "added_lines": [1],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
