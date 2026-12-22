---
name: hx-java-decompile
description: 离线反编译 jar/war/aar/class，输出可读 Java 源码、类清单、包结构和入口候选；支持变量改名和可选的大模型辅助命名。用户说反编译 jar、看 jar 源码、分析三方 SDK 或遗留包时使用。
version: 0.9.0
schema_version: "1.0"
template_version: 0.2.0
runtime: python3
dependencies: []
---

# hx-java-decompile

## 一句话说明

输入一个没有源码的 jar 包，输出可读的 Java 源码、类清单和结构索引，供后续定位接口、加解密、校验逻辑或依赖冲突。

## 平台执行方式

平台以本 `SKILL.md` 为准，不需要额外的 `skill.yaml`。

- **支持 Python**：执行 `scripts/decompile.py`，一次完成解包、反编译和索引；
- **不支持 Python**：按“手工执行”一节的命令直接调用技能内置的 `vendor/cfr.jar`；
- **只有大模型、没有文件系统**：本技能不适用，需要先由平台提供 jar 文件或反编译产物。

技能内置 CFR 0.152（`vendor/cfr.jar`，MIT 协议），全程离线，不访问外网。运行环境只要求 JDK 17+。

## 何时使用

- 分析三方 SDK、中间件客户端、加密机的 Java 包，确认版本、接口和实现；
- 接手无源码的遗留系统，需要还原业务逻辑和调用链；
- 排查依赖冲突：确认某个类到底来自哪个 jar、内部实现是什么；
- 分析被 ProGuard/Allatori 混淆的 Java 包，先恢复结构再定位关键逻辑。

不适用：

- Android APK/DEX 直接分析（先用 jadx 转成 jar，再用本技能）；
- .NET 程序集、C/C++ 原生库；
- 壳加固样本，需要先脱壳拿到标准 class，再进入本技能。

## 输入

| 参数 | 必填 | 默认 | 说明 |
|---|---|---|---|
| input | 是 | - | `.jar`、`.war`、`.ear`、`.zip`、`.aar`、`.class` |
| out | 否 | `decompile-output` | 输出目录 |
| list_only | 否 | false | 只解包和生成索引，不反编译，适合大包先摸底 |
| cfr | 否 | `vendor/cfr.jar` | CFR 路径，可用环境变量 `CFR_JAR` 覆盖 |
| java | 否 | `JAVA_HOME` 或 PATH | java 可执行文件路径 |
| max_packages | 否 | 15 | 索引中展示的顶层包数量 |
| readable | 否 | false | 额外产出 `sources-readable/`：规则改名 + 护栏校验 |
| keep_comments | 否 | false | 保留 CFR 行号注释 |
| llm_export | 否 | - | 导出模型改名请求包，如 `out/llm-request.json` |
| llm_import | 否 | - | 导入模型返回的改名映射，支持单个 JSON 或多个 JSON 所在目录 |
| with_deps | 否 | false | 解析内嵌依赖，生成可编译 Maven 工程和本地仓库 |
| decompile_deps | 否 | - | 按文件名子串反编译依赖，逗号分隔，如 `spring-core,mybatis` |
| fix_compile | 否 | false | 编译并自动修复泛型擦除导致的类型错误，自动启用 `with_deps` |
| fix_dry_run | 否 | false | 只输出修复计划，不修改源码 |
| keep_unpacked | 否 | false | 保留 `unpacked/`，默认处理后清理 |

## 执行

```bash
python3.12 scripts/decompile.py app.jar -o decompile-output
python3.12 scripts/decompile.py app.jar -o decompile-output --list-only
python3.12 scripts/decompile.py app.jar -o decompile-output --readable
python3.12 scripts/decompile.py app.jar -o decompile-output --readable --llm-export out/llm-request.json
python3.12 scripts/decompile.py app.jar -o decompile-output --readable --llm-import out/llm-map.json
# 解析依赖并生成可编译 Maven 工程
python3.12 scripts/decompile.py app.jar -o decompile-output --with-deps
# 同时按需反编译指定依赖
python3.12 scripts/decompile.py app.jar -o decompile-output --with-deps --decompile-deps spring-core,mybatis
# 生成工程后编译，并自动修复泛型擦除导致的可安全修复错误
python3.12 scripts/decompile.py app.jar -o decompile-output --fix-compile
# 依赖仓库默认放在输出目录同级的 repo/，多个工程自动共享；需要换位置时：
python3.12 scripts/decompile.py app.jar -o decompile-output --with-deps --repo-dir /data/m2-repo
# 只看修复计划，不改源码
python3.12 scripts/decompile.py app.jar -o decompile-output --fix-dry-run
# 简化 CFR 的 blockN 标签块（只处理安全模式）
python3.12 scripts/decompile.py app.jar -o decompile-output --readable --simplify
# 只统计可简化项，不修改源码
python3.12 scripts/decompile.py app.jar -o decompile-output --simplify-dry-run
# 无 Python 环境：纯 Shell 一键反编译（同样支持 --with-deps / --fix-compile）
bash scripts/decompile.sh app.jar decompile-output --fix-compile
```

