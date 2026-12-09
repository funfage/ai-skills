import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, *args], capture_output=True, text=True
    )


class ContextToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "demo"
        self.repo.mkdir()
        subprocess.run(["git", "-C", str(self.repo), "init", "-b", "master"], check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(self.repo), "config", "user.email", "review@example.com"],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(self.repo), "config", "user.name", "Review Test"],
            check=True,
        )
        controller = self.repo / "src/main/java/com/example/DemoController.java"
        controller.parent.mkdir(parents=True)
        controller.write_text(
            "package com.example;\n"
            "import java.util.Map;\n"
            "@RestController\n"
            "@RequestMapping(\"/api/demo\")\n"
            "public class DemoController {\n"
            "  private final DemoService demoService;\n"
            "  @PostMapping(\"/run\")\n"
            "  public Map<String, Object> run() {\n"
            "    return demoService.run();\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        service = self.repo / "src/main/java/com/example/DemoService.java"
        service.write_text(
            "package com.example;\n"
            "import java.util.Map;\n"
            "public class DemoService {\n"
            "  public Map<String, Object> run() {\n"
            "    return Map.of();\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        config = self.repo / "src/main/resources/application.yml"
        config.parent.mkdir(parents=True)
        config.write_text("server:\n  port: 8080\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", str(self.repo), "commit", "-m", "init"],
            check=True,
            capture_output=True,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_index_and_call_graph(self) -> None:
        index_path = Path(self.tmp.name) / "index.json"
        result = _run(
            str(ROOT / "scripts/index_repo.py"),
            "--repo",
            str(self.repo),
            "--head",
            "master",
            "--out",
            str(index_path),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        index = json.loads(index_path.read_text(encoding="utf-8"))
        self.assertEqual(index["stats"]["endpoints"], 1)
        self.assertTrue(any(item.get("endpoints") for item in index["files"].values()))

        graph_path = Path(self.tmp.name) / "graph.json"
        result = _run(
            str(ROOT / "scripts/build_call_graph.py"),
            "--repo",
            str(self.repo),
            "--index",
            str(index_path),
            "--out",
            str(graph_path),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
        self.assertIn(
            "DemoController#run",
            (graph.get("callers") or {}).get("DemoService#run", []),
        )

    def test_context_pack_and_batches(self) -> None:
        pack_path = Path(self.tmp.name) / "context-pack.json"
        result = _run(
            str(ROOT / "scripts/select_context.py"),
            "--repo",
            str(self.repo),
            "--head",
            "master",
            "--out",
            str(pack_path),
            "--max-files",
            "10",
            "--max-chars",
            "20000",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        pack = json.loads(pack_path.read_text(encoding="utf-8"))
        self.assertTrue(pack["files"])
        self.assertTrue(any(item["path"].endswith("DemoController.java") for item in pack["files"]))

        batches = Path(self.tmp.name) / "batches"
        cache = Path(self.tmp.name) / "ai-cache.json"
        result = _run(
            str(ROOT / "scripts/run_batches.py"),
            "plan",
            "--context-pack",
            str(pack_path),
            "--out",
            str(batches),
            "--batch-size",
            "2",
            "--cache",
            str(cache),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads((batches / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["batches"])

        ai_dir = Path(self.tmp.name) / "ai-results"
        ai_dir.mkdir()
        first = json.loads((batches / "batch-001.json").read_text(encoding="utf-8"))
        target = first["files"][0]["path"]
        (ai_dir / "batch-001.json").write_text(
            json.dumps(
                {
                    "findings": [
                        {
                            "file": target,
                            "line": 1,
                            "severity": "medium",
                            "category": "测试",
                            "issue": "示例",
                            "evidence": "x",
                            "impact": "y",
                            "suggestion": "z",
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        merged = Path(self.tmp.name) / "ai-findings.json"
        result = _run(
            str(ROOT / "scripts/run_batches.py"),
            "merge",
            "--batches",
            str(batches),
            "--ai-dir",
            str(ai_dir),
            "--out",
            str(merged),
            "--cache",
            str(cache),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(merged.read_text(encoding="utf-8"))["findings"]), 1)

        result = _run(
            str(ROOT / "scripts/run_batches.py"),
            "plan",
            "--context-pack",
            str(pack_path),
            "--out",
            str(batches),
            "--batch-size",
            "2",
            "--cache",
            str(cache),
        )
        self.assertIn("缓存命中", result.stdout)

    def test_profile_report(self) -> None:
        out = Path(self.tmp.name) / "review"
        out.mkdir()
        (out / "timing.json").write_text(
            json.dumps({"preflight": 0.1, "collect": 0.2, "rules": 0.3, "merge": 0.0, "render": 0.1, "total": 0.7}),
            encoding="utf-8",
        )
        result = _run(str(ROOT / "scripts/profile_report.py"), str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0.70", result.stdout)


if __name__ == "__main__":
    unittest.main()
