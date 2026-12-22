# 端到端示例：一段转账代码怎么审

<!-- INDEX:START -->
> **本文件分节索引**：用 `Read(offset, limit)` 只读需要的节，不要整文件读入上下文。

| 行号 | 小节 |
|---|---|
| 35 | 一、输入（被审查的真实代码） |
| 111 | 二、测绘（Phase 1 产物，缩略） |
| 121 | 三、命中清单 |
| 141 | 四、逐条验证（Phase 3，以 001 与 002 为例） |
| 143 | SEC-001 付款账户未校验归属 |
| 155 | SEC-002 SQL 注入 |
| 165 | 五、输出（台账行，与 Excel 中一行对应） |
| 167 | SEC-MBANK-001 |
| 223 | 六、输出（报告正文段落） |
| 252 | 七、不合格的输出长什么样 |
| 273 | 八、本例可复用的三个动作 |
| 281 | 九、香港场景的差异应用 |
| 285 | 例 A：Scameter 校验只在客户端做 |
| 303 | 例 B：新设备绑定只校验短信验证码 |
| 320 | 与内地例子的核心区别 |
<!-- INDEX:END -->



本文件是**输出质量的基准**。审查实际代码时，结论的粒度、证据的写法、定级的理由、门槛的齐全程度，都应与本例对齐。

> **口径提示**：第 1–8 节的业务形态是内地手机银行（绑卡四要素、代扣），**只用于示范"方法"**——测绘 → 三问 → 定级 → 台账行 → 报告段落。
> 香港系统交付时，台账第 8 列必须填香港依据（`TM-E-1` / `PDPO` / HKMA 通函 / 法例），**不得出现等保条款与 C1/C2/C3 分级**；差异见第 9 节与 `hk-banking-controls.md`。
> 若系统两地均适用，则另起一行写"内地：…"，不要合并成一条。

---

## 一、输入（被审查的真实代码）

`TransferController.java`
```java
@RestController
@RequestMapping("/api/transfer")
public class TransferController {

    @Autowired
    private TransferService transferService;

    @PostMapping("/do")
    public Result<TransferResp> doTransfer(@RequestBody TransferReq req) {
        return Result.ok(transferService.transfer(req));
    }
}
```

`TransferReq.java`
```java
public class TransferReq {
    private String payerCardNo;    // 付款卡号
    private String payeeCardNo;    // 收款卡号
    private BigDecimal amount;
    private String password;       // 交易密码
    private String smsCode;
    // getter/setter 省略
}
```

`TransferService.java`
```java
@Service
public class TransferService {

    @Autowired
    private AccountMapper accountMapper;

    @Transactional
    public TransferResp transfer(TransferReq req) {
        // 1. 查付款账户
        AccountDO payer = accountMapper.selectByCardNo(req.getPayerCardNo());
        if (payer == null) {
            throw new BizException("付款账户不存在");
        }
        // 2. 校验交易密码
        if (!req.getPassword().equals(payer.getTransPwd())) {
            throw new BizException("交易密码错误");
        }
        // 3. 校验余额
        if (payer.getBalance().compareTo(req.getAmount()) < 0) {
            throw new BizException("余额不足");
        }
        // 4. 扣款
        accountMapper.updateBalance(req.getPayerCardNo(),
                payer.getBalance().subtract(req.getAmount()));
        // 5. 入账
        accountMapper.updateBalance(req.getPayeeCardNo(), req.getAmount());
        return new TransferResp(req.getPayerCardNo(), req.getPayeeCardNo(), req.getAmount());
    }
}
```

`AccountMapper.xml`（节选）
```xml
<select id="selectByCardNo" resultType="AccountDO">
    SELECT * FROM t_account WHERE card_no = '${cardNo}'
</select>

<select id="queryByCustNo" resultType="AccountDO">
    SELECT * FROM t_account WHERE cust_no = #{custNo} ORDER BY ${sortField}
</select>
```

---

## 二、测绘（Phase 1 产物，缩略）

| 接口 | 方法 | 鉴权 | 涉及资金 | 优先级 |
|---|---|---|---|---|
| `/api/transfer/do` | POST | 依赖全局拦截器（未提供 → 待确认） | 是 | 最高 |

