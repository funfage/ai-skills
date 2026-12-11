---
name: hx-code-review
description: 基于 git diff 或当前分支全库扫描的 Java/Spring/MyBatis 代码评审，内置银行安全规则，输出 Markdown、Excel、HTML。
version: 1.11.1
schema_version: "1.0"
template_version: 1.1.0
runtime: python3
dependencies:
  - openpyxl>=3.1
  - jinja2>=3.1
  - PyYAML>=6.0
---

# hx-code-review

## 一句话说明

对当前开发分支相对基线分支的变更做代码评审，或按 `scope=full` 对当前分支做全库扫描，输出 Markdown、Excel、HTML 三种报告。

## 模式定位

- `scope=full`（全库扫描）：定位是 **bug 与安全审查**。正文只保留空指针、并发、事务、数据一致性、金额精度、SQL 注入、越权/鉴权、加解密等类别；规范、日志、性能、配置建议进入附录“其他建议”，不计入问题总数。
- `scope=diff`（分支对比）：定位是 **改动评审**。先输出改动说明（AI 的 `changes` 字段，缺省时用 git diff 统计兜底），再只列增量代码中的关键问题；高/中危且证据充分的最多 10 条进入正文，其余进附录；git blame 判定为历史遗留的直接排除，只在说明里给出数量。
- 两种模式都以大模型判断为主，规则只负责可证明的事实；无法确认的问题不做推测性展示。

规则命中复核（AI 最终判断）：上下文中带 `rule_id` 的规则命中需要复核。确认时正常输出 finding 并回填 `rule_id`；判定误报时输出 `{"verdict": "false_positive", "rule_id": "BM-002", "file": "...", "line": 12, "issue": "规则误报", "suggestion": "无需处理"}`，`review.py` 会移除对应规则命中。同一位置、同一类别下规则与 AI 结论合并时以 AI 为准，并保留 `rule_id` 便于追溯。

金额精度必查：金额字段/参数是否用 `double/float`（含字段声明）、相等比较是否误用 `==`/`equals`、`divide/setScale` 是否显式舍入、是否用 `parseDouble/getDouble` 或 `intValue/longValue` 处理金额、分元换算是否统一。

## 平台执行方式

平台以本 `SKILL.md` 为准，不需要额外的 `skill.yaml`。

- **支持 Python**：按下方命令执行脚本，使用完整模式；
- **不支持 Python**：按“失败与降级”切换为提示词模式，模型直接基于 `diff.patch` / 变更文件输出 Markdown/CSV；
- **只有表格工具**：Excel 交给平台表格能力，Markdown/HTML 由模型或平台生成。

## 何时使用

- 提测前自检；
- MR/PR 评审；
- 重构、迁移、双轨并行后的回归检查；
- 需要快速判断一批变更的影响范围和风险时。

## 不适用

- 全仓库无差别扫描；
- 自动修改业务代码；
- 运行时故障定位、性能压测；
- 没有代码、只有需求文档的场景。

## 输入

| 参数 | 必填 | 默认 | 说明 |
|---|---|---|---|
| repo_path | 是 | 当前目录 | Java 项目根目录 |
| base_ref | 否 | origin/master | 对比基线；`scope=full` 时忽略 |
| head_ref | 否 | HEAD | 当前开发分支或提交 |
| scope | 否 | diff | `diff`=仅本次变更；`full`=当前分支全库扫描 |
| since | 否 | 空 | 全库增量基线，只重扫该提交之后的文件，其余命中缓存 |
| keep-going | 否 | 开 | 单文件/单阶段失败时继续，错误写入 manifest.json |
| fail-fast | 否 | 关 | 遇到错误立即终止 |
| formats | 否 | md,xlsx,html | 输出格式 |
| focus | 否 | - | 重点：transaction,null,concurrency,sql,security |
| project_name | 否 | 仓库目录名 | 报告中的项目名 |
| ai_findings | 否 | - | 平台模型产出的语义评审结果 JSON |
| rules_profile | 否 | ai-first | 规则档位：`ai-first`=只跑确定性规则；`strict`=全部规则；`off`=不跑模式规则 |
| enable_rules | 否 | - | 强制启用的规则 ID，逗号分隔，如 `BM-002,JS-004` |
| disable_rules | 否 | - | 强制关闭的规则 ID，逗号分隔 |

## 前置检查

0. 可先运行 `python3 scripts/doctor.py --repo <repo>` 做环境自检：依赖、git、分支、磁盘、输出目录、Java；
1. 检查 `.git` 和 `git` 命令；
2. 检查 `head_ref` 是否存在；diff 模式还需检查 `base_ref` 并计算 `git merge-base`；
3. 检查是否浅克隆；
4. 检查工作区是否有未提交修改；
5. 排除 `target/`、`build/`、`dist/`、`*.lock`、`generated/` 等非业务文件；
6. `scope=full` 时用 `git ls-files` 枚举当前分支全部受控文件，不要求基线。

