import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import compile_fix  # noqa: E402


class ParseTests(unittest.TestCase):
    def test_parse_english_with_bounds(self):
        log = """
[ERROR] /tmp/src/HealthController.java:[23,30] incompatible types: inference variable T has incompatible bounds
    equality constraints: java.util.Map<java.lang.String,java.lang.Object>
    lower bounds: java.util.LinkedHashMap<java.lang.String,java.lang.String>
[ERROR] /tmp/src/HealthController.java:[23,30] incompatible types: inference variable T has incompatible bounds
[ERROR]     equality constraints: java.util.Map<java.lang.String,java.lang.Object>
[ERROR]     lower bounds: java.util.LinkedHashMap<java.lang.String,java.lang.String>
"""
        diagnostics = compile_fix.parse_diagnostics(log)
        self.assertEqual(len(diagnostics), 1)
        self.assertEqual(len(diagnostics[0].details), 2)
        self.assertIn("Map", diagnostics[0].details[0])

    def test_parse_chinese(self):
        log = (
            "[ERROR] /tmp/A.java:[8,20] 不兼容的类型: java.lang.Object无法转换为java.util.Map<java.lang.Long,com.X>\n"
        )
        diagnostics = compile_fix.parse_diagnostics(log)
        self.assertEqual(len(diagnostics), 1)
        self.assertEqual(compile_fix._cast_target(diagnostics[0].message), "java.util.Map<java.lang.Long,com.X>")


class PlanTests(unittest.TestCase):
    def _plan(self, files: dict[str, str], log: str):
        root = Path(tempfile.mkdtemp())
        for name, content in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        diagnostics = compile_fix.parse_diagnostics(log.replace("/ROOT", str(root)))
        fixes = compile_fix.plan_fixes(diagnostics)
        compile_fix._apply(fixes, root)
        return root, fixes

    def test_generic_object_to_t(self):
        root, fixes = self._plan(
            {"ApiResponse.java": "public class A {\n    return new ApiResponse<Object>(0, \"ok\", null);\n}\n"},
            "[ERROR] /ROOT/ApiResponse.java:[2,12] incompatible types: com.X.ApiResponse<java.lang.Object> cannot be converted to com.X.ApiResponse<T>\n",
        )
        self.assertEqual(len(fixes), 1)
        self.assertIn("new ApiResponse<T>", (root / "ApiResponse.java").read_text(encoding="utf-8"))

    def test_tomap_cast(self):
        root, fixes = self._plan(
            {"S.java": "class S {\n    return items.stream().collect(Collectors.toMap(Item::getId, q -> q));\n}\n"},
            "[ERROR] /ROOT/S.java:[2,12] incompatible types: java.lang.Object cannot be converted to java.util.Map<java.lang.Long,com.X.Item>\n",
        )
        self.assertEqual(len(fixes), 1)
        text = (root / "S.java").read_text(encoding="utf-8")
        self.assertIn("return (java.util.Map<java.lang.Long,com.X.Item>)items.stream()", text)

    def test_widen_collection_args(self):
        root, fixes = self._plan(
            {
                "H.java": (
                    "class H {\n"
                    "    public ApiResponse<Map<String, Object>> health() {\n"
                    "        LinkedHashMap<String, String> data = new LinkedHashMap<String, String>();\n"
                    "        return ApiResponse.ok(data);\n"
                    "    }\n"
                    "}\n"
                )
            },
            "[ERROR] /ROOT/H.java:[4,16] incompatible types: inference variable T has incompatible bounds\n"
            "    equality constraints: java.util.Map<java.lang.String,java.lang.Object>\n"
            "    lower bounds: java.util.LinkedHashMap<java.lang.String,java.lang.String>\n",
        )
        self.assertEqual(len(fixes), 1)
        text = (root / "H.java").read_text(encoding="utf-8")
        self.assertIn("LinkedHashMap<String, Object> data = new LinkedHashMap<String, Object>();", text)

    def test_unknown_error_not_changed(self):
        root, fixes = self._plan(
            {"J.java": "class J {\n    String s = d.getKind();\n}\n"},
            "[ERROR] /ROOT/J.java:[2,16] cannot find symbol\n",
        )
        self.assertEqual(fixes, [])
        self.assertIn("d.getKind()", (root / "J.java").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
