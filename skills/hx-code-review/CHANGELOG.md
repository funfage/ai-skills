# Changelog

## 1.6.0

- 新增 `index_repo.py`：类、方法、注解、Controller 路由、调用、SQL 与配置键索引，支持 `--since` 增量；
- 新增 `build_call_graph.py`：方法级调用图与 `Class#method` 调用方/被调方查询；
- 新增 `select_context.py`：按角色、变更和风险评分选文件，生成受字符预算约束的 `context-pack.json/.md`，并附带调用关系；
- 新增 `run_batches.py plan/merge/mark`：分批、断点续跑、AI 结果按文件哈希缓存与去重合并；
- 新增 `profile_report.py` 与 `timing.json`：输出预检、收集、规则、合并、渲染各阶段耗时；
- 修复 Java 方法解析不支持嵌套泛型返回值的问题（如 `ApiResponse<Map<String, Object>>`）。

## 1.5.0

- 规则正则改为加载时预编译，去掉每个文件重复编译；统计合并进扫描，避免二次全量读文件；
- 新增 `.hx-review-cache/` 文件哈希缓存与 `--since <ref>` 增量全库扫描，未变更文件直接复用规则结果；
- 新增 `scripts/doctor.py` 环境自检：Python 依赖、git、分支、浅克隆、工作区、磁盘、输出目录、Java；
- 新增统一命令封装：git 命令 120 秒超时、超时重试、`GIT_TERMINAL_PROMPT=0`、结构化 stderr；
- 支持 `--keep-going` / `--fail-fast`，单文件或单阶段失败写入 `manifest.json` 的 `errors`，不拖垮整份报告；
- merge-base 失败时自动降级为 `base..head` 比较，并在报告中提示。

## 1.4.0

- 新增 `rules/banking-security.yaml`，落地 26 条安全规则（SEC-011~037）：
  - 注入与反序列化：XXE、Fastjson AutoType、XStream/SnakeYAML、Jackson 默认类型、SpEL/OGNL、命令拼接；
  - 认证与业务：JWT 未验签、会话固定、回调未验签、MQ 消费无幂等、定时任务可 HTTP 触发；
  - 文件与网络：上传路径穿越、上传校验缺失、解压炸弹、SSRF、明文 HTTP；
  - 加密与配置：弱算法/ECB、硬编码 IV/密钥、Actuator/Swagger/Redis/Nacos 配置、异常信息外泄、批量赋值、缺少 `@Valid`、下载路径拼接、日志注入；
- 规则新增 `needs_context` 标记：diff 模式默认隐藏缺少调用链的安全线索，只在说明中提示数量；`--scope full` 时保留并标为低置信度；
- 新增 `--scope full`：用 `git ls-files` 对当前分支做全库扫描，不要求基线，结果全部按存量处理；
- AI 提示词补齐 15 项安全必查项，以及调用链、三问验证、敏感值脱敏和“无法确认不入清单”的约束；
- 报告新增扫描统计：Java 文件/类、SQL 文件/语句、配置文件、代码行数，Markdown/HTML/Excel/终端同步展示；
- SQL 注入规则降噪：`SQL-001` 仅扫描 mapper XML，新增 `SQL-009` 处理 Java SQL 字符串；排除 `pom.xml`、配置占位符和 MyBatis-Plus `ew.*SqlSegment` 等安全片段；
- 移除低价值规则 `SEC-028`、`SEC-038`、`JS-007`、`JS-014`，低优先级规则只保留 `JS-002`、`SQL-002`；
- 问题清单表格改为固定列宽，位置列 170px；证据改为整行全宽展开，修复表格溢出和代码被挤压的问题。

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
