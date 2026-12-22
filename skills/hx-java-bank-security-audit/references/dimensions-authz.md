# 维度切片：身份与访问控制

> 本文件是 20 维度清单的切片之一（共 5 个切片）。先读 `dimensions-index.md` 选文件，再用 `Read(offset, limit)` 只读需要的那一个维度 —— **不要整文件读入上下文**。
> 跨文件引用用维度编号寻址，映射见 `dimensions-index.md` 末尾的维度→文件表。

**本切片覆盖**（行号为本文件内起始行）：

| 维度 | 标题 | 行号 |
|---|---|---|
| 维度 2 | 认证与会话 | 18–61 |
| 维度 3 | 授权与越权 | 63–138 |
| 维度 19 | 服务间调用认证 | 140–174 |

**切片适用说明**：手机银行经济价值最高的三个维度。**必须按接口逐个过，不能抽样**；单看一个文件往往"没毛病"，越权只有在链路层面才看得出来。

---

## 维度 2 · 认证与会话

### 检索锚点
```
login / authenticate / doLogin
jwt / Jwts / alg / setSigningKey
session.setAttribute / getSession
token / accessToken / refreshToken
rememberMe / autoLogin
```

### 危险特征

**2.1 密码校验**
- 明文比对 `if (pwd.equals(user.getPassword()))` → 确认。
- 存在 `if ("admin".equals(user))`、万能密码、测试账号硬编码后门 → 严重。
- 密码用 MD5/SHA1 单次无盐散列 → 高危；用 `BCryptPasswordEncoder` 且 strength≥10 才合格。

**2.2 JWT**
```java
// 危险1：不校验签名
Jwts.parserBuilder().build().parseClaimsJwt(token);   // parseClaimsJwt 不验签！
// 危险2：空密钥/固定密钥
.signWith(SignatureAlgorithm.HS256, "secret")
// 危险3：只取 payload 不解码校验
String payload = new String(Base64.getDecoder().decode(token.split("\\.")[1]));
```
另查：是否支持 `alg: none`、是否校验 `exp`、refresh token 是否可无限制续期、密钥是否在配置文件中。

**2.3 Session / Token 生命周期**
- 登录成功后是否 `session.invalidate()` 后重建（防会话固定）。
- 登出是否真的让服务端 token 失效（Redis 删除 / 黑名单），只清前端 localStorage 视为无效 → 中危。
- Token 是否设过期时间；是否写在 URL 参数里（会进日志、Referer）→ 中危。

**2.4 认证绕过**
- 手机银行常见：登录态校验写在 Controller 里手工 `if (token == null) return`，漏一个接口就是裸奔 → 见维度 3。
- 短信验证码 / 图形验证码：是否校验、是否能前端返回、是否可爆破、`code` 是否与手机号绑定。
- 生物识别 / 手势密码的校验结果是否由客户端回传 `true` 就算通过 → 严重。
- 设备指纹、模拟器检测结果是否被客户端伪造即可绕过。

### 判定标准
"登录是否有漏洞"必须结合**登录失败次数锁定、验证码、密码强度、多因子**整体判定。单独看某项不足以定级。`parseClaimsJwt` 属例外：该 API 语义本身即"不验签"，代码自证，无需追外部可达性即可定确认 —— 这类"API 语义即缺陷"的条目是本维度唯一可以跳过链路证明的情形，其余仍须给链路。

---

## 维度 3 · 授权与越权

这是手机银行经济价值最高的维度，也是最容易在代码审查中被结构性漏掉的维度（因为单看一个文件都"没毛病"）。

### 检索锚点
```
@RequestMapping / @GetMapping / @PostMapping / @PutMapping / @DeleteMapping
permitAll / addPathPatterns / excludePathPatterns / @PreAuthorize / @RequiresPermissions
@Login / @NoAuth / @Anonymous / @IgnoreAuth（自研注解）
getUserId / getCustId / getUser() 
```

### 检查动作（必须逐个接口过，不能抽样）

**3.1 建立接口-鉴权对照表**
把全部对外接口列出来，标注：URI、方法、所在 Controller、是否需要登录、所需角色、是否有 `@PreAuthorize` 或自研鉴权注解。找出**鉴权缺口**。

**3.2 水平越权（IDOR）—— 最高发**
```java
// 危险：账号 / 客户号 / 卡号 来自请求参数，未与当前登录人比对
@PostMapping("/account/detail")
public Result<AccountVO> detail(@RequestParam String cardNo) {
    return Result.ok(accountService.queryByCardNo(cardNo));   // 谁的卡都能查
}
```
判定要点：任何以 `cardNo`、`acctNo`、`custNo`、`id`、`orderId`、`txnId`、`bizNo` 为入参的查询/修改接口，必须确认：
1. 是否从登录上下文取当前用户（`SecurityContextHolder` / `UserContext.get()` / ThreadLocal）；
2. 是否在 SQL 层带上 `and cust_no = #{currentCustNo}` 这类归属条件；
3. 若只做参数级校验（"卡号格式正确"），**不算防护**。

