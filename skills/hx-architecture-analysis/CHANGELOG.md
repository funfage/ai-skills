# 变更记录

## 0.1.0 — 2026-12-22

首版。由公开 skill `java-architecture-analyzer` 移植并按内网环境改造，纳入本仓库统一打包与校验。

### 移植来源

- 上游：`github.com/alex-99-wq/java-codex-skills` 的 `skills/java-architecture-analyzer`（MIT）
- 保留：四阶段递进结构、四问/三问模板、设计模式检索词典、Spring 避坑清单、「禁止无证据表述」的取证纪律
- 说明：本版本为改写版，不是原文件拷贝；如上游更新需人工比对取舍

### 内网化改造（相对原版）

| 项 | 原版 | 本版 |
|---|---|---|
| 平台绑定 | `agents/openai.yaml`、`update_plan` 进度跟踪、「Codex App 可视化规范」 | 全部移除，改为通用表述与 TodoWrite 语义 |
| 可视化 | 允许内嵌 Mermaid CDN 的 HTML、可选 Mermaid CLI | **只允许手写内嵌 SVG**，禁止任何外部 CDN，禁用 `mmdc` / `npx` |
| 联网依赖 | 未约束 | 明确「全程不联网、不下载文档、不调外部 API」 |
| 检索命令 | 仅 rg | rg 优先，附 `grep -rn` / `find` 等价命令 |
| 交付位置 | 「工作目录」 | 用户指定目录，默认 `<项目>/docs/analysis/` |
| 断链引用 | 指向 `$java-backend-vibe-upskill`（未随附） | 移除，改为说明与 `hx-gateway-analysis`、`hx-java-decompile`、`hx-impact-analysis` 的分工 |
| 时效问题 | `spring.redis.*`、Hystrix、Boot 2.6 语境 | 改为 `spring.data.redis.*`（Boot 3.x），Hystrix 标注已停更，建议 Resilience4j / Sentinel |

### 结构调整

- 四阶段细节保留在 `references/stage1~4-*.md`，各阶段新增「追不下去时如何标注」的要求
- 新增 `references/visualization.md`，承接原 SKILL.md 内的可视化规范，并补四类图的画法
- 阶段二新增：动态代理、反射、MQ 消费端导致链路断开时的标注方式，禁止编造后续调用
- 阶段三新增：`Map` 投影类项目的判定规则（是取舍不是缺陷）、事务内含远程调用/MQ 发送列为独立风险
- 阶段四新增：配置与版本时效提醒，出配置片段前先确认 Boot / Cloud 版本

### 工程

- 自包含 `scripts/package_skill.py`（不依赖其它 skill，也不依赖 PyYAML）
- `tests/test_package.py` 覆盖：frontmatter 契约、5 个阶段模板存在、SKILL.md 篇幅、离线约束（无外部域名）、平台绑定残留检查、打包产物完整性
