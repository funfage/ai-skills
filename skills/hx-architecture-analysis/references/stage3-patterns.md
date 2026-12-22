# 阶段三：架构设计与模式提炼

> 阶段三加载。目标是用 rg 验证模式特征、读核心代码，给出有证据的设计剖析与代码评审。

## 一、前置确认

**必须问用户**：

> 想重点剖析哪个模块或哪几个类？给模块路径或类名。

范围控制：单类直接读；整包用 `rg --files -g '*.java' | rg '/{package}/'` 列出后并行读；整模块用 `rg --files {module}/src -g '*.java'`。

## 二、设计模式词典

每条模式：先 rg 命中特征，再读上下文确认，最后给类名与行号。

### 工厂

```bash
rg -n '@Bean.*Factory|FactoryBean|implements.*Factory' -g '*.java'
rg -n 'class.*Factory' -g '*.java'
```

特征：`FactoryBean<T>` 实现、`@Bean` 返回接口类型、`*Factory` 命名。

### 策略

```bash
rg -n 'Map<String,\s*\w*Strategy>|implements.*Strategy' -g '*.java'
rg -n '@Qualifier|@Conditional' -g '*.java'
```

特征：注入 `Map<String, XxxStrategy>` 由 Spring 自动装配所有实现；`@Service("pay_alipay")` 按名路由；`@ConditionalOnProperty` 动态启用。

### 责任链

```bash
rg -n 'setNext|next\.handle|next\.execute|abstract.*Handler' -g '*.java'
rg -n '@Order' -g '*.java'
```

特征：抽象 Handler + `setNext()` + 链式 `handle()`；`@Order` 控制顺序；`@Component` 自动收集。

### 代理

```bash
rg -n '@Aspect|@Pointcut|@Around|@Before' -g '*.java'
rg -n 'InvocationHandler|Proxy\.newProxyInstance|MethodInterceptor' -g '*.java'
```

### 模板方法

```bash
rg -n 'abstract class' -g '*.java'
rg -n 'templateMethod|doExecute|doHandle|protected abstract' -g '*.java'
```

### 观察者

```bash
rg -n 'ApplicationEvent|@EventListener|@TransactionalEventListener' -g '*.java'
rg -n 'publishEvent|ApplicationEventPublisher' -g '*.java'
```

### 单例

```bash
rg -n 'private static.*instance|volatile|getInstance' -g '*.java'
```

注意：Spring 的 `@Component` / `@Bean` 默认单例，不必当「设计模式亮点」重复计数。

### 装饰器 / 适配器

```bash
rg -n 'implements.*Wrapper|extends.*Decorator|Adapter' -g '*.java'
```

## 三、高可用与高性能扫描

```bash
# 缓存
rg -n '@Cacheable|@CacheEvict|@CachePut|Caffeine|RedisTemplate|StringRedisTemplate' -g '*.java'

# 缓存三防
rg -n 'BloomFilter|布隆|nullObject|空值缓存' -g '*.java'        # 穿透
rg -n 'randomTime|随机过期|互斥锁' -g '*.java'                   # 雪崩
rg -n 'setIfAbsent|SETNX|RLock|Redisson' -g '*.java'             # 击穿

# 限流降级（Hystrix 已停止维护，不要建议新用）
rg -n '@SentinelResource|RateLimiter|Semaphore|Resilience4j|@RateLimit' -g '*.java'
rg -n 'fallback|blockHandler' -g '*.java'

# 重试与超时
rg -n '@Retryable|RetryTemplate|exponentialBackOff' -g '*.java'
rg -n 'setConnectTimeout|setReadTimeout|\.timeout\(' -g '*.java'
```

## 四、必答 3 问

### 1. 设计模式识别

| 模式 | 类名 | 解决的问题 | 代码证据 | 实现质量 |
|---|---|---|---|---|
| 策略 | `PayStrategyImpl` | 多支付方式路由 | `PayService.java:42` `Map<String,PayStrategy>` | 教科书式 |

要点：给行号；解释**为什么用这个模式**；评估是标准实现还是妥协实现。

### 2. 高可用 / 高性能设计

按主题分组，每条给证据：

- 缓存层级（本地 Caffeine + 远程 Redis）、键设计、过期策略
- 缓存防护：穿透 / 雪崩 / 击穿各用了什么
- 并发控制：锁粒度、超时、失败策略
- 限流降级：Sentinel / Resilience4j / 自研，降级返回什么
- DB：读写分离、分库分表、慢 SQL 监控
- 异步：哪些走 MQ / `@Async`，线程池是否自定义

### 3. 亮点与瑕疵

**亮点**（至少 3 条）：职责单一、`Optional` 防空、Stream 替代循环、枚举替代魔法值、`@FunctionalInterface` 扩展点、异常分级。

**瑕疵**（至少 3 条，每条给改法）：

| 类型 | 常见问题 |
|---|---|
| 性能 | 事务包住过多逻辑；循环里调 Mapper（N+1）；`selectList` 全表查未分页；缓存键命中率低；本可异步的同步调用；**事务内含远程调用或 MQ 发送** |
| 规范 | Service 直接返回 Entity；DTO 与 DO 混用；`catch(Exception e){}` 吞异常；字段注入；缺关键日志 |
| 正确性 | `@Transactional` 自调用失效；`@Async` 与事务叠加；`rollbackFor` 缺失导致受检异常不回滚 |

写法建议：判为「取舍」而非「缺陷」时要说清理由（如统一用 Map 投影换取迭代速度），不要一律按规范扣分。

## 五、交付格式

写入 `设计模式与调优分析.md`：

```markdown
# {模块/类} 设计模式与调优分析

## 一、设计模式识别（表格 + 片段 + 质量评估）
## 二、高可用 / 高性能设计
### 缓存与防护
### 并发控制
### 限流降级
### DB 优化
### 异步化
## 三、亮点与瑕疵（各 ≥3，瑕疵附改法）
## 四、未识别项（明确写「未发现 XX 模式」）
```

## 六、注意事项

1. 禁止「代码不够优雅」这类空话，必须指出哪一行、什么问题、怎么改
2. 没识别到就写「未发现」，不硬凑数量
3. 只夸或只挑刺都不合格，两边都要有
4. 引用框架能力的旧写法要注意时效性（例如 Hystrix、`spring.redis.*`），按项目实际版本判断，不要照抄记忆里的配置
