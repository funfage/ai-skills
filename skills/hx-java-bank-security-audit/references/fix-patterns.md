# 修复代码模板库

<!-- INDEX:START -->
> **本文件分节索引**：用 `Read(offset, limit)` 只读需要的节，不要整文件读入上下文。

| 行号 | 小节 |
|---|---|
| 81 | 维度 → 小节（按维度取，不要整文件读） |
| 98 | 一、SQL 注入 |
| 100 | 1.1 `${}` → `#{}` |
| 116 | 1.2 动态排序字段（必须白名单，`#{}` 无法用于列名） |
| 151 | 1.3 MyBatis-Plus 的 `apply` / `last` |
| 164 | 1.4 命令执行 |
| 184 | 二、鉴权与越权 |
| 186 | 2.1 从登录上下文取客户号，绝不从请求取 |
| 246 | 2.2 方法级鉴权确认生效 |
| 263 | 2.3 拦截器统一切面 |
| 315 | 三、密码与加密 |
| 317 | 3.1 口令散列 |
| 330 | 3.2 对称加密（AES-GCM） |
| 370 | 3.3 随机数 |
| 383 | 3.4 密钥管理 |
| 401 | 四、脱敏 |
| 472 | 五、金额与并发 |
| 474 | 5.1 金额类型 |
| 492 | 5.2 条件更新扣减（防并发双花） |
| 519 | 5.3 幂等 |
| 558 | 5.4 分布式锁 |
| 593 | 六、支付回调 |
| 637 | 七、文件上传 / 下载 |
| 639 | 7.1 上传 |
| 681 | 7.2 下载（防路径穿越） |
| 700 | 八、反序列化 |
| 702 | 8.1 Fastjson |
| 717 | 8.2 SnakeYAML |
| 727 | 8.3 Jackson |
| 740 | 8.4 原生反序列化 |
| 746 | 九、SSRF |
| 802 | 十、异常与日志 |
| 804 | 10.1 全局异常处理（不泄露堆栈） |
| 828 | 10.2 日志脱敏 |
| 843 | 10.3 不能吞掉安全校验异常 |
| 868 | 十一、线程安全 |
| 889 | 十二、事务 |
| 916 | 十三、参数校验与批量赋值 |
| 946 | 十四、消息消费（维度 17） |
| 995 | 十五、批处理与定时任务（维度 18） |
| 1058 | 十六、服务间调用认证（维度 19） |
| 1108 | 十七、反欺诈控制（维度 20，香港重点） |
| 1163 | 十八、修复建议的写法要求 |
<!-- INDEX:END -->



给整改建议时统一从这里取写法，避免同一问题在不同报告里给出互相矛盾的方案。

**说明**：

1. 代码以 **Java 17** 编写。给 JDK 8 项目出方案时，必须替换以下 API，否则粘贴即编译失败：

| Java 9+ 写法 | JDK 8 替代 |
|---|---|
| `Map.of(k, v)` | `new HashMap<>()` + `put`，或 Guava `ImmutableMap` |
| `Set.of(a, b)` | `new HashSet<>(Arrays.asList(a, b))` |
| `List.of(...)` | `Arrays.asList(...)` |
| `in.readNBytes(n)` | 手动 `byte[] buf = new byte[n]; in.read(buf);` |
| `String.isBlank()` | `StringUtils.isBlank()` |
| `var x = ...` | 显式写类型 |

2. 加密算法按 **AES/RSA + BCrypt** 给默认方案。若行内或后续密评要求国密，按此对照替换，其余结构不变：

| 用途 | 默认方案 | 国密替换 |
|---|---|---|
| 对称加密 | AES-256-GCM | **SM4**（GCM 模式对应 SM4-GCM） |
| 非对称签名/加密 | RSA-2048 / ECDSA | **SM2** |
| 摘要 | SHA-256 | **SM3** |
| 密钥来源 | KMS / 配置中心加密项 | 同左，或 HSM/密码机 |

3. 示例为生产可直接借鉴的写法，注释标出了不可省略的关键点（省略即失效）。

## 维度 → 小节（按维度取，不要整文件读）

| 维度 | 小节 | 维度 | 小节 |
|---|---|---|---|
| 1 注入 | 一 | 11 配置密钥 | 三.4 / 十.1 |
| 2 认证会话 | 二.2 / 三.1 | 12 事务 | 十二 |
| 3 授权越权 | 二.1 / 二.3 | 13 接口协议 | 十三 |
| 4 敏感数据 | 三 / 四 | 14 三方调用 | 六 / 十.3 |
| 5 交易逻辑 | 五 / 六 | 15 依赖供应链 | （无模板，按版本升级建议给出） |
| 6 文件操作 | 七 | 17 消息中间件 | 十四 |
| 7 反序列化 | 八 | 18 批处理定时 | 十五 |
| 8 SSRF | 九 | 19 服务间调用 | 十六 |
| 9 并发线程 | 五.4 / 十一 | 20 反欺诈 | 十七 |
| 10 异常日志 | 十 | 修复写法要求 | 十八 |

---

## 一、SQL 注入

### 1.1 `${}` → `#{}`

```xml
<!-- 修复前 -->
<select id="queryByCustNo" resultType="AccountDO">
    SELECT * FROM t_account WHERE cust_no = '${custNo}'
</select>

<!-- 修复后：#{} 走 PreparedStatement 参数绑定 -->
<select id="queryByCustNo" resultType="AccountDO">
    SELECT card_no, cust_no, balance
    FROM t_account
    WHERE cust_no = #{custNo}
</select>
```

### 1.2 动态排序字段（必须白名单，`#{}` 无法用于列名）

```java
public final class SortWhitelist {

    /** 允许排序的字段：前端传的 key 只能映射到固定的列名，绝不直接拼接 */
    private static final Map<String, String> ALLOWED =
            Map.of("createTime", "create_time", "amount", "txn_amt");

    private static final Set<String> ORDERS = Set.of("ASC", "DESC");

    private SortWhitelist() {
    }

    /** 白名单外的一律回落到默认排序，不抛异常也不拼接原值 */
    public static String safeOrderBy(String field, String order) {
        String column = ALLOWED.getOrDefault(field, "create_time");
        String direction = ORDERS.contains(String.valueOf(order).toUpperCase())
                ? order.toUpperCase() : "DESC";
        return column + " " + direction;
    }
}
```

