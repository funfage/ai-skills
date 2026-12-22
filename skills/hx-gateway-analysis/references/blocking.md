# 阻塞与响应式风险审查

> 本文件供阶段三加载。网关是「一个线程扛上千并发」的模型，任何阻塞调用都是全局性风险，优先级高于架构美观问题。

## 一、先讲清为什么这是第一优先级

Reactor Netty 默认 EventLoop 线程数 = CPU 核数 × 2（常见 8 核机器上是 16 个线程）。一个请求在 EventLoop 上阻塞 3 秒，意味着**该线程上排队的其它请求全部被拖住**，而不是只慢一个请求。

对比：MVC 项目里一个线程阻塞只影响那一个请求，Tomcat 会用更多线程兜住。**同一种写法，在 MVC 里是性能问题，在网关里是可用性问题。**

因此审查顺序固定为：先阻塞，后逻辑。

## 二、阻塞源清单（逐条 rg 命中即列风险）

```bash
# 1. 显式阻塞
rg -n '\.block\(|\.blockFirst\(|\.blockLast\(' -g '*.java'

# 2. 线程睡眠 / 等待
rg -n 'Thread\.sleep|TimeUnit\.\w+\.sleep|CountDownLatch|\.await\(' -g '*.java'

# 3. 同步数据库访问
rg -n 'DriverManager|JdbcTemplate|@Transactional|EntityManager|SqlSession' -g '*.java'

# 4. 同步 HTTP 调用
rg -n 'RestTemplate|HttpURLConnection|OkHttpClient|HttpClients\.' -g '*.java'

# 5. 同步文件 IO
rg -n 'Files\.(readAllBytes|readString|write|copy)|new FileInputStream|FileUtils' -g '*.java'

# 6. 锁与同步块
rg -n 'synchronized|ReentrantLock|\.lock\(\)' -g '*.java'

# 7. Redis 客户端是否阻塞式
rg -n 'Jedis|LettuceConnectionFactory|RedisTemplate' -g '*.java'
```

判读规则：

| 命中 | 严重度 | 说明 |
|---|---|---|
| `block()` / `blockFirst()` | **高** | 在 EventLoop 上直接死锁风险，网关里几乎总是错误写法 |
| JDBC / `@Transactional` | **高** | 网关不该查业务库；确实需要则必须切 `boundedElastic` |
| `RestTemplate` / `HttpURLConnection` | **高** | 同步 HTTP，应改 `WebClient` 或 `HttpClient` |
| `Thread.sleep` / `CountDownLatch.await` | **高** | 重试退避、限流等待的常见误写 |
| `synchronized` 包住远程调用 | **中高** | 锁粒度覆盖 IO，串行化整条链路 |
| 同步文件 IO | **中** | 大文件场景会明显拖慢 |
| Jedis（非 Lettuce） | **中** | 连接池阻塞式，高并发下争用 |

### 跨模块追一跳（必做，否则会漏判）

上面的扫描只覆盖**当前模块内的字面命中**。网关高频依赖公共模块封装的工具类，真实阻塞点常常藏在这些封装里。**在网关模块内扫出「无命中」不等于没有阻塞。**

规则：过滤器里出现对服务类/工具类的调用时，必须追进该方法的实现再看一层，直到确认底层是响应式还是阻塞 API。

```bash
# 1. 先找过滤器里调了哪些封装
rg -n '\w*(Service|Client|Helper|Utils|Template)\.\w+\(' -g '*.java'

# 2. 按类名去全仓库定位实现（多模块时不要只看网关模块）
rg -n 'class (Redis|Auth|Token|Cache)Service' --glob '!**/test/**'
rg -n 'RedisTemplate|ReactiveRedisTemplate|JdbcTemplate|RestTemplate|HttpClient' -g '*.java'

# 3. 确认依赖的 starter 是不是阻塞式
rg -n 'spring-boot-starter-data-redis|spring-boot-starter-data-redis-reactive' -g 'pom.xml'
```

常见「伪异步」封装（看着像普通方法调用，实际阻塞）：

