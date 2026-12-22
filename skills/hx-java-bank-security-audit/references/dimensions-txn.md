# 维度切片：交易、并发、事务与异步

> 本文件是 20 维度清单的切片之一（共 5 个切片）。先读 `dimensions-index.md` 选文件，再用 `Read(offset, limit)` 只读需要的那一个维度 —— **不要整文件读入上下文**。
> 跨文件引用用维度编号寻址，映射见 `dimensions-index.md` 末尾的维度→文件表。

**本切片覆盖**（行号为本文件内起始行）：

| 维度 | 标题 | 行号 |
|---|---|---|
| 维度 5 | 交易与业务逻辑 | 20–73 |
| 维度 9 | 并发与线程安全 | 75–101 |
| 维度 12 | 事务与数据一致性 | 103–113 |
| 维度 17 | 消息中间件（MQ） | 115–151 |
| 维度 18 | 批处理与定时任务 | 153–175 |

**切片适用说明**：银行代码审查的分水岭：这里没有"危险函数"，只有业务语义错误与并发窗口。**必须结合完整业务流程判定，单段代码只能给疑似**，审查时主动索取主流程 Service、余额更新 SQL、幂等实现、风控调用点。

---

## 维度 5 · 交易与业务逻辑

银行代码审查的分水岭。通用 SAST 工具在此几乎失效，因为这里没有"危险函数"，只有**业务语义错误**。

### 检索锚点
```
transfer / pay / payment / repay / purchase / redeem / bind
amount / amt / money / balance / fee / rate / limit
@Transactional / tryLock / setnx / idempotent
callback / notify / sign / verify
```

### 检查项

**5.1 金额相关**
- 金额是否由前端传入并直接使用（可被篡改成 0.01 或负数）→ 严重。
- 是否用 `double`/`float` 表示金额（精度问题可被利用）→ 必须 `BigDecimal`。
- 金额校验：是否校验 >0、上限、小数位、是否与订单金额/费率重算比对。
- 手续费、汇率、利率是否服务端重新计算。前端传 `fee` 直接入账 → 严重。
- 积分/优惠券抵扣是否服务端校验可用性与面值。

**5.2 并发与竞态**
```java
// 危险：先查后改，无锁
BigDecimal balance = accountMapper.selectBalance(acctNo);
if (balance.compareTo(amount) >= 0) {
    accountMapper.updateBalance(acctNo, balance.subtract(amount));   // 并发双花
}
```
正确：`update ... set balance = balance - #{amt} where acct_no=#{no} and balance >= #{amt}`，靠影响行数判定；或悲观锁 `select ... for update`；或分布式锁（校验证 Redis 锁的 key 粒度与释放逻辑）。

- 同一笔交易重复提交是否可导致重复扣款/重复入账（幂等）。
- 幂等键是否由客户端生成并服务端唯一约束；仅靠前端按钮置灰不算。
- 分布式锁：`setnx` 未设过期、释放时未校验持有者（可能删掉别人的锁）、锁粒度是整个方法而非账户。

**5.3 状态机与流程绕过**
- 订单/交易状态流转是否校验当前状态（`status='INIT'` 才能支付），直接按 id 更新状态 → 高危。
- 是否可跳过前置步骤（未绑卡直接转账、未实名直接提现）。
- 退款/冲正/撤销接口是否可重复调用、是否校验原交易归属与状态。
- 回调接口（支付、代扣、对账）是否验签、是否校验金额与订单一致性、是否可伪造 → 严重。

**5.4 限额与风控**
- 单笔/日累计/月累计限额是否服务端强校验；是否并发下可突破（同时发多笔绕过日限额）。
- 限额是否可在请求中传入并覆盖（`limit` 参数来自前端）→ 严重。
- 大额、夜间、异地交易的风控规则是否可绕过（例如先降额再提额、切换渠道）。

**5.5 参数篡改类**
- 交易密码错误次数锁定是否有效（是否可换 IP / 换渠道重置）。
- 短信验证码是否与业务场景、手机号、金额绑定；是否一次性、是否有时效、是否可重放。

### 判定标准
此维度**必须结合完整业务流程**判定，单段代码只能给"疑似"。审查时主动索取：交易主流程 Service、账户余额更新 SQL、幂等实现、风控调用点。

---

## 维度 9 · 并发与线程安全

### 检索锚点
```
static + 非 final 集合/对象
SimpleDateFormat / Calendar / DecimalFormat 作为成员变量
ThreadLocal / InheritableThreadLocal
new ThreadPoolExecutor / Executors.
@Async / CompletableFuture
```

### 检查项
- **单例 Bean 持有可变状态**：`@Service`/`@Component` 中把请求相关数据存成员变量 → 并发串号（A 用户看到 B 用户数据，银行场景下即为数据泄露）。这是手机银行最危险的"非典型漏洞"。
```java
@Service
public class AccountService {
    private String currentCustNo;        // 危险：单例共享
    public void setCust(String no) { this.currentCustNo = no; }
}
```
- `SimpleDateFormat` 作静态/成员变量 → 线程不安全（可导致解析异常或数据错乱）。
- `ThreadLocal` 是否在 `finally` 中 `remove()`，线程池复用否则泄漏前一个用户上下文——**这会造成跨用户数据串号，按高危处理**。
- 线程池是否无界队列、无拒绝策略、核心线程数不合理。
- `HashMap` 并发写入、`i++` 非原子、`check-then-act` 竞态（关联维度 5.2）。
- 异步任务中丢失用户上下文（`@Async` 内取 `UserContext.get()` 返回 null，可能退化为无权限校验）。

