# AI Skills

面向内网 AI 大模型平台的技能仓库。一个仓库维护多个 skill，公共模板、渲染脚本和规范放在 `shared/`，每个 skill 独立打包、独立打 tag。

## 目录

```text
skills/
  hx-code-review/           代码评审 skill
  hx-impact-analysis/       影响范围分析 skill
  hx-java-decompile/        离线 jar 反编译与结构索引 skill
  hx-gateway-analysis/      Spring Cloud Gateway 网关注解与请求链路分析 skill
  hx-architecture-analysis/ Java/Spring 项目架构四阶段分析 skill
  hx-java-bank-security-audit/ 香港手机银行 Java 后端代码安全审计 skill
shared/                 公共脚本、模板和文档
scripts/                仓库级校验与打包入口
.github/workflows/      CI
```

## 快速开始

```bash
cd ~/Workspace/projects/ai-skills
python3.12 -m venv .venv
.venv/bin/pip install -r skills/hx-code-review/requirements.txt
.venv/bin/pip install -r skills/hx-impact-analysis/requirements.txt

# 校验并跑测试
make test

# 打包
make package SKILL=hx-code-review
make package SKILL=hx-impact-analysis

# 代码评审
.venv/bin/python skills/hx-code-review/scripts/review.py \
  --repo /path/to/java-project \
  --base origin/master \
  --head HEAD \
  --out review-output

# 影响范围分析
.venv/bin/python skills/hx-impact-analysis/scripts/analyze.py \
  --repo /path/to/java-project \
  --base origin/master \
  --head HEAD \
  --out impact-output

# 新旧流程对比（同仓库并存）
.venv/bin/python skills/hx-impact-analysis/scripts/analyze.py \
  --mode flow-compare \
  --repo /path/to/java-project \
  --flow flow.yaml \
  --out flow-output

# jar 包反编译（内置 CFR，可离线）
python3.12 skills/hx-java-decompile/scripts/decompile.py app.jar -o decompile-output
# 额外产出可读源码（只改变量名，带护栏校验）
python3.12 skills/hx-java-decompile/scripts/decompile.py app.jar -o decompile-output --readable
# 解析依赖并生成可编译 Maven 工程
python3.12 skills/hx-java-decompile/scripts/decompile.py app.jar -o decompile-output --with-deps
# 无 Python 环境：纯 Shell 一键反编译
bash skills/hx-java-decompile/scripts/decompile.sh app.jar decompile-output
```

### 提示型 skill（无 CLI）

`hx-gateway-analysis`、`hx-architecture-analysis` 与 `hx-java-bank-security-audit` 是**提示型** skill：不含命令行入口，靠 SKILL.md 与 `references/` 约束 AI 的取证流程，只做静态分析，不执行构建、不修改业务代码。

```bash
# 打包后导入平台
make package SKILL=hx-gateway-analysis
make package SKILL=hx-architecture-analysis
make package SKILL=hx-java-bank-security-audit
```

- `hx-gateway-analysis`：过滤器链 order 顺序表、路由表、EventLoop 阻塞与响应式陷阱、鉴权限流灰度改造。不适用于 MVC 项目
- `hx-architecture-analysis`：四阶段（骨架 → 链路 → 模式 → 重构），产出带 `文件:L行号` 证据的架构报告。不适用于网关（用 hx-gateway-analysis）与仅剩 jar 的场景（用 hx-java-decompile）
- `hx-java-bank-security-audit`：20 维度白盒安全审计（注入、越权、交易逻辑、并发事务、配置密钥、MQ、批处理等），六阶段流程，产出中文检测报告与 Excel 缺陷台账。全程静态：不发请求、不打靶

三者均要求可视化只用**手写内嵌 SVG**，禁止外部 CDN，保证内网断网可打开。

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

impact-output/
  impact-report.md
  impact-report.html
  impact-findings.xlsx
  impact.json
  change-context.json
  diff.patch

flow-output/                 # --mode flow-compare
  flow-compare-report.md
  flow-compare-report.html
  flow-compare-findings.xlsx
  flow-compare.json
  manifest.json
```

三种报告格式共用结构化 JSON，避免数字和结论不一致。真实变更校准记录：

- 代码评审：`skills/hx-code-review/docs/calibration-mall.md`
- 影响范围分析：`skills/hx-impact-analysis/docs/calibration-mall.md`

## Skill 发布

每个 skill 独立版本、独立 tag：

```bash
make release SKILL=hx-code-review VERSION=1.0.3
make release SKILL=hx-impact-analysis VERSION=0.1.0
```

发布流程见 `shared/docs/release.md`。

## 约束

- 不自动修改业务代码；
- 没有证据的问题不进入正式清单；
- 跨仓、动态调用、运行时配置等无法确认的内容标记为“未覆盖/待确认”；
- 模板、schema、renderer 分别记版本，输出 `manifest.json` 可追溯。
