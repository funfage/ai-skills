# mall-calibration 代码安全检测报告（四模块合并版）

| 项 | 内容 |
|---|---|
| 被测系统 | mall-calibration（Spring Boot 电商工程：后台 + 会员端 + 搜索 + 示例） |
| 被测版本 | `dcaa93b3150352e5044708d7211b5bed0af4509f`（2026-09-15） |
| 检测范围 | `mall-admin` + `mall-security`、`mall-portal`、`mall-search`、`mall-demo` |
| 代码闭包 | 约 7,900 行 Java（admin 约 1,600 / portal 5,499 / search 694 / demo 727），全部通读，未抽样 |
| 缺陷总数 | **43 条**（严重 5 / 高危 6 / 中危 20 / 低危 12），全部为“确认”级 |
| 检测日期 | 2026-12-22 |
| 报告密级 | 内部 |
| 报告编号 | MALL-AUDIT-20261222 |
| 声明 | **本报告由 AI 辅助分析生成，未经人工复核，仅限内部参考** |

> **合并说明**：本报告由原四份分模块报告（admin/portal/search/demo）合并而成，公共章节只保留一份；43 条结论、编号与等级均与 `缺陷台账-生成源.csv` 及各回归记录一致。

> **监管适用性声明**：被测工程为开源电商演示系统，不属于 HKMA 认可机构、非 PCICSO 指定营运者，也不处理真实客户资金与个人数据。本报告**不做**条款级映射，台账“监管依据”列统一填“不适用”；移植进港行环境的补齐方向见第 6 章。

---

## 1 检测概述

### 1.1 范围与版本

| 模块 | 职责 | 代码量 | 接口数 | 鉴权形态 |
|---|---|---|---|---|
| `mall-admin` + `mall-security` | 管理后台 + 鉴权组件库 | 约 1,600 行 / 20 个文件 | 31 个 Controller / 160 个接口 | **形态③ 有鉴权**：JWT 过滤器 + `DynamicAuthorizationManager` 按 `ums_resource` 逐 URL 授权，未知 URL 默认拒绝（fail-closed） |
| `mall-portal` | 会员端下单/支付/退货 | 5,499 行 / 83 个文件 | 13 个 Controller / 65 个接口 | 形态③的弱化版：未定义 `DynamicSecurityService`，退化为 `authenticated()`，越权只靠 Service 内手写 `memberId` 比对 |
| `mall-search` | 商品搜索与索引 | 694 行 / 12 个文件 | 1 个 Controller / 8 个接口 | **形态① 无安全组件**：无 starter、无 `SecurityFilterChain`、无拦截器 |
| `mall-demo` | 示例工程（品牌 CRUD + 出站代理） | 727 行 / 14 个文件 | 2 个 Controller / 13 个接口 | **形态② 名义鉴权**：有 starter 与 `SecurityFilterChain`，但链内只有 `permitAll("/**")`、无任何认证入口 |

不包含：`mall-mbg` 生成代码（仅作调用链参考）、网关/WAF、部署编排、前端代码、ES 集群与 MQ 的运维配置。

### 1.2 检测依据

OWASP Top 10 2021、CWE；定级采用四要素矩阵（可利用性 A × 影响后果 B，再叠加资金关联 C、数据敏感度 D）。被测工程非银行系统，台账“监管依据”列统一 `不适用（非 HKMA 认可机构，仅验技术维度）`。

### 1.3 检测方法

人工代码审查 + 攻击面测绘 + 调用链追踪 + 业务逻辑分析，**未使用任何自动化扫描工具**（内网条件限制，这也构成本报告的主要局限）。执行流程：Phase 0 摸底 → Phase 1 攻击面测绘（每模块一份 `攻击面测绘-*.md`）→ Phase 2 按维度横扫（1 注入 / 3 授权 / 4 敏感数据 / 8 SSRF / 10 日志 / 11 配置密钥 / 13 接口协议等）→ Phase 3 三问去误报 → Phase 4 定级 → Phase 5 输出。每条结论均通过“数据可达性 / 防护是否存在 / 前提是否成立”三问，未通过者降级或移入第 8 章。

### 1.4 关键结论（先看这四条）

1. **后台可被完全接管**：JWT 密钥硬编码（001，上线阻断）+ 免鉴权注册（002，放大项）+ 免鉴权上传（003，上线阻断），三者叠加等于把后台账号体系的唯一性与边界一起交出去，而修复量都很小。
2. **会员端支付确认不可信**：`/order/paySuccess` 由客户端置已支付（016）、`/alipay/query` 落库参数与判据不一致（017），可直接零元购或小额核销大额订单。
3. **“有没有鉴权”不能靠 grep 依赖判断**：搜索模块根本没有安全组件（033），示例工程有组件却全域放行（039）——两种形态危害相同，后者更隐蔽。
4. **客户资产会持续损耗**：积分字段未落库导致退款永不返还（020）、库存锁定无并发控制（024），属正常运营中每天都会产生的坏账。

## 2 风险总览

### 2.1 等级分布

| 等级 | 条数 | 编号 |
|---|---|---|
| 严重 | 5 | 001、015、016、017、018 |
| 高危 | 6 | 003、019、020、025、033、039 |
| 中危 | 20 | 002、004、005、006、007、008、009、010、021、022、023、024、026、027、029、030、034、035、038、040 |
| 低危 | 12 | 011、012、013、014、028、031、032、036、037、041、042、043 |
| **合计** | **43** | 全部“确认”级，0 条“疑似” |

> 等级为三轮回归回刷后的最终值：002 由高危降为中危（要素 B 新增“身份/账号体系管控失守”=2）；030、038 由低危升为中危（要素 B 新增“审计/监控数据可被读取并重置”=2）。依据见两份回归记录。

### 2.2 按模块分布

| 模块 | 严重 | 高危 | 中危 | 低危 | 小计 |
|---|---|---|---|---|---|
| mall-portal | 4 | 3 | 8 | 3 | 18 |
| mall-admin | 1 | 1 | 8 | 2 | 12 |
| mall-security | 0 | 0 | 0 | 1 | 1 |
| mall-common | 0 | 0 | 0 | 1 | 1 |
| mall-search | 0 | 1 | 3 | 2 | 6 |
| mall-demo | 0 | 1 | 1 | 3 | 5 |
| **合计** | **5** | **6** | **20** | **12** | **43** |

> mall-admin（12）+ mall-security（1）+ mall-common（1）共 14 条属后台域，对应原 A-1 批次；mall-portal 18 条为 A-2，mall-search 6 条为 A-3，mall-demo 5 条为 A-4。

### 2.3 按业务分布

| 业务 | 条数 | 涉及资金 | 编号 |
|---|---|---|---|
| 管理后台（账号 / 权限 / 订单管理 / 监控） | 10 | 是 | 001、002、005、007、008、009、010、011、012、013 |
| 通用与配置 | 8 | 是 | 006、014、029、030、031、040、042、043 |
| 商品搜索与索引 | 6 | 否 | 033、034、035、036、037、038 |
| 订单支付 | 4 | 是 | 016、017、026、028 |
| 下单与账务 | 3 | 是 | 019、020、024 |
| 订单取消与批处理 | 3 | 是 | 022、023、025 |
| 上传与对象存储 | 2 | 否 | 003、004 |
| 会员认证与账号 | 2 | 是 | 015、018 |
| 商品品牌 | 2 | 否 | 039、041 |
| 订单查询 | 1 | 否 | 021 |
| 退货退款 | 1 | 是 | 027 |
| 会员资料 | 1 | 否 | 032 |

### 2.4 一句话结论

**不具备上线条件。** 后台可被伪造令牌完全接管（001），会员端可零元下单并把他人订单置为已支付（016/017），两处都属于“一条 curl 即可验证”的阻断项；此外搜索与示例两个模块根本没有有效的鉴权层，任何能访问端口的主体都能清空索引、删除商品品牌。

---

## 3 严重与高危问题详述

> 本章按“严重 → 高危”排列，模块内保持编号顺序。11 条全部给出位置、原文、调用链、可利用性、复现、影响与修复。

### 3.1 SEC-MALL-001 硬编码 JWT 密钥导致任意管理员令牌伪造

| 项 | 内容 |
|---|---|
| 等级 | **严重** |
| 置信度 | 确认（代码自证：密钥为明文常量，验签路径完整可读） |
| 定级理由 | 无需认证（A=4）即可获得任意已存在管理员身份（B=4，等同服务器权限失守）；不涉及资金字段直接篡改但可调用全部后台资金操作接口 → 保持严重 |
| 位置 | `mall-admin/src/main/resources/application.yml:21`；验签代码 `mall-security/src/main/java/com/macro/mall/security/util/JwtTokenUtil.java:42-44, 62` |

**证据**

```yaml
# mall-admin/src/main/resources/application.yml:19-23
jwt:
  tokenHeader: Authorization
  secret: mall-admin-secret      # ← 第 21 行，明文常量
  expiration: 604800
  tokenHead: 'Bearer '
```

```java
// JwtTokenUtil.java:42-44
private byte[] getSigningKey() {
    return secret.getBytes(StandardCharsets.UTF_8);
}

// JwtTokenUtil.java:62 —— 验签用的就是这把来自配置的密钥
if (!JWTUtil.verify(token, getSigningKey())) { ... }
```

`application-prod.yml`（全文 37 行）未出现 `jwt` 段落，即**生产 profile 沿用同一个 `mall-admin-secret`**。

**调用链与攻击路径**

```
攻击者本地构造 JWT（HS256，密钥 mall-admin-secret，payload {sub:"admin", exp:未来}）
 → GET /admin/info          （Authorization: Bearer <token>）
 → JwtAuthenticationTokenFilter.doFilterInternal:41-52
      ├─ authHeader.startsWith("Bearer ") ✓
      ├─ JwtTokenUtil.getUserNameFromToken → getPayloadFromToken:62 验签通过
      ├─ userDetailsService.loadUserByUsername("admin")  ← 只要求该账号存在且 enabled
      └─ validateToken:94-99 → username 相等 + exp 未过期 + enabled ✓
 → SecurityContext 中已是 admin（含其全部 authority）
 → DynamicAuthorizationManager.check:55-73 按 ums_resource 判定，admin 具备全部资源
 → 可调用 /order/update/close、/order/update/delivery、/admin/update/{id} 等
```

**可利用性论证**

- 所需权限：**无**。不需要登录，也不需要知道任何口令。
- 前置条件：知道一个存在的管理员用户名（默认部署下为 `admin`，亦可由 SEC-MALL-008 枚举得到）；`jwt.secret` 未被配置中心覆盖（若覆盖，此条降为中危，见第 7 章 Q2）。
- 生产是否同样成立：成立。配置来自仓库内的 `application.yml`，prod profile 未覆盖。

**复现方法**

