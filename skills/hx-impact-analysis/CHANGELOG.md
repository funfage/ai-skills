# Changelog

## 0.4.0

- 报告改为精简视图：新增结论、关键差异、主要风险、建议动作和问题与优化清单，默认不再展开全部符号；
- 只列类、接口、配置、出口和表级关键差异，方法/常量/边缘类只计数；
- 共享依赖只列可能产生并存风险的表、配置、跨流程依赖、MQ、任务和出口，实体/DTO/工具类只计数；
- 维度对比改为可读判断：入口数量、报文模型、编排模式、扩展点、设计模式等，无证据的维度不再输出同一句空话；
- 流程图只保留从入口可达的主链路，过滤报文、工具、常量和边缘类；
- 新增 `--detail full`，需要时可展开完整符号清单；
- 问题清单把共享风险、同名取值差异和仅旧有实现转成可执行待核对项；
- diff 模式同步改为精简输出：结论、关键变更、重点影响和回归范围，完整清单保留在 Excel/JSON。

- 新增 Java 类型关系解析：`extends`、`implements`、抽象类、抽象方法、接口方法和接口实现列表；
- `flow-compare.json` 新增 `type_relations` 字段，按新旧两侧输出类型关系和关键方法签名；
- 新增 `flow-compare-ai-context.md`，只包含类型关系、接口实现和关键方法签名，供 AI 判断复用性、扩展性和设计模式；
- 新增测试：接口定义、`implements` 关系和 AI 上下文渲染。

## 0.2.4

- 修复 HTML 报告表格错位：长文件路径挤压“类型/说明”列导致逐字换行；
- 表格改为 `table-layout: fixed` 并为每张表设置 `colgroup` 列宽；
- 单元格和 `code` 增加 `word-break` / `overflow-wrap`，长路径可在列内换行；
- 已用浏览器验证共享依赖表格无逐字换行、无水平溢出。

## 0.2.3

- 修正流程角色判定：`entries` 仅用于圈定范围，入口角色由 `@RestController`/`@Controller` 或类名推断，避免 Service/Repository 被误标为入口；
- 报告和 Excel 中的“入口”标签调整为“范围类”；
- 用 `java-exam` 项目完成一次真实仓库的并存流程对比验证。

## 0.2.2

- 内置 Mermaid v10 `mermaid.min.js`（约 3.2 MB），HTML 报告改为离线渲染，不再依赖 CDN；
- 渲染 HTML 时自动把 `templates/html/assets` 复制到输出目录 `assets/`；
- 单独分发 HTML 时若缺少 assets，页面保留 Mermaid 源码折叠区作为降级；
- 安装包体积由约 41 KB 增至约 1 MB。

## 0.2.1

- flow-compare 新增 Mermaid 流程图对比：旧流程链路、新流程链路、共享依赖三张图；
- 图中节点来自类角色与表/MQ/HTTP 出口符号，边来自字段注入、`new` 和 import 引用；
- Markdown 使用 ```mermaid 代码块，HTML 内嵌 Mermaid 渲染并提供源码降级；
- `flow-compare.json` 增加 `graphs` 字段，schema 同步更新。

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
