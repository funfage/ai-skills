# 维度切片：数据、日志与配置

> 本文件是 20 维度清单的切片之一（共 5 个切片）。先读 `dimensions-index.md` 选文件，再用 `Read(offset, limit)` 只读需要的那一个维度 —— **不要整文件读入上下文**。
> 跨文件引用用维度编号寻址，映射见 `dimensions-index.md` 末尾的维度→文件表。

**本切片覆盖**（行号为本文件内起始行）：

| 维度 | 标题 | 行号 |
|---|---|---|
| 维度 4 | 敏感数据与加密 | 19–71 |
| 维度 10 | 异常与日志 | 73–86 |
| 维度 11 | 配置与密钥 | 88–102 |
| 维度 15 | 依赖与供应链 | 104–115 |

**切片适用说明**：数据全生命周期与运行环境。看到的是配置和写法，但判定标准要按监管口径，不因内网放宽。

---

## 维度 4 · 敏感数据与加密

### 检索锚点
```
password / pwd / passwd / secret / privateKey / aesKey / salt
cardNo / pan / cvv / cvv2 / idCard / idNo / mobile / phone
MD5 / SHA1 / DES / TripleDES / ECB / RC4
Cipher.getInstance / SecureRandom / Random
setCardNo / log.info / log.debug / System.out
```

### 危险特征

**4.1 弱算法与错误用法**
```java
Cipher.getInstance("AES/ECB/PKCS5Padding");   // ECB 模式，确认
Cipher.getInstance("DES");                     // 确认
MessageDigest.getInstance("MD5");              // 用于口令 → 高危
new Random().nextInt();                        // 用于验证码/令牌/盐 → 确认
```
正确写法见 `fix-patterns.md`：`AES/GCM/NoPadding` + 随机 IV；口令 `BCrypt`；随机数 `SecureRandom`。

**4.2 硬编码密钥**
```java
private static final String AES_KEY = "1234567890abcdef";
private static final String SIGN_KEY = "bank@2023";
```
在代码、配置文件、`application.yml`、常量类中出现对称密钥或签名密钥 → **高危起**（内网代码库泄露风险低于外网，但只要参与生产环境即高危）。密钥应来自 KMS / 配置中心加密项 / 环境变量。

**4.3 敏感信息落库与落盘**
- 卡号、CVV2、磁道数据、交易密码是否明文存库。CVV2 与磁道**禁止存储**（PCI DSS 硬要求）。
- 密码、PIN 是否可逆加密（可逆即等于可泄露）。
- 日志中打印完整卡号/身份证/手机号/密码/报文全量。

**4.4 脱敏**
- 接口响应、导出文件、日志、错误提示中是否脱敏。
- 脱敏是否可被绕过：`mask` 只在前端做、后端返回明文 → 确认。
- 是否提供"查看完整卡号"接口且仅凭一次鉴权即可调用、无二次验证、无审计。

**4.5 传输与证书**
```java
TrustManager[] trustAll = { new X509TrustManager() { ... } };   // 信任所有证书 → 高危
hostnameVerifier = (h, s) -> true;                               // 关闭主机名校验 → 高危
```
以及：内部 HTTP 调用未走 TLS、证书固定（pinning）缺失、`http://` 硬编码。

**4.6 密钥管理**
密钥是否与代码同仓、是否在 Git 历史中出现过、是否多环境共用同一密钥、是否可被配置中心明文读取。

### 判定标准
凡涉及**卡号、密码、CVV、身份证、生物特征**的存储或传输方式，一律按最严标准判定，不做"内网所以放宽"的妥协——这类结论要能过监管检查。

---

## 维度 10 · 异常与日志

### 检查项
- 全局异常处理器是否把 `e.getMessage()`/堆栈/`toString()` 返回前端 → 中危（泄露表名、路径、框架版本）。
- 是否有 `catch (Exception e) { }` 空吞异常，掩盖鉴权失败或校验失败 → 高危（安全判断被静默跳过）。
```java
try { checkPermission(user); } catch (Exception e) { log.warn("xxx"); }  // 校验失败仍继续执行
```
- 日志是否打印敏感信息（完整卡号、身份证、密码、CVV、token、报文全文）。
- 日志是否记录关键安全事件（登录、登出、改密、转账、限额变更、权限变更）——缺审计日志在等保测评中是明确扣分项。
- 日志注入：外部输入未清洗直接打印，可伪造日志行（`\n` 后接伪造内容）。
- 是否使用 `System.out.println` 输出敏感数据（且生产可见）。

---

## 维度 11 · 配置与密钥

### 检查项
- `application*.yml/properties` 中数据库密码、Redis 密码、第三方密钥明文；是否使用配置中心加密或 Jasypt。
- Actuator：`management.endpoints.web.exposure.include=*` 且无鉴权 → 高危（`/actuator/env`、`/heapdump` 可拿密钥）。
- Swagger/Knife4j 在生产开启 → 中危（接口全暴露，为攻击者提供地图）。检查是否用 `@Profile` 或 `springfox.documentation.enabled=false` 关闭。
- Druid 监控页未改默认密码或未鉴权 → 高危。
- CORS：`allowedOrigins("*")` 且 `allowCredentials(true)` → 高危。
- 错误页是否暴露堆栈（`server.error.include-stacktrace=always`）。
- 是否强制 HTTPS、HSTS、安全 Header（`X-Frame-Options`、`X-Content-Type-Options`、CSP）。
- 调试开关/后门接口（`/test/**`、`/debug/**`、参数 `debug=true` 走特殊逻辑）是否随包上线。
- 默认账号与默认口令（初始化 SQL 中的 admin/123456）。
- Redis：是否设置密码、是否绑定 0.0.0.0、是否可被内网任意主机访问、是否关闭了危险命令（`FLUSHALL`、`CONFIG`、`KEYS`）。Redis 未授权 + 应用用 JDK 反序列化 = RCE，与维度 7 交叉检查。

---

## 维度 15 · 依赖与供应链

### 检查项
- `pom.xml` / `build.gradle` 中组件版本，比对已知高危：Fastjson <1.2.83、Log4j2 <2.17.1、Shiro <1.8.0（RememberMe 反序列化）、Spring <5.3.18/5.2.20（Spring4Shell）、XStream <1.4.20、SnakeYAML <1.32、Jackson-databind 多个版本、commons-collections 3.x、Struts2、Druid <1.2.9。
- 是否存在已知有漏洞但被传递依赖引入的组件（`mvn dependency:tree` 结果）。
- 是否使用了行内私服以外的仓库；jar 是否直接 lib 目录硬塞。
- 是否引入无维护的第三方工具类（自研加密工具、自研 HTTP 客户端）。

### 局限说明
无法联网查询 CVE 时，只报"组件版本低于已知安全版本 X，需核实"这类结论，**不要编造 CVE 编号**。可以在报告中列出组件与版本清单，交由行内漏洞库比对。

---