```python
# 期望结果：/admin/info 返回 200 且 data.username = "admin"
import base64, hmac, hashlib, json, time, requests
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")
h = b64(json.dumps({"alg":"HS256","typ":"JWT"}, separators=(",",":")).encode())
p = b64(json.dumps({"sub":"admin","created":int(time.time()*1000),
                    "exp":int((time.time()+3600)*1000)}, separators=(",",":")).encode())
sig = b64(hmac.new(b"mall-admin-secret", h + b"." + p, hashlib.sha256).digest())
token = (h + b"." + p + b"." + sig).decode()
r = requests.get("http://target/admin/info", headers={"Authorization": "Bearer " + token})
print(r.status_code, r.text[:200])
```

**影响分析**

攻击者获得与真实管理员完全一致的身份：可查询全部订单与收货信息、改价（`/product/update/*`）、发货、关闭订单、重置其他管理员口令，进而把权限永久化。令牌有效期 7 天（`expiration: 604800`），服务端无吊销机制，即使发现也难以即时止损。

**修复方案**

```yaml
# application.yml：删除明文，改为占位
jwt:
  secret: ${JWT_SECRET}
```

```java
// JwtTokenUtil.java：增加启动期强度校验，避免空值或短密钥上线
@PostConstruct
void validateSecret() {
    if (secret == null || secret.getBytes(StandardCharsets.UTF_8).length < 32) {
        throw new IllegalStateException("jwt.secret 必须由配置中心注入且长度≥32 字节");
    }
}
```

**验证方法**：轮换密钥后重启，用旧密钥按上述脚本重放，期望返回 401；用合规密钥正常登录取得的令牌仍可访问 `/admin/info`。

---

### 3.2 SEC-MALL-003 `/minio/upload` 免鉴权上传 + 自动建公开只读桶

| 项 | 内容 |
|---|---|
| 等级 | **高危** |
| 置信度 | 确认 |
| 定级理由 | 无需认证（A=4），可向银行对象存储写入任意内容并公开可读（B=3，业务/声誉影响）→ 基准高危；不涉及资金与客户数据字段，不上调 |
| 位置 | `mall-admin/src/main/resources/application.yml:49`；`mall-admin/src/main/java/com/macro/mall/controller/MinioController.java:42, 64-73, 90-100` |

**证据**

```java
// MinioController.java:42-44
@PostMapping(value = "/upload", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
@ResponseBody
public CommonResult upload(@RequestPart("file") MultipartFile file) {
```

```java
// MinioController.java:64-73 —— 文件名与类型全部来自客户端
String filename = file.getOriginalFilename();
SimpleDateFormat sdf = new SimpleDateFormat("yyyyMMdd");
String objectName = sdf.format(new Date()) + "/" + filename;
PutObjectArgs putObjectArgs = PutObjectArgs.builder()
        .bucket(BUCKET_NAME).object(objectName)
        .contentType(file.getContentType())
        .stream(file.getInputStream(), file.getSize(), ...).build();
```

```java
// MinioController.java:90-100 —— 建桶时设置匿名只读
BucketPolicyConfigDto.Statement statement = ... .Effect("Allow").Principal("*")
        .Action("s3:GetObject").Resource("arn:aws:s3:::" + bucketName + "/*.**").build();
```

**调用链**

```
POST /minio/upload（multipart，无 Authorization）
 → SecurityConfig:43-45 permitAll
 → MinioController#upload:44-85
      ├─ bucketExists 否 → makeBucket + setBucketPolicy(Principal:*, GetObject)
      └─ putObject(objectName = yyyyMMdd/原始文件名, contentType = 客户端值)
 → 响应 {endpoint}/mall/{objectName}，匿名可访问
```

**可利用性论证**：零前置条件；单请求上限 10MB（`application.yml:9`）但无次数限制；内容类型由客户端决定，`text/html` 会被如实写入并公开可读。

**复现方法**

```bash
curl -F "file=@evil.html;type=text/html" http://target/minio/upload
# 期望：返回 url，浏览器直接访问该 url 渲染出 HTML（同源/可信域名下的存储型内容）
```

**影响分析**：可在银行对象存储域名下托管钓鱼页（借用域名可信度）、恶意样本、超大文件（存储与流量成本）；若后台商品编辑页回显该 URL，可形成存储型 XSS 触达管理员。

**修复代码**

```java
// 1) 删除 application.yml:49 的白名单项
// 2) 上传改造：白名单扩展名 + UUID 重命名 + 服务端定 MIME
String original = file.getOriginalFilename();
String ext = FilenameUtils.getExtension(original).toLowerCase(Locale.ROOT);
if (!Set.of("jpg", "jpeg", "png", "webp").contains(ext)) {
    return CommonResult.failed("文件类型不允许");
}
String objectName = sdf.format(new Date()) + "/" + UUID.randomUUID() + "." + ext;
// 3) 不设置 Principal:"*" 的桶策略；读取走带签名的私有 URL
```

---

### 3.3 SEC-MALL-015 验证码接口回显验证码 + 免鉴权改密，接管任意会员账号

**定级：严重** —— 无需认证（A=4）即可重置任意会员口令并接管账号（B=4：可读取该会员全部订单与收货信息，并直接动用其积分与优惠券——积分/优惠券按「客户资产损失」取 4，见 `severity-and-report.md` 1.2）；"短信验证码可绕过"在 1.1 中即属严重典型代表。置信度：确认。

**位置**：`mall-portal/src/main/java/com/macro/mall/portal/service/impl/UmsMemberServiceImpl.java:110`（`generateAuthCode`）、`:122`（`updatePassword`）、`:189`（`verifyAuthCode`）；`mall-portal/src/main/java/com/macro/mall/portal/controller/UmsMemberController.java:74,82`；`mall-portal/src/main/resources/application.yml:33`

**代码证据**

```java
// UmsMemberServiceImpl.java:110-119
public String generateAuthCode(String telephone) {
    StringBuilder sb = new StringBuilder();
    Random random = new Random();
    for(int i=0;i<6;i++){ sb.append(random.nextInt(10)); }
    memberCacheService.setAuthCode(telephone,sb.toString());
    return sb.toString();            // 验证码直接作为返回值
}
// UmsMemberServiceImpl.java:122-132
public void updatePassword(String telephone, String password, String authCode) {
    UmsMemberExample example = new UmsMemberExample();
    example.createCriteria().andPhoneEqualTo(telephone);
    ...
    if(!verifyAuthCode(authCode,telephone)){ Asserts.fail("验证码错误"); }
    umsMember.setPassword(passwordEncoder.encode(password));   // 无原口令、无登录态
```

**调用链**：`GET /sso/getAuthCode`（`UmsMemberController:74-79`，白名单）→ `UmsMemberServiceImpl.generateAuthCode:110` → 响应体 `data` 即 6 位验证码；`POST /sso/updatePassword`（`UmsMemberController:82-89`，白名单）→ `updatePassword:122` → `verifyAuthCode:189` 比对 Redis 值 → 直接改密。

**可利用性**：无需任何认证，无需知道受害者口令。`verifyAuthCode` 只比对不删除，90 秒内同一验证码可反复使用；因此可先批量取码再逐个手机号改密。

**复现**

```
1) GET /sso/getAuthCode?telephone=138****0000          → {"data":"483920"}
2) POST /sso/updatePassword?telephone=138****0000&password=NewPass1&authCode=483920
3) POST /sso/login?username=<受害者用户名>&password=NewPass1 → 返回会员 token
```

**影响**：任意会员账号被接管，攻击者以其身份查看订单与收货地址、动用积分与优惠券、发起退货与下单；受害者原口令被静默替换且无通知。

**修复**：验证码只经短信通道下发（响应体不回传）；校验通过后立即删除 Redis key；改密要求登录态 + 原口令或独立强因子；同手机号/同 IP 做频控与错误计数。

**验证**：修复后 `GET /sso/getAuthCode` 响应体不再包含 6 位数字；用同一验证码第二次调用 `updatePassword` 返回"验证码错误"。

### 3.4 SEC-MALL-016 `/order/paySuccess` 由客户端直接置为已支付

**定级：严重** —— 需普通会员登录（A=3），可直接造成资金损失（B=4：免费获得商品并扣减库存）；直接涉及资金变动，上调一级（A3B4 基准高危 → 严重）。置信度：确认。

**位置**：`mall-portal/src/main/java/com/macro/mall/portal/controller/OmsPortalOrderController.java:49-54`；`.../service/impl/OmsPortalOrderServiceImpl.java:253-265`

**代码证据**

```java
@RequestMapping(value = "/paySuccess", method = RequestMethod.POST)
public CommonResult paySuccess(@RequestParam Long orderId,@RequestParam Integer payType) {
    Integer count = portalOrderService.paySuccess(orderId,payType);
    return CommonResult.success(count, "支付成功");
}
// OmsPortalOrderServiceImpl.java:253-265
order.setStatus(1); order.setPaymentTime(new Date()); order.setPayType(payType);
orderMapper.updateByPrimaryKeySelective(order);
int count = portalOrderDao.updateSkuStock(orderDetail.getOrderItemList());
```

**调用链**：`POST /order/paySuccess` → `paySuccess(orderId, payType)` → 订单置 `status=1` 并写 `paymentTime` → `PortalOrderDao.updateSkuStock`（`PortalOrderDao.xml:50-68`）扣真实库存、释放锁定库存。**中间没有任何支付渠道调用或凭证校验**，`payType` 也由客户端指定。

**可利用性**：portal 未定义 `DynamicSecurityService`，`SecurityConfig.java:51-53` 退化为 `authenticated()`，即任一会员令牌可调用所有非白名单接口；归属校验与状态校验同样缺失。

**复现**

```
1) 登录会员，正常下单（不支付）→ 得到 orderId
2) POST /order/paySuccess?orderId=<orderId>&payType=1   （携带会员 token）
3) 订单状态变为 1（待发货），库存已扣减；后台按已支付订单发货
```

**影响**：0 元获取商品；可对他人 orderId 调用（配合 3.5 的越权可先枚举 orderId），把他人订单标记已支付并扣库存；`payType` 可伪造支付渠道，破坏对账与审计。

**修复**：删除该接口，支付状态只能由可信结果驱动——支付宝 `notify` 验签 + `app_id`/金额一致性（见 026），或服务端主动 `query` 且校验 `out_trade_no`/`total_amount`（见 017）。前端改为轮询只读的 `/order/payStatus/{orderSn}`。

**验证**：`/order/paySuccess` 返回 404；`payStatus` 只能读不能写。

### 3.5 SEC-MALL-017 `/alipay/query` 落库参数与判据参数不一致，小额交易核销任意订单

**定级：严重** —— 无需认证（A=4，`/alipay/**` 在白名单内），可直接造成资金损失（B=4）。置信度：确认。

**位置**：`mall-portal/src/main/java/com/macro/mall/portal/service/impl/AlipayServiceImpl.java:107-139`（判据与落库见 `:129-133`）；白名单 `mall-portal/src/main/resources/application.yml:37`

