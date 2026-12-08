from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from analyze_impact import analyze  # noqa: E402
from common import collect_diff, preflight  # noqa: E402
from extract_changes import extract_changes  # noqa: E402
from render_excel import render_excel  # noqa: E402
from render_html import render_html  # noqa: E402
from render_markdown import render_markdown  # noqa: E402


class ImpactAnalysisTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self._write("src/main/java/demo/DemoService.java", """
package demo;
public interface DemoService {
    void pay(String orderSn);
}
""")
        self._write("src/main/java/demo/DemoServiceImpl.java", """
package demo;
import org.springframework.stereotype.Service;
@Service
public class DemoServiceImpl implements DemoService {
    public void pay(String orderSn) {
        System.out.println(orderSn);
    }
}
""")
        self._write("src/main/java/demo/DemoController.java", """
package demo;
import org.springframework.web.bind.annotation.*;
@RestController
public class DemoController {
    private DemoService demoService;
    @GetMapping("/demo/pay")
    public void pay() {
        demoService.pay("1");
    }
}
""")
        self._write("src/main/resources/application.yml", """
alipay:
  returnUrl: http://old
""")
        self._git("init", "-q")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "Test")
        self._git("add", ".")
        self._git("commit", "-qm", "base")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write(self, rel: str, text: str) -> None:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.strip() + "\n", encoding="utf-8")

    def _git(self, *args: str) -> str:
        proc = subprocess.run(["git", *args], cwd=self.repo, text=True, capture_output=True, check=True)
        return proc.stdout.strip()

    def test_extract_and_analyze(self) -> None:
        self._write("src/main/java/demo/DemoService.java", """
package demo;
public interface DemoService {
    void pay(String orderSn);
    String getOrderByOrderSn(String orderSn);
}
""")
        self._write("src/main/java/demo/DemoServiceImpl.java", """
package demo;
import org.springframework.stereotype.Service;
@Service
public class DemoServiceImpl implements DemoService {
    public void pay(String orderSn) {
        getOrderByOrderSn(orderSn);
    }
    public String getOrderByOrderSn(String orderSn) {
        return orderSn;
    }
}
""")
        self._write("src/main/java/demo/DemoController.java", """
package demo;
import org.springframework.web.bind.annotation.*;
@RestController
public class DemoController {
    private DemoService demoService;
    @GetMapping("/demo/pay2")
    public void pay() {
        demoService.getOrderByOrderSn("1");
    }
}
""")
        self._write("src/main/resources/application.yml", """
alipay:
  returnUrl: http://new
""")
        self._git("add", ".")
        self._git("commit", "-qm", "head")

        info = preflight(self.repo, "HEAD~1", "HEAD")
        context = collect_diff(self.repo, info)
        changes = extract_changes(context)
        names = {(item["type"], item["name"]) for item in changes}
        self.assertIn(("method", "getOrderByOrderSn"), names)
        self.assertIn(("config", "alipay.returnUrl"), names)
        self.assertIn(("api", "GetMapping /demo/pay2"), names)

        report = analyze(context, changes, self.repo)
        objects = {item["object"] for item in report["impacts"]}
        self.assertIn("getOrderByOrderSn", objects)
        self.assertIn("alipay.returnUrl", objects)
        self.assertTrue(any(item["file"].endswith("DemoController.java") for item in report["impacts"]))
        self.assertTrue(any(item["file"].endswith("DemoServiceImpl.java") for item in report["impacts"]))
        self.assertGreaterEqual(report["summary"]["p0"], 1)

        out = self.repo / "out"
        render_markdown(report, SCRIPTS.parent / "templates/markdown/impact-report.md.j2", out / "impact.md")
        render_html(report, SCRIPTS.parent / "templates/html/impact-report.html.j2", out / "impact.html")
        render_excel(report, out / "impact.xlsx", SCRIPTS.parent / "templates/excel/excel_style.yaml")
        self.assertIn("影响清单", (out / "impact.md").read_text(encoding="utf-8"))
        self.assertIn("<html", (out / "impact.html").read_text(encoding="utf-8"))
        self.assertTrue((out / "impact.xlsx").stat().st_size > 0)


if __name__ == "__main__":
    unittest.main()
