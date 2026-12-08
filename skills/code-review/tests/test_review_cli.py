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
            self.assertIn("JS-002", rule_ids)
            self.assertTrue((out / "review-report.md").exists())
            self.assertTrue((out / "review-report.html").exists())
            self.assertTrue((out / "review-findings.xlsx").exists())
            self.assertTrue((out / "change-context.json").exists())
            self.assertTrue((out / "diff.patch").exists())


if __name__ == "__main__":
    unittest.main()