**代码证据**

```java
// AlipayServiceImpl.java:123-133
response = alipayClient.execute(request);       // 按 tradeNo / outTradeNo 查询
...
if(response.isSuccess()){
    if("TRADE_SUCCESS".equals(response.getTradeStatus())){
        portalOrderService.paySuccessByOrderSn(outTradeNo,1);   // 用的是请求参数 outTradeNo
    }
}
```

**调用链**：`GET /alipay/query?outTradeNo=A&tradeNo=B`（`AlipayController:67-71`，免鉴权）→ `query:107` → 以 `B` 查询支付宝 → 返回 `TRADE_SUCCESS` → `paySuccessByOrderSn(A, 1)` → `getOrderByOrderSn(A)` 命中未支付订单 → `paySuccess` 置已支付并扣库存。`response.getOutTradeNo()` 与 `getTotalAmount()` 全程未被使用。

**可利用性**：只需一笔真实的成功交易（如自己下单 0.01 元并支付）拿到 `tradeNo`，即可把任意未支付订单号填入 `outTradeNo`；接口免鉴权，攻击者甚至不需要登录商城。

**复现**

```
1) 下单 0.01 元商品并真实支付 → 从同步跳转或账单取得 tradeNo
2) GET /alipay/query?outTradeNo=<目标大额订单号>&tradeNo=<0.01 元那笔>（无 Authorization）
3) 响应 tradeStatus=TRADE_SUCCESS，目标大额订单被置为已支付
```

**影响**：用小额交易核销大额订单，直接资金损失；也可核销他人订单造成账实不符与库存错乱。与 016 一起构成"支付结果确认完全不可信"的组合结论。

**修复**：以 `response.getOutTradeNo()` 为准做等值校验，并校验 `response.getTotalAmount()` 与订单 `pay_amount` 相等；`/alipay/query` 移出白名单，要求登录并校验订单归属；`paySuccessByOrderSn` 内部再做状态与幂等判断。

**验证**：传入不匹配的 `outTradeNo` 与 `tradeNo` 时返回失败且订单状态不变。

### 3.6 SEC-MALL-018 会员端 JWT 密钥硬编码且生产未覆盖

**定级：严重** —— 无需认证（A=4）即可离线伪造任意会员令牌，影响为账号接管与订单数据读取（B=4 视为身份体系与数据面同时失守）；与 A 轮 SEC-MALL-001（后台侧同问题）同源。置信度：确认（代码自证：配置项明文 + prod 未覆盖）。

**位置**：`mall-portal/src/main/resources/application.yml:15-19`；验签实现 `mall-security/src/main/java/com/macro/mall/security/util/JwtTokenUtil.java:42-69`；`application-prod.yml` 全文无 `jwt` 段

**代码证据**

```yaml
jwt:
  tokenHeader: Authorization
  secret: mall-portal-secret
  expiration: 604800
```

**调用链**：本地以 HS256 + `mall-portal-secret` 签发 `{sub:<任意会员用户名>, exp:<未来>}` → `JwtAuthenticationTokenFilter:36-56` → `JwtTokenUtil.getUserNameFromToken` 验签通过 → `loadUserByUsername` 加载会员 → 建立认证 → 调用 `/order/**`、`/member/**`。

**可利用性**：密钥出现在仓库与镜像中；令牌只承载 `sub/created/exp`，无 `kid`、无服务端吊销，7 天有效。

**复现**

```
python3 -c 生成 HS256 token(secret='mall-portal-secret', sub='member01')
curl -H "Authorization: Bearer <token>" http://portal:8085/order/list?status=-1
```

**影响**：完全绕过登录接管任意会员（含读取其收货地址、动用积分与优惠券、以其身份下单与退货）。与 SEC-MALL-001 叠加后，前后台可被同一手法同时伪造。

**修复**：密钥移出代码，由配置中心/环境变量按环境独立注入（≥32 字节随机），纳入 KMS 并支持轮换；轮换时引入 `kid` 使历史令牌立即失效。

**验证**：用 `mall-portal-secret` 签发的令牌访问 `/order/list` 返回 401。

### 3.7 SEC-MALL-019 下单主流程无事务

**定级：高危** —— 需普通会员登录（A=3），会造成订单、库存、积分、优惠券四套账不一致（B=3 业务中断/数据错乱），涉及订单金额与库存（C 间接资金，上调一级，封顶高危）。置信度：确认。

**位置**：`mall-portal/src/main/java/com/macro/mall/portal/service/impl/OmsPortalOrderServiceImpl.java:94-250`（无 `@Transactional`，全类 0 处）

**代码证据**

```java
lockStock(cartPromotionItemList);          // L165 库存锁定
orderMapper.insert(order);                 // L224 订单主表
orderItemDao.insertList(orderItemList);    // L229 订单明细
updateCouponStatus(...);                   // L232 优惠券
memberService.updateIntegration(...);      // L240 积分
deleteCartItemList(...);                   // L243 购物车
sendDelayMessageCancelOrder(order.getId());// L245 MQ 投递
```

**调用链**：`POST /order/generateOrder` → `generateOrder` → 七步独立提交；`paySuccess:253-265`（改状态 + 扣库存）与 `cancelOrder:297-325`（改状态 + 释放库存 + 回滚优惠券 + 返还积分）同样无事务。

**可利用性 / 前提**：无需恶意构造，任何一步异常（明细字段超长、MQ 不可达、Redis 抖动）都可触发；攻击者也可主动构造超长 `productName` 等使后续写入失败。

**影响**：出现"锁了库存没有订单""扣了积分没有订单""有订单没有明细"等半成品状态，需人工对账；恶意用户可反复制造半成品订单占用库存（拒绝服务）；MQ 投递失败会让订单永不被超时关闭。

**修复**：`@Transactional(rollbackFor = Exception.class)` 包住本地库写；MQ 投递移到 `afterCommit` 或本地消息表；积分扣减改条件更新。

**验证**：在 `insertList` 处人为抛异常，确认订单主表与库存锁均回滚。

### 3.8 SEC-MALL-020 积分使用字段未落库，取消订单永不返还积分

**定级：高危** —— 需普通会员登录（A=3，任何使用积分的订单都会复现），造成客户资产（积分）永久损失（B=4，按 1.2「客户资产损失」直接取 4，**不再借要素 C 的"间接涉及"上调**——旧写法属用户所说"理由写不硬"）→ A3/B4 映射为高危。置信度：确认。

**位置**：`mall-portal/src/main/java/com/macro/mall/portal/service/impl/OmsPortalOrderServiceImpl.java:224`（insert）与 `:235-241`（setUseIntegration 在 insert 之后）；返还判断见 `:288-291`、`:320-323`

**代码证据**

```java
orderMapper.insert(order);                                  // L224：此时 useIntegration 仍为 null
if (orderParam.getUseIntegration() != null) {
    order.setUseIntegration(orderParam.getUseIntegration()); // L236：insert 之后才设置
    memberService.updateIntegration(currentMember.getId(),
        currentMember.getIntegration() - orderParam.getUseIntegration());  // L240：已扣减
}
// cancelOrder:320
if (cancelOrder.getUseIntegration() != null) { ... }        // 从库里读，恒为 null
```

**调用链**：`POST /order/generateOrder`（带 `useIntegration`）→ 账户积分已扣（`updateIntegration:148-154`）→ `oms_order.use_integration` 落库为 NULL → 订单超时（延迟消息或 `POST /order/cancelTimeOutOrder`）→ `cancelOrder:320` 判断为 null → 跳过返还。

**可利用性 / 前提**：任何使用积分的订单都会复现，无需特殊前提；`PortalOrderDao.xml:29-48` 的 `getTimeOutOrders` 虽然 select 了 `use_integration`，但库中该列就是 NULL。

**影响**：每笔被取消/超时的积分订单都永久吞掉客户积分；订单表无使用记录，客诉与对账无据；缺陷可稳定复现且覆盖全部积分订单。

**修复**：`insert` 前设置 `useIntegration`（与 `integrationAmount` 一起），取消路径按 `order.use_integration` 做条件原子返还；同时清理 L183/L212 对 `integration` 字段的重复赋值。

**验证**：用积分下单后查 `oms_order.use_integration` 非空；取消后会员积分恢复到下单前。

### 3.9 SEC-MALL-025 MQ 消费端信任消息 + 生产 MQ 弱口令

**定级：高危** —— 需能访问 MQ（A=2：内网/弱口令可及），可批量关闭订单并回滚库存与优惠券（B=3），属状态变更类消费逻辑缺来源校验（维度 17 判定规则：高危起评）且涉及订单金额（C 上调）。置信度：确认。

**位置**：`mall-portal/src/main/java/com/macro/mall/portal/component/CancelOrderReceiver.java:16-25`；`mall-portal/src/main/resources/application-prod.yml:29-34`

**代码证据**

```java
@RabbitListener(queues = "mall.order.cancel")
public class CancelOrderReceiver {
    @RabbitHandler
    public void handle(Long orderId){
        portalOrderService.cancelOrder(orderId);   // 无来源校验、无签名、无归属
    }
}
```

**调用链**：向 exchange `mall.order.direct`、routingKey `mall.order.cancel` 投递 `orderId` → `CancelOrderReceiver.handle` → `cancelOrder` → 状态置 4、`releaseSkuStockLock`、回滚优惠券与积分。

**可利用性**：`application-prod.yml:33-34` 为 `mall/mall`，vhost `/mall`，无 TLS、无来源限制；任何能连 5672 的主体（同网段失陷主机、外包运维、误配置的服务）都可投递伪造消息。消息体只有一个 `Long`，无法与正常消息区分。

**影响**：批量关单造成业务中断与账务错乱；消费逻辑一旦扩展为退款或入账，同一入口直接成为资金通道；日志无法区分真伪消息，事后追溯困难。

**修复**：消息体加来源标识 + 时间戳 + HMAC 签名并在消费端校验；MQ 改强口令、启用 TLS、vhost 最小权限；消费端校验订单状态与消息时效并落幂等表。

**验证**：投递未签名的消息被消费端丢弃；用 `mall/mall` 无法再连上 broker。

### 3.10 SEC-MALL-033 搜索服务全部接口无鉴权，含索引重建与删除

**定级：高危** —— 无需认证（A=4）即可删除/重建/覆盖索引，造成前台搜索整体失效与商品展示被篡改（B=3 业务中断）；索引含价格与库存，篡改后可影响交易展示，但不直接造成资金变动，故不上调为严重。置信度：确认。

**位置**
- 依赖：`mall-search/pom.xml:20-35`
- 控制器：`mall-search/src/main/java/com/macro/mall/search/controller/EsProductController.java:32,40,48,56`
- 实现：`.../service/impl/EsProductServiceImpl.java:45,58,74,63`