`TransferReq` 中 `payerCardNo`、`amount`、`password` 全部来自请求体，无 `@Valid`。这是本次审查的**污点源**。

---

## 三、命中清单

| 编号 | 缺陷 | 维度 | 维度内条目 |
|---|---|---|---|
| 001 | 付款账户未校验归属 | 3 / 5 | 3.2 + 5.1 |
| 002 | `selectByCardNo` SQL 注入 | 1 | 1.1 |
| 003 | 金额未校验正负与精度 | 5 | 5.1 |
| 004 | 先查后改，并发双花 | 5 | 5.2 |
| 005 | 无幂等，重复提交重复扣款 | 5 | 5.2 |
| 006 | 交易密码明文比对 | 4 | 4.3 |
| 007 | 交易密码错误无次数限制 | 2 / 5 | 5.5 |
| 008 | 收款账户未校验存在性 | 5 | 5.1 |
| 009 | `SELECT *` 返回全字段 | 13 | 响应过度暴露 |
| 010 | 无交易审计日志 | 10 | 审计日志缺失 |
| 011 | `ORDER BY ${sortField}` 排序注入 | 1 | 1.2（该 Mapper 方法未被本链路调用，列为潜在） |

**一段约 40 行代码（Controller + DTO + Service + Mapper 片段）出 11 条**，其中 5 条与资金直接相关——这是手机银行代码的常态，不是夸张。注意 011 因未被本链路调用，只能列"潜在"，不计入正式缺陷。

---

## 四、逐条验证（Phase 3，以 001 与 002 为例）

### SEC-001 付款账户未校验归属

1. **数据可达性**：`payerCardNo` 来自 `@RequestBody`，无任何校验注解，直达 `selectByCardNo` → **可达**。
2. **防护是否存在**：Service 内仅有 `payer == null` 判断（存在性），**无归属判断**（`payer.getCustNo()` 与登录客户比对）。上游拦截器可能校验登录态，但不校验"这张卡是不是你的" → **无防护**。
3. **利用前提**：需普通客户登录。任意持卡客户可构造 `payerCardNo` 为他人的卡号 → **成立**。

**门槛核对（确认级必填）**：入口 `POST /api/transfer/do`｜权限：普通客户登录｜前置：无特殊角色、无配置开关｜复现：A 客户提交 B 的卡号，B 余额减少 → **六项齐全，可定确认**。

**结论：确认。**

> 如果代码里有 `if (!payer.getCustNo().equals(CurrentUser.get().getCustNo())) { log.warn(...) }` 但**没有 return / throw**，仍然是确认缺陷 —— 日志不等于阻断。这是审查中最常见的漏判。

### SEC-002 SQL 注入

1. **数据可达性**：`${cardNo}` 由 `req.getPayerCardNo()` 透传 → **可达**。
2. **防护是否存在**：XML 中直接 `${}` 文本替换，无 `#{}`、无正则校验 → **无防护**。
3. **利用前提**：该接口在手机银行对外，无需特殊权限 → **成立**。

**结论：确认。** 且注入点位于**转账主链路**，攻击者可构造 `' OR '1'='1` 使 `selectByCardNo` 返回任意账户，配合 SEC-001 直接操控他人账户资金。

---

## 五、输出（台账行，与 Excel 中一行对应）

### SEC-MBANK-001