```xml
<select id="queryList" resultType="OrderDO">
    SELECT id, order_no, txn_amt
    FROM t_order
    WHERE cust_no = #{custNo}
    ORDER BY ${orderBy}   <!-- orderBy 已由 SortWhitelist 生成，非外部原值 -->
</select>
```

关键点：`${orderBy}` 保留是允许的，但**传入它的值必须来自白名单枚举**，且这个约束要写在 Mapper 方法的 Javadoc 上，防止后来人直接传外部参数。

### 1.3 MyBatis-Plus 的 `apply` / `last`

```java
// 修复前：等价 ${}
wrapper.apply("date_format(create_time,'%Y') = " + year);

// 修复后：参数用 {0} 占位，MyBatis-Plus 会走参数绑定
wrapper.apply("date_format(create_time,'%Y') = {0}", year);

// last() 只允许常量，禁止任何变量进入
wrapper.last("LIMIT 100");
```

### 1.4 命令执行

```java
// 修复前：拼接命令，可注入任意指令
Runtime.getRuntime().exec("sh -c " + userInput);

// 修复后 1：能不用 shell 就不用，参数分离
ProcessBuilder pb = new ProcessBuilder("convert", safePath, "-resize", "800x600", outPath);
pb.redirectErrorStream(true);
Process p = pb.start();

// 修复后 2：必须走 shell 时，参数做严格白名单校验
private static final Pattern SAFE_ARG = Pattern.compile("^[a-zA-Z0-9_\\-.]{1,64}$");
if (!SAFE_ARG.matcher(userInput).matches()) {
    throw new BizException("非法参数");
}
```

---

## 二、鉴权与越权

### 2.1 从登录上下文取客户号，绝不从请求取

```java
public final class CurrentUser {

    private static final ThreadLocal<UserContext> HOLDER = new ThreadLocal<>();

    private CurrentUser() {
    }

    public static void set(UserContext ctx) {
        HOLDER.set(ctx);
    }

    public static UserContext get() {
        UserContext ctx = HOLDER.get();
        if (ctx == null) {
            throw new BizException("未登录");
        }
        return ctx;
    }

    /** 必须 remove，否则线程池复用会造成跨用户数据串号（高危） */
    public static void clear() {
        HOLDER.remove();
    }
}
```

```java
// 修复前：卡号来自入参，可查任意客户
@PostMapping("/account/detail")
public Result<AccountVO> detail(@RequestParam String cardNo) {
    return Result.ok(accountService.queryByCardNo(cardNo));
}

// 修复后：强制与当前登录客户绑定
@PostMapping("/account/detail")
public Result<AccountVO> detail(@RequestParam @Pattern(regexp = "^\\d{16,19}$") String cardNo) {
    String custNo = CurrentUser.get().getCustNo();
    AccountVO vo = accountService.queryByCardNoAndCustNo(cardNo, custNo);
    if (vo == null) {
        // 不区分"卡不存在"与"非本人卡"，避免卡号枚举
        throw new BizException("账户不存在");
    }
    return Result.ok(vo);
}
```

```xml
<select id="queryByCardNoAndCustNo" resultType="AccountDO">
    SELECT card_no, cust_no, balance
    FROM t_account
    WHERE card_no = #{cardNo}
      AND cust_no = #{custNo}   <!-- 归属条件必须在 SQL 层，不能只在 Java 层 if 判断 -->
</select>
```

**原则**：归属校验要有三处之一——SQL 条件、Service 显式校验并抛异常、数据权限拦截器。只写 `if (!vo.getCustNo().equals(custNo)) { log.warn(...) }` 然后继续返回，等于没修。

### 2.2 方法级鉴权确认生效

```java
@Configuration
@EnableGlobalMethodSecurity(prePostEnabled = true, securedEnabled = true)  // 缺这行注解全部静默失效
public class MethodSecurityConfig {
}
```

```java
@PreAuthorize("hasRole('ADMIN') and hasAuthority('ACCT:ADJUST')")
@PostMapping("/admin/account/adjust")
public Result<?> adjust(@RequestBody @Valid AdjustReq req) {
    // req 中不含 custNo 以外的任何权限字段
}
```

### 2.3 拦截器统一切面

```java
@Component
public class AuthInterceptor implements HandlerInterceptor {

    /** 白名单仅放行登录、验证码、健康检查，其余一律校验 */
    private static final Set<String> WHITE_LIST = Set.of("/api/login", "/api/captcha", "/actuator/health");

    @Override
    public boolean preHandle(HttpServletRequest req, HttpServletResponse resp, Object handler) {
        if (isWhiteListed(req)) {
            return true;
        }
        UserContext ctx = tokenService.verify(req.getHeader("Authorization"));
        if (ctx == null) {
            resp.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
            return false;
        }
        CurrentUser.set(ctx);
        return true;
    }

    /**
     * 关键：必须用规范化后的路径比对。
     * 直接用 req.getRequestURI() 精确匹配会被下列变体绕过（Spring 路由归一化与拦截器取到的原始 URI 不一致）：
     *   /api/login/..;/transfer     /api/login/../transfer     //api/login
     *   /api/login%2f..%2ftransfer  /api/login;jsessionid=xxx
     */
    private boolean isWhiteListed(HttpServletRequest req) {
        String uri = StringUtils.uriDecode(req.getRequestURI(), StandardCharsets.UTF_8);
        if (uri == null) {
            return false;
        }
        String path = uri.replace(";", "").replaceAll("/{2,}", "/");
        if (path.contains("..")) {            // 含上跳片段直接拒绝，不进白名单
            return false;
        }
        return WHITE_LIST.contains(path);
    }

    @Override
    public void afterCompletion(HttpServletRequest req, HttpServletResponse resp, Object handler, Exception ex) {
        CurrentUser.clear();   // 防止线程池复用串号
    }
}
```