**代码证据**

```java
// pom.xml:20-35 —— 只有这两个依赖，没有 mall-security，也没有 spring-boot-starter-security
<dependency><artifactId>mall-mbg</artifactId></dependency>
<dependency><artifactId>spring-boot-starter-data-elasticsearch</artifactId></dependency>

// EsProductController.java:31-45
@Operation(summary = "导入所有数据库中商品到ES")
@RequestMapping(value = "/importAll", method = RequestMethod.POST)
public CommonResult<Integer> importAllList() { return CommonResult.success(esProductService.importAll()); }

@Operation(summary = "根据id删除商品")
@RequestMapping(value = "/delete/{id}", method = RequestMethod.GET)   // 写操作却用 GET
public CommonResult<Object> delete(@PathVariable Long id) { esProductService.delete(id); ... }
```

**调用链**：`POST /esProduct/importAll` → `EsProductServiceImpl.importAll:45` → `EsProductDao.getAllEsProductList(null)`（全表 JOIN）→ `productRepository.saveAll(...)` 覆盖 `pms` 索引；`GET /esProduct/delete/{id}` → `productRepository.deleteById(id)`；`POST /esProduct/delete/batch` → `deleteAll`；`POST /esProduct/create/{id}` → `save`（可写入任意 id 对应的库内商品）。

**可利用性**：三条证据同时成立——(a) 依赖树中无任何安全 starter（`grep -rn "spring-boot-starter-security" --include=pom.xml .` 仅命中 `mall-security`、`mall-demo`）；(b) 本模块无 `SecurityFilterChain`/`WebSecurityConfigurer`/`HandlerInterceptor`；(c) 8 个映射方法上无任何鉴权注解。生产同样成立（profile 未引入安全配置）。唯一不确定项是网络可达性（Q15）。

**复现**

```
curl -X POST http://search:8081/esProduct/importAll          # 返回导入条数，索引被整体重建
curl http://search:8081/esProduct/delete/1                     # 删除 id=1 的文档，前台搜索不再出现该商品
curl -X POST "http://search:8081/esProduct/delete/batch?ids=1,2,3"
```

**影响**：可清空或污染整个搜索索引 → 前台搜索页全空或返回伪造商品（价格、库存、图片、标题均可被改）；`importAll` 可被反复触发，叠加 035 造成资源耗尽。搜索是电商主流量入口，属可用性与展示完整性问题。

**修复**：引入 `mall-security`（或最小化的 `spring-boot-starter-security` + JWT 过滤器）；读接口（`search`/`search/simple`/`recommend`/`search/relate`）放行，写接口（`importAll`/`delete`/`delete/batch`/`create`）纳入后台资源权限；`delete/{id}` 改为 `DELETE` 方法；网关层再限制 `/esProduct/**` 仅内网可达。

**验证**：无令牌调用 `POST /esProduct/importAll` 返回 401/403；带普通会员令牌同样返回 403。

### 3.11 SEC-MALL-039 全部 13 个接口无鉴权，`GET /brand/delete/{id}` 可未授权删除品牌

**定级：高危** —— 无需认证（A=4）即可删除/新增/篡改商品品牌数据，品牌被删后前台商品列表品牌信息缺失、按品牌筛选失效（B=3 业务中断 + 展示完整性受损）。品牌数据不含资金与个人信息，故不上调为严重。置信度：确认。

**位置**
- 安全配置：`mall-demo/src/main/java/com/macro/mall/demo/config/SecurityConfig.java:33-37`（关键行 35）
- 删除接口：`.../controller/DemoController.java:70-82`（映射 71、方法 73）
- 其余写接口：`DemoController.java:39-52`（create）、`:54-68`（update）

**代码证据**

```java
// SecurityConfig.java:27-37
@Configuration
@EnableWebSecurity
public class SecurityConfig{
    @Bean
    SecurityFilterChain filterChain(HttpSecurity httpSecurity) throws Exception {
        httpSecurity.authorizeHttpRequests(registry -> registry.requestMatchers("/**").permitAll());
        return httpSecurity.build();
    }

// DemoController.java:70-74
@Operation(summary = "删除品牌")
@RequestMapping(value = "/brand/delete/{id}", method = RequestMethod.GET)   // 写操作却用 GET
@ResponseBody
public CommonResult deleteBrand(@PathVariable("id") Long id) {
    int count = demoService.deleteBrand(id);
```

**调用链**：`GET /brand/delete/{id}` → `DemoController#deleteBrand:73` → `DemoServiceImpl#deleteBrand:45` → `PmsBrandMapper#deleteByPrimaryKey`（MBG 参数化）→ `pms_brand` 行被删除。

**可利用性**：三条同时成立——(a) `SecurityConfig.java:35` 对 `/**` permitAll；(b) 全模块无 `formLogin`/`httpBasic`/自定义认证过滤器，`UserDetailsService`（`SecurityConfig.java:44-59`）无调用入口；(c) 13 个映射方法上无 `@PreAuthorize`，也无注册的 `HandlerInterceptor`。删除接口用 GET，**不受 Spring Security 默认 CSRF 保护**，外部请求无需任何令牌即可触发。

**复现**

```
curl -i "http://demo:8082/brand/1"            # 先确认 id=1 存在，返回品牌 JSON
curl -i "http://demo:8082/brand/delete/1"     # 再删除，返回 {"code":200}
curl -i "http://demo:8082/brand/1"            # 返回 data:null，删除生效
```

**影响**：品牌数据是商品展示的关联维度（`pms_product.brand_id`）。批量遍历 id 删除可让前台商品列表大面积丢失品牌名与 logo、按品牌检索结果为空，属展示完整性与可用性问题；新增/改名则可植入钓鱼 logo URL 或误导性品牌名（`PmsBrandDto.logo`、`bigPic` 均无域名白名单）。

**修复**：把 `filterChain` 改为最小白名单 + 认证入口（本模块当前连认证入口都没有，应先决定用 `mall-security` 的 JWT 还是表单登录）；写接口纳入资源权限；`/brand/delete/{id}` 改为 `DELETE` 方法；无论前端是否有入口，服务端都必须鉴权。

**验证**：无令牌调用 `GET /brand/delete/1` 返回 401/403；带普通后台令牌调用返回 200 且行为与权限矩阵一致。

**POST 写接口的边界（须在复测时一并核对）**：`/brand/create`、`/brand/update/{id}` 当前被 Spring Security **默认开启的 CSRF 过滤器**拦住（无 token 返回 403，且本工程没有任何页面渲染 `_csrf`，外部取不到 token）。这是框架默认值带来的偶然防护，不是设计：示例工程常见的 `csrf(AbstractHttpConfigurer::disable)` 一加，这两条立刻变为可未授权调用。因此本条按"无鉴权"定级，复现只取 GET 删除做实证。

---

## 4 中危问题

### 4.1 详述（5 条）

#### 4.1.1 SEC-MALL-002 `/admin/register` 免鉴权创建启用状态管理员

| 项 | 内容 |
|---|---|
| 等级 | **中危**（2026-12-22 回归修订，原高危） |
| 置信度 | 确认 |
| 定级理由 | 无需认证（A=4），可自助创建**启用状态**的后台账号，但新账号无角色、动态鉴权默认拒绝（B=2「身份/账号体系管控失守：可自助建号，未直接造成数据外泄或资金变动」）→ A=4 / B=2 按 1.3 映射为**中危**。原定高危系旧矩阵缺 B=2 档位、借用 B=3 所致，属等级虚高 |
| 位置 | `mall-admin/src/main/resources/application.yml:46`；`mall-admin/src/main/java/com/macro/mall/controller/UmsAdminController.java:47-55`；`mall-admin/src/main/java/com/macro/mall/service/impl/UmsAdminServiceImpl.java:79-96` |

**证据**

```yaml
# application.yml:33-50（节选）
secure:
  ignored:
    urls:
      - /admin/register     # ← 第 46 行
```

```java
// UmsAdminServiceImpl.java:79-96（节选）
public UmsAdmin register(UmsAdminParam umsAdminParam) {
    UmsAdmin umsAdmin = new UmsAdmin();
    BeanUtils.copyProperties(umsAdminParam, umsAdmin);
    umsAdmin.setCreateTime(new Date());
    umsAdmin.setStatus(1);                 // ← 第 83 行：直接启用
    ...
    umsAdmin.setPassword(passwordEncoder.encode(umsAdmin.getPassword()));
    adminMapper.insert(umsAdmin);
    return umsAdmin;
}
```

**调用链**

```
POST /admin/register（无 Authorization）
 → SecurityConfig:43-45 permitAll（命中白名单）
 → UmsAdminController#register:47-55
 → UmsAdminServiceImpl#register:79-96 → insert(status=1)
 → POST /admin/login 取得有效 token（validateToken 只校验 enabled）
```

**可利用性论证**：零前置条件；`passwordEncoder` 使用 BCrypt（`CommonSecurityConfig.java:20-22`），说明口令本身不会弱存，但账号可自助创建。新账号无角色，`DynamicAuthorizationManager` 默认拒绝其访问非白名单接口，**故本条不构成"直接提权"**，而是账号体系失控 + 登录审计污染 + 与 SEC-MALL-009/001 组合后的提权跳板。

**复现方法**：`POST /admin/register {"username":"attacker01","password":"Passw0rd!","icon":null}` → 返回 200 且含 id；随后 `POST /admin/login` 用该口令可取 token。

**影响分析**：账号可批量创建并合法登录，登录日志（`UmsAdminLoginLog`）中混入攻击者记录，事后无法区分；若运维按"用户名是否存在"排查，会被误导。

**修复代码**

```java
// 删除 application.yml:46 的 - /admin/register
umsAdmin.setStatus(0);          // 新账号待审批
// 注册接口改为超管专属：不加入白名单，加入 ums_resource 并绑定"账号管理"资源
```

---

#### 4.1.2 SEC-MALL-034 ES 与数据库凭证：ES 无认证无 TLS、生产库明文弱口令

**定级：中危** —— 需内网可达（A=2），可直读/直改索引与商品库（B=3 业务中断 + 数据面暴露）。置信度：确认（代码自证：配置项明文且生产 profile 未覆盖）。

**位置**：`mall-search/src/main/resources/application-prod.yml:5`（DB 口令）、`:14`（Druid 口令）、`:20`（ES 地址）

```yaml
username: reader
password: 123456
...
      login-username: druid
      login-password: druid
...
  elasticsearch:
    uris: es:9200        # 无 username/password，无 https
```

**调用链**：任意能访问 `es:9200` 的主体 → 直接 `POST /pms/_delete_by_query` 或 `PUT /pms/_doc/1` 篡改索引，完全绕过应用；`reader/123456` 可直连 MySQL 读全量商品与库结构。

