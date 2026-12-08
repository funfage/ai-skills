# Changelog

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