关键点：**默认拒绝**（不在白名单就要鉴权），而不是默认放行再逐个加注解。后者漏一个就是裸奔。

---

## 三、密码与加密

### 3.1 口令散列

```java
// 修复前：MD5 单次无盐
String hash = DigestUtils.md5Hex(password);

// 修复后：BCrypt（自带盐，可调 cost）
private final PasswordEncoder encoder = new BCryptPasswordEncoder(12);

String hash = encoder.encode(rawPassword);           // 存储
boolean ok = encoder.matches(rawPassword, hash);     // 校验，禁止用 equals 比对
```

### 3.2 对称加密（AES-GCM）

```java
public final class AesGcmUtil {

    private static final String TRANSFORMATION = "AES/GCM/NoPadding";
    private static final int GCM_IV_LENGTH = 12;   // GCM 推荐 12 字节
    private static final int GCM_TAG_BITS = 128;

    private AesGcmUtil() {
    }

    /** 单例复用，避免每次 new 的额外开销；SecureRandom 本身线程安全 */
    private static final SecureRandom RANDOM = new SecureRandom();

    /** key 来自 KMS / 配置中心加密项，长度 32 字节（AES-256），禁止硬编码 */
    public static byte[] encrypt(byte[] plain, SecretKey key) throws GeneralSecurityException {
        byte[] iv = new byte[GCM_IV_LENGTH];
        RANDOM.nextBytes(iv);   // 必须用 SecureRandom，禁止 new Random()
        Cipher cipher = Cipher.getInstance(TRANSFORMATION);
        cipher.init(Cipher.ENCRYPT_MODE, key, new GCMParameterSpec(GCM_TAG_BITS, iv));
        byte[] cipherText = cipher.doFinal(plain);
        // IV 与密文一起存储，IV 不需要保密但必须每次随机
        byte[] out = new byte[iv.length + cipherText.length];
        System.arraycopy(iv, 0, out, 0, iv.length);
        System.arraycopy(cipherText, 0, out, iv.length, cipherText.length);
        return out;
    }

    public static byte[] decrypt(byte[] data, SecretKey key) throws GeneralSecurityException {
        Cipher cipher = Cipher.getInstance(TRANSFORMATION);
        cipher.init(Cipher.DECRYPT_MODE, key,
                new GCMParameterSpec(GCM_TAG_BITS, data, 0, GCM_IV_LENGTH));
        return cipher.doFinal(data, GCM_IV_LENGTH, data.length - GCM_IV_LENGTH);
    }
}
```

禁止：`AES/ECB/*`（相同明文得相同密文，可做字典攻击）、固定 IV、IV 复用。

### 3.3 随机数

```java
// 修复前
String code = String.valueOf(new Random().nextInt(900000) + 100000);

// 修复后
private static final SecureRandom RANDOM = new SecureRandom();
String code = String.format("%06d", RANDOM.nextInt(1_000_000));
```

**不要用 `SecureRandom.getInstanceStrong()`**。它在 Linux 上可能选用 `NativePRNGBlocking`，熵池不足时会**阻塞线程**，高并发下（如批量发验证码）会拖死业务线程池，Tomcat 曾因此出现启动长达数分钟的著名事故。`new SecureRandom()` 使用非阻塞实现，安全性足够，且应当**静态复用**而非每次创建。

### 3.4 密钥管理

```yaml
# 修复前：明文
spring:
  datasource:
    password: Bank@2023

# 修复后：配置中心加密项 / 环境变量，配合 Jasypt 或行内 KMS
spring:
  datasource:
    password: ENC(密文由 KMS 加密产生)
```

关键点：密钥轮换方案要一并说明——只有一套密钥时，更换密钥会导致历史数据无法解密，需预留 keyId 字段。

---

## 四、脱敏

```java
public final class MaskUtil {

    private MaskUtil() {
    }

    /** 卡号：保留前 6 后 4 */
    public static String cardNo(String no) {
        if (no == null || no.length() < 10) {
            return "****";
        }
        return no.substring(0, 6) + "****" + no.substring(no.length() - 4);
    }

    /** 手机号：香港 8 位、内地 11 位都要支持，其余长度一律整体遮蔽 */
    public static String mobile(String m) {
        if (m == null) {
            return "****";
        }
        String s = m.replaceAll("[^0-9]", "");
        if (s.length() == 11) {                      // 内地：138****8888
            return s.substring(0, 3) + "****" + s.substring(7);
        }
        if (s.length() == 8) {                       // 香港：5123****
            return s.substring(0, 4) + "****";
        }
        return "****";
    }

    /** 证件号：香港身份证 A123456(7) 与内地 18 位身份证分别处理 */
    public static String idCard(String id) {
        if (id == null) {
            return "****";
        }
        String s = id.trim().toUpperCase();
        if (s.matches("^[A-Z]\\d{6}\\(?[0-9A]\\)?$")) {   // HKID：保留首字母 + 末 2 位
            return s.charAt(0) + "******" + s.substring(s.length() - 1);
        }
        if (s.length() >= 15) {                          // 内地身份证：保留前 4 后 4
            return s.substring(0, 4) + "**********" + s.substring(s.length() - 4);
        }
        return "****";
    }

    public static String name(String n) {
        return (n == null || n.isEmpty()) ? "**" : n.charAt(0) + "**";
    }
}
```

**脱敏必须在服务端出口做**。JSON 序列化层统一处理最稳：

```java
public class CardNoSerializer extends JsonSerializer<String> {
    @Override
    public void serialize(String value, JsonGenerator gen, SerializerProvider sp) throws IOException {
        gen.writeString(MaskUtil.cardNo(value));
    }
}

// 在 VO 上标注，避免每个接口各写一遍导致脱敏不一致
@JsonSerialize(using = CardNoSerializer.class)
private String cardNo;
```

需要看完整卡号的场景单独开接口：二次认证 + 限频 + 审计日志，且不返回给普通列表接口。

---

## 五、金额与并发

### 5.1 金额类型

