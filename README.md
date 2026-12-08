# AI Skills

面向内网 AI 大模型平台的技能仓库。一个仓库维护多个 skill，公共模板、渲染脚本和规范放在 `shared/`，每个 skill 独立打包、独立打 tag。

## 目录

```text
skills/
  hx-code-review/          代码评审 skill
shared/                 公共脚本、模板和文档
scripts/                仓库级校验与打包入口
.github/workflows/      CI
```

## 快速开始

```bash
cd ~/Workspace/projects/ai-skills
python3.12 -m venv .venv
.venv/bin/pip install -r skills/hx-code-review/requirements.txt

# 校验并跑测试
make test

# 打包 hx-code-review
make package SKILL=hx-code-review

# 在目标仓库上运行
.venv/bin/python skills/hx-code-review/scripts/review.py \
  --repo /path/to/java-project \
  --base origin/master \
  --head HEAD \
  --out review-output
```

## 输出

默认生成：

```text
review-output/
  review-report.md
  review-report.html
  review-findings.xlsx
  findings.json
  change-context.json
  diff.patch
```

三种报告格式共用 `findings.json`，避免数字和结论不一致。

## Skill 发布

每个 skill 独立版本、独立 tag：

```bash
make release SKILL=hx-code-review VERSION=1.0.1
```

发布流程见 `shared/docs/release.md`。

## 约束

- 不自动修改业务代码；
- 没有证据的问题不进入正式清单；
- 跨仓、动态调用、运行时配置等无法确认的内容标记为“未覆盖/待确认”；
- 模板、schema、renderer 分别记版本，输出 `manifest.json` 可追溯。
