---
name: hx-code-review
description: 基于 git diff 的 Java/Spring/MyBatis 代码评审，输出 Markdown、Excel、HTML。
version: 1.3.0
schema_version: "1.0"
template_version: 1.0.0
runtime: python3
dependencies:
  - openpyxl>=3.1
  - jinja2>=3.1
  - PyYAML>=6.0
---

# hx-code-review

## 一句话说明

对当前开发分支相对基线分支的变更做代码评审，输出 Markdown、Excel、HTML 三种报告。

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
| base_ref | 否 | origin/master | 对比基线，如 origin/master、origin/release/1.2 |
| head_ref | 否 | HEAD | 当前开发分支或提交 |
| formats | 否 | md,xlsx,html | 输出格式 |
| focus | 否 | - | 重点：transaction,null,concurrency,sql,security |
| project_name | 否 | 仓库目录名 | 报告中的项目名 |
| ai_findings | 否 | - | 平台模型产出的语义评审结果 JSON |

## 前置检查

1. 检查 `.git` 和 `git` 命令；
2. 检查 `base_ref`、`head_ref` 是否存在；
3. 计算 `git merge-base`；
4. 检查是否浅克隆；
5. 检查工作区是否有未提交修改；
6. 排除 `target/`、`build/`、`dist/`、`*.lock`、`generated/` 等非业务文件。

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
  --out review-output
```

`review.py` 会生成 `change-context.json`、`diff.patch`、规则检查结果 `findings.json`，并渲染三种报告。

### 3. 规则检查

先执行确定性规则。规则默认在新增行所属方法范围内匹配，避免跨方法误报：

- Java/Spring：异常处理、日志、字符串比较、日期格式、线程休眠、静态可变集合、事务/异步自调用；
- 银行金额：`double`/`float` 金额、`BigDecimal` 比较、除法舍入、`setScale`、浮点构造、分元换算；
- 银行账务：多写无事务、账务写缺少幂等、冲正未引用原流水、余额读改写、事务内调外部接口、事务吞异常、循环记账；
- 微服务低误报：硬编码地址、分布式锁加锁与过期分离、全局路径放行、信任身份请求头、无界线程池、`@Async` 吞异常；
- MyBatis/SQL：`${}` 注入、`SELECT *`、前导通配符、无列名 INSERT、无 WHERE 更新/删除；
- 安全：硬编码密钥、弱哈希、随机数、敏感日志、信任所有证书、SQL 拼接、反序列化、跨域通配。

规则字段支持 `scope: method`、`method_name`、`return_type_pattern`、`param_type_pattern`、`variable_type_pattern`、`class_extends_pattern`、`class_implements_pattern`、`method_annotations_present`、`method_annotations_absent`、`multiline`、`dotall`、`min_occurrences`、`exclude_pattern`，用于方法级、类型级和跨行模式判断。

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
- `prompts/cross-cutting.md`：安全、兼容性、配置、资源泄漏、可观测性。

每轮只给该层相关文件和检查清单，不给全仓库。模型输出 `ai-findings.json`，字段遵循 `schema/report.schema.json` 中的 `findings`。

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
- 所有问题都保留在清单中；是否本次引入由 `git blame` 按行自动判定：行所属提交在 merge-base 及更早为历史遗留，在 merge-base..head 之间为本次引入；
- 无法定位引入提交时沿用评审结果中的标记，并在报告“说明”中提示；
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

## 版本

- skill：1.3.0
- schema：1.0
- 模板：1.0.0