输出：

```text
decompile-output/
  INDEX.md               # 类数、字节码版本、Main-Class、入口候选、顶层包、混淆提示
  decompile.json         # 结构化元数据，含 fat jar/多版本/签名/内嵌 jar/警告/可读性统计
  classes.txt            # 全部类路径清单
  sources/               # CFR 还原的 Java 源码（未生成工程时）
  sources-readable/      # 使用 --readable 时唯一保留的源码目录，sources/ 会被清理
  src/main/java/         # --with-deps 生成工程后的源码目录（标准 Maven 布局）
  src/main/resources/    # --with-deps 生成工程后的资源目录
  sources-deps/          # --decompile-deps 按需还原的依赖源码
  readable-report.json   # 每个文件改了哪些名字、校验结果、回滚原因
  dependencies.json      # Python 版依赖坐标、来源和统计
  dependencies.tsv       # Shell 版依赖坐标、来源
  pom.xml                # --with-deps 生成的可编译 Maven 工程
  compile-fixes.json     # --fix-compile 的修复记录、剩余错误和风险级别
  simplify-report.json   # --simplify 的标签块简化记录（改写/跳过数量与明细）
  local-repo/            # 仅 --repo-dir 指到工程内时的依赖仓库；默认在输出目录同级 repo/
  install-to-m2.sh       # 可选：把依赖装进 ~/.m2
  llm-request.json       # --llm-export 生成
  .rename-cache.json     # 模型改名映射缓存，重复分析复用
  unpacked/              # 仅 --keep-unpacked 时保留
  cfr.log                # CFR 执行日志
```

## 依赖与可编译工程

`--with-deps` 针对 fat jar / war：

1. 扫描 `BOOT-INF/lib`、`WEB-INF/lib` 下的依赖 jar；
2. 优先读 `META-INF/maven/**/pom.properties` 获取准确坐标，缺失时退回 manifest，再退回文件名，并在 `dependencies.json` 标记来源；
3. 把依赖按 Maven 本地仓库布局写入输出目录同级的 `repo/`（可用 `--repo-dir` 改位置），在输出根目录生成 `pom.xml`，源码落到标准目录 `src/main/java/`；
4. 反编译时把依赖拼成 `--extraclasspath`，提升继承、泛型相关代码的还原质量；
5. 复制业务目录下的非 class 文件到 `src/main/resources/`；
6. 清理源码中的 Lombok import 和 `@Generated`（反编译代码已包含生成后的方法，保留注解反而编译冲突）；
7. 生成 `install-to-m2.sh`，可选把依赖装进 `~/.m2`。

### 依赖仓库位置（默认共享）

默认不再在每个工程里放一份 `local-repo/`，而是把依赖仓库放到**输出目录同级**的 `repo/`，多个反编译工程自动共用：

```text
work/
  repo/          # 依赖仓库，多工程共用，只存一份
  out-a/         # 第一次反编译：新增 58 个
  out-b/         # 第二次反编译：复用 58 个
```

- `pom.xml` 中写成相对路径 `file://${project.basedir}/../repo`，只依赖 pom 与仓库的相对位置，工作目录/用户名/盘符变化都不影响解析；
- 同坐标 jar 已存在且大小一致时直接复用，输出打印「新增 X 个，复用 Y 个」；
- 拷贝工程到内网时，把 `repo/` 与工程目录按原相对位置一起拷贝即可，无需改 pom；
- `decompile.json` 的 `repo` 字段记录 `path`/`url`/`external`/`added`/`reused`；
- 想放别处用 `--repo-dir DIR`：传相对路径按 cwd 解析，传绝对路径时 pom 写绝对 `file:` URI；
- 想回到工程自包含，用 `--repo-dir <输出目录>/local-repo`，pom 会写成 `file://${project.basedir}/local-repo`；
- Shell 版规则一致（默认同样使用 `输出目录/../repo`）。

