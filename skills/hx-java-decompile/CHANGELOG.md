# hx-java-decompile 变更记录

## 0.9.0 - 2026-12-14

- 默认改为共享依赖仓库：仓库落在输出目录同级的 `repo/`，多个反编译工程自动共用，工程内不再生成 `local-repo/`；
- `pom.xml` 的 `<repository>` 默认写成相对路径 `file://${project.basedir}/../repo`，跨工作目录、换机器只要保持相对位置即可解析；
- `--repo-dir DIR` 仍可覆盖仓库位置：相对路径按 cwd 解析后写相对引用，绝对路径仍写绝对 `file:` URI；
- 需要工程自包含时传 `--repo-dir <输出目录>/local-repo`，pom 自动回退为 `${project.basedir}/local-repo`；
- `decompile.json` 的 `repo` 字段增加 `url`；Python 版与 Shell 版行为一致。

## 0.8.0 - 2026-12-14

- 新增 `--repo-dir DIR`：把依赖仓库固定到指定目录，多个反编译工程共享同一份依赖，避免每个工程都复制 50MB+ 的 jar；
- 共享仓库中已存在且大小一致的构件直接复用，不重复复制，输出打印「新增 X 个，复用 Y 个」；
- 使用共享仓库时工程内不再生成 `local-repo/`，`pom.xml` 的 `<repository>` 改为该目录的绝对 `file:` URI，`mvn -o` 仍可离线编译；
- `decompile.json` 增加 `repo` 字段（`path`/`external`/`added`/`reused`），`INDEX.md` 标注仓库位置；
- Python 版与 Shell 版行为一致。

## 0.7.1 - 2026-12-14

- `--simplify` 去掉标签后同步清理多余的花括号，并按缩进层级整体左移，不再留下 `{ ... }` 冗余块；
- 花括号是否保留改为按变量作用域判断：只有块内声明与其他代码同名、去掉后会重复定义时才保留 `{ }`；
- 块内出现文本块（`"""`）时跳过改写，避免调整缩进改动字符串内容；
- 补充单测覆盖去花括号、同名冲突保留花括号、守卫改写后的缩进。

## 0.7.0 - 2026-12-14

- 新增 `--simplify` / `--simplify-dry-run`：简化 CFR 生成的 `blockN` 标签块；
- 只处理两种等价结构：纯标签块去标签、顶层单个 `if (cond) break blockN;` 反转为 `if (!cond)`；
- 嵌套在 `try`/`if`/循环内的 `break`、多 `break` 场景自动跳过，避免破坏 `try/catch` 配对；
- 统计与明细写入 `simplify-report.json`；Shell 版暂不支持该参数。

## 0.6.1 - 2026-12-14

- 修复反编译后中文变成 `\u6d4b` 转义的问题：CFR 增加 `--hideutf false`，并显式指定 `--outputencoding UTF-8`；
- Python 版与 Shell 版同步修改，`--decompile-deps` 的依赖反编译同样生效；
- 已有输出需要重新反编译才能恢复中文；
- 补充已知限制：CFR 可能丢失 `try/finally` 并产生未捕获 `IOException`，需人工补 `throws` 或 `try/catch`，详见 SKILL.md。

## 0.6.0 - 2026-12-14

- `--with-deps` 改为标准 Maven 布局：源码输出到 `src/main/java/`，资源输出到 `src/main/resources/`，`pom.xml` 不再覆盖 `sourceDirectory` 和 `resources`；
- `--readable` 与 `--with-deps` 同时使用时，改名后的源码直接落到 `src/main/java/`，不再保留 `sources-readable/`；
- `--fix-compile` 的修复目录同步改为 `src/main/java/`；
- Python 版与 Shell 版行为保持一致；
- 兼容性说明：生成工程后不再存在 `sources/`、`resources/` 目录，读取脚本请改用 `src/main/java/`、`src/main/resources/`。

## 0.5.1 - 2026-12-11

- Shell 版新增 `--fix-compile` / `--fix-dry-run`，支持与 Python 版相同的四类编译修复规则；
- 修复记录输出为 `compile-fixes.tsv`，改前备份，错误数增加时整批回滚；
- Shell 版实测 `java-exam.jar`：编译错误 9 处降到 2 处，与 Python 版结果一致；
- 两版规则需同步维护。

## 0.5.0 - 2026-12-11

