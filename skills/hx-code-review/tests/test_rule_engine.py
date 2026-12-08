from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from rule_engine import scan  # noqa: E402


class RuleEngineTest(unittest.TestCase):
    def test_java_rules_hit_added_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/Demo.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class Demo {",
                        "  public void run() {",
                        "    try {",
                        "      work();",
                        "    } catch (Exception e) {",
                        "      e.printStackTrace();",
                        "    }",
                        "    System.out.println(\"done\");",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/Demo.java",
                        "added_lines": [6, 8],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            rule_ids = {f["rule_id"] for f in findings}
            self.assertIn("JS-001", rule_ids)
            self.assertIn("JS-002", rule_ids)
            self.assertTrue(all(f["file"].endswith("Demo.java") for f in findings))

    def test_loop_write_rule_hits_added_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/StockService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class StockService {",
                        "  public void reduce(List<Item> items) {",
                        "    for (Item item : items) {",
                        "      stockMapper.reduceSkuStock(item.getId(), item.getQuantity());",
                        "    }",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/StockService.java",
                        "added_lines": [3, 4],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            self.assertIn("JS-018", {f["rule_id"] for f in findings})

    def test_test_paths_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/test/java/com/example/DemoTest.java"
            source.parent.mkdir(parents=True)
            source.write_text("System.out.println(\"test\");\n", encoding="utf-8")
            context = {
                "files": [
                    {
                        "path": "src/test/java/com/example/DemoTest.java",
                        "added_lines": [1],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            self.assertEqual(findings, [])

    def test_method_scope_does_not_cross_methods(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/ScopeDemo.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class ScopeDemo {",
                        "  public void first() {",
                        "    for (int i = 0; i < 3; i++) {",
                        "      work();",
                        "    }",
                        "  }",
                        "  public void second() {",
                        "    mapper.updateStock();",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/ScopeDemo.java",
                        "added_lines": [3],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            self.assertNotIn("JS-018", {f["rule_id"] for f in findings})

    def test_banking_money_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/MoneyService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class MoneyService {",
                        "  public void calc() {",
                        "    double totalAmount = 0.0;",
                        "    BigDecimal fee = new BigDecimal(0.1);",
                        "    BigDecimal avg = fee.divide(new BigDecimal(\"3\"));",
                        "    BigDecimal rounded = fee.setScale(2);",
                        "    boolean same = fee.equals(avg);",
                        "    if (fee == avg) {",
                        "      log.info(\"x\");",
                        "    }",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/MoneyService.java",
                        "added_lines": [3, 4, 5, 6, 7, 8],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            rule_ids = {f["rule_id"] for f in findings}
            for expected in ("BM-001", "BM-002", "BM-003", "BM-004", "BM-005", "BM-006"):
                self.assertIn(expected, rule_ids)

    def test_banking_accounting_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/LedgerService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class LedgerService {",
                        "  public void posting(Ledger l) {",
                        "    ledgerMapper.insert(l);",
                        "    balanceMapper.update(l);",
                        "  }",
                        "  @Transactional",
                        "  public void settle(Ledger l) {",
                        "    ledgerMapper.insert(l);",
                        "    balanceMapper.update(l);",
                        "  }",
                        "  public void reverse(String id) {",
                        "    ledgerMapper.insert(new Ledger());",
                        "  }",
                        "  @Transactional",
                        "  public void callRemote() {",
                        "    try {",
                        "      restTemplate.getForObject(\"x\", String.class);",
                        "    } catch (Exception e) {",
                        "      log.warn(\"x\");",
                        "    }",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/LedgerService.java",
                        "added_lines": list(range(3, 21)),
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            rule_ids = {f["rule_id"] for f in findings}
            for expected in ("BA-001", "BA-002", "BA-003", "BA-006", "BA-007"):
                self.assertIn(expected, rule_ids)
            ba001_lines = {f["line"] for f in findings if f["rule_id"] == "BA-001"}
            self.assertTrue(ba001_lines)
            self.assertTrue(all(line <= 4 for line in ba001_lines))

    def test_class_level_transaction_suppresses_multi_write_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/BatchService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "@Transactional",
                        "public class BatchService {",
                        "  public void post() {",
                        "    ledgerMapper.insert();",
                        "    balanceMapper.update();",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/BatchService.java",
                        "added_lines": [4, 5],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            self.assertNotIn("BA-001", {f["rule_id"] for f in findings})

    def test_hardcoded_url_rule_skips_comments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/RemoteService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class RemoteService {",
                        "  public void call() {",
                        "    registry.addMapping(\"/**\").allowedOriginPatterns(\"http://localhost:*\");",
                        "    // http://legacy-pay:8080/api",
                        "    String url = \"http://10.1.2.3:8080/api\";",
                        "    restTemplate.getForObject(url, String.class);",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/RemoteService.java",
                        "added_lines": [3, 4, 5, 6],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            ms005 = [f for f in findings if f["rule_id"] == "MS-005"]
            self.assertEqual([f["line"] for f in ms005], [5])

    def test_method_declaration_is_not_counted_as_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/Cleanup.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class Cleanup {",
                        "  private static void deleteQuietly(Path path) {",
                        "    Files.deleteIfExists(path);",
                        "  }",
                        "  public void cleanup() {",
                        "    deleteQuietly(path);",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/Cleanup.java",
                        "added_lines": list(range(1, 9)),
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            self.assertNotIn("BA-001", {f["rule_id"] for f in findings})

    def test_method_declaration_is_not_reported_as_business_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/AccountService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class AccountService {",
                        "  public void updateAccount(String id) {",
                        "    accountRepository.save(new Account());",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            rule_dir = repo / "rules"
            rule_dir.mkdir()
            (rule_dir / "test.yaml").write_text(
                "version: 1\n"
                "rules:\n"
                "  - id: TEST-DECL\n"
                "    title: 方法声明不应作为业务写操作\n"
                "    severity: low\n"
                "    category: 测试\n"
                "    applies_to: [\".java\"]\n"
                "    scope: method\n"
                "    method_name: '(?i)update'\n"
                "    pattern: 'update\\w*\\s*\\('\n"
                "    enabled: true\n",
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/AccountService.java",
                        "added_lines": list(range(1, 6)),
                    }
                ]
            }
            findings = scan(repo, context, rule_dir)
            self.assertEqual([f for f in findings if f["rule_id"] == "TEST-DECL"], [])

    def test_controller_is_not_reported_by_accounting_idempotency_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/AccountController.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "@RestController",
                        "public class AccountController {",
                        "  public void updateAccountStatus(String id) {",
                        "    accountService.updateStatus(id);",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/AccountController.java",
                        "added_lines": list(range(1, 7)),
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            self.assertNotIn("BA-002", {f["rule_id"] for f in findings})

    def test_optional_branches_are_not_multiple_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/SequenceService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class SequenceService {",
                        "  public Long next() {",
                        "    return sequenceRepository.findById(1L)",
                        "        .map(sequence -> sequenceRepository.save(sequence))",
                        "        .orElseGet(() -> sequenceRepository.save(new Sequence()));",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/SequenceService.java",
                        "added_lines": list(range(1, 8)),
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            self.assertNotIn("BA-001", {f["rule_id"] for f in findings})

    def test_distributed_lock_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/LockService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class LockService {",
                        "  public void lock(String key) {",
                        "    Boolean ok = redisTemplate.opsForValue().setIfAbsent(key, \"1\");",
                        "    if (Boolean.TRUE.equals(ok)) {",
                        "      redisTemplate.expire(key, 30, TimeUnit.SECONDS);",
                        "    }",
                        "  }",
                        "  public void safe(String key) {",
                        "    redisTemplate.opsForValue().setIfAbsent(key, \"1\", 30, TimeUnit.SECONDS);",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/LockService.java",
                        "added_lines": list(range(3, 11)),
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            ms011 = [f for f in findings if f["rule_id"] == "MS-011"]
            self.assertEqual([f["line"] for f in ms011], [3])

    def test_microservice_security_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/SecurityConfig.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class SecurityConfig {",
                        "  public SecurityFilterChain filterChain(HttpSecurity http) throws Exception {",
                        "    http.authorizeRequests()",
                        "        .antMatchers(\"/**\")",
                        "        .permitAll();",
                        "    return http.build();",
                        "  }",
                        "  public String current(HttpServletRequest request) {",
                        "    return request.getHeader(\"X-User-Id\");",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/SecurityConfig.java",
                        "added_lines": list(range(3, 11)),
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            rule_ids = {f["rule_id"] for f in findings}
            self.assertIn("MS-015", rule_ids)
            self.assertIn("MS-016", rule_ids)

    def test_microservice_thread_pool_and_async_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/AsyncConfig.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class AsyncConfig {",
                        "  public ExecutorService build() {",
                        "    return Executors.newFixedThreadPool(10);",
                        "  }",
                        "}",
                        "public class AsyncService {",
                        "  @Async",
                        "  public void run() {",
                        "    try { work(); } catch (Exception e) { }",
                        "  }",
                        "  @Async",
                        "  public void ok() {",
                        "    try { work(); } catch (Exception e) { log.error(\"x\", e); }",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/AsyncConfig.java",
                        "added_lines": list(range(1, 16)),
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            rule_ids = {f["rule_id"] for f in findings}
            self.assertIn("MS-020", rule_ids)
            self.assertIn("MS-021", rule_ids)
            ms021_lines = [f["line"] for f in findings if f["rule_id"] == "MS-021"]
            self.assertEqual(ms021_lines, [9])

    def test_sql_rule_ignores_value_annotations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/Config.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class Config {",
                        "  @Value(\"${spring.application.ok}\")",
                        "  private String ok;",
                        "  public String sql(String id) {",
                        "    return \"select * from t where id = ${id}\";",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/Config.java",
                        "added_lines": list(range(1, 8)),
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            sql001_lines = [f["line"] for f in findings if f["rule_id"] == "SQL-001"]
            self.assertEqual(sql001_lines, [5])


if __name__ == "__main__":
    unittest.main()
