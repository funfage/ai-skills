# Changelog

## 1.3.0

- 规则引擎升级为结构化代码模式识别：
  - 支持多行方法签名、多行注解、参数类型、返回类型、局部变量类型、`extends`/`implements`；
  - 新增 `return_type_pattern`、`param_type_pattern`、`variable_type_pattern`、`class_extends_pattern`、`class_implements_pattern`；
  - 新增 `multiline`/`dotall`，支持跨行调用链和顺序模式，命中定位到起始行；
  - `min_occurrences` 按实际匹配次数统计，同一行多次写操作也会计入；
- `MS-011` 改为跨行顺序匹配，避免 `expire` 出现在加锁之前时误报；
- 新增多行签名、跨行匹配、参数类型、返回类型、接口实现关系测试。

## 1.2.2

- 用两个金融开源仓库做案例校准：banking-microservices（130 个 Java 文件）、e-wallet（65 个）；
- 转账提交端到端评审从 4 条降到 2 条，保留的 2 条均为跨服务双写缺少事务/补偿；
- 方法声明行不再作为业务写操作证据；
- `BA-002` 限定转账、记账、结算等方法，并排除 Controller；
- `BA-001` 排除 Optional 分支中的互斥写入；
- `SQL-001` 排除 `@Value`、`@ConfigurationProperties` 等配置注解，避免把 `${}` 配置占位符当成 SQL 拼接；
- 新增 `exclude_pattern` 规则字段。

## 1.2.1

- 用 java-exam 全量 38 个 Java 文件做真实仓库校准，新规则误报从 17 条降到 2 条；
- `min_occurrences` 不再把方法声明行计入写操作次数，修复 `deleteQuietly`、`updateWrongBook` 等方法声明误报；
- 账务规则的方法名范围去掉过宽的 `book`/`post`，避免误命中错题本、普通 POST 方法；
- `MS-005` 排除 CORS 通配来源地址。

## 1.2.0

- 新增 `microservice-baseline.yaml`，低误报优先的微服务规则 6 条：
  - 硬编码服务地址/IP 端口、分布式锁加锁与过期分离、全局路径放行、信任身份请求头、无界线程池、`@Async` 吞异常；
- 规则扫描默认跳过注释行，降低示例地址和注释代码的误报；
- 新增微服务规则、注释过滤和原子加锁测试。

## 1.1.0

- 规则引擎升级为方法级分析：解析 Java 方法范围、注解和所属类，规则默认只在新增行所在方法内匹配；
- 新增 `scope`、`method_name`、`method_annotations_present`、`method_annotations_absent`、`min_occurrences` 规则字段；
- 新增 `banking-money.yaml` 8 条金额精度规则；
- 新增 `banking-accounting.yaml` 8 条账务一致性规则；
- 新增方法隔离、金额规则、账务规则和类级事务测试。

## 1.0.3

- 新增 `git blame` 历史缺陷自动判定：按问题所在行的最后一次修改提交判断“本次引入 / 历史遗留”；
- 历史问题保留在清单中，不再依赖模型主观标记；
- 三种报告统一展示引入标记：Markdown 增加「引入」列与引入提交，HTML 增加历史遗留卡片和列，Excel 增加「引入提交」列；
- 摘要增加「本次引入 / 历史遗留」计数；
- 证据提示词要求把 `line` 指向缺陷实际所在行，便于 blame 判定；
- 用 mall `dcaa93b` 完成一次语义评审验证。

## 1.0.2

- 用 `macrozheng/mall` 两个真实变更校准规则；
- 新增 JS-018 循环内逐条写库规则；
- 新增 JS-019/JS-020/JS-021 事务、幂等、接口事务注解人工检查项；
- 规则引擎支持 near_pattern / near_lines / absent_pattern 上下文判断；
- 补充 Service、SQL、跨切面提示词。

## 1.0.1

- 适配平台只识别 SKILL.md 的要求；
- 版本、依赖、运行时等元数据迁移到 SKILL.md front matter；
- 打包不再包含 skill.yaml。

## 1.0.0

- 首版：基于分支 diff 的 Java/Spring/MyBatis 代码评审；
- 内置 20 条确定性规则和 15 条人工检查项；
- 输出 Markdown、Excel、HTML；
- Excel 支持列宽、框线、表头底色、自动换行、冻结、筛选、条件格式、数据验证、打印设置；
- 支持合并平台模型的 `ai-findings.json`；
- 支持独立打包、版本化和 CI。
