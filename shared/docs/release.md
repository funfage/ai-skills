# Skill 发布流程

## 版本规则

- 每个 skill 独立版本，语义化版本 `MAJOR.MINOR.PATCH`；
- tag 使用 `<skill>/v<version>`，例如 `hx-code-review/v1.0.1`；
- schema、模板、skill 版本分开记录，输出 `manifest.json` 可追溯。

## 发布步骤

```bash
# 1. 修改 SKILL.md front matter 的 version，更新 CHANGELOG
# 2. 跑测试
make test

# 3. 打包，检查 dist 下的 zip
make package SKILL=hx-code-review

# 4. 打本地 tag
git tag -a hx-code-review/v1.0.1 -m "hx-code-review 1.0.1"

# 5. 推送（需明确确认）
git push origin HEAD --tags
```

## 回滚

```bash
git checkout hx-code-review/v0.9.0
make package SKILL=hx-code-review
```

旧版本 zip 保留在 `dist/` 或 CI artifact 中，平台重新导入即可回滚。

## 模板更新

- 复制 `templates/<format>/v<old>` 到新版本目录；
- 修改后用样例 `findings.sample.json` 渲染；
- 跑 `make test`，对比 Markdown/HTML 差异，读回 Excel 检查结构；
- 更新模板版本和 CHANGELOG，再按上面的流程发版。