| 过滤器里的写法 | 追进去常见实现 | 判定 |
|---|---|---|
| `redisService.hasKey(k)` | `RedisTemplate` / `Jedis` | **阻塞**，改 `ReactiveRedisTemplate` |
| `tokenService.check(t)` | `RestTemplate` 远程校验 | **阻塞**，改 `WebClient` |
| `userService.findById(id)` | `JdbcTemplate` / MyBatis | **阻塞**，且网关通常不该查库 |
| `cache.get(k)` | Caffeine | 非阻塞（内存），可用 |

**实证（RuoYi-Cloud）**：`AuthFilter.java:59` 调用 `redisService.hasKey(...)`，在 `ruoyi-gateway` 模块内跑第 2 节的 7 条扫描全部无命中；追进 `ruoyi-common-redis` 才看到 `RedisService.java:27` 是 `RedisTemplate`。若只扫网关模块，会得出「本网关无阻塞」的错误结论。

**输出要求**：报告中每条阻塞结论必须写明「追了几跳、在哪一层确认」，例如「AuthFilter → RedisService → RedisTemplate（2 跳）」。只写「疑似阻塞」不算完成分析。

## 三、响应式语义陷阱（比阻塞更隐蔽）

| 陷阱 | 现象 | 判据 |
|---|---|---|
| **冷流未订阅** | 代码写了但从未执行 | 构造了 `Mono`/`Flux` 却没有返回给链、也没 `subscribe` |
| **火后不管的 `subscribe()`** | 副作用偶发丢失、异常被吞 | `doOnNext`/`subscribe` 未挂到主链，脱离请求生命周期 |
| **漏 `.then()`** | post 逻辑被跳过 | `chain.filter()` 返回后另起语句而非 `.then(...)` |
| **`map` 里做副作用** | 无订阅时副作用不执行 | 用 `map` 改外部状态 |
| **`onErrorResume` 缺失** | 下游异常直接 500，无统一错误体 | 自定义过滤器链没有错误兜底 |
| **错误处理器用错类型** | `@ControllerAdvice` 不生效 | WebFlux 需 `ErrorWebExceptionHandler` |
| **Reactor Context 丢失** | MDC/traceId 在异步段变空 | 用 `ThreadLocal` 传递而非 `contextWrite` |
| **`flatMap` 并发度失控** | 下游被打满 | 未设置 `concurrency` 参数 |
| **响应体未 flush** | 客户端挂住直到超时 | 写 body 后未 `setComplete()` / 未 `writeWith` 完成 |

## 四、修复模式（给建议时用，不要只说「别阻塞」）

```java
// 必须调用阻塞 API 时，切到弹性线程池，而不是留在 EventLoop
return Mono.fromCallable(() -> legacyBlockingCall(exchange))
           .subscribeOn(Schedulers.boundedElastic())
           .flatMap(result -> chain.filter(exchange));

// post 逻辑必须用 then 串联，否则不会随响应回来执行
return chain.filter(exchange).then(Mono.fromRunnable(() -> {
    // 响应已写回，此处只能做收尾，不能再改 body
}));
```

**注意**：`boundedElastic` 是「减少伤害」不是「没问题」——它只有有限线程，大量阻塞调用仍会打满队列。真实建议应是「去掉阻塞」，而不是「换个线程池」。

## 五、审查产出表

| # | 位置 | 类型 | 触发条件 | 影响面 | 严重度 | 建议 |
|---|---|---|---|---|---|---|
| 1 | `AuthFilter.java:64` | `block()` | 每次鉴权 | 全部路由 | 高 | 改 `WebClient` 异步校验 |
| 2 | `GrayFilter.java:88` | `Thread.sleep` | 灰度重试 | 灰度流量 | 中高 | 改为非阻塞 `delayElement` |

严重度只按「是否在 EventLoop 上、是否覆盖全部请求」两维判定，不按代码行数。

## 六、与容量规划的关系

静态分析能给出的结论边界：

- **能给**：阻塞点位置、阻塞必然发生与否、影响哪些路由
- **不能给**：具体 QPS 阈值、超时分布、真实线程饱和度

后者需要压测与指标（`gateway.requests`、`http.server.requests` 的 P99、EventLoop pending tasks）。报告中必须把这两类结论分开写，不要把静态推断说成运行时事实。
