---
name: hx-architecture-analysis
description: 分析 Java/Spring 项目的整体架构、业务链路与设计模式，输出带文件行号证据的架构报告、链路时序图与改造方案。用于接手陌生项目、梳理下单/登录/鉴权链路、提炼设计模式、二次开发前评估影响面。不适用于网关过滤器链（用 hx-gateway-analysis）与仅剩 jar 的场景（用 hx-java-decompile）。
version: 0.1.0
schema_version: "1.0"
template_version: 0.1.0
runtime: python3
dependencies: []
---

# hx-architecture-analysis

四阶段递进法：把「看懂一个 Java 项目」拆成骨架定位 → 链路还原 → 模式提炼 → 假设重构，每阶段产出带证据的报告。

## 何时触发

- 接手陌生的 Java / Spring 项目，需要快速掌握整体架构
- 要梳理某条业务主线（下单、登录、鉴权、支付回调）的代码流转
- 想学项目里的设计模式与高可用实践
- 二次开发或技术替换前，需要评估影响面

## 何时不要用

| 场景 | 改用 |
|---|---|
| Spring Cloud Gateway / 网关的请求链路 | `hx-gateway-analysis`（过滤器链模型，不是三层模型） |
| 只有 jar 没有源码 | `hx-java-decompile`（反编译后再回到本 skill） |
| 只看一次改动的影响范围 | `hx-impact-analysis` |

## 内网运行约束（硬性）

1. **全程不联网**：不下载文档、不调外部 API、不访问 npm / CDN
2. **可视化只用手写内嵌 SVG**：禁止引用 jsDelivr、unpkg、cdnjs、BootCDN 等外部资源；不依赖 `mmdc` 或 `npx @mermaid-js/mermaid-cli`。详细规范见 `references/visualization.md`
3. **检索命令双备份**：优先 `rg`，若内网无 ripgrep 用注释里的 `grep -rn` 等价命令
4. **不执行构建**：本 skill 只读代码，不跑 `mvn` / `gradle` / 测试。需要编译产物时说明原因，由用户决定

## 四阶段

按需启用，不必每次跑完。**每阶段开始前先确认范围**（哪个目录、哪条链路、哪个模块），避免一次性吞掉整个代码库。

| 阶段 | 主题 | 参考文件 |
|---|---|---|
| 一 | 骨架定位与架构全景 | `references/stage1-skeleton.md` |
| 二 | 关键数据流与时序还原 | `references/stage2-dataflow.md` |
| 三 | 架构设计与模式提炼 | `references/stage3-patterns.md` |
| 四 | 假设性重构与实战演练 | `references/stage4-refactor.md` |
| 交付 | 报告结构与 SVG 规范 | `references/visualization.md` |

进入路径判断：

- 首次接触 → 阶段一
- 已有架构认知、要看具体链路 → 直接阶段二
- 想学设计精髓 → 阶段三
- 要动手改 → 阶段四

---

## 阶段一：骨架定位与架构全景

**目标**：先答「这个项目由什么组成」，不要一上来钻细节。

**主动动作**（不要等用户粘贴）：

```bash
rg --files -g 'pom.xml' -g 'build.gradle' -g 'settings.gradle' -g 'gradle.properties'
# 无 rg：
# find . -name pom.xml -o -name build.gradle

rg --files -g 'application*.yml' -g 'application*.properties' -g 'bootstrap*.yml'
rg --files -g '*Application.java'
rg -n '<modules>' -A10 pom.xml          # 多模块树
```

并行读构建文件、配置文件、启动类，提取：框架版本、业务依赖、数据源、中间件、注册/配置中心、`@EnableXxx` 与组件扫描范围。

**必答 4 问**（写入报告）：

1. 技术栈清单（分类 + 版本 + 作用，版本必须来自 pom 原文）
2. 业务模块推断（依据数据源、包路径、第三方 Service 配置）
3. 架构模式（单体 / 微服务 / 模块化单体；分层 / DDD / CQRS，给出结论 + 证据）
4. 运行依赖与启动顺序（本地拉起最少需要什么）

**产出**：`架构全景报告.md` + 架构图 SVG

---

## 阶段二：关键数据流与时序还原

**前置确认**：问用户「想分析哪条业务主线」。**一次只做一条**，不要把整个项目塞进上下文。

**主动动作**：

