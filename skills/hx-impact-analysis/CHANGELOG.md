# Changelog

## 0.2.0

- 新增 `flow-compare` 模式：同仓库并存的新旧流程结构对比；
- 通过 `flow.yaml` 指定 `old_flow`、`new_flow` 和对比维度；
- 双侧提取类、方法、路由、配置键、表、MQ、任务、HTTP 出口与常量，并推断角色；
- 输出仅旧有、仅新有、同名不同，检测共享表/配置/MQ/出口/公共类的并存风险；
- 新增 Markdown/HTML/Excel 对比报告和 `flow-compare.json`；
- 新增 `prompts/flow-compare.md`，语义结论交由模型基于结构化结果判断；
- 第一版只支持同仓库并存，不含跨仓库和版本 diff。

## 0.1.0

- 首版：基于 git diff 分析 Java/Spring/MyBatis 变更影响；
- 提取类、方法、Controller 接口、Mapper/XML、表、配置键；
- 反向检索调用方、入口、数据、配置、任务/MQ；
- 输出 Markdown、HTML、Excel 和 impact.json；
- 使用 `macrozheng/mall` 完成两轮真实变更校准。
