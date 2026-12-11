from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from cache import FileCache
from rule_engine import load_rules, parse_java_methods, scan  # noqa: E402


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
            sql_lines = [f["line"] for f in findings if f["rule_id"] == "SQL-009"]
            self.assertEqual(sql_lines, [5])
            self.assertEqual([f for f in findings if f["rule_id"] == "SQL-001"], [])

    def test_accounting_rules_cover_mapper_update_balance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/TransferService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class TransferService {",
                        "  public void transfer(AccountMapper mapper, Account payer) {",
                        "    mapper.updateBalance(payer.getCardNo(), payer.getBalance().subtract(ONE));",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/TransferService.java",
                        "added_lines": [1, 2, 3, 4, 5],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules", profile="strict")
            rule_ids = {f["rule_id"] for f in findings}
            self.assertIn("BA-009", rule_ids)
            self.assertIn("BA-002", rule_ids)

    def test_money_rule_covers_field_declaration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/Wallet.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "public class Wallet {\n  private double amount;\n}\n",
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/Wallet.java",
                        "added_lines": [1, 2, 3],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules", profile="strict")
            self.assertIn("BM-001", {f["rule_id"] for f in findings})

    def test_ai_first_profile_skips_hint_rules(self) -> None:
        ai_first, manual = load_rules(ROOT / "rules", "ai-first")
        ai_ids = {rule["id"] for rule in ai_first}
        self.assertNotIn("BM-002", ai_ids)
        self.assertNotIn("JS-004", ai_ids)
        self.assertNotIn("SQL-002", ai_ids)
        self.assertIn("BM-001", ai_ids)
        self.assertIn("SQL-001", ai_ids)
        self.assertTrue(manual)

        strict_ids = {rule["id"] for rule in load_rules(ROOT / "rules", "strict")[0]}
        self.assertIn("BM-002", strict_ids)
        self.assertIn("JS-004", strict_ids)

    def test_enable_rules_restores_hint_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/MoneyService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class MoneyService {",
                        "  public void compare(BigDecimal amount, BigDecimal limit) {",
                        "    if (amount == limit) {",
                        "      return;",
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
                        "added_lines": list(range(1, 8)),
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules", profile="ai-first")
            self.assertNotIn("BM-002", {f["rule_id"] for f in findings})

            findings = scan(
                repo,
                context,
                ROOT / "rules",
                profile="ai-first",
                enable_rules=["BM-002"],
            )
            bm002 = [f for f in findings if f["rule_id"] == "BM-002"]
            self.assertTrue(bm002)
            self.assertEqual(bm002[0]["rule_mode"], "hint")

            findings = scan(
                repo,
                context,
                ROOT / "rules",
                profile="ai-first",
                disable_rules=["BM-002"],
            )
            self.assertNotIn("BM-002", {f["rule_id"] for f in findings})

    def test_parser_supports_multiline_signature_and_types(self) -> None:
        lines = [
            "public class PayService extends BaseService implements PayHandler {",
            "  @Transactional(",
            "      rollbackFor = Exception.class",
            "  )",
            "  public BigDecimal transfer(",
            "      String from,",
            "      double amount",
            "  ) throws Exception {",
            "    BigDecimal fee = BigDecimal.ZERO;",
            "    return fee;",
            "  }",
            "}",
        ]
        methods = parse_java_methods(lines)
        self.assertEqual(len(methods), 1)
        method = methods[0]
        self.assertEqual(method["name"], "transfer")
        self.assertEqual(method["return_type"], "BigDecimal")
        self.assertEqual([p["type"] for p in method["params"]], ["String", "double"])
        self.assertEqual(method["class_extends"], ["BaseService"])
        self.assertEqual(method["class_implements"], ["PayHandler"])
        self.assertTrue(any("Transactional" in item for item in method["annotations"]))
        self.assertEqual(method["variables"].get("fee"), "BigDecimal")

    def test_multiline_rule_matches_across_lines(self) -> None:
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
                "  - id: TEST-MULTI\n"
                "    title: 跨行加锁与过期\n"
                "    severity: high\n"
                "    category: 测试\n"
                "    applies_to: [\".java\"]\n"
                "    scope: method\n"
                "    multiline: true\n"
                "    pattern: 'setIfAbsent[\\s\\S]{0,120}expire'\n"
                "    enabled: true\n",
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/LockService.java",
                        "added_lines": list(range(1, 9)),
                    }
                ]
            }
            findings = scan(repo, context, rule_dir)
            self.assertEqual([f["line"] for f in findings], [3])

    def test_param_type_pattern_limits_rule_to_matching_signature(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/TransferService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class TransferService {",
                        "  public void transfer(String id, double amount) {",
                        "    repository.save(id);",
                        "  }",
                        "  public void transferSafe(String id, BigDecimal amount) {",
                        "    repository.save(id);",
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
                "  - id: TEST-PARAM\n"
                "    title: 金额参数为浮点类型\n"
                "    severity: high\n"
                "    category: 测试\n"
                "    applies_to: [\".java\"]\n"
                "    scope: method\n"
                "    method_name: '(?i)transfer'\n"
                "    param_type_pattern: 'double|float'\n"
                "    pattern: 'save\\s*\\('\n"
                "    enabled: true\n",
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/TransferService.java",
                        "added_lines": list(range(1, 9)),
                    }
                ]
            }
            findings = scan(repo, context, rule_dir)
            self.assertEqual([f["line"] for f in findings], [3])

    def test_loop_write_rule_requires_repository_call(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/LoopService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class LoopService {",
                        "  public void judge(java.util.List<String> cases) {",
                        "    for (String c : cases) {",
                        "      deleteQuietly(c);",
                        "    }",
                        "  }",
                        "  public void saveAll(java.util.List<Item> items) {",
                        "    for (Item item : items) {",
                        "      itemRepository.save(item);",
                        "    }",
                        "  }",
                        "  private void deleteQuietly(String c) {}",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/LoopService.java",
                        "added_lines": list(range(1, 14)),
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            lines = [f["line"] for f in findings if f["rule_id"] == "JS-018"]
            self.assertEqual(lines, [8])

    def test_banking_security_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            base = repo / "src/main/java/com/example"
            base.mkdir(parents=True)
            (base / "XxeService.java").write_text(
                "\n".join(
                    [
                        "public class XxeService {",
                        "  public Object parse(String xml) throws Exception {",
                        "    DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();",
                        "    return factory.newDocumentBuilder().parse(new java.io.ByteArrayInputStream(xml.getBytes()));",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            (base / "JwtService.java").write_text(
                "\n".join(
                    [
                        "public class JwtService {",
                        "  public Object parse(String token) {",
                        "    return Jwts.parser().parseClaimsJwt(token);",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            (base / "UploadService.java").write_text(
                "\n".join(
                    [
                        "public class UploadService {",
                        "  public void save(MultipartFile file, File dir) throws Exception {",
                        "    String name = file.getOriginalFilename();",
                        "    file.transferTo(new File(dir, name));",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            (base / "SsrfService.java").write_text(
                "\n".join(
                    [
                        "public class SsrfService {",
                        "  public String fetch(String url) {",
                        "    return restTemplate.getForObject(url, String.class);",
                        "  }",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            (repo / "application.yml").write_text(
                "management.endpoints.web.exposure.include=*\n",
                encoding="utf-8",
            )
            context = {
                "files": [
                    {"path": "src/main/java/com/example/XxeService.java", "added_lines": list(range(1, 7))},
                    {"path": "src/main/java/com/example/JwtService.java", "added_lines": list(range(1, 6))},
                    {"path": "src/main/java/com/example/UploadService.java", "added_lines": list(range(1, 7))},
                    {"path": "src/main/java/com/example/SsrfService.java", "added_lines": list(range(1, 6))},
                    {"path": "application.yml", "added_lines": [1]},
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            by_rule = {f["rule_id"]: f for f in findings}
            for expected in ("SEC-011", "SEC-017", "SEC-019", "SEC-022", "SEC-026"):
                self.assertIn(expected, by_rule)
            self.assertTrue(by_rule["SEC-019"]["needs_context"])
            self.assertTrue(by_rule["SEC-022"]["needs_context"])
            self.assertFalse(by_rule["SEC-011"]["needs_context"])

    def test_sql_injection_rule_flags_mapper_and_skips_safe_fragments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            mapper = repo / "src/main/resources/mapper/UserMapper.xml"
            mapper.parent.mkdir(parents=True)
            mapper.write_text(
                "\n".join(
                    [
                        "<mapper namespace=\"UserMapper\">",
                        "  <select id=\"find\">select * from t where id = ${id}</select>",
                        "  <select id=\"page\">select * from t ${ew.customSqlSegment}</select>",
                        "</mapper>",
                    ]
                ),
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/resources/mapper/UserMapper.xml",
                        "added_lines": [1, 2, 3, 4],
                    }
                ]
            }
            findings = scan(repo, context, ROOT / "rules")
            sql001 = [f for f in findings if f["rule_id"] == "SQL-001"]
            self.assertEqual([f["line"] for f in sql001], [2])

    def test_sql_injection_rule_skips_pom_placeholders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "pom.xml").write_text(
                "<project><version>${project.version}</version></project>\n",
                encoding="utf-8",
            )
            context = {"files": [{"path": "pom.xml", "added_lines": [1]}]}
            findings = scan(repo, context, ROOT / "rules")
            self.assertNotIn("SQL-001", {f["rule_id"] for f in findings})

    def test_full_scope_uses_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/Demo.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "public class Demo {\n  public void run() {\n    e.printStackTrace();\n  }\n}\n",
                encoding="utf-8",
            )
            context = {
                "files": [
                    {"path": "src/main/java/com/example/Demo.java", "added_lines": []}
                ]
            }
            cache = FileCache(repo)
            first = scan(
                repo, context, ROOT / "rules", scope="full", cache=cache, rules_hash="v1"
            )
            second = scan(
                repo, context, ROOT / "rules", scope="full", cache=cache, rules_hash="v1"
            )
            self.assertTrue(first)
            self.assertEqual(
                [(item["rule_id"], item["line"]) for item in first],
                [(item["rule_id"], item["line"]) for item in second],
            )

    def test_full_scope_scans_all_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/Demo.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "public class Demo {\n  public void run() {\n    e.printStackTrace();\n  }\n}\n",
                encoding="utf-8",
            )
            context = {
                "files": [
                    {"path": "src/main/java/com/example/Demo.java", "added_lines": []}
                ]
            }
            self.assertEqual(scan(repo, context, ROOT / "rules"), [])
            findings = scan(repo, context, ROOT / "rules", scope="full")
            self.assertIn("JS-001", {f["rule_id"] for f in findings})
            self.assertTrue(all(not f["introduced_by_change"] for f in findings))

    def test_type_and_hierarchy_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            source = repo / "src/main/java/com/example/PayService.java"
            source.parent.mkdir(parents=True)
            source.write_text(
                "\n".join(
                    [
                        "public class PayService implements PayHandler {",
                        "  public BigDecimal calc() {",
                        "    double amount = 1.0;",
                        "    repository.save(amount);",
                        "    return BigDecimal.ONE.divide(BigDecimal.TEN);",
                        "  }",
                        "  public void handle() {",
                        "    handler.handle();",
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
                "  - id: TEST-RET\n"
                "    title: 返回 BigDecimal 的除法\n"
                "    severity: medium\n"
                "    category: 测试\n"
                "    applies_to: [\".java\"]\n"
                "    scope: method\n"
                "    return_type_pattern: 'BigDecimal'\n"
                "    pattern: 'divide\\s*\\('\n"
                "    enabled: true\n"
                "  - id: TEST-VAR\n"
                "    title: 方法内存在浮点金额变量\n"
                "    severity: medium\n"
                "    category: 测试\n"
                "    applies_to: [\".java\"]\n"
                "    scope: method\n"
                "    variable_type_pattern: 'double|float'\n"
                "    pattern: 'save\\s*\\('\n"
                "    enabled: true\n"
                "  - id: TEST-IMPL\n"
                "    title: 实现指定接口\n"
                "    severity: low\n"
                "    category: 测试\n"
                "    applies_to: [\".java\"]\n"
                "    scope: method\n"
                "    class_implements_pattern: 'PayHandler'\n"
                "    pattern: 'handle\\s*\\('\n"
                "    enabled: true\n",
                encoding="utf-8",
            )
            context = {
                "files": [
                    {
                        "path": "src/main/java/com/example/PayService.java",
                        "added_lines": list(range(1, 11)),
                    }
                ]
            }
            findings = scan(repo, context, rule_dir)
            by_rule = {f["rule_id"]: f["line"] for f in findings}
            self.assertEqual(by_rule.get("TEST-RET"), 5)
            self.assertEqual(by_rule.get("TEST-VAR"), 4)
            self.assertEqual(by_rule.get("TEST-IMPL"), 8)


if __name__ == "__main__":
    unittest.main()
