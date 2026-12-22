# 阶段四：假设性重构与实战演练

> 阶段四加载。目标是给出可落地、可回滚的改造方案，包含影响面、避坑与步骤清单。

## 一、前置确认

**必须问用户**：

> 改造目标是什么？常见类型：缓存替换（本地 → Redis）、框架引入（分布式事务 / 分库分表）、架构演进（单体拆微服务）、协议替换（HTTP → RPC）、数据源切换（单库 → 读写分离）。请给目标，并指出现有代码位置。

## 二、影响面分析

### 1. 读现状

记录：接口签名、实现类（是否多实现）、相关配置项、调用方清单。

### 2. 扫全部引用点

```bash
rg -n '@Autowired.*OldService|@Resource.*OldService' -g '*.java'
rg -n 'private final.*OldService|OldService\s+\w+;' -g '*.java'
rg -n 'oldService\.\w+\(' -g '*.java'
```

每个引用点记录：所在类、方法、调用方式，用于评估波及范围。

### 3. Bean 注册与生命周期

```bash
rg -n '@Bean|@Component|@Service|@Configuration|@Import|@ImportResource' -g '*.java'
rg -n '@PostConstruct|@PreDestroy|DisposableBean|InitializingBean|SmartInitializingSingleton' -g '*.java'
rg -n '@ConfigurationProperties|@Value' -g '*.java'
rg -n 'spring.profiles.active' -g '*.yml'
```

## 三、必答 3 问

### 1. 改造方案

给「改造前 vs 改造后」对比（SVG 左右两栏）+ 类与配置清单：

| 类型 | 操作 | 名称 | 说明 |
|---|---|---|---|
| 新增 | 类 | `RedisConfig` | 连接、序列化、Key 前缀 |
| 新增 | 类 | `RedisCacheServiceImpl` | 实现原接口 |
| 修改 | yml | `application.yml` | 增加 Redis 配置 |
| 保留 | 类 | `LocalCacheServiceImpl` | 加 `@Profile("local")` 而非删除 |

原则：**接口不变则调用方零改动**，这是把风险降到最低的关键。

### 2. 避坑指南

#### Spring 容器

- **循环依赖**：Boot 2.6+ 默认禁止，需 `@Lazy` / setter 注入 / 事件解耦
- **Bean 重名**：`@Service("cacheService")` 冲突，用不同名或 `@Primary`
- **`@Conditional` 评估时机**：条件在 `@Configuration` 解析时评估，注意 `matchIfMissing`
- **配置优先级**：命令行参数 > 环境变量 > `application-{profile}.yml` > `application.yml` > 默认值；排查用 `actuator/env`

#### `@Transactional` 五种失效

| 场景 | 原因 | 解法 |
|---|---|---|
| 同类自调用 | 未走代理 | 拆类或注入自身代理 |
| `private` / `final` 方法 | CGLIB 无法代理 | 改 `public` |
| 异常被 catch 吞掉 | 代理感知不到 | 重新抛出或 `TransactionAspectSupport` 标记回滚 |
| 抛受检异常 | 默认只回滚 `RuntimeException` | `rollbackFor = Exception.class` |
| `@Async` + `@Transactional` | 异步线程无事务上下文 | 事务放到异步方法内部 |

#### `@Async`

- 默认 `SimpleAsyncTaskExecutor` 每次新建线程，高并发 OOM → 自定义 `ThreadPoolTaskExecutor` 并 `@Bean("taskExecutor")`
- 跨线程丢失 `ThreadLocal` / `RequestContextHolder` / Security 上下文 → 用 `TaskDecorator` 复制

#### 序列化兼容

- Redis 默认 `JdkSerializationRedisSerializer` 需实现 `Serializable`，跨语言不友好 → `GenericJackson2JsonRedisSerializer`
- 字段增删导致旧缓存反序列化失败 → 版本号字段、或灰度期换 Key 前缀

#### 配置与版本时效

- Boot 3.x：Redis 前缀是 `spring.data.redis.*`，不是 `spring.redis.*`
- Hystrix 已停止维护，熔断用 Resilience4j 或 Sentinel
- 给出配置片段前，先确认项目实际的 Boot / Cloud 版本

#### 数据迁移

- 本地缓存迁 Redis：是否预热、是否双写过渡
- 单体拆微服务：用 Strangulate（绞杀者）渐进替换，不要一刀切

### 3. 步骤清单

文件级最小步骤，每步给路径 + 操作 + 验证方式，且**每步可独立提交**：

```
1. 开分支：git checkout -b feature/xxx
2. 新增配置类：src/main/java/com/xxx/config/RedisConfig.java
3. 新增实现类：src/main/java/com/xxx/service/impl/RedisCacheServiceImpl.java（@Primary）
4. 修改配置：application.yml 增加 spring.data.redis.*
5. 旧实现降级：LocalCacheServiceImpl 加 @Profile("local")
6. 启动验证：起 Redis → 起应用 → 调接口 → redis-cli 查 Key 结构
7. 补测试：覆盖命中 / 未命中 / 过期 / 淘汰
```

## 四、交付格式

写入 `重构方案.md`：

```markdown
# {改造目标} 重构方案

> 改造目标：{一句话}　影响模块：{列表}　风险等级：低 / 中 / 高

## 一、改造方案（含对比图 SVG 与类清单）
## 二、避坑指南（按场景）
## 三、步骤清单（路径 + 操作 + 验证）
## 四、回滚方案
## 五、未确认项
```

风险分级：**低** = 接口不变仅换实现；**中** = 接口扩展、部分调用方需改；**高** = 破坏性变更或架构级重构。

## 五、注意事项

1. **本阶段只出方案，不改代码**。需要实际改动时另起确认
2. 波及范围必须扫全，改一个 Bean 可能影响 N 个调用方
3. 回滚方案必备：保留旧实现加 `@Profile`、或 feature 分支失败即弃
4. 每条建议都要能在 IDE 里落地：具体路径、类名、关键代码片段