**影响**：ES 在 8.x 默认开启安全特性但本配置未提供任何凭证，若部署为禁用安全的单节点则无任何保护；索引可被清空（搜索瘫痪）或写入虚假商品。DB 只读账号泄露商品库结构，为注入与数据爬取提供便利。

**修复**：ES 启用账号口令 + TLS（或至少绑定内网并配 IP 白名单）；DB/Redis/Druid 口令改环境变量注入、禁止默认值；建立轮换流程。

**验证**：`curl http://es:9200/_cat/indices` 返回 401；`mysql -ureader -p123456` 连接失败。

#### 4.1.3 SEC-MALL-035 索引全量重建无分批、无并发控制、无失败回滚

**定级：中危** —— 触发无需认证（A=4）、后果为业务中断（B=3），按矩阵基准为高危；因放大倍数受 ES `max_result_window`（默认 10000）与商品规模约束、且需高频触发，故按更保守的中危记录（见 `severity-and-report.md` 1.4：取不出可信放大倍数时不上调）。置信度：确认。

**位置**：`.../service/impl/EsProductServiceImpl.java:45-55`；`mall-search/src/main/resources/dao/EsProductDao.xml:14-45`

**代码证据**

```java
public int importAll() {
    List<EsProduct> esProductList = productDao.getAllEsProductList(null);  // 一次性全量入内存
    Iterable<EsProduct> esProductIterable = productRepository.saveAll(esProductList);
    ...
}
// EsProductDao.xml:38-41
from pms_product p
left join pms_product_attribute_value pav on p.id = pav.product_id
left join pms_product_attribute pa on pav.product_attribute_id= pa.id
where delete_status = 0 and publish_status = 1
```

**调用链**：`POST /esProduct/importAll` → 单条 SQL 全表 LEFT JOIN（商品 × 属性值，行数为商品数的数十倍）→ MyBatis 一次性映射为 `List<EsProduct>` → `saveAll` 全量写入 ES。

**可利用性 / 前提**：无需认证即可反复触发；并发触发时两次 `saveAll` 并行写同一索引，产生写入放大与版本冲突；`create` 与 `importAll` 并发会重复覆盖。

**影响**：商品量达十万级时堆内存打满 → JVM OOM 重启；重建期间索引处于半更新状态，前台搜索出现"部分商品消失/重复"；无进度与断点，失败后只能整体重跑。

**修复**：按 id 区间分批（每批 500–1000）读取与写入；同一时刻只允许一个重建任务（`Redis` 分布式锁或数据库标记位）；写入完成后用别名切换（`pms_v1` → 别名 `pms`）避免半更新；接口加鉴权与频控（依赖 033 的修复）。

**验证**：连续两次调用 `importAll`，第二次返回"已有任务在执行"；重建完成后 `_count` 与库内商品数一致。

#### 4.1.4 SEC-MALL-038 生产开启 Swagger/API 文档与 Druid 监控台，且本模块无鉴权层

**定级：中危**（回归：原低危）—— 无需认证（A=4：本模块根本没有鉴权层，`/druid/**` 只剩默认口令 `druid/druid`），可读取 SQL 原文与内部 URI，并**重置监控统计**（B=2「审计/监控数据可被读取并重置，影响事后追溯」）→ A4/B2 映射为中危。原按 B=1（内部信息泄露）定低危，属"忽略可重置"的低估；仅含 Swagger/Actuator 的同类条目（A-1 的 012、A-4 的 042）仍按低危，差别就在此处有 Druid 控制台。置信度：确认。

**位置**：`mall-search/src/main/resources/application.yml:18-33`（springdoc 在基础配置开启，无 prod 关闭）；`mall-search/src/main/resources/application-prod.yml:13-14`（`login-username: druid / login-password: druid`）

```yaml
# application.yml:18-33
springdoc:
  swagger-ui:
    enabled: true
  api-docs:
    enabled: true
# application-prod.yml:12-14
      stat-view-servlet:
        login-username: druid
        login-password: druid
```

**调用链**：`GET /v3/api-docs` → springdoc 直接返回本模块 8 个接口的定义（无需任何凭据）；`GET /druid/index.html` → Druid `StatViewServlet` 仅校验默认口令 → 进入 `/druid/sql.html`（SQL 原文与执行统计）与 `/druid/websession.html`（会话统计），`resetEnable` 默认开启，可清空统计。

**复现**

```
curl http://search:8081/v3/api-docs            # 200，返回 8 个接口定义
curl -c /tmp/c "http://search:8081/druid/index.html"   # 表单登录 druid/druid 后 200
curl -b /tmp/c -X POST "http://search:8081/druid/reset-all.json"   # 统计被清空
```

**影响**：SQL 原文与库表结构外泄，为注入与越权提供靶点；监控统计可被清空，事后追溯与容量分析失去依据。叠加 033（写接口无鉴权），攻击者可在同一模块内完成"看结构 → 改索引 → 抹痕迹"。

**修复**：生产关闭 `springdoc.api-docs.enabled` 与 `swagger-ui.enabled`；`stat-view-servlet.enabled: false`，确需保留时改强口令 + 内网 IP 白名单 + `resetEnable: false`；根本修复仍是 033 的鉴权层。

**验证**：`/v3/api-docs` 返回 404；`/druid/index.html` 内网外不可达、内网需强口令；`reset-all.json` 返回 403。

#### 4.1.5 SEC-MALL-040 数据库以 root/root 明文连接且关闭 TLS

**定级：中危** —— 需能获取仓库或制品（A=3），即可直连数据库并具备**超级用户**权限（B=3 数据面完全暴露）。置信度：确认（代码自证：配置项明文，且本模块**只有** `application.yml`，不存在任何 profile 覆盖）。

**位置**：`mall-demo/src/main/resources/application.yml:7-10`

```yaml
datasource:
  url: jdbc:mysql://localhost:3306/mall?useUnicode=true&characterEncoding=utf-8&serverTimezone=Asia/Shanghai&useSSL=false
  username: root
  password: root
```

**调用链**：任何拿到源码/镜像的人 → 读取 `application.yml:9-10` → 若数据库端口可达（`localhost` 在容器编排中通常被覆盖为服务名，且 `useSSL=false` 意味着口令明文过网）→ `root` 账号可读写全库（订单、会员、后台账号哈希）。

**影响**：与 A-1 的 SEC-MALL-006 同类，但**权限更高**（`root` 而非只读 `reader`）。`root` 可 DROP 表、修改订单金额、替换后台账号口令哈希。`useSSL=false` 使口令与结果集在网络上明文传输。

**修复**：改环境变量注入；应用账号降为最小权限（仅本模块需要的 `pms_brand` 读写）；开启 TLS 或走内网加密通道；本模块若只用于演示，应在 `application.yml` 中显式标注并阻止其被打包进生产镜像。

**验证**：配置中无明文口令；用低权限账号连接后执行 `DELETE FROM pms_brand` 被拒绝。

### 4.2 汇总（其余 15 条）

| 编号 | 标题 | 位置 | 定级理由 / 说明 | 验证方法 |
|---|---|---|---|---|
| SEC-MALL-004 | `/aliyun/oss/policy` 免鉴权发签名 | `OssController.java:30`、`application.yml:50` | A=4 无认证；仅能写固定前缀、300s 有效期、无读删权限 → 中危而非高危 | 无 Authorization 请求 `GET /aliyun/oss/policy`，返回 accessKeyId/policy/signature 即成立；再用该 policy 直传 OSS 能成功 |
| SEC-MALL-005 | `/druid/**` 免鉴权 + 默认口令 druid/druid | `application-prod.yml:13-14`、`application.yml:44` | 只剩一层默认凭证，暴露 SQL/表结构/内部 URI | 无 Spring Security 凭据访问 `/druid/index.html`，用 `druid/druid` 能登录即成立 |
| SEC-MALL-006 | 生产配置明文弱口令（DB reader/123456、Redis 无口令、MinIO minioadmin） | `application-prod.yml:4-5, 20, 26-27` | 配置随代码分发；Redis 可达时可篡改 `ums:admin` 缓存伪造身份 | 用 `reader/123456` 连 `db:3306`；`redis-cli -h redis` 无口令 `GET ums:admin`；`mc` 用 minioadmin 列桶 |
| SEC-MALL-007 | `/admin/list`、`/admin/{id}` 回传 BCrypt 哈希 | `UmsAdminController.java:121, 129`；`UmsAdmin.java:12` 无 `@JsonIgnore` | 低权限运营可批量导出全量管理员哈希 | 带任意具备该资源的 token 调 `GET /admin/list`，响应 JSON 含 `"password":"$2a$..."` 即成立（静态可证：实体无 `@JsonIgnore`，Mapper `selectByExample` 返回全字段） |
| SEC-MALL-008 | 登录失败提示不一致，可枚举用户名 | `UmsAdminServiceImpl.java:104`（`Asserts.fail` 未被 `catch (AuthenticationException)` 捕获，经 `GlobalExceptionHandler:22-29` 回显） | "密码不正确" vs "用户名或密码错误"可区分 | 两次 `POST /admin/login`：存在账号 + 错误口令 → `密码不正确`；不存在账号 → `用户名或密码错误` |
| SEC-MALL-009 | `/admin/update/{id}` 可在不知旧口令下重置他人密码 | `UmsAdminController.java:136` → `UmsAdminServiceImpl.java:171-188` | 具备"用户管理"资源的账号可接管超管（内部纵向提权） | 低权限 token 调 `POST /admin/update/{超管id}` 传 `{"password":"NewPass1"}` → 用新口令登录超管成功即成立（静态可证：`update:174-184` 只比对"新旧哈希是否相同"，无旧口令入参）；同源方法 `updateRole:199-218`、`updateStatus` 亦不做层级校验 |
| SEC-MALL-010 | 登录无频控与锁定 | `application.yml:45`、`UmsAdminServiceImpl.java:99-119` | 全仓无 RateLimiter/Captcha/锁定实现，可在线爆破 | 对同一账号连续 20 次错误口令，全部返回业务错误、无 429/无锁定/无验证码即成立（静态可证：全仓无 `RateLimiter`/`Captcha`/`loginFailCount`） |
| SEC-MALL-021 | 订单详情缺归属校验，可遍历读他人订单与收货信息 | `OmsPortalOrderServiceImpl.java:396` | A=3（会员），B=3（单客户数据泄露），D 手机号/地址不上调 → 中危 | 会员 A 的令牌调 `GET /order/detail/{会员B的orderId}`，响应含 B 的 receiverName/receiverPhone 即成立 |
| SEC-MALL-022 | 取消订单缺归属校验，可关闭他人未支付订单 | `OmsPortalOrderServiceImpl.java:300` | A=3，B=3（业务中断），C 间接资金；竞争窗口有限 → 中危 | 会员 A 对 B 的未支付订单调 `POST /order/cancelUserOrder?orderId=`，B 的订单 status 变为 4 |
| SEC-MALL-023 | 超时关单批处理暴露给任意会员，批量改单不带状态条件 | `OmsPortalOrderServiceImpl.java:281` | A=3，B=3（批量业务中断）；与支付竞争可致已付款订单被关闭 → 中危（提示升级路径） | 任一会员令牌调 `POST /order/cancelTimeOutOrder` 返回处理条数；与 `paySuccess` 并发时已付款订单被改为 4 |
| SEC-MALL-024 | 库存锁定先查后改无并发控制，可超卖 | `OmsPortalOrderServiceImpl.java:737` | A=3，B=3（超卖/赔付），需精确并发窗口 → 中危 | 对库存 1 的 SKU 并发提交两笔下单，两者均建单而 `lock_stock` 只加 1（后写覆盖）；`updateSkuStock` 可使 `stock` 为负 |
| SEC-MALL-026 | 支付宝通知未校验 app_id / seller_id / 金额 | `AlipayServiceImpl.java:91` | 验签已存在，缺的是绑定关系校验；公钥是否按应用隔离待确认 → 中危 | 用本商户密钥对一条 `app_id` 为他人、`total_amount` 小于订单的通知签名后 POST `/alipay/notify`，订单仍被置已支付（静态可证：L91-97 只用 trade_status 与 out_trade_no） |
| SEC-MALL-027 | 退货申请订单号与金额由前端决定且无归属校验 | `OmsPortalOrderReturnApplyServiceImpl.java:24` | A=3，B=3；需后台按申报值退款才形成资金链 → 中危 | 以 A 的令牌 POST `/returnApply/create` 传 B 的 orderId 与任意 productRealPrice，落库成功且 `member_username` 为 B |
| SEC-MALL-029 | portal 生产配置明文弱口令（DB/Redis/MQ/Druid） | `application-prod.yml:8` | 需能接触仓库/制品或内网直达（A=2），B=3（数据层暴露）→ 中危 | `mysql -ureader -p123456`、`redis-cli -h redis`（空口令）、`rabbitmqadmin -u mall -pmall` 三者均能连上即成立 |
| SEC-MALL-030 | portal 侧 Swagger / **Druid 监控台**免鉴权且生产未关闭 | `application.yml:31` | **A=4（白名单 + 默认口令等价无认证），B=2（监控数据可读取并重置，影响事后追溯）→ 中危**（回归：原按 B=1 计低危） | 无 token `GET /druid/index.html` 用 `druid/druid` 登录成功，且 `POST /druid/reset-all.json` 能清空统计；`GET /v3/api-docs` 返回 200 |

