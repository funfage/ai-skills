import tempfile
import unittest
from pathlib import Path

import simplify


class SimplifyTest(unittest.TestCase):
    def _run(self, source: str, dry_run: bool = False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "Demo.java"
            target.write_text(source, encoding="utf-8")
            stats = simplify.process(root, dry_run=dry_run, report_path=root / "report.json")
            return target.read_text(encoding="utf-8"), stats

    def test_removes_pure_label(self) -> None:
        text, stats = self._run("class A {\n    block3: {\n        int a = 1;\n    }\n}\n")
        self.assertNotIn("block3:", text)
        self.assertIn("int a = 1;", text)
        self.assertEqual(stats["rewritten"], 0)
        self.assertEqual(stats["skipped"], 0)

    def test_rewrites_single_guard(self) -> None:
        source = (
            "class A {\n"
            "    void run() {\n"
            "        block10: {\n"
            "            init();\n"
            "            if (error == null) break block10;\n"
            "            handle(error);\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        text, stats = self._run(source)
        self.assertNotIn("block10:", text)
        self.assertNotIn("break block10", text)
        self.assertIn("if (error != null) {", text)
        self.assertIn("handle(error);", text)
        self.assertEqual(stats["rewritten"], 1)

    def test_keeps_multiple_breaks(self) -> None:
        source = (
            "class A {\n"
            "    void run() {\n"
            "        block2: {\n"
            "            if (a) break block2;\n"
            "            if (b) break block2;\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        text, stats = self._run(source)
        self.assertIn("block2:", text)
        self.assertEqual(stats["skipped"], 1)

    def test_keeps_break_inside_try(self) -> None:
        source = (
            "class A {\n"
            "    void run() {\n"
            "        block9: {\n"
            "            try {\n"
            "                if (in == null) break block9;\n"
            "            }\n"
            "            catch (Throwable t) {\n"
            "                throw t;\n"
            "            }\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        text, stats = self._run(source)
        self.assertIn("block9:", text)
        self.assertEqual(stats["skipped"], 1)

    def test_dry_run_does_not_write(self) -> None:
        source = "class A {\n    block9: {\n        int a = 1;\n    }\n}\n"
        text, stats = self._run(source, dry_run=True)
        self.assertIn("block9:", text)
        self.assertTrue(stats["dry_run"])

    def test_removes_braces_without_declaration(self) -> None:
        source = (
            "class A {\n"
            "    void run() {\n"
            "        block3: {\n"
            "            init();\n"
            "        }\n"
            "        done();\n"
            "    }\n"
            "}\n"
        )
        text, _ = self._run(source)
        self.assertEqual(
            text,
            "class A {\n"
            "    void run() {\n"
            "        init();\n"
            "        done();\n"
            "    }\n"
            "}\n",
        )

    def test_removes_braces_with_declaration(self) -> None:
        source = (
            "class A {\n"
            "    void run() {\n"
            "        block3: {\n"
            "            int a = 1;\n"
            "            init(a);\n"
            "        }\n"
            "        done();\n"
            "    }\n"
            "}\n"
        )
        text, _ = self._run(source)
        self.assertEqual(
            text,
            "class A {\n"
            "    void run() {\n"
            "        int a = 1;\n"
            "        init(a);\n"
            "        done();\n"
            "    }\n"
            "}\n",
        )

    def test_keeps_braces_on_name_conflict(self) -> None:
        source = (
            "class A {\n"
            "    void run() {\n"
            "        block3: {\n"
            "            int a = 1;\n"
            "            init(a);\n"
            "        }\n"
            "        int a = 2;\n"
            "        done(a);\n"
            "    }\n"
            "}\n"
        )
        text, _ = self._run(source)
        self.assertEqual(
            text,
            "class A {\n"
            "    void run() {\n"
            "        {\n"
            "            int a = 1;\n"
            "            init(a);\n"
            "        }\n"
            "        int a = 2;\n"
            "        done(a);\n"
            "    }\n"
            "}\n",
        )

    def test_return_is_not_a_declaration(self) -> None:
        source = (
            "class A {\n"
            "    int run() {\n"
            "        block3: {\n"
            "            return value;\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        text, _ = self._run(source)
        self.assertNotIn("        {", text)
        self.assertIn("        return value;", text)

    def test_guard_without_declaration_removes_wrapper(self) -> None:
        source = (
            "class A {\n"
            "    void run() {\n"
            "        block10: {\n"
            "            init();\n"
            "            if (error == null) break block10;\n"
            "            handle(error);\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        text, _ = self._run(source)
        self.assertEqual(
            text,
            "class A {\n"
            "    void run() {\n"
            "        init();\n"
            "        if (error != null) {\n"
            "            handle(error);\n"
            "        }\n"
            "    }\n"
            "}\n",
        )

    def test_guard_with_name_conflict_keeps_wrapper(self) -> None:
        source = (
            "class A {\n"
            "    void run() {\n"
            "        block10: {\n"
            "            int a = 1;\n"
            "            if (error == null) break block10;\n"
            "            handle(error, a);\n"
            "        }\n"
            "        int a = 2;\n"
            "    }\n"
            "}\n"
        )
        text, _ = self._run(source)
        self.assertEqual(
            text,
            "class A {\n"
            "    void run() {\n"
            "        {\n"
            "            int a = 1;\n"
            "            if (error != null) {\n"
            "                handle(error, a);\n"
            "            }\n"
            "        }\n"
            "        int a = 2;\n"
            "    }\n"
            "}\n",
        )

    def test_guard_with_declaration_removes_wrapper(self) -> None:
        source = (
            "class A {\n"
            "    void run() {\n"
            "        block10: {\n"
            "            int a = 1;\n"
            "            if (error == null) break block10;\n"
            "            handle(error, a);\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        text, _ = self._run(source)
        self.assertEqual(
            text,
            "class A {\n"
            "    void run() {\n"
            "        int a = 1;\n"
            "        if (error != null) {\n"
            "            handle(error, a);\n"
            "        }\n"
            "    }\n"
            "}\n",
        )


if __name__ == "__main__":
    unittest.main()