```java
// 修复前：double 精度问题
double balance = account.getBalance() - amount;

// 修复后：BigDecimal，且必须指定 scale 与舍入
BigDecimal amt = req.getAmount().setScale(2, RoundingMode.HALF_UP);
if (amt.compareTo(BigDecimal.ZERO) <= 0) {
    throw new BizException("金额必须大于 0");
}
if (amt.compareTo(MAX_SINGLE_LIMIT) > 0) {
    throw new BizException("超出单笔限额");
}
```

金额一律加 `@DecimalMin` / `@Digits` 校验；禁止 `new BigDecimal(double)`，用 `BigDecimal.valueOf` 或字符串构造。

### 5.2 条件更新扣减（防并发双花）

```java
// 修复前：先查后改，并发下双花
BigDecimal balance = mapper.selectBalance(acctNo);
if (balance.compareTo(amt) >= 0) {
    mapper.updateBalance(acctNo, balance.subtract(amt));
}

// 修复后：条件更新 + 影响行数判定，余额校验与扣减在同一原子语句内
@Update("UPDATE t_account SET balance = balance - #{amt}, version = version + 1, "
      + "update_time = NOW() "
      + "WHERE acct_no = #{acctNo} AND balance >= #{amt}")
int deduct(@Param("acctNo") String acctNo, @Param("amt") BigDecimal amt);
```
```java
int rows = accountMapper.deduct(acctNo, amt);
if (rows != 1) {
    throw new BizException("余额不足或账户状态异常");
}
```

**注意两个容易混淆的点**：

1. 上面 `version = version + 1` 只是**版本号自增**，`WHERE` 里没有 `version = #{version}`，所以它**不是乐观锁**，是"条件更新"——安全性来自 `balance >= #{amt}` 与影响行数判定，已经足够防双花。不要把它说成乐观锁，否则研发以为已经做了版本校验。
2. 若确实要用乐观锁（例：需要检测"读后被人改过"），`WHERE` 必须同时带 `AND version = #{expectVersion}`，由调用方传读取时的版本号，`rows == 0` 时重试或报冲突。**只自增不比对，等于没锁。**

### 5.3 幂等

```java
// 方案一：数据库唯一约束（最可靠，优先用这个）
// t_transfer 上建 UNIQUE KEY uk_cust_req (cust_no, req_no)
//   必须带客户维度：reqNo 由客户端生成，若只对 req_no 建唯一键，
//   任一客户可先提交他人 reqNo 占位，导致对方交易被拒（跨客户拒绝服务）
// 重复插入抛 DuplicateKeyException，捕获后查首次结果返回即可
// 优点：与业务写入同一事务，不存在"键已置位但业务未落库"的窗口

// 方案二：Redis 三态幂等键 + 提交后确认
public Result<?> transfer(TransferReq req) {
    String key = "idem:transfer:" + req.getReqNo();
    // 第一阶段：占位为 PROCESSING，占位成功才允许执行
    Boolean first = redis.opsForValue().setIfAbsent(key, "PROCESSING", Duration.ofMinutes(10));
    if (!Boolean.TRUE.equals(first)) {
        String state = redis.opsForValue().get(key);
        if ("SUCCESS".equals(state)) {
            return queryResultByReqNo(req.getReqNo());       // 已完成，返回首次结果
        }
        throw new BizException("交易处理中，请勿重复提交");     // 处理中，让客户端稍后查询
    }
    try {
        Result<?> result = doTransfer(req);                    // 内含事务，返回即已提交
        redis.opsForValue().set(key, "SUCCESS", Duration.ofHours(24));   // 事务提交后才置成功
        return result;
    } catch (Exception e) {
        redis.delete(key);                                     // 业务失败才释放，允许重试
        throw e;
    }
}
```

注意，这段有三个容易写错的地方：

1. **必须是三态（PROCESSING / SUCCESS），不能用 `"1"` 布尔值**。布尔值无法区分"正在处理中"和"已完成"，前者应让客户端等待，后者应直接返回首次结果 —— 混为一谈会导致客户看到"交易处理中"却查不到任何记录。
2. **只有事务提交后才写 SUCCESS**。若在执行前就置为成功，事务回滚后客户重试会被当成"已完成"直接返回，钱没扣却显示成功。
3. **进程被 Kill / OOM 时 `catch` 不执行**，键会停在 PROCESSING。所以 TTL 必须设，且必须有日终对账兜底 —— Redis 幂等键是性能优化，唯一索引才是最终防线，两者要同时有。

### 5.4 分布式锁

```java
// 锁必须在事务外层：加锁 → 开事务 → 提交 → 释放锁
// 若在事务方法内部加锁/释放，事务未提交锁已释放，并发窗口依然存在
public void transfer(TransferReq req) {
    String lockKey = "lock:account:" + req.getPayerAcctNo();   // 锁粒度到账户，不是方法名
    RLock lock = redissonClient.getLock(lockKey);
    boolean locked = false;
    try {
        // waitTime 3s 必须小于接口超时；leaseTime 10s 必须大于事务最大耗时，否则锁会提前释放
        locked = lock.tryLock(3, 10, TimeUnit.SECONDS);
        if (!locked) {
            throw new BizException("系统繁忙，请稍后再试");
        }
        // 此处调用另一个 Bean 的事务方法（同类 this 调用会使 @Transactional 失效）
        transferTxService.doTransfer(req);
    } catch (InterruptedException e) {
        Thread.currentThread().interrupt();
        throw new BizException("系统繁忙，请稍后再试");
    } finally {
        if (locked && lock.isHeldByCurrentThread()) {   // 必须判断持有者，否则可能删掉别人的锁
            lock.unlock();                              // doTransfer 返回时事务已提交，此处释放安全
        }
    }
}
```

多账户转账（A→B）必须**按账号排序后依次加锁**，否则两个方向的并发转账会互相等待造成死锁。


禁止手写 `setnx` + `del`：释放时未校验持有者、未设过期时间导致死锁。

---

## 六、支付回调

