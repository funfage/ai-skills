"""hx-java-decompile 脚本级测试。"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "decompile.py"
FAKE_CLASS = b"\xca\xfe\xba\xbe\x00\x00\x00\x37"


def make_jar(path: Path, entries: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)


def run_script(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=str(cwd),
        text=True,
        capture_output=True,
    )


class ListOnlyTest(unittest.TestCase):
    def test_plain_jar_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jar = root / "demo.jar"
            make_jar(
                jar,
                {
                    "META-INF/MANIFEST.MF": b"Manifest-Version: 1.0\r\nMain-Class: com.demo.Main\r\n\r\n",
                    "com/demo/Main.class": FAKE_CLASS,
                    "com/demo/a.class": FAKE_CLASS,
                },
            )
            proc = run_script([str(jar), "-o", "out", "--list-only"], root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            index = (root / "out" / "INDEX.md").read_text(encoding="utf-8")
            self.assertIn("com.demo.Main", index)
            self.assertIn("混淆提示", index)
            data = json.loads((root / "out" / "decompile.json").read_text(encoding="utf-8"))
            self.assertEqual(data["class_count"], 2)
            self.assertEqual(data["main_class"], "com.demo.Main")
            self.assertEqual(data["entry_candidates"], ["com/demo/Main.class"])
            self.assertEqual(data["obfuscated_classes"], 1)
            self.assertIn("Java 11", data["java_version_hint"])
            self.assertEqual(data["unpacked"], "unpacked")

    def test_fat_jar_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jar = root / "app.jar"
            make_jar(
                jar,
                {
                    "BOOT-INF/classes/com/demo/AppApplication.class": FAKE_CLASS,
                    "BOOT-INF/lib/dep.jar": b"PK\x05\x06" + b"\x00" * 18,
                },
            )
            proc = run_script([str(jar), "-o", "out", "--list-only"], root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads((root / "out" / "decompile.json").read_text(encoding="utf-8"))
            self.assertTrue(data["is_fat_jar"])
            self.assertEqual(data["nested_jars"], ["BOOT-INF/lib/dep.jar"])
            self.assertIn("BOOT-INF/classes/com/demo/AppApplication.class", data["entry_candidates"])

    def test_aar_uses_classes_jar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inner_jar = root / "classes.jar"
            make_jar(inner_jar, {"com/demo/Lib.class": FAKE_CLASS})
            aar = root / "lib.aar"
            with zipfile.ZipFile(aar, "w") as archive:
                archive.writestr("classes.jar", inner_jar.read_bytes())
                archive.writestr("AndroidManifest.xml", b"<manifest/>")
            proc = run_script([str(aar), "-o", "out", "--list-only"], root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads((root / "out" / "decompile.json").read_text(encoding="utf-8"))
            self.assertEqual(data["class_count"], 1)
            self.assertEqual(data["unpacked"], "unpacked-classes")

    def test_missing_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_script(["nope.jar"], Path(tmp))
            self.assertEqual(proc.returncode, 2)


@unittest.skipUnless(
    shutil.which("javac") and shutil.which("jar") and shutil.which("java"),
    "需要 JDK（javac/jar/java）",
)
class RealDecompileTest(unittest.TestCase):
    def test_decompile_hello_jar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "src"
            classes_dir = root / "classes"
            source_dir.mkdir()
            classes_dir.mkdir()
            (source_dir / "Hello.java").write_text(
                "public class Hello {\n"
                "    public static void main(String[] args) {\n"
                '        System.out.println("hello");\n'
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            subprocess.run(
                ["javac", "-d", str(classes_dir), str(source_dir / "Hello.java")],
                check=True,
                text=True,
                capture_output=True,
            )
            jar_path = root / "hello.jar"
            subprocess.run(
                ["jar", "cf", str(jar_path), "-C", str(classes_dir), "."],
                check=True,
                text=True,
                capture_output=True,
            )

            proc = run_script([str(jar_path), "-o", "out"], root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads((root / "out" / "decompile.json").read_text(encoding="utf-8"))
            self.assertEqual(data["class_count"], 1)
            self.assertGreaterEqual(data["decompiled_java_count"], 1)
            sources = list((root / "out" / "sources").rglob("Hello.java"))
            self.assertTrue(sources, "未产出 Hello.java")
            self.assertIn("class Hello", sources[0].read_text(encoding="utf-8"))
            self.assertTrue((root / "out" / "cfr.log").is_file())


if __name__ == "__main__":
    unittest.main()