任一硬性条件不满足时停止评审，并说明原因，不要猜测分支。

## 执行流程

### 1. 预检

```bash
python3 scripts/preflight.py --repo <repo> --base <base> --head <head>
```

### 2. 收集变更

```bash
python3 scripts/review.py \
  --repo <repo> \
  --base <base> \
  --head <head> \
  --scope diff \
  --out review-output
```

全库扫描当前分支：

```bash
python3 scripts/review.py --repo <repo> --head <branch> --scope full --out review-output
```

`review.py` 会生成 `change-context.json`、规则检查结果 `findings.json`，并渲染三种报告；diff 模式额外生成 `diff.patch`，全库模式生成空的 `diff.patch` 占位。

全库扫描会在仓库下维护 `.hx-review-cache/`，按“文件内容哈希 + 规则指纹”缓存规则命中；二次扫描或 `--since` 增量扫描时未变更文件直接复用，可删除该目录强制全量重算。规则正则已预编译，统计与扫描合并为一次文件读取。

## 大仓库提效（P1/P2）

大仓库或需要 AI 语义评审时，按以下顺序使用，避免把全库源码塞给模型：

1. **建索引**：`python3 scripts/index_repo.py --repo <repo> --head <branch> --since <commit>`
   - 生成 `.hx-review-cache/index.json`，包含类、方法、路由、调用、SQL 计数和配置键。
2. **建调用图**：`python3 scripts/build_call_graph.py --repo <repo>`
   - 生成 `call-graph.json`；查询影响面：`--symbol 'PaperService#generate' --depth 2`。
3. **选上下文**：`python3 scripts/select_context.py --repo <repo> --base <base> --head <head> --max-chars 120000 --findings <findings.json>`
   - 只选 Controller/Service/配置/高风险变更文件，生成 `context-pack.json` 和可读的 `context-pack.md`，并附带调用方/被调方。
4. **分批评审**：`python3 scripts/run_batches.py plan --context-pack <pack> --out <batches> --cache .hx-review-cache/ai-cache.json`
   - 每个批次一个 JSON；把批次交给并行子任务，结果写入 `ai-results/batch-xxx.json`。
   - `run_batches.py merge --batches <batches> --ai-dir <ai-results> --out ai-findings.json --cache ...` 合并、去重并更新缓存；未变更文件下次直接命中缓存。
   - `run_batches.py mark --batches <batches> --batch batch-001 --status done` 标记断点。
5. **看耗时**：`python3 scripts/profile_report.py <输出目录>...`
   - 对照 `timing.json` 判断瓶颈在规则、收集还是渲染。

AI 缓存按“文件内容哈希 + `AI_CACHE_VERSION`”失效；修改提示词后需要提升 `run_batches.py` 中的 `AI_CACHE_VERSION`（或删除缓存）。

### 3. 规则检查

先执行确定性规则。规则默认在新增行所属方法范围内匹配，避免跨方法误报：

- Java/Spring：异常处理、日志、字符串比较、日期格式、线程休眠、静态可变集合、事务/异步自调用；
- 银行金额：`double`/`float` 金额、`BigDecimal` 比较、除法舍入、`setScale`、浮点构造、分元换算；
- 银行账务：多写无事务、账务写缺少幂等、冲正未引用原流水、余额读改写、事务内调外部接口、事务吞异常、循环记账；
- 微服务低误报：硬编码地址、分布式锁加锁与过期分离、全局路径放行、信任身份请求头、无界线程池、`@Async` 吞异常；
- MyBatis/SQL：mapper XML 与 Java SQL 字符串中的 `${}` 注入、`SELECT *`、前导通配符、无列名 INSERT、无 WHERE 更新/删除；
- 安全基础：硬编码密钥、弱哈希、随机数、敏感日志、信任所有证书、SQL 拼接、反序列化、跨域通配；
- 银行安全（SEC-011~037，26 条）：XXE、Fastjson/XStream/SnakeYAML/Jackson 反序列化、SpEL/OGNL、命令执行、JWT 未验签、会话固定、上传路径穿越与校验缺失、解压炸弹、SSRF、弱加密/ECB、硬编码 IV、明文 HTTP、Actuator/Swagger/Redis/Nacos 配置、异常信息外泄、回调未验签、MQ 消费无幂等、定时任务可 HTTP 触发、批量赋值、缺少 `@Valid`、下载路径拼接。