> 002 的详述见 4.1.1（原定高危，回归降为中危，保留完整证据供整改对照）。

## 5 低危问题汇总

| 编号 | 标题 | 位置 | 说明 | 验证方法 |
|---|---|---|---|---|
| SEC-MALL-011 | JWT 校验失败时把完整 token 写 info 日志 | `JwtTokenUtil.java:63, 69` | 落盘的多为非法令牌，但真实过期令牌同样被记录；日志经 logstash 外送 | 携带被篡改的 `Bearer` token 请求任意接口，应用日志出现 `JWT签名验证失败:` + 完整 token 即成立（生产 `logging.level.com.macro.mall: info`，该行为 info） |
| SEC-MALL-012 | Swagger / Actuator 处于免鉴权白名单 | `application.yml:36-37, 43`、`52-64` | 当前 Actuator 仅默认 health/info；api-docs 暴露 160 个接口定义 | 无 token `GET /v3/api-docs/default` 返回 200 与接口清单；`GET /actuator/env` 当前应 404（未放开 exposure） |
| SEC-MALL-013 | CORS 任意源 + 允许凭证 | `GlobalCorsConfig.java:23-25` | 后台为 Header 携带 JWT、无 Cookie 会话，实际危害有限；引入 Cookie 即升级为严重 | 任意来源带 `Origin: https://evil.example` 请求，响应含反射的 `Access-Control-Allow-Origin` 与 `Allow-Credentials: true` 即成立 |
| SEC-MALL-014 | SQL 异常原文回显 | `GlobalExceptionHandler.java:59-67` | 泄露表名、字段名、SQL 片段 | 向任一 list 接口传类型非法参数（如 `pageSize=abc`）触发数据库异常，响应体出现数据库原始错误文本即成立 |
| SEC-MALL-028 | `/alipay/query` 异常时对 null 响应解引用 | `AlipayServiceImpl.java:129` | `catch` 后 `response` 为 null → NPE → 500；异常堆栈可能带内部类名 | 传非法 tradeNo 或断开支付宝网关使 `execute` 抛异常 → `GET /alipay/query` 返回 500（静态可证：catch 分支未 return，直接调 `response.isSuccess()`） |
| SEC-MALL-031 | portal 全局 CORS 任意源 + 允许凭证 | `GlobalCorsConfig.java:23` | 与 SEC-MALL-013 同类；当前 JWT 走 Header，无 Cookie 会话，危害有限 | 任意 Origin 请求 `/order/list`，响应含反射的 `Access-Control-Allow-Origin` 与 `Allow-Credentials: true` |
| SEC-MALL-032 | `/sso/info` 回传本人口令 BCrypt 哈希 | `UmsMemberController.java:69` | 泄露范围仅限本人，故低于 SEC-MALL-007 | 登录后 `GET /sso/info`，响应 JSON 含 `"password":"$2a$..."`（静态可证：`UmsMember.password` 无 `@JsonIgnore`） |
| SEC-MALL-036 | 搜索 DSL 全文写入 info 日志并经 logstash 外送 | `EsProductServiceImpl.java:151`、`:203`、`:237` | 日志含用户原始关键词（可含手机号等），且未转义，存在日志注入（CRLF）与关键词泄露 | 触发一次 `GET /esProduct/search?keyword=1%0aFAKE`，日志出现 `DSL:{...}` 全文且含换行伪造的第二行即成立 |
| SEC-MALL-037 | 分页与批量参数无上限 | `EsProductController.java:70-72`、`:84-86`、`:50` | `pageSize`/`pageNum`/`ids` 均无约束；`pageSize` 过大触发 ES `max_result_window` 报错，`ids` 过大造成请求体与批量删除放大 | `GET /esProduct/search?pageSize=20000` 返回 500（超 `max_result_window`）；`POST /esProduct/delete/batch` 传 5000 个 id 不报错且全部执行 |
| SEC-MALL-041 | 分页与全量列表无上限，`pageSize<=0` 时退化为全表查询 | `DemoController.java:87-89`、`:32-35`；`DemoServiceImpl.java:50-53` | `pageSize` 直接进 `PageHelper.startPage`，无上限；PageHelper 在 `pageSize<=0` 时**不施加 limit**，返回全表；`/brand/listAll` 无分页直接 `selectByExample` 全表 |
| SEC-MALL-042 | springdoc/Swagger 全开且免鉴权 | `application.yml:35-47`；`SpringDocConfig.java:24-49` | 暴露 13 个接口的参数模型、`/template/**` 内部调用链；叠加 039 无鉴权，攻击者无需猜测路径 |
| SEC-MALL-043 | 日志级别固定 debug，MyBatis SQL 与参数落盘 | `application.yml:26-29` | `com.macro.mall: debug` 是唯一配置（无 prod 覆盖），mapper 包 debug 会打印 SQL 与绑定参数；模块引入了 `logstash-logback-encoder`（`pom.xml:32-35`）但仓库内无 `logback-spring.xml`，外送未启用 |

## 6 监管映射（本轮不适用）

被测系统为开源电商演示工程，**不属于** HKMA 认可机构、非 PCICSO 指定营运者，不处理真实客户资金与个人数据，因此不做条款级映射。若整体移植进港行环境（例如作为手机银行商城），需按下列方向补齐（**未经条款原文核对，不作为结论**）：

| 缺陷类别 | 移植后需对齐的依据方向 | 条目 |
|---|---|---|
| 认证与令牌 | HKMA TM-E-1 客户认证与访问控制；TM-C-1 身份与授权管理；令牌密钥纳入密钥管理 | 001、015、018 |
| 支付结果确认 | TM-E-1 交易完整性与不可否认性；支付渠道对账；商户号/应用隔离 | 016、017、026 |
| 账务一致性 | TM-C-1 数据完整性；客户资产（积分/优惠券）账簿与对账控制 | 019、020、024 |
| 越权与个人信息 | PDPO Cap.486 附表 1 DPP4（数据保安）、DPP2；TM-E-1 数据访问控制 | 021、022、027、007、032 |
| 配置与基础设施 | TM-C-1 网络安全与配置基线、中间件安全基线、密钥与凭证管理 | 005、006、012、029、030、034、038、040、042 |
| 变更与批处理 | TM-C-1 变更授权与职责分离；批处理与索引重建纳入生产变更 | 023、033、035、039 |
| 日志与审计 | 行内日志与审计基线（可读性、不可否认、留存） | 011、036、043 |

---

## 7 待确认事项

| # | 缺失项 | 无法判定什么 | 影响条目 | 建议提供方 |
|---|---|---|---|---|
| Q1 | Hutool 5.8.40 `JWTUtil.verify` 对 `header.alg` 的处理 | 是否存在 alg 篡改（`none`/算法混淆）绕过验签 | 001 | 安全组件组 |
| Q2 | 生产是否由配置中心覆盖 `jwt.secret` 与数据源口令 | 若已覆盖，001 由严重降为中危、006 降为提示 | 001、006、018 | 运维 |
| Q3 | 网关是否对外暴露 `/druid/**`、`/actuator/**`，是否有 IP 白名单 | 005/030/038 的 A 要素（当前取 4）；若仅内网可达则 A=2，等级回落 | 005、012、030、038 | 运维/网络 |
| Q4 | MinIO 桶是否绑定 CDN 或对外域名 | 003 的影响面（能否以银行域名直接访问恶意内容） | 003 | 基础架构 |
| Q5 | `ums_resource` 生产实际数据 | 动态鉴权是否覆盖 160 个接口（未配只是 403，不影响本轮结论） | — | 运维 |
| Q6 | 未捕获异常的默认错误响应体 | 014 的实际泄露面（是否含堆栈） | 014 | 需运行时抓包 |
| Q7 | 是否存在前置 API 网关的登录频控 | 010 若网关已限流，可降为中危以下 | 010 | 运维 |
| Q8 | 生产实际生效配置（配置中心是否覆盖 portal 的 `jwt.secret`、DB/Redis/MQ 口令） | 018 是否降为中危、029 是否降为提示 | 018、029 | 运维 |
| Q9 | 支付宝 `alipayPublicKey` 是否按应用隔离 | 026 能否升级为“可用低额交易核销高额订单” | 026 | 支付对接人 |
| Q10 | 后台退货审批按哪个字段计算退款额 | 027 是否构成实际资金损失 | 027 | 后台退款模块负责人 |
| Q11 | 生产 RabbitMQ 是否启用 TLS / vhost 隔离 / 网络 ACL | 025 的 A 要素（A=2 是否降为 1） | 025 | 运维 |
| Q12 | 网关是否对 `/order/**`、`/alipay/**` 追加鉴权或限流 | 016/017 的可达性 | 016、017 | 运维/网络 |
| Q13 | `ums_resource` 生产数据（portal 无动态鉴权，仅影响可用性） | 不影响结论 | — | 运维 |
| Q14 | 短信通道是否已在真实部署接入 | 若已接入且不回显，015 降为中危 | 015 | 会员账号组 |
| Q15 | `mall-search` 是否经网关暴露、是否有内网 ACL | 033 的 A 要素（4 或 2） | 033 | 运维/网络 |
| Q16 | ES 生产是否在部署层另有鉴权（xpack/前置代理） | 034 的实际暴露面 | 034 | 运维/DBA |
| Q17 | 生产 `pms_product` 行数与属性值放大倍数 | 035 的 OOM 阈值与最终等级 | 035 | 商品/数据组 |
| Q18 | `mall-demo` 是否在任何环境实际部署 | 039/040 是“实验室缺陷”还是“生产缺陷” | 039、040 | 运维/架构 |
| Q19 | 是否计划接入 `mall-security` 或表单登录 | 039 的修复方向；`AdminUserDetails` 恒 `true` 的账号状态问题是否被激活 | 039 | 研发负责人 |