```bash
# 1. 入口
rg -n '@RestController|@Controller' -g '*Controller.java'
rg -n '@RequestMapping.*(order|login|pay)' -g '*Controller.java'

# 2. 沿链追（Controller → Service → Mapper/Cache/MQ）
rg -n 'orderService\.|OrderService' -g '*Controller.java'
rg -n 'orderMapper\.|baseMapper\.|redisTemplate\.|rabbitTemplate\.|kafkaTemplate\.' -g '*ServiceImpl.java'

# 3. 扫链路关键注解
rg -n '@Transactional' -g '*.java'
rg -n '@Cacheable|@CacheEvict|@CachePut' -g '*.java'
rg -n '@Async|@Scheduled' -g '*.java'
rg -n '@RabbitListener|@KafkaListener|@RocketMQMessageListener' -g '*.java'
rg -n 'RLock|Redisson|SETNX|setIfAbsent|@Lock4j' -g '*.java'
rg -n '@Retryable|RetryTemplate' -g '*.java'
```

链路上的 Controller / ServiceImpl / Mapper / DTO / Entity **并行读**，不要串行。

**必答 3 问**：

1. **链路时序图**：Client → Controller → Service → Cache → DB → MQ，标出事务边界、锁、幂等、异步。图用 SVG，Mermaid 源码只作附录
2. **数据流变**：入参 DTO 如何校验、转换、落库为 DO/Entity，再如何裁剪为 VO
3. **关键逻辑节点**：事务传播与回滚、锁粒度与失败策略、幂等方案、异常兜底

**产出**：`链路时序分析.md` + 时序图 SVG

---

## 阶段三：架构设计与模式提炼

**前置确认**：问用户「重点剖析哪个模块或哪几个类」。

用 `rg` 验证模式特征（完整词典见 `references/stage3-patterns.md`），再读代码确认：

```bash
rg -n 'Map<String,.*Strategy>|implements.*Strategy' -g '*.java'      # 策略
rg -n 'ApplicationEvent|@EventListener|@TransactionalEventListener'  # 观察者
rg -n '@Aspect|@Around|InvocationHandler|Proxy\.newProxyInstance'    # 代理
rg -n 'abstract class|templateMethod|doExecute' -g '*.java'          # 模板方法
rg -n '@Bean.*Factory|FactoryBean|class.*Factory' -g '*.java'        # 工厂
rg -n 'next\.|@Order|implements.*Handler' -g '*.java'                # 责任链
rg -n 'Caffeine|BloomFilter|RateLimiter|@SentinelResource'           # 高可用
```

**必答 3 问**：

1. 设计模式识别：类名 + 代码片段 + 解决什么耦合。**识别不到就写「未发现」**，不要硬编
2. 高可用/高性能设计：缓存三防（穿透/雪崩/击穿）、锁竞争、DB 压力、限流降级、异步化
3. 亮点与瑕疵：各至少 3 条，瑕疵要给具体改法（改哪一行、怎么改）

**产出**：`设计模式与调优分析.md`

---

## 阶段四：假设性重构与实战演练

**前置确认**：问用户「改造目标是什么」（缓存换 Redis、单体拆微服务、引入分布式事务、数据源切换等）。

**主动动作**：

```bash
# 影响面：被改造对象的全部引用点
rg -n '@Autowired.*OldService|@Resource.*OldService' -g '*.java'
rg -n 'private final.*OldService|OldService\s+\w+;' -g '*.java'
rg -n 'oldService\.\w+\(' -g '*.java'

# Bean 注册与生命周期
rg -n '@Bean|@Component|@Configuration|@Import' -g '*.java'
rg -n '@PostConstruct|@PreDestroy|DisposableBean|InitializingBean' -g '*.java'
rg -n '@ConfigurationProperties|@Value' -g '*.java'
```

**必答 3 问**：

1. 改造方案：改/增哪些接口、类、配置，给「改造前 vs 改造后」对比图（SVG）与类清单表
2. 避坑指南：循环依赖、Bean 重名、`@Conditional` 失效、配置优先级、`@Transactional` 自调用失效、`@Async` 线程池耗尽、序列化兼容
3. 步骤清单：文件级最小步骤，每步给路径 + 验证方式；附回滚方案

**只出方案，不改代码**。需要实际改动时先与用户确认。

---

## 证据与输出纪律

1. 每个结论附 `文件:L行号`；禁止「这个项目采用了策略模式」这类无证据表述
2. 版本号、配置值必须来自文件原文，不得按印象填写
3. 识别不到的模式、说不清的结构，写「未发现 / 未确认 + 原因」
4. 静态分析结论与运行时结论分开标注，不把推断说成事实
5. 交付物写入用户指定目录（未指定时默认 `<项目>/docs/analysis/`），文件名见各阶段

## 交付前自检

- [ ] 每阶段引用的模板文件已实际加载
- [ ] 所有版本号与配置值能指回原文
- [ ] 图是手写 SVG，无任何外部链接，离线可打开
- [ ] 每条瑕疵都有具体改法
- [ ] 未确认项已单列并给出核实方式