**3.3 垂直越权**
- 手机银行与柜面/网银/管理后台共用后端时，是否只按"已登录"校验而未校验渠道与角色。
- 管理类接口（用户查询、限额调整、参数配置、交易冲正、手动调账）是否暴露在同一网关后且鉴权仅要求普通用户 token → 严重。
- 角色判断是否只在前端隐藏按钮，后端无校验 → 确认。

**3.4 鉴权注解失效**
```java
@PreAuthorize("hasRole('ADMIN')")
public void xxx() { ... }
// 但：@EnableGlobalMethodSecurity(prePostEnabled = false) 或缺失 → 注解静默失效
```
同类：自研 `@Login` 注解未注册对应拦截器；AOP 切点包路径写错导致不生效。**必须看到切面实现或 `@EnableGlobalMethodSecurity(prePostEnabled = true)` 才能认定生效**，否则标"需上下文"。

**3.5 内部调用链绕过鉴权**
Service 层被 Dubbo/Feign/内部 HTTP 调用，内部接口路径落在网关放行名单里（`/inner/**`、`/api/internal/**`），若网关未做来源 IP 或服务间认证限制 → 高危。

**3.6 数据权限**
行级数据权限（客户经理只能看自己名下客户、不同分行数据隔离）是否在 SQL 层落地。仅在列表接口过滤而详情接口不过滤，是最常见的绕法。

**3.7 缓存层绕过**

缓存本身不是鉴权环节，但它经常被**错误地当成鉴权环节**：

```java
// 危险：登录态只查缓存，缓存未命中就认为未登录？反过来更糟——
// 缓存 key 不含用户维度，A 的权限缓存被 B 命中
@GetMapping("/user/info")
public UserVO info() {
    return cache.get("user:info", UserVO::loadByCurrent);   // key 无 custNo，跨用户串数据
}
```

必查：
- 缓存 key 是否包含用户维度（`custNo`/`token`），缺维度 → 跨用户串数据，按**高危**处理。
- 鉴权结果（权限列表、角色）是否被缓存且**权限变更后未失效** → 降权后仍可操作，等同越权。
- 缓存穿透兜底是否"查不到就放行"。`if (perm == null) return true;` 这类写法 → 严重。
- 是否把 `null` 或空对象缓存为"通过"（`@Cacheable` 默认不缓存 null，但手写 `set` 会）。
- Redis 是否可被外部写入（未授权访问、无密码、内网可直连），写入伪造的权限缓存即可提权。

### 易漏点
- 批量接口（`batchQuery(List<String> ids)`）逐个校验缺失。
- 导出接口（Excel 导出）常被单独实现，绕过列表的权限过滤。
- 文件下载接口按 fileId 取文件，未校验归属。
- 查询条件由前端传入 `custNo` 的"代客查询"场景（客户经理功能），权限边界最模糊。

---

## 维度 19 · 服务间调用认证

内网微服务架构的默认假设是"内网即可信"，而实际的越权往往从这里进来：一个低权限服务被攻破，或一个被误配置的网关路由，就能调用任意内部接口。

### 检索锚点
```
@DubboService / @DubboReference / @FeignClient
/inner/ / /api/internal/ / /internal/
dubbo.protocol / token / accesslog / nacos
X-Cust-No / X-User-Id / X-Token / 透传
```

### 检查项

- **Dubbo 认证**：是否配置 `token` 或 TLS。未配置时，任何能连上注册中心的服务都可调用全部接口 —— 包括调账、冲正、限额修改。
- **注册中心安全**：Nacos / Eureka / ZK 是否开启认证。Nacos 默认无鉴权，可通过 `/nacos/v1/ns/instance` 注册恶意实例劫持流量。
- **内部路径是否被网关放行**：`/inner/**`、`/api/internal/**`、`/dubbo/**` 若在网关 permitAll 且无来源 IP 限制，等于把内部接口暴露到可访问网关的任何位置。
- **身份透传的可信性**：Feign/HTTP 调用时把用户标识放 Header 传下游，下游是否**盲目信任该 Header**：

```java
// 危险：谁都能传一个 X-Cust-No 来查任意客户
@PostMapping("/inner/account/query")
public AccountVO query(@RequestHeader("X-Cust-No") String custNo) {
    return accountService.queryByCustNo(custNo);
}
```

正确做法：内部调用带服务级签名（含时间戳 + nonce 防重放），或下游重新校验调用方身份；Header 透传只作为辅助，不作为鉴权依据。
- **服务白名单**：是否有调用方 ACL，还是"内网全通"。
- **固定签名密钥**：服务间签名密钥是否所有服务共用、是否写在配置里可被任意服务读取。共用密钥等于没有隔离。

### 判定标准
内部接口涉及客户数据或资金操作，且仅靠网络隔离防护 → **高危**。若内部接口可从网关直接访问且透传 `X-Cust-No` 类 Header → **严重**。

---