---

## 8 已排查项

> 判据：已完成三问（数据可达性 / 防护是否存在 / 前提是否成立）且确认不成立，或确认不构成安全缺陷。每条写明排除理由，便于复现判断过程，也便于下一轮不重复劳动。

### 8.1 后台（mall-admin / mall-security / mall-common）

| # | 候选点 | 位置 | 三问结论 | 处理 |
|---|---|---|---|---|
| E1 | MBG 生成 SQL 中的 `${criterion.condition}`、`${orderByClause}` | `mall-mbg/src/main/resources/com/macro/mall/mapper/*.xml`（76 个文件） | 可达性：`Example` 对象全部由服务端代码构造，控制器不接受排序片段或条件片段入参；`setOrderByClause` 实参均为字符串常量（`"sort desc"` 等 10 处，已逐条查看）。无外部可控路径 | 撤销 |
| E2 | 手写 DAO XML 是否存在拼接 | `mall-admin/src/main/resources/dao/*.xml`（22 个）、`mall-portal/src/main/resources/dao/*.xml`（6 个） | 全部使用 `#{}`；`grep '\${'` 零命中 | 撤销 |
| E3 | 新接口未配置 `ums_resource` 是否等于裸奔 | `DynamicAuthorizationManager.java:55-73` | `needAuthorities` 为空时返回 `new AuthorizationDecision(false)`，且 `SecurityConfig.java:51-54` 对 `anyRequest` 应用该管理器 | 撤销（fail-closed，反而是可用性风险） |
| E4 | `/admin/info` 在白名单是否会泄露账号信息 | `UmsAdminController.java:89-92` | principal 为 null 时直接 `CommonResult.unauthorized(null)`；无 principal 无法进入后续查询 | 撤销 |
| E5 | `/admin/logout` 在白名单 | `UmsAdminController.java:108-113` | `principal.getName()` 在未认证时为 NPE→500，属可用性缺陷，不泄露数据、不改变鉴权结果 | 不计入（质量建议） |
| E6 | 口令存储是否弱算法 | `CommonSecurityConfig.java:20-22` | `BCryptPasswordEncoder`，未见 MD5/SHA1/明文 | 撤销（正向确认） |
| E7 | `@PreAuthorize` 是否存在但失效 | 全仓 | 工程未启用方法级安全（无 `@EnableMethodSecurity`），权限由动态资源承担；不存在"注解失效"场景 | 不适用 |
| E8 | CSRF | `SecurityConfig.java:56-58` | CSRF 关闭 + `STATELESS` + Header 携带 JWT，无 Cookie 会话 | 不适用 |
| E9 | `RequestUtil.getRequestIp` 信任 `x-forwarded-for` | `mall-common/.../RequestUtil.java:15-25` | 仅用于登录日志记 IP；伪造 IP 不改变访问控制结果，且需已认证才有意义 | 提示性建议，不占缺陷名额 |
| E10 | `UmsAdminServiceImpl.update:174` `rawAdmin.getPassword().equals(...)` | 同上 | id 不存在时 NPE→500，属健壮性问题；不导致校验被跳过 | 不计入（质量建议） |
| E11 | `SimpleDateFormat` 线程安全 | `MinioController.java:65`、`OssServiceImpl.java:53` | 均为方法内局部变量，非共享静态字段 | 撤销 |
| E12 | 反序列化组件（Fastjson/XStream/SnakeYAML） | `pom.xml` 全模块 | 未引入；`JSONUtil` 仅用于序列化出参，无 `parseObject` 到任意类型 | 撤销 |
| E13 | 上传接口的路径穿越（文件名含 `../`） | `MinioController.java:67` | MinIO 的 object key 是扁平字符串，`..` 不会跨桶；不构成文件系统穿越，只造成对象名不规范 | 撤销（不按穿越计） |

### 8.2 会员端（mall-portal）

| # | 候选点 | 位置 | 三问结论 | 处理 |
|---|---|---|---|---|
| P1 | Mapper 注入（`${}`） | `mall-portal/src/main/resources/dao/*.xml`（5 个） | 全部 `#{}`，`grep '\${'` 零命中；排序与条件片段均由服务端常量构造 | 撤销 |
| P2 | `pay`/`webPay` 金额被前端篡改 | `AlipayServiceImpl.java:59-65`、`:157-163` | 已改为从 `oms_order.pay_amount` 取值，前端只传订单号；篡改金额不成立 | 撤销（"任意未支付订单可被发起支付"另记影响有限） |
| P3 | `/order/confirmReceiveOrder`、`/order/deleteOrder` 越权 | `OmsPortalOrderServiceImpl.java:337-350`、`:408-420` | 均先比对 `member.getId()`，逻辑正确 | 撤销（正向确认） |
| P4 | `/cart/**`、`/member/address/**` 归属校验 | `OmsCartItemServiceImpl.java:39-138`、`UmsMemberReceiveAddressServiceImpl.java:26-80` | 全部查询条件带 `memberId`，无按 id 直取 | 撤销（正向确认） |
| P5 | 优惠券/积分分摊是否被重复乘算套利 | `OmsPortalOrderServiceImpl.java:157`、`:565`、`:662` | 逐项核算：`perAmount`/`couponAmount` 均为"单件分摊额"，聚合时乘 `quantity` 还原总额，`handleRealAmount` 用单件值，三处口径一致，**不存在重复抵扣** | 撤销（这是最像缺陷的一处，实测不成立） |
| P6 | `paySuccess` 是否因 `getCurrentMember()` 为 null 而退化 | `OmsPortalOrderServiceImpl.java:253` | 该方法不取当前用户；真正问题是缺支付凭证与归属校验，已按 SEC-MALL-016 记录 | 撤销（不重复计） |
| P7 | 定时任务多节点重复执行 | `OrderTimeOutCancelTask.java:14` | 类上 `@Component` 被注释（`//@Component`），Bean 未注册，`@Scheduled` 不生效 | 撤销（批处理风险转由 HTTP 入口承担，见 SEC-MALL-023） |
| P8 | 延迟队列队首长 TTL 阻塞短 TTL | `CancelOrderSender.java:25-32` | 属关单时效准确性问题，不产生越权或资金变动 | 不计入（质量建议） |
| P9 | `/home/**`、`/product/**`、`/brand/**` 免鉴权 | 三个 Controller 共 12 个接口 | 全部只读查询，无写操作、不返回用户数据 | 撤销 |
| P10 | 文件上传 / 反序列化 / SSRF | `mall-portal` 全模块 | 无上传组件、无 `ObjectInputStream`、无 fastjson 反序列化到任意类型、无外部 URL 请求入口 | 不适用 |
| P11 | CSRF | `SecurityConfig.java:56-58` | CSRF 关闭 + STATELESS + Header 携带 JWT，无 Cookie 会话 | 不适用 |
| P12 | 退款申请 `status` 被前端篡改 | `OmsPortalOrderReturnApplyServiceImpl.java:26` | 服务端强制 `setStatus(0)`，无法直接构造"已通过"的退货单 | 撤销 |
| P13 | `/sso/refreshToken` 可无限续签 | `UmsMemberController.java:93-105` | 只在旧令牌仍在有效期时续签，未放宽过期时间与权限 | 撤销 |
| P14 | 单例 Bean 持有可变请求状态 / 共享 `SimpleDateFormat` | `OmsPortalOrderServiceImpl.java:448`、`OmsPromotionServiceImpl` | `SimpleDateFormat` 为方法内局部变量；各 Service 无可变成员字段 | 撤销 |

### 8.3 搜索（mall-search）

| # | 候选点 | 位置 | 三问结论 | 处理 |
|---|---|---|---|---|
| S1 | Elasticsearch 查询注入（keyword 拼进 DSL） | `EsProductServiceImpl.java:117-127`、`:221` | 全部经 `QueryBuilders.match/multiMatch(...).query(keyword)`，keyword 作为 JSON **值**进入 DSL，不作为查询语句片段；`findByNameOrSubTitleOrKeywords` 是派生查询，参数化 | 撤销 |
| S2 | Mapper 注入 | `EsProductDao.xml:42-44` | 仅一个 `<if test="id!=null">` + `#{id}`，无 `${}` | 撤销 |
| S3 | `sort` 参数导致任意字段排序 / 注入 | `EsProductServiceImpl.java:135-149` | Integer 入参，经 `if/else` 白名单映射到 id/sale/price，默认 `_score`；无用户可控字段名 | 撤销 |
| S4 | `recommend` 的 keyword 来自用户输入 | `EsProductServiceImpl.java:163-168` | keyword 取自库内 `esProduct.getName()`，非请求参数 | 撤销 |
| S5 | 搜索接口返回 `stock`/`price`/`promotionType` | `EsProduct.java:42-48` | 商品价格与库存本就是前台展示信息；核对过无 `cost`/`purchasePrice` 等成本字段 | 撤销 |
| S6 | `delete/{id}` 用 GET 造成 CSRF | `EsProductController.java:40` | 无 Cookie 会话、无鉴权，不存在"借受害者身份"的前提；危害已并入 SEC-MALL-033 | 撤销（不单列） |
| S7 | 反序列化 / SSRF / 文件操作 | `mall-search` 全模块 | 无 `ObjectInputStream`、无用户可控外部请求、无上传下载 | 不适用 |
| S8 | `@Setting(shards = 1, replicas = 0)` 零副本 | `EsProduct.java:22` | 节点故障即搜索不可用，属可用性设计问题，不构成安全缺陷 | 不计入（已在 攻击面测绘-搜索服务.md 记录） |

