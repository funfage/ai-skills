# 过滤器链还原法

> 本文件供阶段二加载。目标是产出可核对、可复现的过滤器顺序，而不是画一张示意图。

## 一、合并机制（必须先理解，否则顺序永远对不上）

`FilteringWebHandler` 收到 `Route` 后做两件事：

1. 取 route 上声明的 `GatewayFilter` 列表
2. 取容器里所有 `GlobalFilter` Bean
3. 把两类合并成同一个链，**统一按 `Ordered` 排序**（GlobalFilter 被 `GlobalFilterAdapter` 包装后参与排序）

由此得出三条判读规则：

- **order 数值越小越早进入**，post 阶段按相反顺序回溯
- 若 route 上的 GatewayFilter 由 `*GatewayFilterFactory` 产生，其 order 通常是 `Ordered.LOWEST_PRECEDENCE`（即排在自定义 GlobalFilter 之后），除非工厂内部显式实现 `Ordered`
- 两个过滤器 order 相同 → 相对顺序**不保证稳定**（取决于 Bean 注册顺序），属于隐患，必须指出

## 二、框架内置过滤器 order 常量

用于判断「我的过滤器插在整条链的哪一段」。以 Spring Cloud Gateway 4.x 为准，分析时以项目实际 jar 中的值为准。

| 过滤器 | order | 作用 |
|---|---|---|
| `RemoveCachedBodyFilter` | `HIGHEST_PRECEDENCE` | 释放缓存的请求体 |
| `AdaptCachedBodyGlobalFilter` | `HIGHEST_PRECEDENCE + 1000` | 填充缓存请求体 |
| `NettyWriteResponseFilter` | `-1` | 把下游响应写回客户端（post 阶段的关键节点） |
| `ForwardPathFilter` | `0` | 处理 forward 路由 |
| `GatewayMetricsFilter` | `0` | 指标埋点 |
| `RouteToRequestUrlFilter` | `10000` | 把 `lb://svc/path` 拼成 `http://ip:port/path` |
| `ReactiveLoadBalancerClientFilter` | `10100` | 选择实例并改写 URL |
| `WebClientHttpRoutingFilter` | `Integer.MAX_VALUE` | 使用 WebClient 转发 |
| `NettyRoutingFilter` | `Integer.MAX_VALUE - 1` | Netty 转发（默认） |
| `WebClientWriteResponseFilter` | `-1` | 与 Netty 版对应的响应写回 |

**判读要点**：自定义过滤器若 order 落在 `-1 ~ 10000` 之间，它的 post 逻辑会在「下游已响应、但写回客户端之前」执行——这是修改响应 Header 的**唯一有效区间**。

## 三、必须产出的三张表

### 表 1：执行顺序表（核心交付物）

| # | 过滤器 | 来源 | order | 进入时（pre） | 退出时（post） | 证据 |
|---|---|---|---|---|---|---|
| 1 | `AuthGlobalFilter` | 自定义 Global | -100 | 校验 token，失败直接 401 | 无 | `AuthGlobalFilter.java:38` |
| 2 | `TraceIdFilter` | 自定义 Global | 0 | 生成 traceId 写入请求头 | 回写响应头 | `TraceIdFilter.java:26-41` |
| 3 | `RouteToRequestUrlFilter` | 框架 | 10000 | 拼接目标 URL | — | — |
| 4 | `ReactiveLoadBalancerClientFilter` | 框架 | 10100 | 选实例 | — | — |
| 5 | `NettyRoutingFilter` | 框架 | MAX-1 | 发出请求 | — | — |
| 6 | `NettyWriteResponseFilter` | 框架 | -1 | — | 写回响应 | — |

排序后**务必再列一列「退出顺序」**，通常就是上表的倒序（只对 post 阶段真正有代码的过滤器有意义）。

### 表 2：pre / post 判定表

| 过滤器 | `chain.filter()` 位置 | 之后是否有代码 | 判定 |
|---|---|---|---|
| `AuthGlobalFilter` | 方法末尾 `return chain.filter(...)` | 否 | 纯 pre |
| `TraceIdFilter` | 中间 `return chain.filter(ex).then(...)` | 是 | 有 post（用 then 串联） |

判定方法只有一条：**看 `chain.filter(exchange)` 之后还有没有逻辑**。

```bash
rg -n -A3 'chain\.filter\(' -g '*.java'
```

### 表 3：异常与短路路径表

| 场景 | 由谁响应 | 状态码 | 响应体结构 | 证据 |
|---|---|---|---|---|
| 鉴权失败 | `AuthGlobalFilter` 直接 `setComplete` | 401 | 自定义 JSON | `AuthGlobalFilter.java:52-58` |
| 下游超时 | Netty 客户端超时 → 异常传播 | 504 | 框架默认 | `application.yml:xx` |
| 限流拒绝 | `RequestRateLimiter` | 429 | 空体 | — |
| 熔断打开 | `CircuitBreaker` + fallback | 503 | fallback 定义 | — |

短路的正确写法是 `exchange.getResponse().setComplete()` 并 `return`，**不能既写响应又继续 `chain.filter()`**（会导致 `Response already committed`）。

## 四、五个高频错误模式（命中即为问题）

| 模式 | 现象 | 判据 |
|---|---|---|
| **post 阶段改请求头** | 加 Header 不生效 | 修改 `request.getHeaders()` 的代码位于 `chain.filter()` 之后 |
| **响应体改不了** | 只能改 Header，body 原样返回 | 未使用 `ServerHttpResponseDecorator` + 缓存 body |
| **重复写响应** | `Response already committed` / 客户端收到半截响应 | 一个分支写响应后仍继续 `chain.filter()` |
| **order 相同** | 上线后顺序漂移，鉴权时有时无 | 两个自定义过滤器 order 相等 |
| **路由顺序敏感** | 请求走了不该走的路由 | `RoutePredicateHandlerMapping` 是 first match，宽泛谓词排在前面会截胡 |

第五条要专门核对：查看路由声明顺序，确认宽泛谓词（如 `Path=/api/**`）没有排在精确谓词（`Path=/api/order/**`）之前。

## 五、证据采集命令

```bash
# 自定义过滤器与顺序
rg -n 'implements (GlobalFilter|GatewayFilter|Ordered)' -g '*.java'
rg -n -B2 -A6 'getOrder\s*\(' -g '*.java'

# 工厂类过滤器（route 里按名字引用）
rg -n 'extends Abstract\w*GatewayFilterFactory|name\(\)' -g '*.java'

# pre/post 边界
rg -n -A4 'chain\.filter\(' -g '*.java'

# 路由与谓词
rg -n -A6 'routes:' -g '*.yml'
rg -n 'Path=|Header=|Host=|Weight=|Method=' -g '*.yml'
```

## 六、输出时的表述约束

1. order 值必须写出**来源**（常量名 / 配置文件键 / 硬编码数字），不能只写数字
2. 内置过滤器的 order 以框架版本为准，若项目版本较旧，注明「按 4.x 常量，需按实际版本核对」
3. 无法从代码确认的运行时行为（如网关实际生效的路由），标注为「未确认」，并给出 `actuator/gateway/routes` 的核实方法
4. 顺序表必须能回答一个问题：**某个 Header 在哪个阶段被写入，能否被下游看到**
