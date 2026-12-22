# mbank 手机银行 mini 模块安全检测报告（B 轮样本）

| 项 | 内容 |
|---|---|
| 被测系统 | mbank-account-service（自构造样本，Spring Boot 3 + MyBatis） |
| 检测范围 | 20 个源文件（8 个 Controller/Service/Mapper 类 + 3 个 Mapper XML + 3 个配置） |
| 检测日期 | 2026-12-22 |
| 报告编号 | SEC-MBANK-SAMPLE-20261222 |
| 声明 | **未经人工复核，仅限内部参考**；本报告用于验证审计流程，不作为交付件 |
| 监管 | 不适用（样本系统，非认可机构）；仅验证技术维度 |

---

## 1 检测概述

### 1.1 范围与方法

覆盖 8 个 HTTP 接口、3 个 Mapper XML、3 份配置，约 620 行。方法为攻击面测绘 → 调用链追踪 → 三问验证 → 定级，**未使用自动化扫描**。

### 1.2 一个值得记录的架构事实

本模块的认证责任被两层拆开：注释声称"网关已做签名校验，业务侧只解析 payload"（`JwtUtil:11-12`），但业务侧 `AuthInterceptor:41` 确实只解析不验签。这种"责任外包"在银行内网极常见，也是本轮最严重的问题来源——**只要网关没兜住（或流量不经网关），业务侧就完全没有认证**。

---

## 2 风险总览

| 严重 | 高危 | 中危 | 低危 | 提示 | 合计 |
|---|---|---|---|---|---|
| 3 | 7 | 3 | 0 | 0 | **13** |

全部为确认级；已排除 8 项（含 4 个"看起来危险"的陷阱），待确认 3 项。

| 业务 | 条数 | 涉及资金 |
|---|---|---|
| 转账 | 7 | 是 |
| 账户/流水查询 | 2 | 是 |
| 回单下载 | 1 | 否 |
| 登录/凭据 | 2 | 是 |
| 配置/日志 | 1 | 是 |

**结论**：不能上线。三条严重项（伪造身份、SQL 注入、负金额增款）任一单独存在即足以造成资金或全量数据损失。

---

## 3 严重与高危问题详述（节选，完整见 ledger.csv）

### SEC-BANK-002 JWT 只解析不验签

| 项 | 内容 |
|---|---|
| 等级 / 置信度 | 严重 / 确认（代码自证①：API 语义即缺陷，无需可达性） |
| 位置 | `src/main/java/com/bank/mbank/util/JwtUtil.java:30`；消费点 `config/AuthInterceptor.java:41` |

```java
// JwtUtil.java:28-31
Claims claims = Jwts.parserBuilder()
        .build()
        .parseClaimsJwt(token)      // ← 不校验签名，验签须用 parseClaimsJws
        .getBody();
```

**调用链与可利用性**：`AuthInterceptor.preHandle:41` → `JwtUtil.parseCustNo:26` → 取 `custNo` → `:46-49` 写入 `ROLE_CUST` → 放行。无需任何凭证，只需知道目标客户号（可由 SEC-BANK-001 批量获得）。

**复现**：
```bash
# 自造 token：header.payload.任意串
H=$(printf '{"alg":"HS256","typ":"JWT"}' | base64 | tr -d '=' | tr '/+' '_-')
P=$(printf '{"custNo":"C0001","exp":9999999999999}' | base64 | tr -d '=' | tr '/+' '_-')
curl -H "Authorization: Bearer $H.$P.x" http://host/api/payee/list
# 期望：返回 C0001 的收款人簿
```

**影响**：任意客户身份可被冒充，直接覆盖全部 `/api/**` 接口，包括转账。`isExpired`（`JwtUtil:38`）从未被调用，过期校验同样缺失。

**修复**：
```java
Claims claims = Jwts.parserBuilder().setSigningKey(key).build()
        .parseClaimsJws(token).getBody();          // 验签
if (claims.getExpiration().before(new Date())) throw new JwtException("expired");
```

### SEC-BANK-003 负数金额使余额增加

```java
// TransferServiceImpl.java:48 —— 只比上限，不判正负
if (req.getAmount().compareTo(singleLimit) > 0) { return false; }
// TransferServiceImpl.java:57 —— 负负得正
BigDecimal after = payer.getBalance().subtract(req.getAmount());
```

