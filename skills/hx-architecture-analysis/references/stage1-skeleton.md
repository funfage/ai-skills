# 阶段一：骨架定位与架构全景

> 阶段一加载。目标是用工具读真实文件，基于事实产出架构全景，不让用户手动粘贴配置。

## 一、读取策略

### 1. 构建文件

```bash
rg --files -g 'pom.xml' -g 'build.gradle' -g 'settings.gradle' -g 'gradle.properties'
# 无 rg 时：find . \( -name pom.xml -o -name build.gradle -o -name settings.gradle \) -not -path '*/target/*'
```

提取：

- `<parent>` / `dependencyManagement` 中的 Spring Boot / Cloud / Cloud Alibaba 版本
- `<dependencies>` 全量业务依赖（按 groupId 分类，标注作用）
- `<modules>` → 子模块名与层级（多模块项目必读）
- `<properties>` 中的版本变量（如 `java.version`、`spring-cloud.version`）

### 2. 配置文件

```bash
rg --files -g 'application*.yml' -g 'application*.properties' -g 'bootstrap*.yml' -g 'bootstrap*.properties'
rg --files -g 'logback*.xml' -g 'sentinel-*.json' -g 'nacos-*.properties'
```

逐项提取并**记录所在文件与行号**：

| 配置前缀 | 提取内容 |
|---|---|
| `spring.datasource.*` | 数据源 URL、用户名、连接池类型、是否多数据源 |
| `spring.data.redis.*` / `spring.redis.*` | Redis 用途（缓存/锁/session）。**注意**：Boot 3.x 用 `spring.data.redis.*`，2.x 用 `spring.redis.*`，按实际项目版本读，不要套用 |
| `spring.rabbitmq.*` / `spring.kafka.*` / `spring.rocketmq.*` | 消息中间件是否启用 |
| `spring.cloud.nacos.*` / `eureka.client.*` | 注册中心与配置中心 |
| `spring.cloud.sentinel.*` / `resilience4j.*` | 限流熔断 |
| `mybatis.*` / `mybatis-plus.*` / `spring.jpa.*` | ORM 选型与关键参数 |
| `xxx.*`（自定义前缀） | 业务模块线索 |
| `spring.config.import` | 配置是否来自配置中心（若来自 Nacos，仓库内配置只是「声明」） |

### 3. 启动类

```bash
rg --files -g '*Application.java' -g '*Provider*.java' -g '*Consumer*.java'
rg -n '@SpringBootApplication|@EnableFeignClients|@EnableDiscoveryClient|@EnableCaching|@EnableAsync|@EnableScheduling' -g '*.java'
```

提取组件扫描范围（`scanBasePackages`）与所有 `@EnableXxx`——后者是判断「哪些能力真的开了」的直接证据。

### 4. 多模块结构

根 pom 有 `<modules>` 时：列模块名 → 读各子模块 pom 的依赖 → 画模块依赖树（文本树 + SVG）。

## 二、四问模板

### 1. 技术栈清单

| 类别 | 组件 | 版本 | 作用 | 证据 |
|---|---|---|---|---|
| 核心框架 | Spring Boot | 3.5.16 | 应用骨架 | `pom.xml:10` |
| 持久层 | Spring Data JPA | 随 parent | ORM | `pom.xml:31` |
| 数据库 | MySQL | 8.x（驱动版本推断） | 主库 | `pom.xml:39` |

规则：**版本必须来自原文**；推断值标注「推断」并写明推断依据。

### 2. 业务模块推断

三个信号源：

- **数据源配置**：多数据源 / 动态数据源 → 多业务域
- **包路径**：`com.xxx.user`、`com.xxx.order`、`com.xxx.payment`、`com.xxx.inventory`
- **第三方服务配置**：`aliyun.oss.*`（对象存储）、`aliyun.sms.*`（短信）、`wechat.pay.*`（支付）、`tencent.im.*`（IM）

输出模块树 + 每模块职责，并指出模块间的调用方向。

### 3. 架构模式判定

| 维度 | 单体特征 | 微服务特征 |
|---|---|---|
| 注册中心 | 无 nacos/eureka 配置 | 有 `spring.cloud.nacos.discovery.*` |
| 服务调用 | 同 JVM `@Autowired` | `@FeignClient` / `RestTemplate` + `@LoadBalanced` |
| 配置中心 | 仅本地 `application.yml` | `bootstrap.yml` + Nacos Config |
| 网关 | 无 | `spring-cloud-starter-gateway` |
| 数据库 | 单库 | 每服务一库 / 分库分表 |

进一步判断：

- **分层**：`controller / service / mapper(repository)` 三包齐整 → 标准三层
- **DDD**：`domain`（聚合根、值对象）/ `application`（应用服务）/ `infrastructure` / `interfaces` 四层 → DDD
- **CQRS**：读写分离的独立模型与路径

注意例外：用 `Map` / `JSONObject` 代替 VO 的项目，不要直接判为「缺 DTO」，先看是否有统一的视图投影类（如 `Views`、`*Converter`），那是取舍不是缺陷。

### 4. 运行依赖与启动顺序

从配置反推本地拉起最小依赖：

- MySQL：由驱动版本推断兼容服务端版本（8.x 驱动 → 8.0+）
- Redis：是否必需？用于缓存 / 锁 / session
- MQ：RabbitMQ / Kafka / RocketMQ / Pulsar，是否必需
- 注册中心 / 配置中心：版本要求，是否启动时强依赖
- 其他：Elasticsearch、MinIO、Seata、Zipkin、SkyWalking、Sentinel Dashboard、Python 等外部运行时

输出启动顺序，例如：`Nacos → MySQL → Redis → MQ → 业务服务 → 网关`。

## 三、交付格式

写入 `架构全景报告.md`：

```markdown
# {项目名} 架构全景报告

> 范围：{路径} @ {commit}
> 方式：静态分析（未运行服务）

## 一、技术栈清单
## 二、业务模块推断（模块树 + 职责）
## 三、架构模式分析（类型 / 范式 / 证据）
## 四、运行依赖与启动顺序
## 五、未确认项与核实方法
```

附图：`架构全景图.svg`（分层 + 模块 + 外部依赖）。

## 四、注意事项

1. 不要凭空推断版本，凡是推断必须标注依据
2. 多模块项目优先给模块树，用户最关心「由哪些部分组成」
3. 配置来自配置中心时，明确写「仓库内为声明，运行时需核实」并给核实方式
4. 启动命令可以给（如 `docker run`），但不要臆造镜像名；不确定就写「需确认」