注意：默认会在输出目录的父目录创建 `repo/`，如果输出目录本身放在 `/tmp` 之类位置，仓库也会落在那里；清理时要连同 `repo/` 一起处理。

编译：

```bash
cd decompile-output
mvn compile                 # 依赖走 local-repo
mvn -o compile              # 仅当依赖已通过 install-to-m2.sh 装入 ~/.m2
```

已知限制：

- CFR 会丢失部分泛型信息，`Map`、`Collectors.toMap` 等位置可能出现 `Object` 类型错误，属于反编译固有损失，不做自动改写；
- Lombok 只清理 import 和注解，不恢复 `@Builder` 等生成的构建器语义；
- 依赖坐标来自 manifest 或文件名时可能不准确，已在 `dependencies.json` 标注 `source`；
- 编译需要本机已有 Maven 及编译器插件；离线环境请先准备插件缓存。

### 编译修复（--fix-compile）

生成工程后执行 `mvn compile`，只按白名单修复泛型擦除导致的错误：

| 规则 | 触发条件 | 改动 | 风险 |
|---|---|---|---|
| `generic-object-to-t` | `new Wrapper<Object>` 出现在返回 `Wrapper<T>` 的方法 | 改为 `new Wrapper<T>` | 安全 |
| `object-cast-to-t` | `Object` 无法转换为 `T` | 补 `(T)` 转型 | unchecked |
| `tomap-cast` | `Collectors.toMap` 推断为 `Object`，目标是 `Map<K,V>` | 补 `(Map<K,V>)` 转型 | unchecked |
| `widen-collection-args` | 泛型推断上下界冲突 | 把局部集合的类型参数放宽到目标类型 | 安全 |

- 每处改动写入 `compile-fixes.json`，包含文件、行号、原代码、新代码和风险级别；
- 修完重新编译；如果错误数增加，自动全部回滚；
- `cannot find symbol`、原始类型导致的 lambda 推断错误不在白名单，保留为 `unresolved`，需人工处理；
- 典型例子：`DiagnosticCollector diagnostics = new DiagnosticCollector();` 是原始类型，后续 `d.getKind()` 会被推断成 `Object` 并连续报错，补成 `DiagnosticCollector<JavaFileObject> diagnostics = new DiagnosticCollector<>();` 即可；
- `--fix-dry-run` 只输出计划，不改源码；
- 所有改动只涉及类型标注和泛型转型，不改变语句结构和运行时行为。

Shell 版提供相同的 `--fix-compile` / `--fix-dry-run`，规则与 Python 版一致，修复记录为 `compile-fixes.tsv`（制表符分隔），错误数增加时同样整批回滚。两版规则需同步维护。

### 已知限制：CFR 丢失 try/finally

CFR 可能把 `try/finally` 还原成带 `blockN:` 标签的普通代码块，日志会出现 `Removed try catching itself - possible behaviour change`。表现是：

- `未报告的异常错误 java.io.IOException；必须对其进行捕获或声明`（`Files.writeString`、`getInputStream`、`InputStream.close` 等）
- 调用方同时报 `java.lang.Exception` 未处理

这类问题不在 `--fix-compile` 的白名单里，需要人工处理：

1. 给抛出异常的方法补 `throws Exception`，或
2. 在调用处补 `try/catch`，按原逻辑返回业务错误，
3. 注意 `--readable` 改名可能改变 `blockN` 内的局部变量名，修复前先确认变量含义。

重新反编译会覆盖手工修复，建议把补丁点记录到单独文件，或在修复完成后以该工程为准继续分析。

### blockN 标签块简化（`--simplify`）

CFR 无法还原 `try/finally` 时会生成 `blockN: { ... break blockN; ... }`，可读性差。`--simplify` 只做两种可证明等价的重写：

1. 纯标签块（块内没有 `break blockN`）：去掉标签；没有变量作用域风险时连多余的花括号一起去掉并整体左移缩进；
2. 顶层单个 `if (cond) break blockN;` 守卫：反转为 `if (!cond) { 剩余代码 }`，同样去掉外层多余花括号。