| 列 | 值 |
|---|---|
| 缺陷编号 | SEC-MBANK-001 |
| 缺陷标题 | 转账接口未校验付款账户归属，可用他人账户发起交易 |
| 风险等级 | 严重 |
| 置信度 | 确认 |
| 漏洞类型 | 授权与越权 |
| CWE 编号 | CWE-639 |
| OWASP 分类 | A01:2021 访问控制失效 |
| 监管依据 | TM-E-1 §5.3（应用系统保安·访问控制）；PDPO Cap.486 附表1 DPP4（保安措施）。<br>若该系统同时受内地监管，另起一行写：内地：等保三级 访问控制（授权粒度） |
| 涉及业务 | 转账汇款 |
| 是否涉及资金 | 是 |
| 所属模块 | mbank-transfer |
| 文件路径 | mbank-transfer/src/main/java/com/bank/transfer/service/TransferService.java |
| 行号 | 19 |
| 类 / 方法 | `TransferService#transfer` |
| 入口 / 权限 / 前置 | POST /api/transfer/do；需普通客户登录；无特殊角色，生产与测试同逻辑（无 `@Profile` 限制） |
| 代码片段 | `AccountDO payer = accountMapper.selectByCardNo(req.getPayerCardNo());` |
| 问题描述 | 付款卡号直接取自请求体，仅判断账户是否存在，未校验该账户是否属于当前登录客户。任意已登录客户可将 payerCardNo 填为他人卡号，从他人账户扣款。 |
| 攻击路径 | POST /api/transfer/do（body.payerCardNo=他人卡号）→ TransferController.doTransfer → TransferService.transfer → AccountMapper.selectByCardNo → 余额校验 → updateBalance 扣他人款 |
| 复现方法 | A 客户登录，body 中 payerCardNo 填 B 客户卡号、amount 填 1.00，提交后 B 账户余额减少 |
| 影响分析 | 可直接划转任意客户账户资金，单笔受余额限制但无日限额校验，可脚本化批量执行。属可直接造成资金损失的严重缺陷。 |
| 修复建议 | 归属校验下沉到 SQL：查询条件增加 `cust_no = #{currentCustNo}`，并在 Service 层对 null 结果统一返回"账户不存在"（不区分"卡不存在"与"非本人卡"，避免卡号枚举）。 |
| 修复代码 | 见下方 |
| 责任模块 | 手机银行转账组 |
| 责任人 | （留空） |
| 整改状态 | 待整改 |
| 建议完成时间 | 2026-12-10（严重 3 日） |
| 复测结果 | （留空） |

修复代码：

```java
// TransferService.java:19 处改为
String custNo = CurrentUser.get().getCustNo();
AccountDO payer = accountMapper.selectByCardNoAndCustNo(req.getPayerCardNo(), custNo);
if (payer == null) {
    // 不区分"卡不存在"与"非本人卡"，防止卡号枚举
    throw new BizException("付款账户不存在");
}
```

```xml
<select id="selectByCardNoAndCustNo" resultType="AccountDO">
    SELECT card_no, cust_no, balance, trans_pwd, status
    FROM t_account
    WHERE card_no = #{cardNo} AND cust_no = #{custNo}
</select>
```

验证方法：用 A 客户登录，请求体中 `payerCardNo` 填 B 客户卡号，期望返回"付款账户不存在"而非扣款成功。

---

## 六、输出（报告正文段落）

> ### 3.1 SEC-MBANK-001 转账接口未校验付款账户归属
>
> **风险等级**：严重　**置信度**：确认
>
> **定级理由**：需普通客户登录（可利用性=3），可直接造成资金损失（影响=4），属直接涉及资金变动（上调一级）。基准高危，上调后定为严重。
>
> **位置**：`mbank-transfer/.../TransferService.java:19`
>
> **代码证据**：
>
> ```java
> AccountDO payer = accountMapper.selectByCardNo(req.getPayerCardNo());
> if (payer == null) { throw new BizException("付款账户不存在"); }
> ```
>
> **问题**：此处仅校验账户存在性，未校验归属。`payerCardNo` 来自请求体，攻击者填入他人卡号即可从他人账户扣款。
>
> **攻击路径**：`POST /api/transfer/do` → `TransferController.doTransfer` → `TransferService.transfer` → `AccountMapper.selectByCardNo` → `updateBalance`（扣他人款）
>
> **影响**：可直接划转任意客户资金。由于同链路缺少日累计限额校验（见 SEC-MBANK-003）与幂等控制（见 SEC-MBANK-005），可脚本化批量执行。
>
> **修复**：将归属条件下沉到 SQL（详见修复代码），null 结果统一返回"账户不存在"。
>
> **验证**：A 客户登录后以 B 客户卡号发起转账，返回"付款账户不存在"。

---

## 七、不合格的输出长什么样

对照下面两种写法，凡是接近它们的，都要重写：

**错误写法 1 —— 无证据的泛泛而谈**
> 转账接口存在越权风险，建议加强权限校验，确保用户只能操作自己的账户。

问题：没位置、没行号、没代码、没调用链、没定级。研发看完不知道改哪里。

