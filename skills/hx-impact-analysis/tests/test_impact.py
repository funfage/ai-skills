from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from analyze_impact import analyze  # noqa: E402
from common import collect_diff, preflight  # noqa: E402
from extract_changes import extract_changes  # noqa: E402
from flow_compare import build_flow_report, render_ai_context  # noqa: E402
from render_excel import render_excel, render_flow_excel  # noqa: E402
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

    def test_flow_compare(self) -> None:
        self._write("src/main/java/com/demo/old/OldController.java", """
package com.demo.old;
import org.springframework.web.bind.annotation.*;
@RestController
@RequestMapping("/old")
public class OldController {
    private OldService oldService;
    @GetMapping("/pay")
    public String pay(String token) {
        return oldService.pay(token);
    }
}
""")
        self._write("src/main/java/com/demo/old/OldService.java", """
package com.demo.old;
import org.springframework.beans.factory.annotation.Value;
public class OldService implements PayHandler {
    private static final String TRADE_CODE = "OLD001";
    @Value("${demo.channel}")
    private String channel;
    public String pay(String token) {
        return channel + token;
    }
}
""")
        self._write("src/main/java/com/demo/old/PayHandler.java", """
package com.demo.old;
public interface PayHandler {
    String pay(String token);
}
""")
        self._write("src/main/java/com/demo/new/ExternalController.java", """
package com.demo.new;
import org.springframework.web.bind.annotation.*;
@RestController
@RequestMapping("/external")
public class ExternalController {
    private ExternalService externalService;
    @PostMapping("/pay")
    public String pay(String token) {
        return externalService.pay(token);
    }
}
""")
        self._write("src/main/java/com/demo/new/ExternalService.java", """
package com.demo.new;
import org.springframework.beans.factory.annotation.Value;
public class ExternalService {
    private static final String TRADE_CODE = "NEW001";
    @Value("${demo.channel}")
    private String channel;
    public String pay(String token) {
        return channel + token;
    }
}
""")
        self._write("src/main/resources/mapper/OldMapper.xml", """
<mapper namespace="com.demo.old.OldMapper">
  <select id="query">select * from t_order where id = 1</select>
</mapper>
""")
        self._write("src/main/resources/mapper/ExternalMapper.xml", """
<mapper namespace="com.demo.new.ExternalMapper">
  <select id="query">select * from t_order where id = 1</select>
</mapper>
""")
        self._write("src/main/resources/application.yml", """
demo:
  channel: shared
  extra: value
""")
        flow_path = self.repo / "flow.yaml"
        flow_path.write_text(
            "old_flow:\n"
            "  name: 旧流程\n"
            "  entries: [OldController]\n"
            "  packages: [com.demo.old]\n"
            "new_flow:\n"
            "  name: 新流程\n"
            "  entries: [ExternalController]\n"
            "  packages: [com.demo.new]\n"
            "dimensions: [入口, 处理流程, 交易码, 复用性]\n",
            encoding="utf-8",
        )

        report = build_flow_report(self.repo, yaml.safe_load(flow_path.read_text(encoding="utf-8")))

        self.assertEqual(report["mode"], "flow-compare")
        self.assertGreaterEqual(report["flows"]["old"]["file_count"], 3)
        self.assertGreaterEqual(report["flows"]["new"]["file_count"], 3)
        changed = {(item["kind"], item["name"]) for item in report["diff"]["changed"]}
        self.assertIn(("constant", "TRADE_CODE"), changed)
        shared = {(item["kind"], item["name"], item["risk"]) for item in report["shared_dependencies"]}
        self.assertIn(("数据库表", "t_order", "P0"), shared)
        self.assertIn(("配置键", "demo.channel", "P0"), shared)
        self.assertEqual(report["summary"]["risk"], "高")
        dimensions = {item["name"]: item for item in report["dimensions"]}
        self.assertIn("TRADE_CODE", dimensions["交易码"]["old"])
        self.assertIn("TRADE_CODE", dimensions["交易码"]["new"])
        self.assertGreater(len(dimensions["复用性"]["common"]), 0)

        self.assertIn("flowchart LR", report["graphs"]["old"]["mermaid"])
        self.assertIn("OldController", report["graphs"]["old"]["mermaid"])
        self.assertIn("-->", report["graphs"]["old"]["mermaid"])
        self.assertIn("t_order", report["graphs"]["shared"]["mermaid"])
        self.assertGreater(report["graphs"]["old"]["edges"], 0)

        relations = report["type_relations"]["old"]
        old_service = next(item for item in relations["types"] if item["class"] == "OldService")
        self.assertIn("PayHandler", old_service["implements"])
        self.assertIn("OldService", relations["implementations"]["PayHandler"])
        pay_handler = next(item for item in relations["types"] if item["class"] == "PayHandler")
        self.assertEqual(pay_handler["kind"], "interface")
        self.assertIn("pay", [item["name"] for item in pay_handler["interface_methods"]])

        context_text = render_ai_context(report)
        self.assertIn("类型关系", context_text)
        self.assertIn("PayHandler", context_text)
        self.assertIn("OldService", context_text)

        out = self.repo / "flow-out"
        out.mkdir(parents=True, exist_ok=True)
        (out / "flow-ai-context.md").write_text(context_text, encoding="utf-8")
        render_markdown(report, SCRIPTS.parent / "templates/markdown/flow-compare-report.md.j2", out / "flow.md")
        render_html(
            report,
            SCRIPTS.parent / "templates/html/flow-compare-report.html.j2",
            out / "flow.html",
            asset_dir=SCRIPTS.parent / "templates/html/assets",
        )
        render_flow_excel(report, out / "flow.xlsx", SCRIPTS.parent / "templates/excel/excel_style.yaml")
        markdown_text = (out / "flow.md").read_text(encoding="utf-8")
        html_text = (out / "flow.html").read_text(encoding="utf-8")
        self.assertIn("共享依赖", markdown_text)
        self.assertIn("```mermaid", markdown_text)
        self.assertIn('class="mermaid"', html_text)
        self.assertIn("assets/mermaid.min.js", html_text)
        self.assertTrue((out / "assets/mermaid.min.js").stat().st_size > 0)
        self.assertTrue((out / "flow.xlsx").stat().st_size > 0)


if __name__ == "__main__":
    unittest.main()
