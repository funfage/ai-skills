"""hx-java-bank-security-audit 自检：frontmatter 契约、参考文档完整性、状态模板、打包产物。"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import package_skill  # noqa: E402

REQUIRED_KEYS = ["name", "description", "version", "schema_version", "template_version"]
REQUIRED_REFS = [
    "dimensions-index.md",
    "dimensions-authz.md",
    "dimensions-txn.md",
    "dimensions-data.md",
    "dimensions-web.md",
    "dimensions-fraud.md",
    "evidence-rules.md",
    "severity-and-report.md",
    "fix-patterns.md",
    "combinations.md",
    "example-walkthrough.md",
    "bank-business-security.md",
    "compliance-mapping.md",
    "hk-banking-controls.md",
    "hk-regulatory.md",
]
REQUIRED_STATE = [
    "attack-surface.md",
    "excluded.md",
    "open-questions.md",
    "progress.md",
    "ledger.csv",
]


class SkillContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.meta = package_skill.read_skill_meta(SKILL_DIR)

    def test_frontmatter_keys(self) -> None:
        for key in REQUIRED_KEYS:
            self.assertIn(key, self.meta, f"frontmatter 缺 {key}")

    def test_name_matches_dir(self) -> None:
        self.assertEqual(self.meta["name"], SKILL_DIR.name)

    def test_version_is_1_0_0(self) -> None:
        self.assertEqual(self.meta["version"], "1.0.0")
        self.assertEqual(self.meta["template_version"], "1.0.0")
        self.assertEqual(self.meta["schema_version"], "1.0")

    def test_description_covers_trigger(self) -> None:
        desc = self.meta["description"]
        for word in ["代码安全", "审计", "HKMA"]:
            self.assertIn(word, desc)


class ReferenceTest(unittest.TestCase):
    def test_all_references_exist(self) -> None:
        refs = SKILL_DIR / "references"
        for name in REQUIRED_REFS:
            self.assertTrue((refs / name).is_file(), f"缺 reference：{name}")

    def test_dimension_index_lists_20(self) -> None:
        text = (SKILL_DIR / "references" / "dimensions-index.md").read_text(encoding="utf-8")
        for i in range(1, 21):
            self.assertRegex(text, rf"\|\s*{i}\s*\|", f"维度索引缺第 {i} 行")


class StateTemplateTest(unittest.TestCase):
    def test_state_templates_exist(self) -> None:
        state = SKILL_DIR / "assets" / "state"
        for name in REQUIRED_STATE:
            self.assertTrue((state / name).is_file(), f"缺状态模板：{name}")

    def test_ledger_has_25_columns(self) -> None:
        with (SKILL_DIR / "assets" / "state" / "ledger.csv").open(encoding="utf-8-sig") as handle:
            header = next(csv.reader(handle))
        self.assertEqual(len(header), 25, f"台账列数应为 25，实际 {len(header)}")


class PackageTest(unittest.TestCase):
    def test_package_contains_skill_and_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            zip_path, checksum_path = package_skill.package(SKILL_DIR, Path(tmp))
            self.assertTrue(zip_path.is_file())
            self.assertTrue(checksum_path.is_file())
            self.assertIn("hx-java-bank-security-audit-1.0.0", zip_path.name)

            with zipfile.ZipFile(zip_path) as archive:
                names = set(archive.namelist())
                self.assertIn("SKILL.md", names)
                self.assertIn("assets/state/ledger.csv", names)
                self.assertIn("references/evidence-rules.md", names)
                self.assertNotIn("scripts/__pycache__/package_skill.cpython-312.pyc", names)
                manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["name"], "hx-java-bank-security-audit")
            self.assertEqual(manifest["version"], "1.0.0")


if __name__ == "__main__":
    unittest.main()