块内声明了局部变量时不会无条件保留花括号：只有当前置声明与其他代码同名、去掉后会重复定义，才保留一对 `{ }` 维持原作用域。

以下情况一律跳过并计入 `skipped`，不改动源码：

- 存在多个 `break`；
- `break` 位于 `try`、`if`、循环等嵌套结构内（改写会破坏 `try/catch` 配对）；
- 无法匹配守卫格式的其他跳转；
- 块内出现文本块（`"""`），避免调整缩进时改动字符串内容。

建议先 `--simplify-dry-run` 看统计，再执行 `--simplify`；结果写入 `simplify-report.json`。该能力目前仅 Python 版提供，Shell 版保留原始标签块。

## 无 Python 环境（纯 Shell）

适用：本地只有 JDK 和 Bash，没有 Python、也没有大模型。

```bash
bash scripts/decompile.sh app.jar [输出目录]
bash scripts/decompile.sh app.jar [输出目录] --with-deps
bash scripts/decompile.sh app.jar [输出目录] --list-only
bash scripts/decompile.sh app.jar [输出目录] --java /path/to/java --cfr /path/to/cfr.jar
```

- 依赖：bash、java、unzip（没有 unzip 时回退到 jar 解包）；
- 产出：`INDEX.md`、`classes.txt`、`entry-candidates.txt`、`sources/`、`decompile.log`；
- fat jar / war / aar 处理与 Python 版一致：只反编译业务类，统计内嵌依赖 jar；
- 支持单个 `.class`、含空格的路径；
- `--with-deps` 生成标准 Maven 布局：`src/main/java/`、`src/main/resources/`、根目录 `pom.xml`、`local-repo/`、`install-to-m2.sh`，并清理 Lombok；
- 默认清理 `unpacked/`，需要时加 `--keep-unpacked`；
- 支持 `--with-deps`（依赖解析、`pom.xml`、`local-repo`、资源复制、Lombok 清理）和 `--fix-compile`（同样的四类编译修复规则，报告为 `compile-fixes.tsv`）；
- 不支持 `--readable`、LLM 导出/导入和护栏校验，需要这些能力时改用 Python 版。

## 可读性处理（低风险）

### 规则

1. 改写只发生在 `sources-readable/`；`--readable` 完成后会清理 `sources/`，原始字节码仍在 jar 内，随时可重新反编译；
2. 只允许三类改动：按类型重命名 `varN`/`argN`、按用法推导名字（`setPaperId(var2)` → `paperId`）、删除行号注释；
3. 每个文件改写后必须通过护栏校验，否则整文件回滚：
   - 字符串/数字/字符字面量序列不变；
   - 标识符替换为占位符后的 token 序列不变；
   - 只允许标识符名称变化。
4. 不允许改方法体、控制流、条件判断，不允许把 `Iterator` 循环改成 for-each；
5. 同名冲突直接跳过，不硬改。

### 模型接入（可选，skill 方式）

脚本不联网、不调用 API，模型通过 skill 流程参与：

1. `--llm-export out/llm-request.json`：导出精简请求，只含类名、方法签名、`varN` 声明和用法片段；
2. 模型只返回 JSON 映射，不得返回代码、补丁或解释：
   ```json
   {"com.exam.JudgeService": {"var2": "questionIds"}}
   ```
3. `--llm-import out/llm-map.json`：脚本校验「类存在、旧名确实是该类变量、新名合法且无冲突」，非法条目直接丢弃；
4. 映射写入 `.rename-cache.json`，后续反编译自动复用，不重复询问模型；
5. 模型不可用或超时不阻塞主流程，规则命名结果照常产出，报告标记 `llm_status`。

最小示例：

```bash
# 1. 反编译并导出待命名变量
python3.12 scripts/decompile.py app.jar -o out --readable --llm-export out/llm-request.json
# 2. 模型读取 out/llm-request.json，只输出映射，保存为 out/llm-map.json
# 3. 导入映射（也可传包含多个映射文件的目录）
python3.12 scripts/decompile.py app.jar -o out --readable --llm-import out/llm-map.json
```

## 分析流程

### 1. 先看索引，不要一上来读源码

