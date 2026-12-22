---
name: hx-gateway-analysis
description: 分析 Spring Cloud Gateway 网关项目的整体架构与请求链路，输出过滤器链执行顺序、路由表、阻塞风险清单和可视化报告。用于接手陌生网关、梳理请求如何穿过过滤器、排查请求绕行或响应异常、规划鉴权限流灰度改造。
version: 0.1.1
schema_version: "1.0"
template_version: 0.1.1
runtime: python3
dependencies: []
---

# hx-gateway-analysis

## 何时触发

- 接手一个基于 Spring Cloud Gateway 的 API 网关，需要快速看懂它做了什么
- 要搞清一个请求从进来到转发出去，到底穿过了哪些过滤器、按什么顺序
- 排查「加了 Header 不生效」「响应体改不了」「鉴权偶发失效」「某个路由走了另一条路」
- 要加限流、鉴权、灰度、熔断，需要先算清改造影响面

**不适用**：普通 Spring MVC 业务项目的分层架构分析（用 `hx-impact-analysis` 或通用架构分析 skill）；Nginx / Kong / APISIX 等非 JVM 网关。

## 核心认知：不要套用 MVC 三层模板

网关**没有** Controller → Service → Mapper 这条链，也没有事务与业务实体。照三层模板硬套，会得到一张「Client → Gateway → 下游」的空图，毫无信息量。

网关的真实结构是**一条按 `Ordered` 排序的过滤器链**，且**进入与退出顺序相反**：

```
Reactor Netty HttpServer
  → HttpWebHandlerAdapter
  → DispatcherHandler
  → RoutePredicateHandlerMapping        # 按顺序首个匹配（first match），不是最优匹配
  → FilteringWebHandler                 # GlobalFilter ⊕ Route 上的 GatewayFilter，合并后统一排序
       ├─ 业务自定义过滤器（鉴权 / 日志 / 灰度 / 限流）
       ├─ RouteToRequestUrlFilter       # order 10000，把 lb://svc 拼成具体 URL
       ├─ ReactiveLoadBalancerClientFilter  # order 10100，选实例
       └─ NettyRoutingFilter            # order Integer.MAX_VALUE-1，真正发出请求
  → 下游服务
  ← 响应沿过滤器链**逆序**返回（NettyWriteResponseFilter order -1）
```

**因此本 skill 的核心交付物不是「调用链」，而是「过滤器顺序对照表」。** 网关 90% 的疑难问题都出自顺序：某个过滤器在 `chain.filter()` 之后写 Header，那时请求早已发出，改动自然无效。

## 开始前必做：确认网关类型

先分清是 WebFlux 版还是 MVC 版，两者的模型完全不同：

```bash
rg -n 'spring-cloud-starter-gateway|spring-cloud-gateway-mvc|spring-cloud-starter-gateway-server-webflux' -g 'pom.xml' -g 'build.gradle*'
```

| 依赖 | 模型 | 说明 |
|---|---|---|
| `spring-cloud-starter-gateway` | WebFlux + Netty | 主流，本 skill 默认场景 |
| `spring-cloud-starter-gateway-mvc` | Servlet + 阻塞 | 4.1+ 才有，过滤器是 `HandlerFilterFunction`，本 skill 的阶段二需改写 |

若命中的是 MVC 版，**先告知用户模型不同**，再按 Servlet 过滤器模型分析，不要套用 WebFlux 的 order 常量。

## 四阶段递进

按需启用，不必每次跑完。每阶段开始前先确认范围（哪个仓库、哪条路由、哪个自定义过滤器）。

| 阶段 | 主题 | 参考文件 |
|---|---|---|
| 一 | 职责盘点与路由表 | 本文档第三节 |
| 二 | 过滤器链还原 | `references/filter-chain.md` |
| 三 | 阻塞与响应式风险审查 | `references/blocking.md` |
| 四 | 鉴权/限流/灰度改造 | 本文档第六节 |
| 交付 | 报告与 SVG 规范 | `references/report.md` |

---

## 一、职责盘点与路由表