规则字段支持 `scope: method`、`method_name`、`return_type_pattern`、`param_type_pattern`、`variable_type_pattern`、`class_extends_pattern`、`class_implements_pattern`、`method_annotations_present`、`method_annotations_absent`、`multiline`、`dotall`、`min_occurrences`、`exclude_pattern`、`path_pattern`、`exclude_path_pattern`、`near_scope`、`needs_context`、`full_scan`，用于方法级、类型级、路径级和跨行模式判断。

规则分两档（清单见 `rules/profiles.yaml`）：

- `fact`：模式本身即可证明风险，与字段类型、调用链、环境无关，默认启用，如 mapper 里的 `${}`、Fastjson AutoType、ECB 弱加密、Actuator 全暴露；
- `hint`：需要类型、上下文或业务判断才能成立，纯正则容易误报，`ai-first` 档位下默认关闭。例如 BM-002 只看到 `amount ==` 就按 BigDecimal 报，但字段可能是 `String` 或 `long`；JS-004 也无法确认 `==` 两侧是不是字符串。

```bash
# 默认：只跑确定性规则，bug 判断交给 AI 语义评审
python3 scripts/review.py --repo <repo> --base <base> --head <head> --ai-findings ai-findings.json

# 定向开启怀疑有问题的启发式规则
python3 scripts/review.py --repo <repo> --rules-profile ai-first --enable-rules BM-002,JS-004 ...

# 需要完整规则覆盖时
python3 scripts/review.py --repo <repo> --rules-profile strict ...

# 只做 AI 语义评审
python3 scripts/review.py --repo <repo> --rules-profile off ...
```

`hint` 规则的命中不会进入问题清单和问题总数，而是单独输出到报告附录“规则线索”（Excel 为“规则线索”工作表），只作排查参考。切换档位、启停规则都会改变缓存 key，不会复用旧结果。

全库模式默认跳过 `full_scan: false` 的规则（如依赖变更上下文的 `BA-001`），并且单个规则最多输出 20 条；`needs_context: true` 的线索在全库模式保留但标记为低置信度，diff 模式不输出。

复杂模式示例：

```yaml
# 跨行匹配：加锁后单独设置过期时间
- id: DEMO-001
  scope: method
  multiline: true
  pattern: '(?:setIfAbsent|setNX)\s*\([^;]*;[\s\S]{0,400}?(?:\.expire|\.pexpire)\s*\('

# 签名类型：double/float 金额参数
- id: DEMO-002
  scope: method
  param_type_pattern: 'double|float'
  pattern: 'save\s*\('

# 继承关系：只检查实现指定接口的类
- id: DEMO-003
  scope: method
  class_implements_pattern: 'PayHandler'
  pattern: 'handle\s*\('
```

跨行模式在方法文本上匹配，命中位置取匹配起始行；`min_occurrences` 按实际匹配次数计数，同一行多次写操作也会计入。

注释行默认跳过，避免示例地址和注释代码造成误报。规则结果必须带文件、行号、代码证据；没有证据的规则命中不进入正式清单。

### 4. AI 语义评审

平台模型按以下提示词分轮评审：

- `prompts/controller.md`：入口参数、校验、权限、幂等、异常、响应包装；
- `prompts/service.md`：事务、并发、空指针、token、加解密、外部调用、日志脱敏；
- `prompts/sql.md`：索引、查询条件、分页、N+1、锁、字段类型；
- `prompts/cross-cutting.md`：15 项安全必查（授权/认证/资金/敏感数据/文件/SSRF/并发/审计/协议/MQ/批处理/服务间/个人信息/手机银行/供应链）及调用链、三问、脱敏要求，外加兼容性、配置、资源、可观测性。

每轮只给该层相关文件和检查清单，不给全仓库。模型输出 `ai-findings.json`，字段遵循 `schema/report.schema.json` 中的 `findings`。

diff 模式额外输出 `changes`，用于报告“改动说明”；每个变更方法要给出“旧行为 → 新行为 → 风险点”，无法判断的写“无法确认”，没有破坏点写“无”。finding 的 `line` 必须指向本次新增/修改行；方法级问题（幂等、事务边界等）锚定到方法内第一个变更行，锚在未变更的签名行会被 blame 判为历史遗留而过滤。没有 AI 结果时报告用 git diff 统计兜底：

```json
{
  "findings": [],
  "changes": {
    "summary": "本次改动集中在支付回调与库存扣减，新增回调验签与幂等校验",
    "items": [
      {
        "module": "payment",
        "file": "src/main/java/com/example/PayCallbackService.java",
        "method": "handleCallback",
        "change": "新增回调验签、金额校验和幂等键",
        "before": "按订单号直接更新状态，未验签、未校验金额",
        "after": "验签 + 金额一致 + 幂等键命中直接返回",
        "risk": "历史报文缺少 sign 字段会被拒绝，需确认存量商户"
      }
    ]
  }
}
```

### 5. 合并与渲染