### 8.4 示例工程（mall-demo）

| # | 候选点 | 位置 | 三问结论 | 处理 |
|---|---|---|---|---|
| D1 | `/template/**` 是否 SSRF（目标 URL 外部可控） | `RestTemplateDemoController.java:34-35,41,50,61,71,80,89,98`；`RestTemplateConfig.java:13-16` | 目标地址取自 `@Value("${host.mall.admin}")`（`application.yml:31-33`），非请求参数；拼接段 `"/brand/{id}"` 的 `id` 为 `Long`，无法注入路径或换 host；`/post3` 的 `name` 只进 form body | 撤销 |
| D2 | `/template/post*` 构成"免鉴权者借道写 admin"（混淆代理） | `RestTemplateDemoController.java:79-107` | 代理不透传 `Authorization`；`mall-admin` 的 `/brand/create`、`/productAttribute/category/create` 均不在 `secure.ignored.urls` 内（`mall-admin/application.yml:35-49` 逐条核对），无令牌直接被拒 | 撤销（风险在"目标地址变可变量 + admin 接口进白名单"时才成立） |
| D3 | 文件操作 / 反序列化 / 命令执行 | `mall-demo` 全模块 | 无上传下载、无 `ObjectInputStream`、无 `Runtime.exec`/`ProcessBuilder`；`/template/**` 只用 `RestTemplate` 与 `LinkedMultiValueMap` | 不适用 |
| D4 | SQL 注入 / 批量赋值 | `DemoServiceImpl.java:24-58`；`PmsBrandDto.java:13-34` | 全部走 MBG 参数化 Mapper（无手写 XML、无 `${}`）；`updateBrand` 从 DTO 白名单拷字段再 `setId`，不接受实体整体绑定 | 撤销（正向确认） |
| D5 | `AdminUserDetails` 权限与账号状态硬编码 | `bo/AdminUserDetails.java:23-26,39-56` | `getAuthorities()` 返回常量 `"TEST"`，`isEnabled()`/`isAccountNonLocked()` 恒 `true`。当前无认证入口，这两个方法在任何路径上都不会被调用，不构成可利用缺陷；启用表单登录后才会激活 | 不计入（设计缺陷，Q19 跟踪） |
| D6 | `PmsBrandDto` 校验形同虚设 | `DemoController.java:41,57`；`validator/FlagValidatorClass.java:17-26` | `@Validated` 挂在 `@RequestBody` 参数上，`@NotNull`/`@Min`/自定义 `@FlagValidator` 均生效；校验器为字符串等值比对，无正则拼接 | 撤销（正向确认） |
| D7 | `/brand/delete/{id}` 用 GET 的 CSRF 问题 | `DemoController.java:71` | 无 Cookie 会话、无认证，不存在"借受害者身份"的 CSRF 前提；GET 反而不受 CSRF 保护，是本模块唯一可直接利用的写接口，危害已并入 SEC-MALL-039 | 撤销（不单列） |
| D8 | 无全局异常处理器导致堆栈外泄 | 全模块（`mall-common` 的 `@ControllerAdvice` 不在 `com.macro.mall.demo` 扫描路径内） | Spring Boot 默认 `server.error.include-stacktrace=never`，错误响应不含堆栈，本模块未开启 | 撤销 |

### 8.5 后台回归新增（A-1 用 F1–F14 重跑）

| # | 候选点 | 位置 | 三问结论 | 处理 |
|---|---|---|---|---|
| R1 | 无 `exp` 的令牌被视为永不过期 | `JwtTokenUtil.java:112-114`（`if (exp == null) return false;`） | 要构造无 `exp` 令牌必须重新签名，前提仍是掌握 `jwt.secret` → 与 SEC-MALL-001 同一前提、同一后果 | 并入 001 影响面，不单列（避免重复计数） |
| R2 | 每个请求都打 `checking username:{}`（info 级） | `JwtAuthenticationTokenFilter.java:44` | 只泄露用户名（内部工号级），生产 `logging.level.com.macro.mall: info` 下必然落盘 | 并入 011 修复时的附带项 |
| R3 | 上传异常 `e.printStackTrace()` | `MinioController.java:81` | 输出到本机 stdout，不回传客户端、不含敏感数据 | 不计入（代码质量） |
| R4 | 白名单在过滤器链与动态鉴权管理器各匹配一次 | `SecurityConfig.java:44`、`DynamicAuthorizationManager.java:44-49` | 两处读同一个 `IgnoreUrlsConfig`，不存在两套名单漂移；重复匹配只影响性能 | 不计入（正向确认） |
| R5 | `/admin/updatePassword` 是否也缺旧口令校验 | `UmsAdminServiceImpl.java:242-262` | 校验旧口令并在失败时返回 -3，自助改密是安全的 | 不计入（正向确认，作为 009 的对照写进修复建议） |

---

## 9 整改建议与优先级

| 档位 | 条目 | 说明 |
|---|---|---|
| **上线阻断（24h–3d）** | 001、015、016、017、018 | 令牌可伪造、账号可接管、支付结果可伪造；任一条存在都不能上线 |
| **上线前必修（7d）** | 003、005、006、019、020、025、033 | 免鉴权上传、Druid 默认口令、明文弱口令、事务缺失、积分资产损失、MQ 信任模型、搜索写接口裸奔 |
| **迭代内修复（30d）** | 002、004、007、008、009、010、021、022、023、024、026、027、029、030、034、035、038、040 | 越权、并发、回调绑定校验、账号体系加固、文档与监控台收敛、ES 凭证 |
| **排期优化（90d）** | 011、012、013、014、028、031、032、036、037、041、042、043 | 日志脱敏、CORS 白名单、异常统一文案、分页上限 |

**修复顺序**：先关入口（001 换密钥、002 删白名单、003 上传加白名单与重命名）→ 再把支付确认收敛到单一可信入口（016/017/026）→ 然后补鉴权层（033/039/030）→ 最后做账务与并发（019/020/024）与纵深防御（其余）。

**通用整改建议（写进研发规范）**：① `secure.ignored.urls` 变成受控清单，每条需安全评审，CI 中做“白名单端点 × 危险能力”交叉检查；② 新模块接入时强制回答“安全组件三查”，禁止出现 permitAll 全域放行；③ 写接口一律不用 GET；④ 涉及积分/优惠券/库存的写操作必须条件更新 + 事务 + 幂等键。

---

## 10 附录

### 10.1 维度覆盖表（按模块）

| 维度 | 后台 | 会员端 | 搜索 | 示例 |
|---|---|---|---|---|
| 1 注入 | 已检 | 已检 | 已检 | 已检 |
| 2 认证与会话 | 已检 | 已检 | 已检 | 已检 |
| 3 授权与越权 | 已检 | 已检 | 已检 | 已检 |
| 4 敏感数据 | 已检 | 已检 | 已检 | 已检 |
| 5 交易与业务逻辑 | 未检 | 已检 | 不适用 | 不适用 |
| 6 文件操作 | 已检 | 不适用 | 不适用 | 不适用 |
| 7 反序列化 | 已检 | 已检 | 已检 | 已检 |
| 8 SSRF | 已检 | 不适用 | 不适用 | 已检 |
| 9 并发与线程安全 | 已检 | 已检 | 已检 | 已检 |
| 10 异常与日志 | 已检 | 已检 | 已检 | 已检 |
| 11 配置与密钥 | 已检 | 已检 | 已检 | 已检 |
| 12 事务与一致性 | 未检 | 已检 | 已检 | 已检 |
| 13 接口协议 | 已检 | 已检 | 已检 | 已检 |
| 14 依赖组件 | 未有效覆盖 | 未有效覆盖 | 未有效覆盖 | 未有效覆盖 |
| 17 消息中间件 | 未检 | 已检 | 不适用 | 不适用 |
| 18 批处理与定时任务 | 未检 | 已检 | 已检 | 不适用 |
| 19 服务间调用 | 不适用 | 未有效覆盖 | 未有效覆盖 | 已检 |
| 20 反欺诈 | 不适用 | 不适用 | 不适用 | 不适用 |

> 各模块的逐维度说明见 `攻击面测绘-*.md` 与两份回归记录；维度 14（依赖 CVE 比对）四批均未覆盖，因内网无漏洞库。

### 10.2 依赖清单（观察到的版本）

| 组件 | 版本 | 备注 |
|---|---|---|
| Spring Boot | 3.5.14 | `jakarta.*` 命名空间 |
| MyBatis Spring Boot Starter | 3.0.4 | MBG 生成 Mapper |
| Hutool | 5.8.40 | JWT 实现来源（Q1） |
| springdoc-openapi | 2.8.17 | 生产未关闭 |
| mysql-connector-j | 9.3.0 | — |
| Druid | spring-boot-3-starter | 控制台默认口令 |
| MinIO / 阿里云 OSS SDK | 见各模块 pom | 上传与签名 |

### 10.3 术语

- **白名单**：`secure.ignored.urls`，命中即 `permitAll`，完全跳过 JWT 解析与动态鉴权。
- **动态资源权限**：`ums_resource` 表中的 URL → 权限标识映射，由 `DynamicAuthorizationManager` 逐请求匹配。
- **安全组件三查**：依赖 / `SecurityFilterChain` / 已注册拦截器；三查之外还要读链内规则，判断是否“全域 permitAll 且无认证入口”。
- **确认级**：证据六项齐全（位置、原文、调用链、入口、权限前置、复现），或属代码自证类。

### 10.4 本目录产物

| 文件 | 用途 |
|---|---|
| 本报告 | 43 条结论的唯一正文 |
| `mall-calibration_安全缺陷台账_20261222.xlsx` | 派工与跟踪用的 Excel 台账（冻结、筛选、等级条件格式、统计页） |
| `缺陷台账-生成源.csv` | 台账生成源（25 列），供脚本重算与回归回刷 |
| `攻击面测绘-后台.md` / `-会员端` / `-搜索服务` / `-示例工程` | 各模块接口、白名单、鉴权链路与覆盖边界 |
| `已排查项.md` | 全部排除理由（含未有效覆盖） |
| `待确认事项.md` | Q1–Q19 上下文缺口 |
| `审计进度.md` | 批次进度、质量自检与 skill 反馈台账 |
| `回归记录-后台模块.md` / `-会员端与搜索.md` | 三轮等级回刷的逐条判定 |

### 10.5 局限性声明

- 未使用自动化扫描，未做依赖 CVE 比对（维度 14）；未获取生产配置、网关规则、`ums_resource` 真实数据。
- 016/017/026、018/029、025、033/005/030/038 的最终等级取决于 Q2、Q3、Q9、Q11、Q12、Q15。
- 资金类结论基于代码语义与调用链推理，未在运行环境实际打靶。
- 本报告为技术审查意见，非合规结论；对外提交前须由持证人员复核证据链并完成留痕。
