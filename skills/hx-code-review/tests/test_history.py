from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import resolve_introduced_by_blame, run_git  # noqa: E402


class BlameHistoryTest(unittest.TestCase):
    def _init_repo(self, repo: Path) -> None:
        run_git(repo, ["init", "-q"])
        run_git(repo, ["config", "user.email", "tester@example.com"])
        run_git(repo, ["config", "user.name", "tester"])

    def test_marks_new_and_historical_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._init_repo(repo)
            source = repo / "Demo.java"
            source.write_text("line1\nline2\nline3\n", encoding="utf-8")
            run_git(repo, ["add", "Demo.java"])
            run_git(repo, ["commit", "-q", "-m", "base"])
            base = run_git(repo, ["rev-parse", "HEAD"])

            source.write_text("line1 changed\nline2\nline3\nline4\n", encoding="utf-8")
            run_git(repo, ["add", "Demo.java"])
            run_git(repo, ["commit", "-q", "-m", "change"])
            head = run_git(repo, ["rev-parse", "HEAD"])

            findings = [
                {"file": "Demo.java", "line": 1, "introduced_by_change": False},
                {"file": "Demo.java", "line": 3, "introduced_by_change": True},
                {"file": "Demo.java", "line": 9, "introduced_by_change": True},
            ]
            stats = resolve_introduced_by_blame(repo, head, base, findings)

            self.assertTrue(findings[0]["introduced_by_change"])
            self.assertEqual(findings[0]["blame_commit"], head[:8])
            self.assertFalse(findings[1]["introduced_by_change"])
            self.assertEqual(findings[1]["blame_commit"], base[:8])
            # 行号越界时保留原标记
            self.assertTrue(findings[2]["introduced_by_change"])
            self.assertEqual(findings[2]["introduced_source"], "unresolved")
            self.assertEqual(stats["introduced"], 1)
            self.assertEqual(stats["historical"], 1)
            self.assertEqual(stats["unresolved"], 1)


if __name__ == "__main__":
    unittest.main()