```bash
python3 scripts/review.py \
  --repo <repo> \
  --base <base> \
  --head <head> \
  --ai-findings ai-findings.json \
  --out review-output
```

合并规则：

- 以“文件 + 行号 + 类别 + 问题”去重；
- 同一问题同时被规则和 AI 命中时，保留证据更完整的一条；
- 模式聚焦：`full` 只有 bug 与安全类进入正文，其余进附录“其他建议”；`diff` 只保留本次增量中高/中危、置信度非低的关键问题（最多 10 条），其余进附录，均不计入问题总数；
- diff 模式是否本次引入由 `git blame` 按行判定：行所属提交在 merge-base 及更早为历史遗留，直接排除并只在说明中计数；全库模式全部按存量处理；
- 无法定位引入提交时沿用评审结果中的标记，并在报告“说明”中提示；
- diff 模式下，规则标记 `needs_context: true` 的线索（如 SSRF、SpEL、上传穿越、回调验签）因缺少调用链默认不输出，只在“说明”中给出隐藏数量；`scope=full` 时保留并标为低置信度；
- `hint` 规则命中单独进入报告附录“规则线索”，不计入问题总数和结论，避免疑似问题占据正文；只有 `fact` 规则和 AI 确认的问题进入正式清单；
- 无法确认的内容进入 `uncovered`，不进入正式问题清单。

### 6. 输出

```text
review-output/
  findings.json           # 单一数据源
  review-report.md        # 阅读、PR 评论
  review-findings.xlsx    # 跟踪、筛选、分派
  review-report.html      # 展示、打印
  change-context.json     # 变更上下文
  diff.patch              # 原始 diff
  manifest.json           # 版本与生成信息
```

## 输出要求

### Markdown

- 结论、范围、统计、问题清单、重点问题、影响面、未覆盖、附录；
- 问题清单包含「引入」列，区分本次引入与历史遗留；
- 问题位置使用 `文件:行号`；
- 长证据放在重点问题，表格保持可读。

### Excel

- 概览、问题清单、重点问题、影响面、未覆盖与检查项；
- 列宽、框线、表头底色、自动换行、冻结首行、筛选、条件格式、数据验证、打印设置全部由 `templates/excel/excel_style.yaml` 控制；
- 一条问题一行，不合并单元格；
- 代码证据只放短片段，完整内容见 Markdown。

### HTML

- 单文件、自包含，不依赖 CDN；
- 顶部摘要卡、左侧目录、级别/类别/状态筛选；
- 代码片段做 HTML 转义；
- 带 `@media print`，可直接浏览器打印。

## 边界

- **不自动改代码**：只给建议和证据，修改由人决定；
- **不虚构证据**：行号必须能在 head 版本定位，代码片段必须能匹配；
- **不把历史问题算到本次变更**：用 git blame 标记“本次引入 / 历史遗留”，历史问题保留但不冒充本次引入；
- **不夸大影响面**：区分“已确认影响”和“疑似影响”；
- **不替代测试**：没有编译、单测、静态扫描时，标记“未验证”。

## 失败与降级

| 情况 | 行为 |
|---|---|
| 没有 `.git` 或 git 不可用 | 停止，提示改用预生成的 diff/review bundle |
| 浅克隆 | 提示 `git fetch --unshallow`，否则只做文件级检查 |
| base/head 不存在 | 停止，列出可用分支 |
| diff 过大 | 按模块/目录分片，先评审高风险模块 |
| openpyxl 不可用 | 输出 CSV，提示安装依赖 |
| Jinja2 不可用 | 输出纯文本 Markdown，HTML 跳过 |
| 没有 AI 语义评审 | 只输出规则检查结果，并标记“语义评审未执行” |

## 示例

```bash
python3 scripts/review.py \
  --repo ~/Workspace/projects/java-exam \
  --base origin/master \
  --head HEAD \
  --formats md,xlsx,html \
  --out review-output \
  --project-name java-exam
```

## 基准回归

`tests/benchmark/cases/` 存放带标准答案的银行场景，`scripts/benchmark.py` 分别用 `ai-first` 和 `strict` 跑规则，统计覆盖率与未标注命中：

```bash
python3 scripts/benchmark.py
```

- 手机银行转账 40 行案例：11 条确认缺陷，其中 5 条规则应覆盖；`strict` 要求 5/5，`ai-first` 保留 2 条确定性 SQL 注入，其余（越权、密码明文、幂等、审计）由 AI 判断；
- 安全写法基线（`compareTo`、显式舍入、`#{}`、`long`/`String` 比较）：`ai-first` 必须 0 命中，否则返回非 0；
- `validate.sh` 已接入该回归。

## 版本

- skill：1.11.1
- schema：1.0
- 模板：1.0.0