---

## 维度 12 · 事务与数据一致性

### 检查项
- `@Transactional` 失效的四种典型：同类内部调用（未走代理）、方法非 public、异常被 catch 未抛出、`rollbackFor` 未指定导致检查异常不回滚。资金场景事务失效 = 账实不符。
- 事务方法内调用外部接口（短信、风控、三方支付），超时导致事务长期持有连接。
- 事务边界过大（整个 Controller 包事务）导致锁等待。
- 扣款与记账是否在同一事务；跨库是否有一致性方案（本地消息表/TCC/对账补偿）。
- `@Transactional(readOnly = true)` 误用在写方法上。
- 嵌套事务传播行为（`REQUIRES_NEW`）导致部分提交。

---

## 维度 17 · 消息中间件（MQ）

手机银行的异步记账、通知、对账、积分全部走 MQ。**消费端把 MQ 消息当可信输入，是内网最常见也最致命的设计错误** —— 任何能往队列投递消息的人（被攻陷的低权限服务、误操作、MQ 未鉴权时的外部攻击者）都能直接驱动资金动作。

### 检索锚点
```
@RabbitListener / @KafkaListener / @RocketMQMessageListener
MessageListener / onMessage / consumeMessage
convertAndSend / syncSend / sendOneWay / producer.send
msgId / bizNo / correlationId / MessageExt
```

### 危险特征

```java
// 危险：无来源校验、无幂等、无金额核对，直接加钱
@RabbitListener(queues = "account.settle")
public void onMessage(String body) {
    SettleMsg msg = JSON.parseObject(body, SettleMsg.class);
    accountService.addBalance(msg.getCardNo(), msg.getAmount());
}
```

### 检查项

- **消息来源**：消费端是否校验消息由可信生产方发出（签名、来源系统标识、内部交换机权限）。"MQ 在内网所以可信"不成立。
- **消费幂等**：重复投递（MQ 至少一次语义 + 消费失败重试 + 网络抖动）是否导致重复入账。去重键（`msgId`/`bizNo`）必须有唯一约束，且**去重判断与业务写入在同一事务**，否则并发下仍会双记。
- **消息体敏感信息**：消息中是否有明文卡号、密码、完整报文。Kafka 未开 ACL 时任何客户端可订阅全部 topic —— 这等于把交易明细广播到内网。
- **MQ 自身鉴权**：RabbitMQ 是否仍是 `guest/guest` 且允许远程登录；Kafka 是否无 SASL；RocketMQ 是否开了 ACL。未鉴权 = 可任意投递伪造消息。
- **顺序性**：依赖顺序的记账/状态流转消息，乱序是否导致状态错乱（先收"成功"后收"处理中"）。需要顺序时应使用同一分区键（账户号）并单线程消费。
- **事务与发送的原子性**：是否"先发消息后落库" —— 事务回滚但消息已发出，下游多记一笔。正确做法是本地消息表（同事务写库 + 异步投递）或事务消息。
- **死信与重试**：消费失败是否无限重试（可把整个消费组拖死）；是否有死信队列与人工介入通道。

### 判定标准
属于资金类的消费逻辑（记账、入账、状态变更、额度调整），缺幂等或缺来源校验即**高危起评**；若同时 MQ 无鉴权，按**严重**。

---

## 维度 18 · 批处理与定时任务

跑批是"合法的高权限后门"—— 它天然拥有全量数据处理能力，一旦触发条件或数据范围出错，影响面是全行而非单客户。

### 检索锚点
```
@Scheduled / @XxlJob / @ElasticJob / Job / Quartz / JobDetail / Trigger
batch / task / job / runJob / executeJob
分片 / sharding / 跑批 / 对账 / 结息 / 计提
```

### 检查项

- **任务是否可被 HTTP 触发**：常见的运维接口 `/job/run?name=xxx`、`/task/trigger`，若无鉴权或仅靠内网隔离 → 可被反复触发，造成重复结息、重复入账。**高危**。
- **单实例控制**：多节点部署时是否有分布式锁或调度中心保证只跑一次。无控制 → 重复处理。
- **数据范围边界**：跑批 SQL 的 `where` 条件是否有机构号/日期范围约束。缺少边界的全表更新，一次误跑即可改全行数据。
- **可重入与断点续跑**：中断后重跑是否幂等（已处理的记录是否会被二次处理）；分批游标是否正确推进。
- **用户上下文**：定时任务中调用 `CurrentUser.get()` 会取到 null 或**上一个请求残留的 ThreadLocal**（线程池复用）→ 越权改数据或 NPE。这是很隐蔽的坑，必须确认任务内有显式系统用户上下文。
- **参数注入**：调度中心下发的任务参数（机构号、产品码、日期）是否被直接拼进 SQL。
- **日志**：跑批日志是否打印全量客户数据（一次跑批能把几万条卡号写进日志）。
- **网关白名单**：跑批触发接口是否被放进鉴权白名单。

---
