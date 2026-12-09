---
name: hx-impact-analysis
description: 分析 Java/Spring/MyBatis 变更的影响范围，也支持同仓库并存的新旧流程对比，输出受影响入口、调用方、数据、配置和回归范围。
version: 0.4.0
schema_version: "1.0"
template_version: 0.4.0
runtime: python3
dependencies:
  - openpyxl>=3.1
  - jinja2>=3.1
  - PyYAML>=6.0
---

# hx-impact-analysis

## 一句话说明

给定一次代码变更，回答“会影响谁、要回归什么”，而不是判断“代码写得对不对”。

## 平台执行方式

平台以本 `SKILL.md` 为准，不需要额外的 `skill.yaml`。

- **支持 Python**：执行 `scripts/analyze.py`，按 `--mode` 选择 diff 或 flow-compare；
- **不支持 Python**：diff 模式可基于 `diff.patch`、变更文件和本说明做提示词分析，输出 Markdown/CSV；flow-compare 模式需要 Python；
- **只有表格工具**：Excel 交给平台表格能力。

## 输入

| 参数 | 必填 | 默认 | 说明 |
|---|---|---|---|
| mode | 否 | diff | `diff`：基于提交变更分析；`flow-compare`：同仓库并存的新旧流程对比 |
| flow | flow-compare 必填 | - | 新旧流程范围与对比维度配置（flow.yaml） |
| repo_path | 是 | 当前目录 | Java 项目根目录 |
| base_ref | 否 | origin/master | 对比基线（flow-compare 不使用） |
| head_ref | 否 | HEAD | 当前分支或提交 |
| out_dir | 否 | impact-output | 输出目录 |
| formats | 否 | md,xlsx,html | 输出格式 |
| project_name | 否 | 仓库目录名 | 报告项目名 |
| max_refs | 否 | 30 | 每个变更符号最多保留的引用数 |
| detail | 否 | concise | `concise`：只输出关键差异、风险和行动项；`full`：附录展开完整符号清单 |

## 分析流程

### 1. 预检

检查 `.git`、git 命令、base/head、merge-base、浅克隆、工作区状态。

### 2. 收集变更

生成 `change-context.json` 和 `diff.patch`，排除 `target/`、`build/`、`*.lock`、`generated/` 等。

### 3. 提取变更符号[dist](../../dist)

从新增行和变更文件中提取：

- Java：类、接口、方法、Controller 路由、`@Value`/`@ConfigurationProperties`、`@Scheduled`、MQ 监听；
- MyBatis XML：Mapper 方法、SQL 表名；
- SQL/DDL：表、字段、索引；
- 配置文件：变更的配置键。

### 4. 反向检索影响

在仓库内按符号、接口路径、表名、配置键反向查找引用：

- 调用方：Java 类/方法引用；
- 入口：Controller 路由、MQ 监听、定时任务；
- 数据：Mapper XML、SQL、DDL；
- 配置：`@Value`、`@ConfigurationProperties`、YAML/Properties。

### 5. 分类与定级

每条影响标注：

- 类型：入口 / 调用方 / 数据 / 配置 / 任务 / MQ / 模块；
- 方向：直接 / 间接；
- 置信度：高 / 中 / 低；
- 优先级：P0 / P1 / P2；
- 是否需人工确认。

无法从代码确认的，进入“未覆盖/待确认”，不要硬写成确定影响。

### 6. 输出

```text
impact-output/
  impact.json
  impact-report.md
  impact-findings.xlsx
  impact-report.html
  change-context.json
  diff.patch
  manifest.json
```

## flow-compare 模式

适用于同一仓库内新旧两套业务流程并存（例如旧的多家保司 Controller 与新的统一 `ExternalController`）。第一版只支持同仓库并存，不做跨仓库对比，也不比较历史版本 diff。

### flow.yaml

```yaml
old_flow:
  name: 旧流程
  entries: [ChinaLifeController, TaiPingController]
  packages: [com.example.channel.old]
new_flow:
  name: 新流程
  entries: [ExternalController]
  packages: [com.example.channel.external]
dimensions: [入口, 报文, 处理流程, 代理出口, 交易码, token, 加解密, 异常, 日志脱敏, 流水, 复用性, 扩展性, 可维护性, 设计模式]
```

### 执行

```bash
python3.12 scripts/analyze.py \
  --mode flow-compare \
  --repo /path/to/repo \
  --flow flow.yaml \
  --out flow-output
```

### 工具做什么

1. 按 `entries`（类名范围）/ `packages`（包范围）选中新旧两侧文件；入口角色由注解或类名推断，不由 `entries` 强制指定；
2. 提取类、方法、路由、配置键、表、MQ、定时任务、HTTP 出口、常量，并推断角色（入口/编排/处理器/数据访问/配置/工具/流水/报文）；
3. 计算仅旧有、仅新有、同名不同，但报告只列类、接口、配置、出口和表级**关键差异**，方法/常量/边缘类只计数；
4. 检测共享表、配置键、MQ、出口和公共类；实体、DTO、工具类等合理复用只计数不展开，只列可能产生并存风险的依赖；
5. 按 `dimensions` 生成可读的结构判断（入口数量、报文模型、编排模式、扩展点、设计模式等），没有证据的维度不输出空话；
6. 解析类型声明，提取 `extends` / `implements`、抽象方法、接口方法和接口实现列表，写入 `type_relations`，用于判断模板方法、策略、工厂等模式；
7. 只生成旧流程主链路和新流程主链路两张 Mermaid 图，从入口 BFS，过滤报文、工具、常量和边缘类；
8. 生成 `flow-compare-ai-context.md`：只包含类型关系、接口实现和关键方法签名，供 AI 判断复用性、扩展性和设计模式；
9. 生成“问题与优化清单”，把共享风险、同名取值差异和仅旧有实现转成可执行的待核对项。

默认输出为**精简视图**，目标是先看结论、关键差异、主要风险和行动项；完整符号数据保留在 `flow-compare.json`，需要时用 `--detail full` 展开附录。

### 输出

```text
flow-output/
  flow-compare.json
  flow-compare-report.md
  flow-compare-report.html
  flow-compare-findings.xlsx
  flow-compare-ai-context.md
  assets/mermaid.min.js
  manifest.json
```

## 优先级规则

| 优先级 | 典型场景 |
|---|---|
| P0 | 对外接口、数据库结构、鉴权/事务、核心交易、共享配置 |
| P1 | 公共服务方法、跨模块调用、MQ/定时任务、Mapper/SQL |
| P2 | 局部私有方法、测试、文档、低风险配置 |

## 边界

- 不判断代码正确性，不替代 `hx-code-review`；
- flow-compare 第一版只支持同仓库并存的新旧流程，跨仓库和版本 diff 标记“未覆盖”；
- 跨仓调用、反射、AOP、动态路由、配置中心实际值默认标记“未覆盖”；
- 不自动改代码；
- 影响清单必须带文件、行号和证据；
- 没有编译/单测/静态扫描时，标记“未验证”。

## 降级

| 情况 | 行为 |
|---|---|
| 没有 `.git` / git 不可用 | 停止，提示上传预生成的 diff 和文件快照 |
| 浅克隆 | 提示 `git fetch --unshallow`，否则只做文件级检索 |
| base/head 不存在 | 停止并列出可用分支 |
| diff 过大 | 按模块分片，优先分析 P0 模块 |
| Python 不可用 | 使用提示词模式，输出 Markdown/CSV |
| openpyxl 不可用 | 输出 CSV |

## 版本

- skill：0.4.0
- schema：1.0
- 模板：0.4.0