```java
@PostMapping("/pay/notify")
public String notify(@RequestBody String rawBody, HttpServletRequest request) {
    // 1. 验签：必须用原始报文验签，不能反序列化后再验
    String sign = request.getHeader("X-Sign");
    if (!payChannel.verify(rawBody, sign)) {
        log.warn("回调验签失败, ip={}", request.getRemoteAddr());
        return "fail";                      // 验签失败必须明确返回失败
    }

    PayNotifyDTO dto = JSON.parseObject(rawBody, PayNotifyDTO.class);

    // 2. 先查订单、先比金额，再动幂等标记
    //    顺序反了会造成：签名合法但金额不符的回调先把幂等键占住，
    //    真正的回调再来时被当成"已处理"直接应答成功 → 真实支付永远不入账
    OrderDO order = orderMapper.selectByOrderNo(dto.getOrderNo());
    if (order == null) {
        return "fail";                      // 订单不存在：渠道稍后重试，不消耗幂等键
    }
    if (order.getAmount().compareTo(dto.getAmount()) != 0) {
        log.error("回调金额不一致 orderNo={} expect={} actual={}",
                dto.getOrderNo(), order.getAmount(), dto.getAmount());
        return "fail";                      // 金额不符：拒绝且不置幂等，留人工核对
    }

    // 3. 幂等载体：状态机条件更新（只有待支付订单才能转为已支付）
    //    用 update ... where status = INIT 的影响行数做幂等判定，
    //    比"先 set 幂等键再跑业务"更安全——它与业务写入在同一事务内
    int rows = orderMapper.updateStatus(dto.getOrderNo(), OrderStatus.INIT, OrderStatus.PAID);
    if (rows == 0) {
        return "success";                   // 状态已变更，视为重复回调，应答成功避免渠道重试
    }

    // 4. 处理业务（记账、发货、通知），与状态更新在同一事务
    return "success";
}
```

四要素缺一不可：**验签、幂等、金额比对、状态机**。任一缺失即为严重缺陷。

---

## 七、文件上传 / 下载

### 7.1 上传

```java
public String upload(MultipartFile file) throws IOException {
    if (file == null || file.isEmpty()) {
        throw new BizException("文件为空");
    }
    if (file.getSize() > 5L * 1024 * 1024) {
        throw new BizException("文件超过 5MB");
    }

    // 1. 扩展名白名单（黑名单必被绕过）
    String original = StringUtils.cleanPath(file.getOriginalFilename());
    String ext = StringUtils.getFilenameExtension(original);
    if (ext == null || !Set.of("jpg", "jpeg", "png", "pdf").contains(ext.toLowerCase(Locale.ROOT))) {
        throw new BizException("不支持的文件类型");
    }

    // 2. 魔数校验（Content-Type 与扩展名均可伪造）
    try (InputStream in = file.getInputStream()) {
        byte[] head = in.readNBytes(8);
        if (!FileTypeChecker.isImageOrPdf(head)) {
            throw new BizException("文件内容与类型不符");
        }
    }

    // 3. 重命名存储，不落 Web 目录，用 UUID 防路径猜测
    String stored = UUID.randomUUID().toString().replace("-", "") + "." + ext;
    Path base = Paths.get(uploadBaseDir).toAbsolutePath().normalize();
    Path target = base.resolve(stored).normalize();
    if (!target.startsWith(base)) {           // 双保险
        throw new BizException("非法路径");
    }
    file.transferTo(target.toFile());

    // 4. 返回文件 id，下载走鉴权接口，不直接暴露 URL
    return fileRecordService.save(original, stored, file.getSize());
}
```

部署层补充：上传目录必须关闭脚本执行（Nginx `location ~* \.(jsp|php)$ { deny all; }`），存储建议用对象存储并设私有读。

### 7.2 下载（防路径穿越）

```java
public void download(String fileId, HttpServletResponse resp) throws IOException {
    FileRecord rec = fileRecordService.getByIdChecked(fileId, CurrentUser.get().getCustNo());
    Path base = Paths.get(uploadBaseDir).toAbsolutePath().normalize();
    Path target = base.resolve(rec.getStoredName()).normalize();
    if (!target.startsWith(base)) {           // 关键：normalize 之后必须校验前缀
        throw new BizException("非法路径");
    }
    if (!Files.exists(target)) {
        throw new BizException("文件不存在");
    }
    Files.copy(target, resp.getOutputStream());
}
```

---

## 八、反序列化

### 8.1 Fastjson

```java
// 首选：升级到 1.2.83+ 并开启 safeMode
// 启动参数：-Dfastjson.parser.safeMode=true
// 或代码：
ParserConfig.getGlobalInstance().setSafeMode(true);
ParserConfig.getGlobalInstance().setAutoTypeSupport(false);

// 替代方案：迁移到 Jackson（无 autoType 问题）
ObjectMapper om = new ObjectMapper();
om.activateDefaultTyping(LaissezFaireSubTypeValidator.instance, ObjectMapper.DefaultTyping.NON_FINAL);
// 注意：上面这行本身就是风险写法，绝大多数业务不需要 defaultTyping，能删就删
```

### 8.2 SnakeYAML

```java
// 修复前：可实例化任意类
Yaml yaml = new Yaml();

// 修复后
Yaml yaml = new Yaml(new SafeConstructor(new LoaderOptions()));
```

### 8.3 Jackson

```java
// 修复前：开启多态类型
mapper.enableDefaultTyping();

// 修复后：不用 defaultTyping；确需多态时用白名单
PolymorphicTypeValidator ptv = BasicPolymorphicTypeValidator.builder()
        .allowIfSubType("com.bank.mbank.dto.")
        .build();
mapper.activateDefaultTyping(ptv, ObjectMapper.DefaultTyping.NON_FINAL);
```

### 8.4 原生反序列化

禁止 `ObjectInputStream` 处理外部可控数据。若为存量协议无法改造，至少加 `ObjectInputFilter` 类白名单（JDK 9+）。

---

## 九、SSRF

