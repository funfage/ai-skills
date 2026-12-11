# hx-java-decompile 变更记录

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
