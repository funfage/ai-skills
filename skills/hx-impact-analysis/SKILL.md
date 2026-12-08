---
name: hx-impact-analysis
description: 分析 Java/Spring/MyBatis 变更的影响范围，输出受影响入口、调用方、数据、配置和回归范围。
version: 0.1.0
schema_version: "1.0"
template_version: 0.1.0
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

- **支持 Python**：执行 `scripts/analyze_impact.py`，使用完整模式；
- **不支持 Python**：模型基于 `diff.patch`、变更文件和本说明做提示词分析，输出 Markdown/CSV；
- **只有表格工具**：Excel 交给平台表格能力。

## 输入

| 参数 | 必填 | 默认 | 说明 |
|---|---|---|---|
| repo_path | 是 | 当前目录 | Java 项目根目录 |
| base_ref | 否 | origin/master | 对比基线 |
| head_ref | 否 | HEAD | 当前分支或提交 |
| out_dir | 否 | impact-output | 输出目录 |
| formats | 否 | md,xlsx,html | 输出格式 |
| project_name | 否 | 仓库目录名 | 报告项目名 |
| max_refs | 否 | 30 | 每个变更符号最多保留的引用数 |

## 分析流程

### 1. 预检

检查 `.git`、git 命令、base/head、merge-base、浅克隆、工作区状态。

### 2. 收集变更

生成 `change-context.json` 和 `diff.patch`，排除 `target/`、`build/`、`*.lock`、`generated/` 等。

### 3. 提取变更符号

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

## 优先级规则

| 优先级 | 典型场景 |
|---|---|
| P0 | 对外接口、数据库结构、鉴权/事务、核心交易、共享配置 |
| P1 | 公共服务方法、跨模块调用、MQ/定时任务、Mapper/SQL |
| P2 | 局部私有方法、测试、文档、低风险配置 |

## 边界

- 不判断代码正确性，不替代 `hx-code-review`；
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

- skill：0.1.0
- schema：1.0
- 模板：0.1.0
