# Changelog

## 1.11.1

- diff 模式方法级问题锚定修复：finding 锚在未变更的方法签名行时，blame 改用方法内第一个新增行判定，避免“回调缺幂等”这类方法级问题被误判为历史遗留；
- 提示词补充行号约定：finding 行号必须指向新增行，方法级问题锚定到方法内第一个变更行；
- 修复 Markdown 报告“未覆盖与待确认”多条挤成一行的问题。

## 1.11.0

- diff 模式的 AI 改动分析补强为“行为对比”：要求逐个变更方法输出旧行为、新行为、破坏点（兼容性/边界/事务/并发/鉴权/SQL 语义），无法判断写“无法确认”；
- `changes.items` 新增 `method`、`before`、`after` 字段，Markdown/HTML/Excel 的“改动说明”同步展示新旧行为和风险点；
- 四个分层提示词更新 diff 模式约定；schema 与文档同步。

## 1.10.0

- 新增基准回归：`tests/benchmark/cases` 收录手机银行转账 40 行案例（11 条标准答案）与安全写法负例，`scripts/benchmark.py` 统计 `strict`/`ai-first` 的规则覆盖率和未标注命中，`validate.sh` 已接入；
- 新增 BA-009 识别 `updateBalance` 这类“读取余额 → 内存计算 → 写回”的并发覆盖风险；BA-002 扩展识别 `update` 类账务写操作；
- 基准结果：`strict` 覆盖规则类缺陷 5/5，`ai-first` 保留 2 条 SQL 注入；安全基线 `ai-first` 0 误报、`strict` 仅 2 条类型盲 hint 命中。

## 1.9.0

- 修正金额精度规则表述：BM-005 改为 `RoundingMode.UNNECESSARY`、需要舍入时抛 `ArithmeticException`；BM-002 建议去掉有歧义的 `Objects.equals`，改为判空 + `compareTo`；
- BM-001 支持字段声明（`private double amount;` 不再漏报）；新增 BM-009 浮点解析/读取金额、BM-010 BigDecimal 金额转基础类型两条线索规则；
- AI 复核规则命中：AI 可用 `verdict: false_positive` 配合 `rule_id/file/line` 驳回规则；同位置同类别下规则与 AI 结论合并时以 AI 为准，并保留 `rule_id`；
- 提示词新增“金额精度”必查项与规则命中复核约定。

## 1.8.0

- 模式定位拆分：`scope=full` 聚焦 bug 与安全审查，正文只保留空指针、并发、事务、数据一致性、金额精度、SQL 注入、越权/鉴权等类别；规范、日志、性能、配置建议进入附录“其他建议”；
- `scope=diff` 聚焦改动评审：只保留本次增量中高/中危且置信度非低的关键问题（最多 10 条），`git blame` 判定为历史遗留的直接排除，只在说明中计数；
- diff 模式新增“改动说明”：优先读取 AI 输出的 `changes`（summary + items），缺失时用 git diff 的文件、增删行数和模块统计兜底；
- 三种报告同步新增改动说明与“其他建议”附录（Excel 新增“改动说明”“其他建议”工作表）；
- 提示词补充模式定位：全库优先 bug/安全，diff 只报增量关键问题，无法确认不作推测性展示；
- `schema/report.schema.json` 新增 `rule_hints`、`secondary_findings`、`change_summary` 定义。

## 1.7.0

- 规则分级：新增 `rules/profiles.yaml`，把依赖类型/上下文判断的规则标为 `hint`（如 BM-002 金额 `==`、JS-004 字符串 `==`、SQL-002 `SELECT *`、SEC-031 异常信息外泄）；
- 新增 `--rules-profile ai-first|strict|off`（默认 `ai-first`）：`ai-first` 只跑类型无关的确定性规则，`hint` 规则默认关闭；`strict` 复现旧行为；
- 新增 `--enable-rules` / `--disable-rules`：按规则 ID 定向覆盖档位，便于按需开启噪声规则；
- `hint` 规则命中不再进入问题清单，单独输出到报告附录“规则线索”，不计入问题总数，避免大量疑似问题占据正文；
- 规则缓存 key 纳入档位与启停配置，切换档位不会误用旧缓存；
- AI 语义评审成为 bug 判断主力：金额比较、NPE、线程安全等需要类型与上下文的判断交给模型，规则只负责可证明的事实。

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
