"""hx-gateway-analysis 自检：frontmatter 契约、参考文件、离线约束、打包产物。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import package_skill  # noqa: E402

REQUIRED_REFS = ["filter-chain.md", "blocking.md", "report.md"]
FORBIDDEN_HOSTS = ["cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com", "cdn.bootcdn.net"]
REQUIRED_KEYS = ["name", "description", "version", "schema_version", "template_version"]


class SkillContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.meta = package_skill.read_skill_meta(SKILL_DIR)

    def test_frontmatter_has_required_keys(self):
        for key in REQUIRED_KEYS:
            self.assertTrue(self.meta.get(key), f"frontmatter 缺少 {key}")
        self.assertEqual("hx-gateway-analysis", self.meta["name"])
        self.assertEqual(self.meta["name"], SKILL_DIR.name, "name 必须与目录名一致")

    def test_description_has_trigger_words(self):
        desc = self.meta["description"]
        self.assertGreaterEqual(len(desc), 20, "description 过短，无法路由")
        for word in ("Spring Cloud Gateway", "过滤器"):
            self.assertIn(word, desc, f"description 缺少触发词：{word}")

    def test_reference_files_exist(self):
        for name in REQUIRED_REFS:
            self.assertTrue((SKILL_DIR / "references" / name).is_file(), f"缺少 references/{name}")

    def test_skill_body_is_reasonably_sized(self):
        lines = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").splitlines()
        self.assertLess(len(lines), 500, "SKILL.md 过长，应把细节移入 references/")

    def test_no_external_cdn_dependency(self):
        """内网硬约束：任何 markdown 都不允许引用外部 CDN。"""
        offenders = []
        for path in SKILL_DIR.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            for host in FORBIDDEN_HOSTS:
                if host in text:
                    offenders.append(f"{path.relative_to(SKILL_DIR)} -> {host}")
        self.assertEqual([], offenders, f"发现外部 CDN 引用：{offenders}")


class PackageTest(unittest.TestCase):
    def test_package_produces_zip_and_checksum(self):
        with tempfile.TemporaryDirectory() as out:
            zip_path, checksum_path = package_skill.package(SKILL_DIR, Path(out))
            self.assertTrue(zip_path.is_file())
            self.assertTrue(checksum_path.is_file())
            self.assertEqual(f"hx-gateway-analysis-{package_skill.read_skill_meta(SKILL_DIR)['version']}.zip",
                             zip_path.name)

            with zipfile.ZipFile(zip_path) as archive:
                names = archive.namelist()
                self.assertIn("SKILL.md", names)
                self.assertIn("manifest.json", names)
                self.assertIn("references/filter-chain.md", names)

                manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
                self.assertEqual("hx-gateway-analysis", manifest["name"])
                self.assertTrue(manifest["files"])


if __name__ == "__main__":
    unittest.main()
