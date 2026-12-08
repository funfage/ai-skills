from __future__ import annotations

import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from common import SKILL_VERSION  # noqa: E402
from package_skill import package  # noqa: E402


class PackageTest(unittest.TestCase):
    def test_package_contains_skill_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            zip_path, checksum_path = package(ROOT, Path(tmp))
            self.assertTrue(zip_path.exists())
            self.assertTrue(checksum_path.exists())
            checksum_text = checksum_path.read_text(encoding="utf-8")
            self.assertRegex(
                checksum_text,
                rf"^[0-9a-f]{{64}}\s+hx-code-review-{re.escape(SKILL_VERSION)}\.zip$",
            )

            with zipfile.ZipFile(zip_path) as archive:
                names = set(archive.namelist())
            self.assertIn("SKILL.md", names)
            self.assertNotIn("skill.yaml", names)
            self.assertIn("manifest.json", names)
            self.assertIn("templates/html/report.html.j2", names)
            self.assertFalse(any(name.startswith("tests/") for name in names))


if __name__ == "__main__":
    unittest.main()