**错误写法 2 —— 有证据但结论过度**
> **严重**：转账接口存在 SQL 注入，攻击者可直接获取数据库全部数据。

问题：定级可能对（资金链路注入），但"获取全部数据"是推测 —— 实际取决于数据库账号权限（此处未提供）。应写"可查询任意账户记录；能否读取全库取决于连接账号权限，需确认"。**结论不能超过证据能支撑的范围。**

**错误写法 3 —— 把质量建议混进安全缺陷**
> 编号 SEC-MBANK-012：变量命名不规范，`payer` 建议改为 `payerAccount`。

问题：不计入安全缺陷。可放"代码质量建议"附录，不占缺陷编号。

---

## 八、本例可复用的三个动作

1. **先看入参 DTO**。DTO 里哪些字段是外部可控的，决定了后面所有污点分析的起点。本例 `TransferReq` 四个字段全部可控，且无 `@Valid`，等于开局就定了高危基调。
2. **资金类方法一定同时看三处**：归属校验（谁的账户）、余额扣减 SQL（是否原子）、幂等（能否重复）。本例三处全缺，所以一段代码出 5 条资金缺陷。
3. **同一段代码的多条缺陷要交叉引用**。报告里 SEC-001 引用 003/005，说明"单条看是中危、组合看是严重"，这比孤立列 11 条更有说服力。

---

## 九、香港场景的差异应用

上面的例子是内地业务形态。香港系统的**方法完全一样**（测绘 → 三问 → 定级 → 台账），但缺陷类型不同。以下两例说明差异：

### 例 A：Scameter 校验只在客户端做

代码特征：
```java
// TransferService.transfer —— 服务端无任何可疑账号检查
@Override
public Result<?> transfer(TransferReq req) {
    return doTransfer(req);
}
// 前端收到结果后，用返回的 riskFlag 弹窗提示 —— 客户可跳过，改包可绕过
```
验证：
1. 可达性：转账请求直达 Service，无风险校验 → 可达。
2. 防护：服务端无拦截，仅前端展示 → **无有效防护**。
3. 前提：任意已登录客户 → 成立。

台账要点：等级 **严重**（服务端可绕过、涉及资金流出）；监管依据 `可疑账号警示机制（HKMA/HKPF）`、`TM-E-1 §8.1（欺诈监控）`；修复要点为"检查下沉到 Service 执行前 + 四类标识全覆盖 + 命中后服务端阻断 + 调用失败 fail-close"。

### 例 B：新设备绑定只校验短信验证码

代码特征：
```java
@PostMapping("/device/bind")
public Result<?> bind(@RequestBody DeviceBindReq req) {
    if (!smsService.verify(req.getMobile(), req.getSmsCode())) {
        throw new BizException("验证码错误");
    }
    deviceService.bind(req.getDeviceId(), req.getCustomerId());
    return Result.ok();
}
```
验证：短信验证码即可完成新设备绑定 → 若客户手机号被劫持（SIM swap）或验证码被社工获取，攻击者绑定设备后即可完整接管账户。银行侧无第二道防线。

台账要点：等级 **严重**（账户接管风险）；监管依据 `HKMA 通函 2025-04-11 措施 B（设备绑定须人脸识别，2025 Q3 起）`、`TM-E-1 §4.1（客户认证）`；修复要点为"新绑/重绑必须人脸识别 + 活体检测，比对在服务端完成；降级路径走分行核实而非短信"。

### 与内地例子的核心区别

| | 内地例子（本文 1–8 节） | 香港例子 |
|---|---|---|
| 缺陷类型 | 越权、注入、并发 | 认证强度、反诈机制缺失 |
| 为什么危险 | 能改别人的钱 | 能被骗走自己的钱 / 账户被接管 |
| 监管依据 | 等保、JR/T | TM-E-1、HKMA 通函、PDPO |
| 审查难点 | 跨文件追踪调用链 | **知道监管要求长什么样**（不知道有这条要求，就查不出这个缺陷） |

最后一点是关键：香港的反诈类缺陷，**不是靠读代码"感觉不对"发现的，是靠对照监管清单逐项核**。这正是 `hk-banking-controls.md` 存在的意义 —— 先把清单备好，再去看代码。