**可利用性**：任意合法客户，用自己的账户与交易密码，提交 `amount: -10000` 即可给自己加钱；`after.compareTo(ZERO) < 0` 的校验对负数必然通过。**复现**：`POST /api/transfer/do {"payerCardNo":"自己的卡","payeeCardNo":"自己的卡2","amount":-10000,"tradePassword":"******"}`。

**修复**：`if (amount == null || amount.signum() <= 0 || amount.scale() > 2) throw new BizException("金额非法");`

### 其余高危（每条一句话 + 位置）

| 编号 | 问题 | 位置 | 关键证据 |
|---|---|---|---|
| 001 | 卡号拼进 LIKE，注入读全表（含口令哈希） | `AccountMapper.xml:18` | `'${cardNo}'` |
| 004 | 转账未校验付款账户归属 | `TransferServiceImpl.java:39` | `loginCustNo` 仅用于日志（45、49） |
| 005 | 余额先读后写、覆盖式更新、无幂等 | `TransferServiceImpl.java:61` | `SET balance=#{balance}`，`FOR UPDATE` 未调用 |
| 006 | 同类自调用使 `@Transactional` 失效 | `TransferServiceImpl.java:52` | `this.execute(...)` |
| 007 | 回单下载免登录 + 路径穿越 | `StatementController.java:24` | `new File(dir, fileName)`；白名单 `AuthInterceptor:25` |
| 008 | 交易密码/登录口令无盐 MD5 | `CryptoUtil.java:14` | 6 位数字仅 10^6 空间 |
| 009 | 日累计限额未接入 | `application.yml:18` + `TransferRecordMapper.java:17` | 配置与 sumToday 均存在但未被调用 |
| 010 | 流水查询不校验卡号归属 | `TransferController.java:31` | 返回双方完整卡号 |

---

## 4 中危问题汇总

| 编号 | 问题 | 位置 | 判断要点 |
|---|---|---|---|
| 011 | 收款人新增/删除未绑定登录客户 | `PayeeController.java:25`、`:37` | 同一控制器里 list 用了登录态（29-33），add/delete 没有，口径不一致 |
| 012 | 转账日志打印完整报文（含交易密码） | `TransferServiceImpl.java:38` | `TransferReq.tradePassword` 被整体序列化 |
| 013 | 验证码随登录响应返回、Random 生成、无频控 | `AuthController.java:31-34` | 第二步验证被取消；`new Random()` 可预测 |

## 5 监管映射

不适用（样本系统）。若用于港行环境，映射方向：SEC-BANK-002/008/013 → 客户认证与凭据管理；003/004/005/009 → 交易授权与限额控制；001/010/011 → 数据访问控制与 PDPO 保安原则；007/012 → 边界安全与日志脱敏。

## 6 待确认事项

见 `open-questions.md`：Q1 网关是否真的验签（决定 002 是否可降为"纵深缺失"）、Q2 生产是否另有额度服务（决定 009 等级）、Q3 全局异常处理器是否存在（决定是否有额外信息泄露）。

## 7 已排查项

8 项，含 4 个陷阱：`@PreAuthorize` 实际生效、`${sortField}` 走枚举白名单、`SELECT *` 但响应为掩码 VO、`FOR UPDATE`/`sumToday` 存在但未接入（**未接入 ≠ 防护**）。详见 `excluded.md`。

## 8 整改优先级

| 档位 | 条目 |
|---|---|
| 24h 阻断 | 002（验签）、003（金额符号）、001（预编译） |
| 上线前必修 | 004、005、006、007、008、009、010 |
| 迭代内 | 011、012、013 |

## 9 维度覆盖

已检：1、2、3、4、5、6、9、10、11、13；不适用：7（无多态反序列化）、8（无外呼）、17/18（无 MQ/定时任务）、19（单体）、20（非银行真实业务语义）；未有效覆盖：12（事务维度仅依据注解位置判断，未做运行时验证）、15（无依赖清单）。

## 10 局限性

- 无 `pom.xml` 与数据库 schema，依赖与索引层面未审。
- 无网关代码，"网关已验签"仅为注释，无法证实或证伪（Q1）。
- 未运行任何工具，全部结论来自静态阅读，复现脚本未实际执行。