- 新增 `--fix-compile`：生成工程后执行编译，按白名单修复泛型擦除导致的类型错误；
- 支持 `generic-object-to-t`、`object-cast-to-t`、`tomap-cast`、`widen-collection-args` 四类规则；
- 修复后重新编译，错误数增加时自动全部回滚；
- 每处改动写入 `compile-fixes.json`，标注 unchecked 风险，未修复项输出到 `unresolved`；
- 新增 `--fix-dry-run`：只输出修复计划，不修改源码；
- 实测 `java-exam.jar`：编译错误 9 处降到 2 处，只剩 `JudgeService` 的原始类型 lambda 推断问题需人工处理；
- Shell 版不提供自动修复，避免无类型解析下的误改。

## 0.4.1 - 2026-12-11

- Maven 工程改为输出根目录：`pom.xml`、`local-repo/`、`resources/`，不再生成 `project/`；
- `pom.xml` 的 `sourceDirectory` 自动指向 `sources/` 或 `sources-readable/`，避免复制第二份源码；
- `--readable` 只保留 `sources-readable/`，完成后清理 `sources/`；
- `unpacked/` 默认处理后清理，新增 `--keep-unpacked` 保留；
- Shell 版新增 `--with-deps`：依赖解析、本地仓库、`pom.xml`、资源复制、Lombok 清理、`--extraclasspath`；
- Shell 版新增 `--keep-unpacked`，默认与 Python 版一致清理解包目录；
- `dependencies.tsv` 记录 Shell 版依赖坐标与来源。

## 0.4.0 - 2026-12-11

- 新增 `--with-deps`：解析 `BOOT-INF/lib`、`WEB-INF/lib` 依赖，生成 `dependencies.json` 和可编译 Maven 工程；
- 依赖坐标优先读取 `META-INF/maven/**/pom.properties`，缺失时回退 manifest 和文件名，并标注来源；
- 按 Maven 本地仓库布局生成 `project/local-repo/`，配套 `pom.xml` 和 `install-to-m2.sh`；
- CFR 增加 `--extraclasspath`，反编译时带上依赖，改善继承与泛型还原；
- 复制非 class 资源到 `project/src/main/resources/`，源码复制到 `project/src/main/java/`；
- 生成工程时清理 Lombok import 和注解，避免与已反编译的生成方法冲突；
- 新增 `--decompile-deps`：按文件名子串反编译指定依赖到 `sources-deps/`；
- 实测 `java-exam.jar`：58 个依赖全部解析，工程可编译到仅剩 6 个文件因泛型信息丢失报错。

## 0.3.0 - 2026-12-11

- 新增 `scripts/decompile.sh`：纯 Shell 一键反编译，不依赖 Python 和大模型；
- 依赖仅 bash、java、unzip，兼容 macOS 自带 bash 3.2；
- 支持 jar/war/ear/aar/zip/class，fat jar/war 自动打包业务类后交给 CFR；
- 生成 `INDEX.md`、`classes.txt`、`entry-candidates.txt`，包含字节码版本、入口候选、顶层包、内嵌 jar 数和混淆提示；
- 支持 `--list-only`、可选 `--java` / `--cfr`、含空格路径。

## 0.2.1 - 2026-12-11

- `--llm-import` 支持传入目录，自动合并多个映射文件，并跳过导出请求文件；
- 映射文件缺失、JSON 格式错误、误传请求文件时给出可读报错和退出码 2；
- `--llm-import` 在反编译前预校验，避免跑完才失败；
- SKILL.md 补最小示例和触发关键词，修正 `decompile.json` 中过期的版本号。

## 0.2.0 - 2026-12-10

- 新增 `--readable`：产出 `sources-readable/`，只做标识符改名，原始 `sources/` 保持只读；
- 规则改名：`Iterator` → `it`、`StringBuilder` → `sb`、`Map.Entry` → `entry` 等，冲突即跳过；
- 用法定名：`setPaperId(var2)` → `paperId`、`this.userId = var2` → `userId`；
- 护栏校验：字面量序列与 token 结构不变才落盘，否则整文件回滚并在 `readable-report.json` 记录；
- 新增 `--llm-export` / `--llm-import`：脚本不联网，由 skill 流程中的模型产出 JSON 改名映射；
- 模型映射按「类名 + 变量名」校验，非法条目丢弃，结果写入 `.rename-cache.json` 复用；
- 固化 CFR 可读性参数：关闭行号注释（可用 `--keep-comments` 保留）、保留 switch/try-with-resources 语法糖。

## 0.1.0 - 2026-12-09

- 首版：离线反编译 jar/war/aar/class，内置 CFR 0.152，无外网依赖；
- 自动解包并生成 `INDEX.md`、`decompile.json`、`classes.txt`；
- 识别 Spring Boot fat jar、war、Multi-Release jar、签名、内嵌 jar、Main-Class；
- 按类名短名比例给出混淆提示，并输出字节码版本；
- 支持 `--list-only` 快速摸底和大包分批处理。