```java
public final class SafeHttpClient {

    private static final Set<String> ALLOWED_HOSTS = Set.of("api.partner.com", "pay.channel.cn");

    private final OkHttpClient client;

    public SafeHttpClient() {
        this.client = new OkHttpClient.Builder()
                .dns(this::resolveChecked)          // 在解析层校验，关键
                .followRedirects(false)             // 禁止跟随重定向，防跳内网
                .connectTimeout(3, TimeUnit.SECONDS)
                .readTimeout(5, TimeUnit.SECONDS)
                .build();
    }

    /** 校验与建连使用同一批 IP，避免"校验时解析 A、连接时解析 B"的 DNS 重绑定 */
    private List<InetAddress> resolveChecked(String hostname) throws UnknownHostException {
        // 精确匹配域名，禁止 startsWith / contains（https://api.partner.com.evil.com 可绕过）
        if (!ALLOWED_HOSTS.contains(hostname)) {
            throw new UnknownHostException("目标地址不在白名单: " + hostname);
        }
        List<InetAddress> addrs = Dns.SYSTEM.lookup(hostname);
        for (InetAddress a : addrs) {
            if (a.isSiteLocalAddress() || a.isLoopbackAddress() || a.isLinkLocalAddress()
                    || a.isAnyLocalAddress() || a.isMulticastAddress()) {
                throw new UnknownHostException("禁止访问内网地址: " + hostname);
            }
        }
        return addrs;
    }

    public String get(String url) throws IOException {
        HttpUrl u = HttpUrl.parse(url);
        if (u == null || !"https".equals(u.scheme())) {
            throw new BizException("仅支持 https 地址");
        }
        try (Response resp = client.newCall(new Request.Builder().url(u).build()).execute()) {
            if (!resp.isSuccessful() || resp.body() == null) {
                throw new BizException("外部接口返回异常");
            }
            return resp.body().string();
        }
    }
}
```

**为什么必须在 DNS 解析层校验**：常见写法是"先 `InetAddress.getByName` 校验 IP，再 `url.openConnection()` 建连"，但两次解析可能拿到不同结果 —— 攻击者用一个 TTL 极短的域名，第一次解析返回公网 IP 通过校验，第二次解析返回 `127.0.0.1`，即 DNS 重绑定。只有让校验结果直接用于建连，才没有这个窗口。用 `HttpURLConnection` 时无法做到，只能用 HttpClient/OkHttp 的 Dns/DnsResolver 扩展点。

另注：HTTPS 若改用 IP 直连，证书校验会失败（证书签发给域名）。因此这不是"把 URL 换成 IP"就能解决的，必须走解析层方案。


---

## 十、异常与日志

### 10.1 全局异常处理（不泄露堆栈）

```java
@RestControllerAdvice
public class GlobalExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

    @ExceptionHandler(BizException.class)
    public Result<?> handleBiz(BizException e) {
        return Result.fail(e.getCode(), e.getMessage());
    }

    @ExceptionHandler(Exception.class)
    public Result<?> handleOther(Exception e, HttpServletRequest req) {
        // 详情只进日志，且日志不打印请求报文中的敏感字段
        String traceId = MDC.get("traceId");
        log.error("未处理异常 traceId={} uri={}", traceId, req.getRequestURI(), e);
        // 对外只返回 traceId，便于研发排查，不暴露任何内部信息
        return Result.fail("SYS_ERROR", "系统繁忙，请稍后重试（" + traceId + "）");
    }
}
```

### 10.2 日志脱敏

```java
// 修复前
log.info("转账请求: {}", JSON.toJSONString(req));   // 含卡号、金额、手机号

// 修复后
log.info("转账请求: cardNo={} amt={} payee={}",
        MaskUtil.cardNo(req.getPayerCardNo()),
        req.getAmount(),
        MaskUtil.cardNo(req.getPayeeCardNo()));
```

**禁止**打印：完整卡号、CVV、交易密码、身份证号、token、报文全量 JSON。需要排查时打印 traceId + 关键字段。

### 10.3 不能吞掉安全校验异常

```java
// 修复前：校验失败仍继续执行
try {
    permissionService.check(user, "TRANSFER");
} catch (Exception e) {
    log.warn("权限校验异常", e);
}

// 修复后：fail-close
try {
    permissionService.check(user, "TRANSFER");
} catch (BizException e) {
    throw e;                                  // 业务拒绝直接抛出
} catch (Exception e) {
    log.error("权限校验系统异常，拒绝放行", e);
    throw new BizException("系统繁忙，请稍后重试");   // 系统异常也要拒绝，不能放行
}
```

风控调用同理：**风控异常必须 fail-close 或降级到最严限额**，绝不能默认放行。

---

## 十一、线程安全

```java
// 修复前：单例 Bean 存请求态
@Service
public class AccountService {
    private String currentCustNo;
}

// 修复后：请求态放 ThreadLocal 或方法参数
// 见 CurrentUser 工具类；且必须 finally remove

// 修复前：SimpleDateFormat 成员变量
private static final SimpleDateFormat SDF = new SimpleDateFormat("yyyy-MM-dd");

// 修复后：DateTimeFormatter 不可变线程安全（Java 8+）
private static final DateTimeFormatter FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd");
```

---

## 十二、事务

```java
// 修复前：同类内部调用，事务注解失效
public void transfer(TransferReq req) {
    this.doTransfer(req);          // 未走代理，@Transactional 不生效
}

@Transactional
public void doTransfer(TransferReq req) { }

// 修复后 1：拆分到另一个 Bean（推荐）
// 修复后 2：显式指定 rollbackFor，且异常必须抛出

@Transactional(rollbackFor = Exception.class, timeout = 10)
public void doTransfer(TransferReq req) {
    // 扣款、记账、写流水在同一事务内
}
```

关键点：
- `rollbackFor = Exception.class` 必须显式写，否则受检异常不回滚。
- 事务方法内不要调用远程接口（短信、风控、三方），把它们放到事务外。
- 事务内 `catch` 后不抛异常 = 提交，必须 `TransactionAspectSupport.currentTransactionStatus().setRollbackOnly()` 或重新抛出。

---

## 十三、参数校验与批量赋值