**目标**：先答「这个网关负责什么」，再碰代码细节。

### 1.1 依赖矩阵（决定网关职责边界）

```bash
rg -n 'spring-cloud-starter-gateway|loadbalancer|discovery|nacos|eureka|consul' -g 'pom.xml'
rg -n 'circuitbreaker|resilience4j|sentinel|ratelimiter|redis' -g 'pom.xml'
rg -n 'oauth2-resource-server|spring-security|jjwt|java-jwt|sa-token' -g 'pom.xml'
```

逐项判定职责是否真的启用（有依赖 ≠ 启用，必须看到 Bean 或配置）：

| 能力 | 判定证据 |
|---|---|
| 服务发现 | `spring.cloud.nacos.discovery.*` / `eureka.client.*` + `lb://` 路由 |
| 负载均衡 | `spring-cloud-starter-loadbalancer` + `lb://` 前缀 |
| 限流 | `RequestRateLimiter` 过滤器 + `KeyResolver` Bean + Redis |
| 熔断 | `CircuitBreaker` 过滤器 + `resilience4j` 配置 |
| 鉴权 | `SecurityWebFilterChain` Bean / 自定义 `GlobalFilter` 校验 token |
| 跨域 | `spring.cloud.gateway.globalcors` |
| 重试 | `Retry` 过滤器 + `retries` 参数 |
| 日志埋点 | 自定义过滤器写 traceId |
| 灰度 | 自定义过滤器按 Header/权重改写 `GATEWAY_REQUEST_URL_ATTR` |

### 1.2 路由表（最关键的静态事实）

```bash
rg --files -g 'application*.yml' -g 'application*.yaml' -g 'bootstrap*.yml'
rg -n '^\s{2,}(routes|- id:|uri:|predicates:|filters:)' -g '*.yml'
```

抽取每条路由的：`id` / `uri`（`lb://` 还是具体地址）/ `predicates` / `filters`。

**若配置在 Nacos 等配置中心**：以仓库里的 yml 为准只能算「声明」，必须提示用户以运行时为准：

```bash
curl -s localhost:8080/actuator/gateway/routes | python3 -m json.tool
```

`actuator/gateway` 端点会返回**合并后的真实路由**（含配置中心下发部分），这是接手时最快、最可靠的路由取证方式。若端点未开放，明确说明这一限制，不要假装已确认。

### 1.3 自定义扩展清单

```bash
rg -n 'implements (GlobalFilter|GatewayFilter|GatewayFilterFactory|Ordered)' -g '*.java'
rg -n 'extends AbstractGatewayFilterFactory|extends AbstractNameValueGatewayFilterFactory' -g '*.java'
rg -n 'getOrder\s*\(' -g '*.java'
```

每个自定义过滤器记录：类名、类型（Global/Route/Factory）、order 值来源（常量/配置/硬编码）、pre 行为、post 行为。

### 阶段一必答 4 问

1. **职责清单**：只做转发，还是同时承担鉴权、限流、熔断、灰度、日志？（每条给配置或 Bean 证据）
2. **路由清单**：多少条路由、分别指向哪些下游、谓词靠什么匹配（Path/Header/Host/权重）
3. **扩展清单**：有哪些自定义过滤器、各自 order 与职责
4. **运行依赖**：注册中心、配置中心、Redis（限流用）、下游服务；本地拉起最少需要什么

---

## 二、过滤器链还原

详见 `references/filter-chain.md`。核心产出是三张表：

1. **执行顺序表**：全部过滤器按 order 升序排列，标注「进入时做什么 / 退出时做什么」
2. **关键 order 常量表**：框架内置过滤器的 order，用于判断自定义过滤器插在哪一段
3. **异常路径表**：鉴权失败、下游超时、熔断打开时分别由哪个过滤器响应、返回什么结构

方法要点：

```bash
rg -n 'getOrder|Ordered\.|HIGHEST_PRECEDENCE|LOWEST_PRECEDENCE' -g '*.java'
rg -n 'chain\.filter\(' -g '*.java'          # 每个调用点后是否还有逻辑，决定 post 行为
```