读 `INDEX.md` 确认四件事：类数量、字节码版本、入口候选、是否混淆。大包先跑 `--list-only`，确认结构值得展开再反编译。

### 2. 定位入口和关键类

- `Main-Class` 是启动类，直接从 `sources/`（生成工程后为 `src/main/java/`，或 `sources-readable/`）里读；
- 服务端包没有 Main-Class 时，从配置文件和框架注解入手：`@RestController`、`@RequestMapping`、`@Service`、`@Configuration`；
- 从字符串常量切入最有效：`grep -rn "http" sources/ | head`、`grep -rn "decrypt\|encrypt\|sign" sources/`；
- 需要看某个方法真实调用时，用 `javap` 对 `unpacked/` 下的 class 交叉验证：

```bash
javap -p -c unpacked/com/example/Main.class
```

### 3. 处理 Spring Boot fat jar

fat jar 的业务类在 `BOOT-INF/classes/`，依赖在 `BOOT-INF/lib/*.jar`。本技能默认只反编译主包业务类；需要看某个依赖时，单独把该 jar 取出来再跑一次：

```bash
unzip -p app.jar BOOT-INF/lib/xxx-1.0.0.jar > /tmp/xxx.jar
python3.12 scripts/decompile.py /tmp/xxx.jar -o decompile-xxx
```

### 4. 处理混淆

`INDEX.md` 中混淆占比超过 30% 时，类名基本是 `a`、`b`、`c`，不要按名字找逻辑：

1. 先 `grep` 明文提示语、URL、错误码、配置键，找到引用它的类；
2. 沿调用链反向恢复语义，把关键类在 `decompile.json` 之外单独记一份「混淆名 → 业务含义」对照；
3. 字符串加密（Allatori 的 `StringEncryptor`、ZKM 的 `com.zelix.*`）需要先定位解密算法，静态复刻或用 JDB 动态取明文；
4. 有加固壳（JD-GUI 打开空白、`javap` 报文件头异常）时先脱壳，本技能只处理标准 class。

### 5. 校验反编译结果

反编译不是无损还原，以下情况必须对照 `javap -c -p` 字节码确认：

- 语法错乱、`goto`/label 混乱：控制流被优化；
- 出现 `lambda$xxx$0` 合成方法：读 `javap -v -p` 的 BootstrapMethods 表；
- Multi-Release jar：同一类在 `META-INF/versions/N/` 下有多份，按目标 JDK 选层；
- `javap` 报 `unsupported class file version`：class 版本高于本机 JDK，需要装更新的 JDK；
- 还原出的 `.java` 数量少于 class 数量是正常的：`$Builder`、`$1` 这类内部类会被合并到外部类文件中。

## 手工执行

Python 不可用时，用内置 CFR 直接反编译：

```bash
mkdir -p out/unpacked out/sources
unzip -o app.jar -d out/unpacked
java -jar vendor/cfr.jar app.jar --outputdir out/sources
jar tf app.jar | head -50
unzip -p app.jar META-INF/MANIFEST.MF
```

单个类：

```bash
java -jar vendor/cfr.jar out/unpacked/com/example/Main.class --outputdir out/sources
javap -p -c out/unpacked/com/example/Main.class
```

## 降级

| 情况 | 行为 |
|---|---|
| 没有 java / JDK 版本过低 | 停止，提示安装 JDK 17+ 或用 `--java` 指定 |
| Python 不可用 | 走“手工执行”，CFR 仍然离线可用 |
| 包太大（类数超过 2 万） | 先 `--list-only`，再按包范围拆分 jar 分批反编译 |
| CFR 部分类失败 | 保留已产出源码，失败清单看 `cfr.log`，关键类换 CFR 单独重试 |
| 输出为空 | 判断是否为加固包或 class 版本过高，给出结论而不是猜测 |

## 边界

- 只做静态反编译，不做动态调试、脱壳和破解；
- 不自动修改业务代码；
- 可读性处理只改标识符，不修方法体、控制流和业务逻辑；
- 反编译结果与原语义可能存在差异，涉及授权、加密、签名的结论必须标注「需字节码/动态验证」；
- 分析结论必须给出类名、方法名和文件路径作为证据。

## 版本

- skill：0.5.1
- schema：1.0
- 模板：0.2.0
- 反编译引擎：CFR 0.152（内置，MIT）