```java
// 修复前：直接用实体接请求体，前端可传 balance / status / custNo
@PostMapping("/update")
public Result<?> update(@RequestBody AccountDO account) { }

// 修复后：专用 DTO，只含允许修改的字段
public class AccountUpdateReq {
    @NotBlank
    @Pattern(regexp = "^\\d{16,19}$")
    private String cardNo;

    @NotNull
    @DecimalMin("0.01")
    @Digits(integer = 13, fraction = 2)
    private BigDecimal amount;

    // 不含 custNo / balance / status / version，从结构上杜绝批量赋值
}

@PostMapping("/update")
public Result<?> update(@RequestBody @Valid AccountUpdateReq req) {   // @Valid 不可漏
}
```

关键点：`@Valid` 加在 `@RequestBody` 前才生效；`@Validated` 用于类级别分组校验；方法参数上有 `BindingResult` 时异常不会抛，必须手动判 `hasErrors()`。

---

## 十四、消息消费（维度 17）

消费端最常见的写法错误是**把 MQ 消息当可信输入**：无来源校验、无幂等、不核对金额，直接把 `msg.getAmount()` 加到余额上。

```java
// 修复前：任何能投递到该队列的人都能给自己加钱
@RabbitListener(queues = "account.settle")
public void onMessage(String body) {
    SettleMsg msg = JSON.parseObject(body, SettleMsg.class);
    accountService.addBalance(msg.getCardNo(), msg.getAmount());
}
```

```java
// 修复后：来源校验 → 幂等（与业务同事务）→ 金额核对
@RabbitListener(queues = "account.settle")
public void onMessage(Message message, Channel channel) throws IOException {
    long tag = message.getMessageProperties().getDeliveryTag();
    String body = new String(message.getBody(), StandardCharsets.UTF_8);
    SettleMsg msg = JSON.parseObject(body, SettleMsg.class);

    // 1. 来源校验：生产方标识 + 报文签名（密钥按生产方隔离，不共用）
    if (!mqVerify.check(message.getMessageProperties().getHeaders(), body)) {
        log.error("消息来源校验失败 msgId={}", msg.getMsgId());
        channel.basicReject(tag, false);          // 不重新入队，进死信人工处理
        return;
    }

    // 2. 幂等：去重表唯一键 (source_sys, msg_id)，与业务写入同一事务
    //    不要用"先 set 缓存再处理"，进程被 Kill 会残留，且并发下仍可能双记
    try {
        settleService.settleIdempotent(msg);       // 内部 @Transactional
    } catch (DuplicateKeyException e) {
        log.warn("重复消息，忽略 msgId={}", msg.getMsgId());
    }
    channel.basicAck(tag, false);
}
```

关键点（缺一即高危）：

1. **幂等键必须有唯一约束**，且去重判断与业务写入在同一事务。MQ 至少一次投递 + 消费失败重试，没有幂等的资金消费必然重复入账。
2. **来源校验不能靠"内网所以可信"**。RabbitMQ 默认 `guest/guest`、Kafka 未开 SASL 时，内网任意主机都能投递；消息必须带生产方签名或至少可信来源标识 + 交换机权限隔离。
3. **金额与账户状态由消费端重新核对**，不能只信消息体。消息里的 `amount` 只能是"申请值"，实际入账金额需与本地订单/流水比对。
4. **事务与投递的原子性**：先发消息后落库，事务回滚会导致下游多记一笔。正确做法是本地消息表（同事务写库 + 异步投递 + 重试）或事务消息。
5. **重试要有上限与死信通道**，否则一条坏消息能把整个消费组拖死。

---

## 十五、批处理与定时任务（维度 18）

跑批是"合法的高权限后门"：它天然能改全量数据，一旦触发条件或范围写错，影响面是全行。

```java
// 修复前：三个问题同时存在
@GetMapping("/job/run")                       // 1. HTTP 可触发，且在网关白名单里
public String run(@RequestParam String date) {
    List<AccountDO> list = accountMapper.selectAll();   // 2. 无机构/日期边界
    for (AccountDO a : list) {
        String op = CurrentUser.get().getCustNo();      // 3. 线程池复用会取到上一个请求的残留上下文
        interestService.settle(a, date, op);
    }
    return "ok";
}
```

```java
// 修复后
@XxlJob("interestSettleJob")                  // 触发入口由调度中心统一鉴权，不暴露 HTTP
public void settle() {
    // 1. 单实例控制：分布式锁 + 调度中心分片，二者至少一个
    RLock lock = redissonClient.getLock("lock:job:interest-settle");
    if (!lock.tryLock()) {
        return;
    }
    try {
        // 2. 显式系统上下文：禁止在跑批里读请求态 ThreadLocal
        SysContext.setSystemUser("JOB:interest-settle");
        String bizDate = jobParam.getBizDate();          // 参数由调度中心下发并校验格式
        long cursor = 0;
        while (true) {
            // 3. 数据范围边界：按机构 + 日期 + 主键游标分页，绝不 selectAll
            List<AccountDO> page = accountMapper.selectPageByOrgAndDate(
                    jobParam.getOrgNo(), bizDate, cursor, 500);
            if (page.isEmpty()) {
                break;
            }
            for (AccountDO a : page) {
                interestService.settleIdempotent(a, bizDate);   // 4. 幂等：已结息则跳过
                cursor = a.getId();
            }
            jobProgress.save("interest-settle", bizDate, cursor); // 5. 断点续跑
        }
    } finally {
        SysContext.clear();
        if (lock.isHeldByCurrentThread()) {
            lock.unlock();
        }
    }
}
```

关键点：

- **触发入口**：能通过 HTTP 触发的跑批接口必须鉴权、限流、且**不在网关白名单**；生产环境建议只留调度中心入口。
- **单实例**：多节点部署必须有分布式锁或调度中心分片，否则重复结息/重复计提。
- **用户上下文**：定时任务里 `CurrentUser.get()` 会拿到 null 或**上一个请求残留的 ThreadLocal**（线程池复用），会导致 NPE 或用错机构号。必须显式设置系统上下文。
- **数据范围**：`where` 必须有机构号、业务日期、状态边界；缺边界的全表更新一次误跑就改全行数据。
- **可重入**：断点游标 + 幂等标记，中断后重跑不得二次处理。

