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
| hx-code-review | 1.4.0 | - | 2026-12-09 | 新增银行安全规则 SEC-011~037、needs_context 线索隐藏、全库扫描与 AI 安全清单 |
| hx-code-review | 1.5.0 | - | 2026-12-09 | 正则预编译、文件哈希缓存与 `--since` 增量、`doctor` 自检、命令失败降级与 `--keep-going` |
| hx-code-review | 1.6.0 | - | 2026-12-09 | 新增索引、调用图、上下文裁剪、分批与 AI 缓存、耗时画像 |
| hx-code-review | 1.7.0 | - | 2026-12-11 | 规则分 fact/hint 两档，默认 ai-first；hint 命中进附录不计入总数，支持 `--enable-rules` |
| hx-code-review | 1.8.0 | - | 2026-12-11 | 全库聚焦 bug 与安全、diff 只报增量重点关注并新增改动说明；其他建议进附录 |
| hx-code-review | 1.9.0 | - | 2026-12-11 | 修正金额精度规则与字段覆盖，新增 BM-009/010；AI 可复核并驳回规则命中 |
| hx-code-review | 1.10.0 | - | 2026-12-11 | 新增银行场景基准回归与 BA-009 读改写规则，validate.sh 接入基准 |
| hx-code-review | 1.11.0 | - | 2026-12-11 | diff 模式 AI 改动分析升级为“旧行为→新行为→破坏点”对比 |
| hx-code-review | 1.11.1 | - | 2026-12-11 | 修复方法级问题被误判历史遗留，补充行号锚定约定 |
| hx-impact-analysis | 0.1.0 | hx-impact-analysis/v0.1.0 | 2026-12-08 | 首版：变更符号提取、反向调用方检索、影响清单与回归范围；已完成 mall 校准 |
| hx-impact-analysis | 0.2.0 | hx-impact-analysis/v0.2.0 | 2026-12-08 | 新增 flow-compare 模式：同仓库并存新旧流程结构对比、共享依赖与并存风险 |
| hx-impact-analysis | 0.2.1 | hx-impact-analysis/v0.2.1 | 2026-12-08 | flow-compare 新增 Mermaid 流程图对比：旧/新链路与共享依赖图 |
| hx-impact-analysis | 0.2.2 | hx-impact-analysis/v0.2.2 | 2026-12-08 | 内置 mermaid.min.js，HTML 流程图改为离线渲染 |
| hx-impact-analysis | 0.2.3 | hx-impact-analysis/v0.2.3 | 2026-12-08 | 修正流程角色判定，entries 仅圈定范围；完成 java-exam 真实项目验证 |
| hx-impact-analysis | 0.2.4 | hx-impact-analysis/v0.2.4 | 2026-12-08 | 修复 HTML 表格错位：固定布局、列宽和长路径换行 |
| hx-impact-analysis | 0.3.0 | hx-impact-analysis/v0.3.0 | 2026-12-08 | 新增类型关系解析和 AI 分析上下文，支持继承/实现/设计模式判断 |
| hx-impact-analysis | 0.4.0 | hx-impact-analysis/v0.4.0 | 2026-12-09 | 报告精简：关键差异、风险依赖、主链路图、问题清单；diff 模式同步精简 |
| hx-java-decompile | 0.6.0 | - | 2026-12-14 | `--with-deps` 改为标准 Maven 布局（src/main/java、src/main/resources） |
| hx-java-decompile | 0.6.1 | - | 2026-12-14 | 修复中文被转义为 `\uXXXX`，CFR 关闭 hideutf 并指定 UTF-8 输出 |
| hx-java-decompile | 0.7.0 | - | 2026-12-14 | 新增 `--simplify`，简化 CFR 的 `blockN` 标签块（仅 Python 版） |
| hx-java-decompile | 0.7.1 | - | 2026-12-14 | `--simplify` 同时去掉多余花括号并修正缩进，按变量作用域判断是否保留 `{ }` |
| hx-java-decompile | 0.8.0 | - | 2026-12-14 | 新增 `--repo-dir`，多工程共享依赖仓库，已存在构件自动复用 |
| hx-java-decompile | 0.9.0 | - | 2026-12-14 | 默认共享依赖仓库（输出目录同级 repo/），pom 仓库地址改为相对路径 |
| hx-gateway-analysis | 0.1.0 | - | 2026-12-22 | 首版：Spring Cloud Gateway 网关分析，过滤器链 order 顺序表、阻塞与响应式风险、鉴权限流灰度改造 |
| hx-gateway-analysis | 0.1.1 | - | 2026-12-22 | 新增「跨模块追一跳」规则：过滤器内的服务类封装调用必须追进实现，避免漏判阻塞 |
| hx-architecture-analysis | 0.1.0 | - | 2026-12-22 | 首版：由 java-architecture-analyzer 移植并内网化（去平台绑定、仅手写 SVG、rg/grep 双备份），四阶段架构分析 |
| hx-java-bank-security-audit | 1.0.0 | - | 2026-12-22 | 首版：香港手机银行 Java 后端白盒安全审计，20 维度 + 六阶段 + 证据/定级规则；以 mall-calibration 四模块校准，产出 43 条缺陷 |