**判断 post 行为的唯一可靠方法**：看 `chain.filter(exchange)` 之后有没有代码。有则是 post 逻辑（响应回来才执行），没有则纯 pre。

---

## 三、阻塞与响应式风险审查

详见 `references/blocking.md`。这是网关生产事故的第一来源，必查：

```bash
rg -n '\.block\(|\.blockFirst\(|\.blockLast\(' -g '*.java'
rg -n 'Thread\.sleep|CountDownLatch|synchronized' -g '*.java'
rg -n 'DriverManager|JdbcTemplate|@Transactional|RestTemplate|HttpURLConnection|OkHttp' -g '*.java'
rg -n 'Files\.(readAllBytes|write|readString)' -g '*.java'
rg -n 'subscribe\(\)' -g '*.java'             # 手动订阅，易丢错误处理
```

命中即列为风险，标注「在哪个过滤器、什么条件下触发」。

**必做一步**：过滤器里出现 `xxxService.xxx()` 这类封装调用时，必须追进实现确认底层是响应式还是阻塞 API。网关模块内扫出「无命中」不等于没有阻塞——RuoYi-Cloud 的 `AuthFilter` 就是在公共模块的 `RedisService` 里阻塞的。

---

## 四、安全与边界审查

```bash
rg -n 'globalcors|allowedOrigin|allowedMethods' -g '*.yml'
rg -n 'addAllowedOriginPattern|setAllowedOrigin|CorsWebFilter' -g '*.java'
rg -n 'skip|permitAll|whiteList|whitelist|excludePath' -g '*.java' -g '*.yml'
rg -n 'Authorization|X-Token|token' -g '*.java' | head -40
```

重点确认三件事：**白名单路径是否能绕过鉴权**、**下游是否信任网关透传的身份头**（若下游不再校验，网关就是唯一防线）、**错误响应是否泄露内部信息**（目标地址、堆栈、下游原始报文）。

---

## 五、交付报告

模板与 SVG 规范见 `references/report.md`。强制要求：

- 每个结论附 `文件名:L行号`
- 过滤器顺序必须给出「进入顺序 vs 退出顺序」双列，不能只给一个列表
- 可视化全部用手写内嵌 SVG，**禁止引用任何 CDN**（内网打不开）

---

## 六、改造方案（阶段四）

典型目标与必查前置：

| 改造目标 | 前置必须确认 | 常见坑 |
|---|---|---|
| 加限流 | 是否有 Redis、`KeyResolver` 维度（IP/用户/路由） | 限流键选错导致误杀；Redis 不可用时是否降级放行 |
| 加鉴权 | 白名单范围、下游是否已校验 | 在 post 阶段校验 token 无效；`chain.filter()` 分支未 `return` 导致重复响应 |
| 加灰度 | 路由是否能按 Header/权重分流 | 改写 `GATEWAY_REQUEST_URL_ATTR` 后未被 `RouteToRequestUrlFilter` 覆盖 |
| 加熔断 | 超时与重试策略叠加 | 熔断 + 重试放大下游压力 |
| 路由动态化 | 配置中心集成方式 | 刷新生效时机、旧路由残留 |

**版本差异必查**（避免写出过时代码）：

- Spring Boot 3.x：Redis 前缀是 `spring.data.redis.*`，不是 `spring.redis.*`
- Gateway 4.x：属性前缀 `spring.cloud.gateway.*`（2.x 时代的部分 `spring.cloud.gateway.routes` 写法已调整）
- Hystrix 已停止维护，新项目用 Resilience4j 或 Sentinel

---

## 证据与输出纪律

1. 所有结论必须能指回 `文件名:L行号`，禁止「这个网关用了责任链模式」这类无证据表述
2. 无法确认的项写成「未确认 + 为什么无法确认」，不要猜
3. 运行时事实（QPS、超时分布、真实路由）与静态事实分开标注，静态分析不得冒充运行时结论
4. 每阶段结束先给结论摘要，再给证据，最后给原始命令输出（附录）
