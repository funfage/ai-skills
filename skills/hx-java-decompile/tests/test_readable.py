"""hx-java-decompile 可读性后处理测试。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import readable  # noqa: E402


def run_process(code: str, **kwargs) -> tuple[dict, str, dict]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        sources = root / "src"
        sources.mkdir()
        (sources / "Demo.java").write_text(code, encoding="utf-8")
        report = readable.process(sources, root / "out", **kwargs)
        output = (root / "out" / "Demo.java").read_text(encoding="utf-8")
        payload = json.loads((root / "readable-report.json").read_text(encoding="utf-8"))
    return report, output, payload


class RenameTest(unittest.TestCase):
    def test_type_based_rename(self) -> None:
        code = (
            "import java.util.*;\n"
            "class Demo {\n"
            "    void run(List list) {\n"
            "        Iterator var2 = list.iterator();\n"
            "        while (var2.hasNext()) {\n"
            "            StringBuilder var3 = new StringBuilder();\n"
            "            var3.append(var2.next());\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        report, output, payload = run_process(code)
        self.assertIn("Iterator it = list.iterator();", output)
        self.assertIn("it.hasNext()", output)
        self.assertIn("StringBuilder sb = new StringBuilder();", output)
        self.assertIn("sb.append(it.next());", output)
        self.assertEqual(payload["files"][0]["status"], "ok")
        self.assertGreater(report["stats"]["renamed"], 0)

    def test_collision_skipped(self) -> None:
        code = (
            "import java.util.*;\n"
            "class Demo {\n"
            "    void run(List a, List b) {\n"
            "        Iterator it = a.iterator();\n"
            "        Iterator var2 = b.iterator();\n"
            "        it.hasNext();\n"
            "        var2.hasNext();\n"
            "    }\n"
            "}\n"
        )
        _, output, _ = run_process(code)
        self.assertIn("Iterator var2 = b.iterator();", output)

    def test_usage_setter_rename(self) -> None:
        code = (
            "class Demo {\n"
            "    void run(Object source) {\n"
            "        Object var2 = source;\n"
            "        setPaperId(var2);\n"
            "    }\n"
            "}\n"
        )
        _, output, _ = run_process(code)
        self.assertIn("Object paperId = source;", output)
        self.assertIn("setPaperId(paperId);", output)

    def test_literal_and_comment_untouched(self) -> None:
        code = (
            "class Demo {\n"
            "    void run(Iterator var1) {\n"
            "        String text = \"var1\";\n"
            "        // var1\n"
            "        var1.hasNext();\n"
            "    }\n"
            "}\n"
        )
        _, output, _ = run_process(code)
        self.assertIn('String text = "var1";', output)
        self.assertIn("// var1", output)
        self.assertIn("it.hasNext();", output)

    def test_interface_parameter(self) -> None:
        code = "interface I { void run(StringBuilder arg0); }\n"
        _, output, _ = run_process(code)
        self.assertIn("StringBuilder sb", output)


class ExportImportTest(unittest.TestCase):
    CODE = (
        "class Demo {\n"
        "    void run(java.util.List list) {\n"
        "        Object var3 = list.get(0);\n"
        "        System.out.println(var3);\n"
        "    }\n"
        "}\n"
    )

    def test_export_request(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sources = root / "src"
            sources.mkdir()
            (sources / "Demo.java").write_text(self.CODE, encoding="utf-8")
            readable.process(sources, root / "out", export_path=root / "llm-request.json")
            request = json.loads((root / "llm-request.json").read_text(encoding="utf-8"))
            names = [var["name"] for item in request["classes"] for method in item["methods"] for var in method["vars"]]
            self.assertIn("var3", names)

    def test_import_applies(self) -> None:
        mapping = readable.load_llm_map_from_dict({"Demo": {"var3": "element", "var9": "ghost"}})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sources = root / "src"
            sources.mkdir()
            (sources / "Demo.java").write_text(self.CODE, encoding="utf-8")
            readable.process(sources, root / "out", llm_map=mapping, cache_path=root / "cache.json")
            output = (root / "out" / "Demo.java").read_text(encoding="utf-8")
            self.assertIn("Object element = list.get(0);", output)
            self.assertIn("System.out.println(element);", output)
            cache = json.loads((root / "cache.json").read_text(encoding="utf-8"))
            self.assertEqual(cache["map"]["Demo"], {"var3": "element"})

    def test_keyword_identifier_rejected(self) -> None:
        mapping = readable.load_llm_map_from_dict({"Demo": {"var3": "class"}})
        self.assertEqual(mapping, {})


class GuardTest(unittest.TestCase):
    def test_guard_rejects_literal_change(self) -> None:
        ok, error = readable.verify("class A { int a = 1; }", "class A { int a = 2; }")
        self.assertFalse(ok)
        self.assertTrue(error)

    def test_guard_accepts_rename(self) -> None:
        ok, _ = readable.verify("class A { int var1 = 1; }", "class A { int value = 1; }")
        self.assertTrue(ok)


class LoadMapTest(unittest.TestCase):
    def test_directory_merges_and_skips_request(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.json").write_text('{"Demo": {"var1": "first"}}', encoding="utf-8")
            (root / "b.json").write_text('{"Demo": {"var2": "second"}, "Other": {"arg0": "text"}}', encoding="utf-8")
            (root / "llm-request.json").write_text(
                '{"version": 1, "classes": [{"class": "Demo"}]}', encoding="utf-8"
            )
            mapping = readable.load_llm_map(root)
            self.assertEqual(mapping["Demo"], {"var1": "first", "var2": "second"})
            self.assertEqual(mapping["Other"], {"arg0": "text"})

    def test_missing_file_message(self) -> None:
        with self.assertRaises(ValueError) as context:
            readable.load_llm_map(Path("/nonexistent/llm-map.json"))
        self.assertIn("不存在", str(context.exception))

    def test_invalid_json_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text('{"Demo": ', encoding="utf-8")
            with self.assertRaises(ValueError) as context:
                readable.load_llm_map(path)
            self.assertIn("JSON 解析失败", str(context.exception))

    def test_request_file_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "llm-request.json"
            path.write_text('{"classes": [{"class": "Demo", "methods": []}]}', encoding="utf-8")
            with self.assertRaises(ValueError) as context:
                readable.load_llm_map(path)
            self.assertIn("请求文件", str(context.exception))


if __name__ == "__main__":
    unittest.main()
