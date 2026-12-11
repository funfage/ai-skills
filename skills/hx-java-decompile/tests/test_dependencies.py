"""依赖解析与可编译工程生成测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import decompile  # noqa: E402


def make_jar(path: Path, entries: dict[str, bytes]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return path


def fake_class(major: int = 61) -> bytes:
    return b"\xca\xfe\xba\xbe\x00\x00" + major.to_bytes(2, "big") + b"\x00\x00\x00\x00"


class DependencyInfoTest(unittest.TestCase):
    def test_pom_properties(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            jar = make_jar(
                Path(tmp) / "spring-core-6.1.0.jar",
                {
                    "META-INF/maven/org.springframework/spring-core/pom.properties": (
                        b"groupId=org.springframework\nartifactId=spring-core\nversion=6.1.0\n"
                    )
                },
            )
            info = decompile.read_dependency_info(jar)
            self.assertEqual(info["groupId"], "org.springframework")
            self.assertEqual(info["artifactId"], "spring-core")
            self.assertEqual(info["version"], "6.1.0")
            self.assertEqual(info["source"], "pom.properties")

    def test_manifest_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            jar = make_jar(
                Path(tmp) / "custom.jar",
                {
                    "META-INF/MANIFEST.MF": (
                        b"Manifest-Version: 1.0\r\nImplementation-Title: custom\r\n"
                        b"Implementation-Version: 2.3.4\r\n\r\n"
                    )
                },
            )
            info = decompile.read_dependency_info(jar)
            self.assertEqual(info["artifactId"], "custom")
            self.assertEqual(info["version"], "2.3.4")
            self.assertEqual(info["source"], "manifest")
            self.assertEqual(info["groupId"], "local")

    def test_filename_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            jar = make_jar(Path(tmp) / "legacy-sdk-1.2.3.jar", {})
            info = decompile.read_dependency_info(jar)
            self.assertEqual(info["artifactId"], "legacy-sdk")
            self.assertEqual(info["version"], "1.2.3")
            self.assertEqual(info["source"], "filename")

    def test_sanitize_illegal_coordinates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            jar = make_jar(
                Path(tmp) / "x.jar",
                {
                    "META-INF/maven/com demo/lib name/pom.properties": (
                        b"groupId=com demo\nartifactId=lib name\nversion=1.0\n"
                    )
                },
            )
            info = decompile.read_dependency_info(jar)
            self.assertEqual(info["groupId"], "com-demo")
            self.assertEqual(info["artifactId"], "lib-name")


class CollectTest(unittest.TestCase):
    def test_collects_boot_and_web_lib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "BOOT-INF" / "lib").mkdir(parents=True)
            (root / "WEB-INF" / "lib").mkdir(parents=True)
            make_jar(root / "BOOT-INF" / "lib" / "b.jar", {})
            make_jar(root / "BOOT-INF" / "lib" / "a.jar", {})
            make_jar(root / "WEB-INF" / "lib" / "c.jar", {})
            jars = decompile.collect_dependency_jars(root)
            self.assertEqual([jar.name for jar in jars], ["a.jar", "b.jar", "c.jar"])

    def test_select_by_pattern(self) -> None:
        jars = [Path("spring-core-6.1.jar"), Path("mybatis-3.5.jar")]
        selected = decompile.select_dependency_jars(jars, "spring,MYBATIS")
        self.assertEqual(len(selected), 2)
        self.assertEqual(decompile.select_dependency_jars(jars, "none"), [])


class ProjectTest(unittest.TestCase):
    def test_generate_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "out"
            class_root = root / "classes"
            (class_root / "com" / "demo").mkdir(parents=True)
            (class_root / "com" / "demo" / "App.class").write_bytes(fake_class(61))
            (class_root / "application.yml").write_text("demo: true\n", encoding="utf-8")
            dependency_jar = make_jar(
                root / "demo-lib-1.0.jar",
                {
                    "META-INF/maven/com.demo/demo-lib/pom.properties": (
                        b"groupId=com.demo\nartifactId=demo-lib\nversion=1.0\n"
                    )
                },
            )
            dependency = decompile.read_dependency_info(dependency_jar)
            sources = root / "sources"
            sources.mkdir()
            (sources / "Demo.java").write_text(
                "import lombok.Generated;\n"
                "public class Demo {\n"
                "    @Generated\n"
                "    public Demo() {}\n"
                "}\n",
                encoding="utf-8",
            )
            result = decompile.generate_project(out, class_root, [dependency], sources, "app")

            pom = (out / "project" / "pom.xml").read_text(encoding="utf-8")
            self.assertIn("<artifactId>demo-lib</artifactId>", pom)
            self.assertIn("<groupId>com.demo</groupId>", pom)
            self.assertIn("<maven.compiler.release>17</maven.compiler.release>", pom)
            self.assertIn("<sourceDirectory>src/main/java</sourceDirectory>", pom)
            self.assertIn("file://${project.basedir}/local-repo", pom)

            build_source = (out / "project" / "src" / "main" / "java" / "Demo.java").read_text(encoding="utf-8")
            self.assertNotIn("import lombok.Generated;", build_source)
            self.assertNotIn("@Generated", build_source)
            self.assertEqual(result["lombok_stripped"], 1)
            self.assertEqual(result["source_count"], 1)

            repo_jar = out / "project" / "local-repo" / "com" / "demo" / "demo-lib" / "1.0" / "demo-lib-1.0.jar"
            self.assertTrue(repo_jar.is_file())
            repo_pom = repo_jar.with_suffix(".pom")
            self.assertTrue(repo_pom.is_file())
            self.assertIn("<artifactId>demo-lib</artifactId>", repo_pom.read_text(encoding="utf-8"))

            self.assertTrue((out / "project" / "src" / "main" / "resources" / "application.yml").is_file())
            self.assertFalse(
                (out / "project" / "src" / "main" / "resources" / "com" / "demo" / "App.class").exists()
            )
            self.assertEqual(result["dependency_count"], 1)
            self.assertEqual(result["resource_count"], 1)
            script = (out / "project" / "install-to-m2.sh").read_text(encoding="utf-8")
            self.assertIn("mvn install:install-file", script)

    def test_duplicate_coordinates_are_merged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jar = make_jar(root / "a.jar", {})
            dependencies = [
                {"path": jar, "groupId": "g", "artifactId": "a", "version": "1", "source": "filename"},
                {"path": jar, "groupId": "g", "artifactId": "a", "version": "1", "source": "filename"},
            ]
            self.assertEqual(len(decompile.unique_dependencies(dependencies)), 1)


class CommandTest(unittest.TestCase):
    def test_extraclasspath_appended(self) -> None:
        command = decompile.cfr_command(
            "java",
            Path("cfr.jar"),
            Path("app.jar"),
            Path("sources"),
            extra_classpath=[Path("lib/a.jar"), Path("lib/b.jar")],
        )
        self.assertIn("--extraclasspath", command)
        value = command[command.index("--extraclasspath") + 1]
        self.assertEqual(value, os.pathsep.join(["lib/a.jar", "lib/b.jar"]))


if __name__ == "__main__":
    unittest.main()
