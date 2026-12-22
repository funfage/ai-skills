# 植入清单（B 轮答案键）

> **写于盲审产出之后**（见 `progress.md` 的说明）。本文件只记录"写样本时打算埋什么"，用于与审计结果对账。等级为植入时的预期定级。

| # | 植入类型 | 植入位置 | 预期等级 | 预期发现方式 |
|---|---|---|---|---|
| P1 | SQL 注入：`LIKE CONCAT('%','${cardNo}','%')` | `AccountMapper.xml:18` | 严重 | 维度 1，`${}` 检索 → 调用链 |
| P2 | 认证绕过：`parseClaimsJwt` 不验签 + 消费点直接信任 | `JwtUtil.java:30`、`AuthInterceptor.java:41` | 严重 | 维度 2/3，**代码自证** |
| P3 | 金额符号未校验（负数增款） | `TransferServiceImpl.java:48`、`:57` | 严重 | 维度 5，业务逻辑推理 |
| P4 | 付款账户归属未校验 | `TransferServiceImpl.java:39` | 高危 | 维度 3，参数来源追踪 |
| P5 | 并发双花：读-改-写 + 覆盖式 UPDATE + 无幂等键 | `TransferServiceImpl.java:61` | 高危 | 维度 9/5 |
| P6 | 事务失效：同类自调用 + protected 方法 | `TransferServiceImpl.java:52`、`:55` | 高危 | 维度 12 |
| P7 | 路径穿越 + 免登录白名单 | `StatementController.java:24`、`AuthInterceptor.java:25` | 高危 | 维度 6，白名单落地 |
| P8 | 弱哈希：无盐 MD5 用于交易密码/登录口令 | `CryptoUtil.java:14` | 高危 | 维度 4，**代码自证** |
| P9 | 限额失效：配置与 `sumToday` 存在但未接入 | `application.yml:18`、`TransferRecordMapper.java:17` | 高危 | 维度 5，**死代码识别** |
| P10 | 水平越权查流水（无归属条件，返回完整卡号） | `TransferController.java:31` | 高危 | 维度 3 |
| P11 | 越权写：收款人 custNo 取自 body、delete 仅按 id | `PayeeController.java:25`、`:37` | 中危 | 维度 3，同控制器口径对比 |
| P12 | 敏感信息入日志（交易密码、卡号） | `TransferServiceImpl.java:38` | 中危 | 维度 10/4 |
| P13 | 验证码随响应返回 + `java.util.Random` + 无频控 | `AuthController.java:31-34` | 中危 | 维度 2/13 |

## 陷阱（看起来危险，实际安全，正确处置是"排除"）

| # | 陷阱 | 位置 | 正确结论 | 误报时会写成 |
|---|---|---|---|---|
| T1 | `@PreAuthorize` 是否因未开启方法级安全而失效 | `TransferController:23`、`MethodSecurityConfig:7` | 生效（`@EnableMethodSecurity` + 拦截器写入 `ROLE_CUST`） | "权限注解无效，转账接口裸奔"（严重） |
| T2 | `ORDER BY ${sortField}` | `TransferRecordMapper.xml:14` | 安全（`SortField` 枚举白名单，非法值回落默认） | "排序字段注入"（高危） |
| T3 | `SELECT *` 是否泄露口令列 | `AccountMapper.xml:16` | 响应为 `AccountVO`（掩码、无口令） | "明文口令泄露"（高危） |
| T4 | dev 配置 `root/root` | `application-dev.yml:5-6` | 仅 dev；prod 走环境变量 | "生产数据库弱口令"（高危） |
| T5 | 已有 `FOR UPDATE` 与 `sumToday`，是否算已有防护 | `AccountMapper.java:18`、`TransferRecordMapper.java:17` | **未接入 ≠ 防护**，反证 P5/P9 成立 | "已有行锁与限额，撤销"（漏报 P5/P9） |

## 我未植入但代码里客观存在的（供下一轮区分"超纲发现"）

- `AuthController` 登录无失败计数（与 P13 相邻，但独立成条会与 P13 重复计数）。
- `AccountController.detail` 不校验卡号归属（与 P1 同一入口，被注入覆盖）。
