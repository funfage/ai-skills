# 版本记录

| Skill | 版本 | Tag | 日期 | 说明 |
|---|---|---|---|---|
| hx-code-review | 1.0.0 | hx-code-review/v1.0.0 | 2026-12-08 | 首版：分支对比、规则检查、Markdown/HTML/Excel 输出 |
| hx-code-review | 1.0.1 | hx-code-review/v1.0.1 | 2026-12-08 | 适配平台只识别 SKILL.md，移除 skill.yaml |
| hx-code-review | 1.0.2 | hx-code-review/v1.0.2 | 2026-12-08 | 用 mall 校准规则，新增循环写库/事务/幂等检查 |
| hx-code-review | 1.0.3 | hx-code-review/v1.0.3 | 2026-12-08 | git blame 自动判定本次引入/历史遗留，三种报告统一标记 |
| hx-code-review | 1.1.0 | hx-code-review/v1.1.0 | 2026-12-08 | 规则引擎升级为方法级，新增金额和账务规则包 |
| hx-code-review | 1.2.0 | hx-code-review/v1.2.0 | 2026-12-08 | 新增低误报微服务基线规则，注释行默认跳过 |
| hx-code-review | 1.2.1 | hx-code-review/v1.2.1 | 2026-12-08 | java-exam 真实仓库校准，修复方法声明和 CORS 误报 |
| hx-code-review | 1.2.2 | hx-code-review/v1.2.2 | 2026-12-08 | 金融开源仓库案例校准，修复 SQL-001 配置占位符误报 |
| hx-code-review | 1.3.0 | hx-code-review/v1.3.0 | 2026-12-08 | 规则引擎支持多行、类型和继承关系等复杂代码模式 |
| hx-impact-analysis | 0.1.0 | hx-impact-analysis/v0.1.0 | 2026-12-08 | 首版：变更符号提取、反向调用方检索、影响清单与回归范围；已完成 mall 校准 |
| hx-impact-analysis | 0.2.0 | hx-impact-analysis/v0.2.0 | 2026-12-08 | 新增 flow-compare 模式：同仓库并存新旧流程结构对比、共享依赖与并存风险 |
| hx-impact-analysis | 0.2.1 | hx-impact-analysis/v0.2.1 | 2026-12-08 | flow-compare 新增 Mermaid 流程图对比：旧/新链路与共享依赖图 |
| hx-impact-analysis | 0.2.2 | hx-impact-analysis/v0.2.2 | 2026-12-08 | 内置 mermaid.min.js，HTML 流程图改为离线渲染 |
| hx-impact-analysis | 0.2.3 | hx-impact-analysis/v0.2.3 | 2026-12-08 | 修正流程角色判定，entries 仅圈定范围；完成 java-exam 真实项目验证 |
| hx-impact-analysis | 0.2.4 | hx-impact-analysis/v0.2.4 | 2026-12-08 | 修复 HTML 表格错位：固定布局、列宽和长路径换行 |
| hx-impact-analysis | 0.3.0 | hx-impact-analysis/v0.3.0 | 2026-12-08 | 新增类型关系解析和 AI 分析上下文，支持继承/实现/设计模式判断 |
| hx-impact-analysis | 0.4.0 | hx-impact-analysis/v0.4.0 | 2026-12-09 | 报告精简：关键差异、风险依赖、主链路图、问题清单；diff 模式同步精简 |