---

## 十六、服务间调用认证（维度 19）

内网微服务的默认假设是"内网即可信"，而越权往往从这里进来。

```java
// 修复前：谁都能传一个 X-Cust-No 查任意客户
@PostMapping("/inner/account/query")
public AccountVO query(@RequestHeader("X-Cust-No") String custNo) {
    return accountService.queryByCustNo(custNo);
}
```

```java
// 修复后：服务级签名 + 时间戳 + nonce 防重放；Header 只作辅助，不作鉴权依据
@PostMapping("/inner/account/query")
public AccountVO query(@RequestHeader("X-Cust-No") String custNo,
                       @RequestHeader("X-Caller") String caller,
                       @RequestHeader("X-Timestamp") long ts,
                       @RequestHeader("X-Nonce") String nonce,
                       @RequestHeader("X-Sign") String sign,
                       @RequestBody String rawBody) {
    // 1. 每个调用方独立密钥，共用密钥等于没有隔离
    byte[] key = callerKeyStore.get(caller);
    if (key == null) {
        throw new BizException("未知调用方");
    }
    // 2. 时间窗 ≤5 分钟 + nonce 落库去重，防重放
    if (Math.abs(System.currentTimeMillis() - ts) > 5 * 60 * 1000L
            || !nonceStore.trySave(nonce, Duration.ofMinutes(10))) {
        throw new BizException("请求已过期");
    }
    // 3. 签名覆盖方法、路径、body 与业务标识，缺字段会被拼接绕过
    String expect = Hmac.sign(key, caller + "|" + ts + "|" + nonce + "|" + custNo + "|" + rawBody);
    if (!MessageDigest.isEqual(expect.getBytes(StandardCharsets.UTF_8),
                               sign.getBytes(StandardCharsets.UTF_8))) {
        throw new BizException("签名校验失败");
    }
    return accountService.queryByCustNo(custNo);
}
```

配套检查与修复：

- **Dubbo**：配置 `token` 或 TLS；未配置时任何能连上注册中心的服务都能调用全部接口（含调账、冲正）。
- **注册中心**：Nacos / Eureka / ZK 必须开认证。Nacos 默认无鉴权时可通过 `/nacos/v1/ns/instance` 注册恶意实例劫持流量。
- **网关**：`/inner/**`、`/api/internal/**`、`/dubbo/**` 不得出现在 `permitAll` 名单；如必须暴露，加来源 IP/服务白名单。
- **身份透传**：`X-Cust-No`、`X-User-Id` 这类 Header 只能作为辅助信息，下游必须重新校验调用方身份。

---

## 十七、反欺诈控制（维度 20，香港重点）

监管要求几乎全部落在代码里，而最常见的实现错误是**把控制放在前端、把失败当放行**。

```java
// 修复前：风控异常即放行 + 警示只在客户端
public Result<?> transfer(TransferReq req) {
    try {
        riskService.check(req);
    } catch (Exception e) {
        log.warn("风控调用失败", e);          // 继续执行
    }
    return doTransfer(req);                  // 前端拿 riskFlag 弹窗，改包即绕过
}
```

```java
// 修复后：Service 执行前 + 四类标识 + 服务端阻断 + fail-close + 留痕
@Transactional(rollbackFor = Exception.class)
public Result<?> transfer(TransferReq req) {
    // 1. 覆盖四类标识：收款账号、手机号、电邮、FPS 识别码
    RiskHit hit;
    try {
        hit = scameterService.checkAll(
                req.getPayeeAccount(), req.getPayeeMobile(),
                req.getPayeeEmail(), req.getPayeeFpsProxyId());
    } catch (Exception e) {
        // 2. fail-close：拒绝或降级到最低限额 + 人工复核，绝不默认放行
        log.error("可疑账号检查失败，按拒绝处理", e);
        throw new BizException("系统繁忙，请稍后重试");
    }
    // 3. 命中高风险：服务端阻断或强制延时，警示只是辅助
    if (hit.isHighRisk()) {
        auditService.logRiskHit(req, hit);           // 留痕：客户、标识类型、命中项
        if (!riskPolicy.allowContinue(req, hit)) {   // 策略按机构配置，不硬编码在前端
            return Result.warn("该收款账户已被标记为高风险，交易已暂停");
        }
        // 允许继续时也必须走冷却期（SMS OTP 场景）
        coolingService.apply(req);
    }
    return doTransfer(req);
}
```

关键点：

1. **调用点必须在 Service 层执行业务之前**，不能是 Controller 的装饰性校验，更不能只在客户端。
2. **四类标识齐全**（账号/手机号/电邮/FPS ID）。只查账号是香港审查最常见的漏项。
3. **fail-close**：Scameter、风控、限额校验的异常分支必须拒绝或降级，`catch` 后继续执行是重大缺陷。
4. **警示时长由服务端控制**（High Risk ≥10 秒），并记录"客户已阅读并坚持继续"，前端硬编码无法统一管控、可被跳过。
5. **冷却期对所有 SMS OTP 高风险场景生效**，且客户可自助撤销，撤销入口易达。
6. **设备风险信号（越狱/模拟器/屏幕共享/无障碍）必须服务端校验并影响交易决策**，客户端弹窗不算控制。

---

## 十八、修复建议的写法要求

给研发的修复建议必须满足：

1. **说清改哪个文件、哪个方法**，不写"建议对入参做校验"。
2. **给出可直接粘贴的代码**，而不是伪代码（除非改动涉及架构调整）。
3. **标注不可省略的关键点**，尤其是那些"看起来多余但删了就失效"的防护（如 `lock.isHeldByCurrentThread()`、`rollbackFor`、`@Valid`）。
4. **说明兼容性影响**：改完是否影响存量接口契约、是否需要数据迁移（如卡号从明文改为密文存储）。
5. **给出验证方法**：改完怎么证明修好了（构造什么请求、期望什么响应）。
