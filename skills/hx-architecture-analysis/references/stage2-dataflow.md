# 阶段二：关键数据流与时序还原

> 阶段二加载。目标是把一条业务主线从入口追到持久层，画出可读时序图，点出关键逻辑节点。

## 一、前置确认

开始前**必须问用户**：

> 想分析哪条业务主线？例如：用户下单、接口鉴权、支付回调、库存扣减、用户注册（含发券与推送）。请给业务关键词或入口 URL。

**一次只追一条主线。** 贪多条会撑爆上下文，也会让报告失去重点。

## 二、追踪策略

### 1. 定位入口

```bash
# 按业务关键词
rg -n '下单|createOrder|placeOrder|submitOrder' -g '*.java'
# 按路径
rg -n '@RequestMapping.*order|@PostMapping.*order' -g '*Controller.java'
# 按注解
rg -n '@RestController' -g '*Controller.java'
# 无 rg：grep -rn --include='*Controller.java' '@RestController' .
```

定位后读全文，提取：HTTP 方法与路径、入参 DTO、返回 VO、`@Valid` / `@Validated`、`@PreAuthorize` / `@RequiresPermissions`。

### 2. 沿调用链追

```bash
rg -n 'orderService\.|OrderService' -g '*Controller.java'
rg -n 'orderMapper\.|baseMapper\.|redisTemplate\.|rabbitTemplate\.|kafkaTemplate\.|rocketMQTemplate\.' -g '*ServiceImpl.java'
```

每一跳都读目标类；**并行读**同一层级的 Controller / ServiceImpl / Mapper / DTO / Entity。

注意包结构差异：按功能分包（`com.xxx.order.{controller,service,mapper}`）时，上面的 `-g '*Controller.java'` 仍可用，但跨包跳转要靠类名搜索。

### 3. 扫链路关键注解

```bash
rg -n '@Transactional' -g '*.java'
rg -n '@Cacheable|@CacheEvict|@CachePut' -g '*.java'
rg -n '@Async|@Scheduled' -g '*.java'
rg -n '@RabbitListener|@KafkaListener|@RocketMQMessageListener' -g '*.java'
rg -n 'RLock|Redisson|SETNX|setIfAbsent|@Lock4j' -g '*.java'
rg -n '@Retryable|RetryTemplate' -g '*.java'
```

每条命中记录：类、方法、行号、参数（传播行为、超时、重试次数）。

## 三、必答 3 问

### 1. 链路时序图

用 SVG 表达（规范见 `visualization.md`）。图中必须体现：

- 参与者：Client / Controller / Service / Cache / DB / MQ
- 条件分支（缓存命中 vs 未命中、幂等检查通过 vs 拒绝）
- 事务起止位置、锁获取位置、消息投递位置
- 失败路径：超时、异常、降级

Mermaid `sequenceDiagram` 源码放附录即可，不作为主要阅读入口。

### 2. 数据流变

逐个转换点写清：

```
OrderDTO（HTTP 入参）
  ↓ @Valid 校验（@NotNull / @Size / @Pattern）
  ↓ Controller 业务校验
OrderDTO → OrderDO（MapStruct / BeanUtils / 手写 setter）
  ↓ Service 补字段（orderId 雪花、createTime、status）
OrderDO
  ↓ Mapper.insert → MyBatis 拦截器自动填充
DB 行
  ↓ 查询时 DO → VO（脱敏、字段裁剪）
OrderVO（HTTP 出参）
```

要点：标出每层的转换工具、校验时机（入参 / 业务 / DB 约束）、敏感字段脱敏。

### 3. 关键逻辑节点

逐个给「类名 + 方法名 + 行号」：

| 节点 | 要回答的问题 |
|---|---|
| 事务边界 | 在哪一层？传播行为（REQUIRED / REQUIRES_NEW）？`rollbackFor`？事务内是否有远程调用或耗时操作 |
| 并发锁 | 锁粒度（用户/订单/商品）？超时？失败策略（快速失败 / 自旋）？ |
| 幂等性 | 唯一索引 / Token / SETNX / 状态机，具体用了哪个 |
| 异常兜底 | 全局 `@RestControllerAdvice`？业务异常与系统异常是否分离？降级返回什么 |
| 异步解耦 | 哪些走 MQ / `@Async`？失败重试策略？线程池配置 |

## 四、交付格式

写入 `链路时序分析.md`：

```markdown
# {业务主线} 链路时序分析

> 入口：{Controller 类#方法}　证据：{文件:L 行号}
> 方式：静态分析

## 一、链路图（SVG 链接 + 5-9 条解读）
## 二、数据流变
## 三、关键逻辑节点（事务 / 锁 / 幂等 / 兜底 / 异步）
## 四、风险与疑点
## 附录：Mermaid 源码
```

## 五、注意事项

1. **不要逐行死磕**：选一条主线横向追，不钻进单个类的所有方法
2. 每个结论后给 `(类名#方法:L行号)`，方便用户跳回 IDE 核对
3. 追不下去时（如动态代理、反射调用、MQ 消费端），明确写「链在此处断开 + 原因 + 建议核实方式」，不要编造后续调用
4. 事务里包含远程调用、MQ 发送、循环写库，都是要单列的风险，不要混在正文里一笔带过
