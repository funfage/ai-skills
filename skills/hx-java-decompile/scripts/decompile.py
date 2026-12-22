#!/usr/bin/env python3
"""hx-java-decompile 主入口：解包 jar/war/aar/class，调用离线 CFR 还原源码并生成结构索引。"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from compile_fix import fix_compile, write_report

SKILL_VERSION = "0.9.0"
SKILL_DIR = Path(__file__).resolve().parent.parent
ARCHIVE_SUFFIXES = {".jar", ".war", ".ear", ".aar", ".zip"}
OBFUSCATED_NAME = re.compile(r"^[A-Za-z]{1,2}(\$\d+)?$")


class PreflightError(RuntimeError):
    """输入或运行环境不满足要求。"""


def find_cfr(explicit: str | None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env = os.environ.get("CFR_JAR")
    if env:
        candidates.append(Path(env).expanduser())
    candidates.append(SKILL_DIR / "vendor" / "cfr.jar")
    candidates.append(Path.cwd() / "cfr.jar")
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise PreflightError(
        "找不到 CFR：用 --cfr 指定 cfr.jar，或设置 CFR_JAR，"
        "或确认技能目录下 vendor/cfr.jar 存在"
    )


def find_java(explicit: str | None) -> str:
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_dir():
            path = path / "bin" / "java"
        if path.is_file():
            return str(path)
        raise PreflightError(f"--java 指定的程序不存在：{path}")
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = Path(java_home) / "bin" / "java"
        if candidate.is_file():
            return str(candidate)
    java = shutil.which("java")
    if not java:
        raise PreflightError("找不到 java，请安装 JDK 17+，或用 --java 指定 java 可执行文件")
    return java


def safe_extract(archive: Path, target: Path) -> None:
    """解压 zip 容器，拒绝绝对路径和 .. 穿越。"""
    target.mkdir(parents=True, exist_ok=True)
    root = target.resolve()
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = info.filename
            if not name or name.endswith("/"):
                continue
            dest = (target / name).resolve()
            if dest != root and root not in dest.parents:
                raise PreflightError(f"压缩包包含非法路径：{name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)


def read_manifest(unpacked: Path) -> dict[str, str]:
    manifest = unpacked / "META-INF" / "MANIFEST.MF"
    if not manifest.is_file():
        return {}
    result: dict[str, str] = {}
    key: str | None = None
    for line in manifest.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith(" ") and key:
            result[key] += line[1:]
            continue
        if ":" in line:
            key, value = line.split(":", 1)
            key = key.strip()
            result[key] = value.strip()
        else:
            key = None
    return result


def java_version_hint(unpacked: Path, classes: list[str]) -> str | None:
    for relative in classes:
        path = unpacked / relative
        try:
            header = path.read_bytes()[:8]
        except OSError:
            continue
        if len(header) < 8 or header[:4] != b"\xca\xfe\xba\xbe":
            continue
        major = int.from_bytes(header[6:8], "big")
        return f"class major {major}，约 Java {major - 44}"
    return None


def analyze_archive(unpacked: Path, max_packages: int) -> dict:
    all_classes = sorted(
        path.relative_to(unpacked).as_posix() for path in unpacked.rglob("*.class")
    )
    multi_release = [name for name in all_classes if name.startswith("META-INF/versions/")]
    base_classes = [name for name in all_classes if not name.startswith("META-INF/versions/")]

    scope_prefix = ""
    for candidate in ("BOOT-INF/classes/", "WEB-INF/classes/"):
        if any(name.startswith(candidate) for name in base_classes):
            scope_prefix = candidate
            break
    if scope_prefix:
        scoped_classes = [
            name[len(scope_prefix) :] for name in base_classes if name.startswith(scope_prefix)
        ]
    else:
        scoped_classes = base_classes
    root_class_count = len(base_classes) - len(scoped_classes)

    package_counter = Counter()
    obfuscated = 0
    for relative in scoped_classes:
        parts = relative.split("/")
        package = ".".join(parts[:-1]) if len(parts) > 1 else "(默认包)"
        package_counter[package] += 1
        simple = Path(parts[-1]).stem.split("$")[0]
        if OBFUSCATED_NAME.match(simple):
            obfuscated += 1

    manifest = read_manifest(unpacked)
    nested = sorted(path.relative_to(unpacked).as_posix() for path in unpacked.rglob("*.jar"))
    entry_candidates: list[str] = []
    if manifest.get("Main-Class"):
        entry_candidates = [
            name
            for name in base_classes
            if name[: -len(".class")].replace("/", ".") == manifest["Main-Class"]
        ]
    entry_candidates += [
        scope_prefix + name
        for name in scoped_classes
        if name.endswith("Application.class") and "$" not in name
    ]

    meta_inf = unpacked / "META-INF"
    signed = meta_inf.is_dir() and any(
        path.suffix.upper() in {".SF", ".RSA", ".DSA", ".EC"}
        for path in meta_inf.iterdir()
        if path.is_file()
    )
    ratio = round(obfuscated / len(scoped_classes), 3) if scoped_classes else 0.0
    return {
        "class_count": len(scoped_classes),
        "root_class_count": root_class_count,
        "multi_release_class_count": len(multi_release),
        "main_class": manifest.get("Main-Class", ""),
        "entry_candidates": sorted(set(entry_candidates)),
        "is_fat_jar": any(name.startswith("BOOT-INF/classes/") for name in base_classes)
        or any(name.startswith("BOOT-INF/lib/") for name in nested),
        "is_war": any(name.startswith("WEB-INF/classes/") for name in base_classes),
        "signed": signed,
        "nested_jars": nested,
        "top_packages": package_counter.most_common(max_packages),
        "obfuscated_classes": obfuscated,
        "obfuscation_ratio": ratio,
        "java_version_hint": java_version_hint(unpacked, base_classes),
        "classes": base_classes,
        "multi_release_classes": multi_release,
    }


def cfr_command(
    java: str,
    cfr: Path,
    source: Path,
    sources_dir: Path,
    keep_comments: bool = False,
    extra_classpath: list[Path] | None = None,
) -> list[str]:
    command = [
        java,
        "-jar",
        str(cfr),
        str(source),
        "--outputdir",
        str(sources_dir),
        "--silent",
        "true",
        "--hideutf",
        "false",
        "--outputencoding",
        "UTF-8",
        "--usenametable",
        "true",
        "--collectioniter",
        "true",
        "--stringbuilder",
        "true",
        "--tryresources",
        "true",
        "--decodestringswitch",
        "true",
        "--decodeenumswitch",
        "true",
        "--innerclasses",
        "true",
        "--renameillegalidents",
        "true",
    ]
    if not keep_comments:
        command += ["--comments", "false"]
    if extra_classpath:
        command += ["--extraclasspath", os.pathsep.join(str(path) for path in extra_classpath)]
    return command


def run_cfr(
    java: str,
    cfr: Path,
    source: Path,
    sources_dir: Path,
    log_path: Path,
    keep_comments: bool = False,
    extra_classpath: list[Path] | None = None,
) -> tuple[int, str]:
    sources_dir.mkdir(parents=True, exist_ok=True)
    command = cfr_command(java, cfr, source, sources_dir, keep_comments, extra_classpath)
    proc = subprocess.run(command, text=True, capture_output=True)
    log_path.write_text(
        "$ " + " ".join(command) + "\n\n" + proc.stdout + "\n" + proc.stderr,
        encoding="utf-8",
    )
    return proc.returncode, (proc.stderr or proc.stdout).strip()


def bundle_classes(directory: Path, target: Path) -> Path:
    """CFR 不支持目录输入，把 classes 目录重新打成临时 jar。"""
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(directory).as_posix())
    return target


def collect_dependency_jars(unpacked: Path) -> list[Path]:
    jars: list[Path] = []
    for sub in ("BOOT-INF/lib", "WEB-INF/lib"):
        directory = unpacked / sub
        if directory.is_dir():
            jars.extend(sorted(directory.glob("*.jar")))
    return jars


def sanitize_coord(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "-", value.strip())
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip(".-")
    return cleaned


def read_dependency_info(jar: Path) -> dict:
    group = artifact = version = ""
    source = ""
    try:
        with zipfile.ZipFile(jar) as archive:
            names = archive.namelist()
            props = sorted(
                name
                for name in names
                if re.match(r"META-INF/maven/[^/]+/[^/]+/pom\.properties$", name)
            )
            if props:
                values: dict[str, str] = {}
                for line in archive.read(props[0]).decode("utf-8", "replace").splitlines():
                    if "=" in line and not line.lstrip().startswith("#"):
                        key, value = line.split("=", 1)
                        values[key.strip()] = value.strip()
                group = values.get("groupId", "")
                artifact = values.get("artifactId", "")
                version = values.get("version", "")
                if group and artifact and version:
                    source = "pom.properties"
            if not source and "META-INF/MANIFEST.MF" in names:
                manifest = archive.read("META-INF/MANIFEST.MF").decode("utf-8", "replace")
                fields: dict[str, str] = {}
                key = ""
                for line in manifest.splitlines():
                    if line.startswith(" ") and key:
                        fields[key] += line.strip()
                    elif ":" in line:
                        key, value = line.split(":", 1)
                        key = key.strip()
                        fields[key] = value.strip()
                bundle = fields.get("Bundle-SymbolicName", "").split(";")[0].strip()
                if bundle:
                    artifact = bundle
                    version = fields.get("Bundle-Version", "")
                else:
                    artifact = fields.get("Implementation-Title", "")
                    version = fields.get("Implementation-Version", "")
                if artifact and version:
                    group = group or "local"
                    source = "manifest"
    except (zipfile.BadZipFile, KeyError, OSError):
        pass
    if not source:
        match = re.match(r"^(.*?)-(\d[^-]*(?:-[\w.]+)*)$", jar.stem)
        if match:
            artifact, version = match.group(1), match.group(2)
        else:
            artifact, version = jar.stem, "0"
        group = "local"
        source = "filename"
    group = sanitize_coord(group or "local") or "local"
    artifact = sanitize_coord(artifact) or sanitize_coord(jar.stem) or "dependency"
    version = sanitize_coord(version) or "0"
    return {
        "path": jar,
        "jar": jar.name,
        "groupId": group,
        "artifactId": artifact,
        "version": version,
        "source": source,
    }


def dependency_key(dependency: dict) -> tuple[str, str, str]:
    return dependency["groupId"], dependency["artifactId"], dependency["version"]


def unique_dependencies(dependencies: list[dict]) -> list[dict]:
    seen: set[tuple[str, str, str]] = set()
    result: list[dict] = []
    for dependency in dependencies:
        key = dependency_key(dependency)
        if key in seen:
            continue
        seen.add(key)
        result.append(dependency)
    return result


def java_release(class_root: Path | None) -> int:
    if class_root is None:
        return 17
    for path in sorted(class_root.rglob("*.class")):
        try:
            header = path.read_bytes()[:8]
        except OSError:
            continue
        if len(header) >= 8 and header[:4] == b"\xca\xfe\xba\xbe":
            major = int.from_bytes(header[6:8], "big")
            return max(major - 44, 8)
    return 17


def copy_resources(class_root: Path, target: Path) -> int:
    count = 0
    for path in sorted(class_root.rglob("*")):
        if not path.is_file() or path.suffix == ".class":
            continue
        destination = target / path.relative_to(class_root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        count += 1
    return count


def write_local_repo(repo: Path, dependencies: list[dict]) -> dict:
    """按 Maven 布局写入依赖仓库；已存在的同坐标构件直接复用，避免重复占用磁盘。"""
    added = reused = 0
    for dependency in dependencies:
        target = (
            repo
            / dependency["groupId"].replace(".", "/")
            / dependency["artifactId"]
            / dependency["version"]
        )
        target.mkdir(parents=True, exist_ok=True)
        jar_name = f"{dependency['artifactId']}-{dependency['version']}.jar"
        jar_path = target / jar_name
        source = dependency["path"]
        if jar_path.is_file() and jar_path.stat().st_size == source.stat().st_size:
            reused += 1
        else:
            shutil.copy2(source, jar_path)
            added += 1
        pom_path = target / f"{dependency['artifactId']}-{dependency['version']}.pom"
        if pom_path.is_file():
            continue
        pom = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<project xmlns="http://maven.apache.org/POM/4.0.0">\n'
            "  <modelVersion>4.0.0</modelVersion>\n"
            f"  <groupId>{dependency['groupId']}</groupId>\n"
            f"  <artifactId>{dependency['artifactId']}</artifactId>\n"
            f"  <version>{dependency['version']}</version>\n"
            "  <packaging>jar</packaging>\n"
            "</project>\n"
        )
        pom_path.write_text(pom, encoding="utf-8")
    return {"added": added, "reused": reused}


BASEDIR_URL_PREFIX = "file://${project.basedir}/"


def relative_repo_url(repo: Path, out_dir: Path) -> str:
    """把仓库目录写成相对 pom 位置的 file: URL：跨机器只要保持相对位置就能识别。"""
    try:
        rel = Path(os.path.relpath(repo, out_dir.resolve()))
    except ValueError:
        return repo.as_uri()
    return BASEDIR_URL_PREFIX + rel.as_posix()


def project_pom(
    artifact: str,
    release: int,
    dependencies: list[dict],
    repo_url: str = "file://${project.basedir}/local-repo",
) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<project xmlns="http://maven.apache.org/POM/4.0.0"',
        '         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"',
        '         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">',
        "  <modelVersion>4.0.0</modelVersion>",
        "  <groupId>decompiled</groupId>",
        f"  <artifactId>{artifact}</artifactId>",
        "  <version>1.0.0</version>",
        "  <packaging>jar</packaging>",
        "  <properties>",
        f"    <maven.compiler.release>{release}</maven.compiler.release>",
        "    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>",
        "  </properties>",
        "  <repositories>",
        "    <repository>",
        "      <id>local-deps</id>",
        f"      <url>{repo_url}</url>",
        "    </repository>",
        "  </repositories>",
    ]
    if dependencies:
        lines.append("  <dependencies>")
        for dependency in dependencies:
            lines += [
                "    <dependency>",
                f"      <groupId>{dependency['groupId']}</groupId>",
                f"      <artifactId>{dependency['artifactId']}</artifactId>",
                f"      <version>{dependency['version']}</version>",
                "    </dependency>",
            ]
        lines.append("  </dependencies>")
    lines += [
        "</project>",
        "",
    ]
    return "\n".join(lines)


def install_script(dependencies: list[dict], repo_prefix: str = "local-repo") -> str:
    lines = ["#!/usr/bin/env bash", "# 可选：把依赖安装到本机 ~/.m2，方便 IDE 直接识别", "set -eu", ""]
    for dependency in dependencies:
        jar = f"{repo_prefix}/{dependency['groupId'].replace('.', '/')}/{dependency['artifactId']}/{dependency['version']}/{dependency['artifactId']}-{dependency['version']}.jar"
        lines.append(
            "mvn install:install-file "
            f"-Dfile=\"{jar}\" "
            f"-DgroupId={dependency['groupId']} "
            f"-DartifactId={dependency['artifactId']} "
            f"-Dversion={dependency['version']} "
            "-Dpackaging=jar -DgeneratePom=true"
        )
    lines += ["", 'echo "本地依赖安装完成"', ""]
    return "\n".join(lines)


LOMBOK_IMPORT_LINE = re.compile(r"^\s*import\s+lombok(?:\.[\w]+)*(?:\.\*)?;\s*$", re.MULTILINE)
LOMBOK_COMMON = [
    "Data", "Getter", "Setter", "Builder", "Value", "ToString", "EqualsAndHashCode",
    "NoArgsConstructor", "AllArgsConstructor", "RequiredArgsConstructor", "Slf4j",
    "Log4j2", "Builder.Default", "Generated",
]


def strip_lombok(text: str) -> tuple[str, bool, bool]:
    """删除 lombok import 与注解，返回（新文本, 是否改动, 是否仍有残留）。"""
    imports = LOMBOK_IMPORT_LINE.findall(text)
    if not imports:
        return text, False, "lombok." in text
    names = set(re.findall(r"import\s+lombok\.([A-Za-z_$][\w$]*)", text))
    if not names:
        names = set(LOMBOK_COMMON)
    updated = LOMBOK_IMPORT_LINE.sub("", text)
    for name in sorted(names, key=len, reverse=True):
        updated = re.sub(rf"@{re.escape(name)}\b(\s*\([^)]*\))?", "", updated)
    updated = re.sub(r"@lombok\.[\w$]+(\s*\([^)]*\))?", "", updated)
    return updated, True, "lombok." in updated


def strip_lombok_in_tree(source_root: Path) -> dict:
    """就地删除 Lombok 引用；用于可读源码或 CFR 产物目录。"""
    stripped = 0
    residual: list[str] = []
    for path in sorted(source_root.rglob("*.java")):
        text = path.read_text(encoding="utf-8", errors="replace")
        updated, changed, left = strip_lombok(text)
        if changed:
            path.write_text(updated, encoding="utf-8")
            stripped += 1
        if left:
            residual.append(path.relative_to(source_root).as_posix())
    return {"lombok_stripped": stripped, "residual_lombok": residual[:20]}


def generate_project(
    out_dir: Path,
    class_root: Path | None,
    dependencies: list[dict],
    source_root: Path,
    artifact: str,
    repo_dir: Path | None = None,
) -> dict:
    unique = unique_dependencies(dependencies)
    default_repo = (out_dir / "local-repo").resolve()
    explicit = repo_dir is not None
    repo = repo_dir.resolve() if explicit else (out_dir.parent / "repo").resolve()
    external = repo != default_repo
    repo_stats = write_local_repo(repo, unique)
    if not external:
        repo_url = "file://${project.basedir}/local-repo"
    elif explicit:
        repo_url = repo.as_uri()
    else:
        repo_url = relative_repo_url(repo, out_dir)
    prefix = (
        repo_url[len(BASEDIR_URL_PREFIX) :]
        if repo_url.startswith(BASEDIR_URL_PREFIX)
        else str(repo)
    )
    target_source = out_dir / "src" / "main" / "java"
    if source_root != target_source:
        target_source.parent.mkdir(parents=True, exist_ok=True)
        if target_source.exists():
            shutil.rmtree(target_source)
        shutil.move(str(source_root), str(target_source))
        source_root = target_source
    lombok = strip_lombok_in_tree(source_root)
    pom = project_pom(artifact, java_release(class_root), unique, repo_url)
    (out_dir / "pom.xml").write_text(pom, encoding="utf-8")
    script = out_dir / "install-to-m2.sh"
    script.write_text(install_script(unique, prefix), encoding="utf-8")
    script.chmod(0o755)
    resource_count = 0
    if class_root is not None and class_root.is_dir():
        resource_count = copy_resources(class_root, out_dir / "src" / "main" / "resources")
    return {
        "project_dir": out_dir,
        "pom": out_dir / "pom.xml",
        "source_root": source_root,
        "dependency_count": len(unique),
        "resource_count": resource_count,
        "lombok_stripped": lombok["lombok_stripped"],
        "residual_lombok": lombok["residual_lombok"],
        "repo": {
            "path": str(repo),
            "url": repo_url,
            "external": external,
            "added": repo_stats["added"],
            "reused": repo_stats["reused"],
        },
    }


def select_dependency_jars(jars: list[Path], patterns: str | None) -> list[Path]:
    if not patterns:
        return []
    tokens = [token.strip().lower() for token in patterns.split(",") if token.strip()]
    if not tokens:
        return []
    return [jar for jar in jars if any(token in jar.name.lower() for token in tokens)]


def write_classes(path: Path, classes: list[str]) -> None:
    path.write_text("\n".join(classes) + ("\n" if classes else ""), encoding="utf-8")


def write_index(path: Path, info: dict, meta: dict) -> None:
    lines = [
        f"# {meta['input_name']} 反编译索引",
        "",
        f"- 输入文件：`{meta['input']}`",
        f"- 输入大小：{meta['size_mb']} MB",
        f"- 输出目录：`{meta['out']}`",
        f"- 反编译引擎：CFR 0.152（离线）",
        f"- 类文件数：{info['class_count']}",
    ]
    if info.get("root_class_count"):
        lines.append(f"- 根目录/loader 类：{info['root_class_count']} 个，不计入上面的业务类统计")
    scope = meta.get("decompile_scope", "")
    if scope and scope != meta.get("input_name"):
        lines.append(f"- 反编译范围：`{scope}`")
    if info["java_version_hint"]:
        lines.append(f"- 字节码版本：{info['java_version_hint']}")
    if info["main_class"]:
        lines.append(f"- Main-Class：`{info['main_class']}`")
    if info["entry_candidates"]:
        lines.append("- 入口候选：")
        for name in info["entry_candidates"]:
            lines.append(f"  - `{name}`")
    shape = [
        label
        for condition, label in (
            (info["is_fat_jar"], "Spring Boot fat jar"),
            (info["is_war"], "war"),
            (bool(info["multi_release_class_count"]), "Multi-Release jar"),
            (info["signed"], "已签名"),
        )
        if condition
    ]
    lines.append("- 形态：" + ("、".join(shape) if shape else "普通 jar"))
    if info["nested_jars"]:
        lines.append(f"- 内嵌 jar：{len(info['nested_jars'])} 个")
        for name in info["nested_jars"][:10]:
            lines.append(f"  - `{name}`")
        if len(info["nested_jars"]) > 10:
            lines.append(f"  - 其余 {len(info['nested_jars']) - 10} 个见 decompile.json")
    lines += ["", "## 顶层包（按类数）", "", "| 包 | 类数 |", "|---|---|"]
    for package, count in info["top_packages"]:
        lines.append(f"| `{package}` | {count} |")
    if info["obfuscated_classes"]:
        lines.append(
            f"\n> 混淆提示：{info['obfuscated_classes']} 个类的类名只有 1-2 个字符"
            f"（占比 {info['obfuscation_ratio']:.0%}），疑似经过 ProGuard/Allatori 处理。"
            "先从字符串常量入手定位目标逻辑。"
        )
    lines += [
        "",
        "## 产物",
        "",
    ]
    if meta.get("project"):
        lines.append("- `src/main/java/`：反编译源码（标准 Maven 布局）")
        lines.append("- `src/main/resources/`：业务资源文件")
    elif meta.get("source_root") == "sources-readable":
        lines.append("- `sources-readable/`：可读源码（原始 sources 已清理）")
    else:
        lines.append("- `sources/`：CFR 还原的 Java 源码")
    if meta.get("simplify"):
        lines.append("- `simplify-report.json`：blockN 标签块简化记录")
    if meta.get("unpacked", "-") != "-":
        lines.append(f"- `{meta['unpacked']}/`：解包内容，可用于 `javap` 交叉验证")
    lines += [
        "- `classes.txt`：全部类路径清单",
        "- `decompile.json`：结构化元数据",
        "- `cfr.log`：CFR 执行日志",
    ]
    if meta.get("project"):
        repo = meta.get("repo") or {}
        repo_desc = (
            f"共享仓库 `{repo['path']}`"
            if repo.get("external")
            else "依赖在 `local-repo/`"
        )
        lines.append(
            f"- `pom.xml`：可编译 Maven 工程（{meta.get('dependency_count', 0)} 个依赖，"
            f"标准布局 `src/main/java`、`src/main/resources`，{repo_desc}）"
        )
        lines.append("- `dependencies.json`：依赖坐标与来源（pom.properties / manifest / 文件名推断）")
    if meta.get("decompiled_deps"):
        lines.append("- `sources-deps/`：按 `--decompile-deps` 反编译的依赖源码")
    if meta.get("compile_fix"):
        fix = meta["compile_fix"]
        lines.append(
            f"- 编译修复：{fix['before']} → {fix['after']}"
            f"（应用 {fix['applied']} 处，详见 `compile-fixes.json`）"
        )
    lines += [""]
    path.write_text("\n".join(lines), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="离线反编译 jar/war/aar/class，并生成结构索引")
    parser.add_argument("input", help="待反编译的 .jar/.war/.ear/.aar/.zip/.class")
    parser.add_argument("-o", "--out", default="decompile-output", help="输出目录，默认 decompile-output")
    parser.add_argument("--cfr", default=None, help="cfr.jar 路径，默认使用技能内置 vendor/cfr.jar")
    parser.add_argument("--java", default=None, help="java 可执行文件路径，默认读取 JAVA_HOME 或 PATH")
    parser.add_argument("--list-only", action="store_true", help="只解包并生成索引，不做反编译")
    parser.add_argument("--max-packages", type=int, default=15, help="索引中展示的顶层包数量，默认 15")
    parser.add_argument("--readable", action="store_true", help="额外产出 sources-readable/：规则改名并做护栏校验")
    parser.add_argument("--simplify", action="store_true", help="简化 CFR 生成的 blockN 标签块（只处理安全模式）")
    parser.add_argument("--simplify-dry-run", action="store_true", help="只统计可简化的标签块，不修改源码")
    parser.add_argument("--keep-comments", action="store_true", help="保留 CFR 行号注释")
    parser.add_argument("--llm-export", default=None, help="导出 LLM 改名请求包，如 out/llm-request.json")
    parser.add_argument("--llm-import", default=None, help="导入 LLM 改名映射，支持单个 JSON 或多个 JSON 所在目录")
    parser.add_argument("--with-deps", action="store_true", help="解析内嵌依赖并生成可编译 Maven 工程（pom、本地仓库、资源）")
    parser.add_argument(
        "--repo-dir",
        default=None,
        help="依赖仓库目录，默认放在输出目录同级的 repo/（多工程共享，pom 用相对路径引用）；"
        "传绝对路径则 pom 写绝对路径，传工程内 local-repo 则回到工程自包含模式",
    )
    parser.add_argument(
        "--decompile-deps",
        default=None,
        help="按文件名子串反编译指定依赖，逗号分隔，如 spring-core,mybatis",
    )
    parser.add_argument("--keep-unpacked", action="store_true", help="保留 unpacked 解包目录，默认处理后清理")
    parser.add_argument(
        "--fix-compile",
        action="store_true",
        help="生成工程后编译，并修复泛型擦除导致的可安全修复错误（自动启用 --with-deps）",
    )
    parser.add_argument("--fix-dry-run", action="store_true", help="只输出编译修复计划，不修改源码")
    parser.add_argument("--quiet", action="store_true", help="只输出最终产物路径")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.fix_compile or args.fix_dry_run or args.repo_dir:
        args.with_deps = True
    input_path = Path(args.input).expanduser().resolve()
    if not input_path.is_file():
        print(f"输入文件不存在：{input_path}", file=sys.stderr)
        return 2
    suffix = input_path.suffix.lower()
    if suffix not in ARCHIVE_SUFFIXES and suffix != ".class":
        print(f"不支持的输入类型：{suffix}，仅支持 {sorted(ARCHIVE_SUFFIXES)} 和 .class", file=sys.stderr)
        return 2

    llm_map = None
    if args.llm_import:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import readable

        try:
            llm_map = readable.load_llm_map(Path(args.llm_import).expanduser())
        except ValueError as error:
            print(f"错误：{error}", file=sys.stderr)
            return 2

    out_dir = Path(args.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []

    try:
        cfr = None if args.list_only else find_cfr(args.cfr)
        java = None if args.list_only else find_java(args.java)
    except PreflightError as error:
        print(str(error), file=sys.stderr)
        return 2

    if suffix == ".class":
        info = {
            "class_count": 1,
            "multi_release_class_count": 0,
            "main_class": "",
            "entry_candidates": [],
            "is_fat_jar": False,
            "is_war": False,
            "signed": False,
            "nested_jars": [],
            "top_packages": [("(默认包)", 1)],
            "obfuscated_classes": 0,
            "obfuscation_ratio": 0.0,
            "java_version_hint": java_version_hint(input_path.parent, [input_path.name]),
            "classes": [input_path.name],
            "multi_release_classes": [],
        }
        source_for_cfr = input_path
        unpacked_name = "-"
        decompile_scope = input_path.name
        class_root = None
        dependency_jars: list[Path] = []
    else:
        class_root = None
        dependency_jars = []
        unpacked = out_dir / "unpacked"
        if unpacked.exists():
            shutil.rmtree(unpacked)
        try:
            safe_extract(input_path, unpacked)
        except zipfile.BadZipFile as error:
            print(f"无法解包，文件不是有效的压缩容器：{error}", file=sys.stderr)
            return 2
        except PreflightError as error:
            print(str(error), file=sys.stderr)
            return 2
        source_for_cfr = input_path
        analyze_root = unpacked
        unpacked_name = "unpacked"
        decompile_scope = input_path.name
        if suffix == ".aar":
            classes_jar = unpacked / "classes.jar"
            if not classes_jar.is_file():
                print("aar 中没有 classes.jar，无法反编译", file=sys.stderr)
                return 2
            analyze_root = out_dir / "unpacked-classes"
            if analyze_root.exists():
                shutil.rmtree(analyze_root)
            safe_extract(classes_jar, analyze_root)
            source_for_cfr = classes_jar
            unpacked_name = "unpacked-classes"
            decompile_scope = "classes.jar"
        else:
            class_root = unpacked / "BOOT-INF" / "classes"
            if not class_root.is_dir():
                class_root = unpacked / "WEB-INF" / "classes"
            if class_root.is_dir():
                source_for_cfr = bundle_classes(class_root, out_dir / "classes-bundle.jar")
                decompile_scope = class_root.relative_to(unpacked).as_posix()
            else:
                class_root = None
        if args.with_deps or args.decompile_deps:
            dependency_jars = collect_dependency_jars(unpacked)
        info = analyze_archive(analyze_root, args.max_packages)

    dependency_infos = [read_dependency_info(jar) for jar in dependency_jars]
    extra_classpath = dependency_jars if args.with_deps else None
    dependency_stats = {
        "nested_jars": len(dependency_jars),
        "resolved": len(unique_dependencies(dependency_infos)),
        "by_source": {
            source: sum(1 for item in dependency_infos if item["source"] == source)
            for source in ("pom.properties", "manifest", "filename")
        },
    }
    guessed = [item for item in dependency_infos if item["source"] != "pom.properties"]
    if guessed and args.with_deps:
        warnings.append(f"{len(guessed)} 个依赖缺少 pom.properties，坐标由 manifest 或文件名推断，已写入 dependencies.json")

    write_classes(out_dir / "classes.txt", info["classes"])

    if info["obfuscation_ratio"] >= 0.3:
        warnings.append("类名大量为 1-2 个字符，疑似混淆，建议从字符串常量定位逻辑")

    decompile_exit = None
    java_count = 0
    if not args.list_only and source_for_cfr is not None:
        sources_dir = out_dir / "sources"
        if sources_dir.exists():
            shutil.rmtree(sources_dir)
        decompile_exit, message = run_cfr(
            java, cfr, source_for_cfr, sources_dir, out_dir / "cfr.log", args.keep_comments, extra_classpath
        )
        java_count = len(list(sources_dir.rglob("*.java")))
        if java_count == 0:
            warnings.append("没有产出 Java 源码，可能被加固，或 class 版本高于当前 JDK")
        elif decompile_exit != 0:
            warnings.append(f"CFR 返回码 {decompile_exit}，部分类可能还原失败，详见 cfr.log")
        if message and not args.quiet and java_count == 0:
            print(message[:1000], file=sys.stderr)

    readable_report = None
    if java_count > 0 and (args.readable or args.llm_export or args.llm_import):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import readable

        readable_report = readable.process(
            out_dir / "sources",
            out_dir / "sources-readable",
            llm_map=llm_map,
            cache_path=out_dir / ".rename-cache.json",
            export_path=Path(args.llm_export).expanduser() if args.llm_export else None,
        )

    simplify_report = None
    if java_count > 0 and (args.simplify or args.simplify_dry_run):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import simplify

        simplify_root = (
            out_dir / "sources-readable"
            if (out_dir / "sources-readable").is_dir()
            else out_dir / "sources"
        )
        simplify_report = simplify.process(
            simplify_root,
            dry_run=args.simplify_dry_run,
            report_path=out_dir / "simplify-report.json",
        )

    project_result = None
    fix_result = None
    if args.with_deps:
        dependencies_path = out_dir / "dependencies.json"
        dependencies_path.write_text(
            json.dumps(
                {
                    "stats": dependency_stats,
                    "dependencies": [
                        {key: value for key, value in item.items() if key != "path"}
                        for item in dependency_infos
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        if java_count > 0:
            source_root = (
                out_dir / "sources-readable"
                if (out_dir / "sources-readable").is_dir()
                else out_dir / "sources"
            )
            project_result = generate_project(
                out_dir,
                class_root,
                dependency_infos,
                source_root,
                sanitize_coord(input_path.stem) or "app",
                repo_dir=Path(args.repo_dir).expanduser() if args.repo_dir else None,
            )
            if project_result["residual_lombok"]:
                warnings.append(
                    "以下文件仍有 Lombok 引用，可能编译失败："
                    + ", ".join(project_result["residual_lombok"][:5])
                )
            if args.fix_compile or args.fix_dry_run:
                fix_result = fix_compile(
                    project_result["project_dir"],
                    project_result["source_root"],
                    dry_run=args.fix_dry_run,
                )
                write_report(out_dir, fix_result)
                line = (
                    f"编译修复：{fix_result['status']}，错误 "
                    f"{fix_result.get('before', 0)} → {fix_result.get('after', 0)}"
                )
                print(line)
                if fix_result.get("reason"):
                    print(f"说明：{fix_result['reason']}")
        else:
            warnings.append("未能生成 Maven 工程：没有可用的 Java 源码")

    decompiled_deps: list[dict] = []
    selected_jars = select_dependency_jars(dependency_jars, args.decompile_deps)
    if args.decompile_deps and not selected_jars:
        warnings.append(f"没有匹配到要反编译的依赖：{args.decompile_deps}")
    if not args.list_only and selected_jars:
        deps_sources = out_dir / "sources-deps"
        if deps_sources.exists():
            shutil.rmtree(deps_sources)
        classpath_for_deps = extra_classpath or dependency_jars
        for jar in selected_jars:
            target = deps_sources / jar.stem
            exit_code, _ = run_cfr(
                java,
                cfr,
                jar,
                target,
                out_dir / f"cfr-deps-{jar.stem}.log",
                args.keep_comments,
                classpath_for_deps,
            )
            decompiled_deps.append(
                {
                    "jar": jar.name,
                    "java_files": len(list(target.rglob("*.java"))),
                    "exit": exit_code,
                }
            )

    if args.readable and (out_dir / "sources").is_dir() and (
        (out_dir / "src" / "main" / "java").is_dir() or (out_dir / "sources-readable").is_dir()
    ):
        shutil.rmtree(out_dir / "sources")

    if not args.keep_unpacked:
        for name in ("unpacked", "unpacked-classes", "classes-bundle.jar"):
            target = out_dir / name
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
        unpacked_name = "-"

    meta = {
        "skill": "hx-java-decompile",
        "skill_version": SKILL_VERSION,
        "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "input": str(input_path),
        "input_name": input_path.name,
        "size_mb": round(input_path.stat().st_size / 1024 / 1024, 2),
        "out": str(out_dir),
        "unpacked": unpacked_name,
        "decompile_scope": decompile_scope,
        "source_root": (
            "src/main/java"
            if project_result
            else (
                "sources-readable"
                if args.readable and (out_dir / "sources-readable").is_dir()
                else "sources"
            )
        ),
        "dependencies": dependency_stats,
        "dependency_count": dependency_stats["resolved"] if args.with_deps else None,
        "project": str(project_result["project_dir"]) if project_result else "",
        "repo": project_result["repo"] if project_result else None,
        "resources_copied": project_result["resource_count"] if project_result else 0,
        "simplify": simplify_report,
        "decompiled_deps": decompiled_deps,
        "compile_fix": (
            {
                "status": fix_result["status"],
                "before": fix_result["before"],
                "after": fix_result["after"],
                "applied": len(fix_result["fixes"]),
            }
            if fix_result
            else None
        ),
    }
    result = {
        **meta,
        **{key: value for key, value in info.items() if key not in {"classes", "multi_release_classes"}},
        "decompiled_java_count": java_count,
        "decompile_exit": decompile_exit,
        "warnings": warnings,
        "readable": readable_report["stats"] if readable_report else None,
        "llm_status": readable_report["llm_status"] if readable_report else "disabled",
    }
    (out_dir / "decompile.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_index(out_dir / "INDEX.md", info, meta)

    if not args.quiet:
        if args.list_only:
            print(f"类文件 {info['class_count']} 个（--list-only，未反编译）")
        else:
            print(f"类文件 {info['class_count']} 个，还原 Java 文件 {java_count} 个（内部类合并到外部类）")
        if info["main_class"]:
            print(f"Main-Class：{info['main_class']}")
        if info["is_fat_jar"]:
            print("形态：Spring Boot fat jar")
        for warning in warnings:
            print(f"提示：{warning}")
        print(f"索引：{out_dir / 'INDEX.md'}")
        if not args.list_only:
            if project_result:
                print(f"源码：{project_result['source_root']}")
            else:
                source_name = "sources-readable" if (out_dir / "sources-readable").is_dir() else "sources"
                print(f"源码：{out_dir / source_name}")
        if readable_report:
            stats = readable_report["stats"]
            readable_root = project_result["source_root"] if project_result else out_dir / "sources-readable"
            print(
                f"可读源码：{readable_root}"
                f"（改名 {stats['renamed']} 处，回滚 {stats['reverted']} 个文件）"
            )
            if args.llm_export:
                print(f"LLM 请求包：{Path(args.llm_export).expanduser()}")
        if simplify_report:
            suffix = "（dry-run，未写入）" if simplify_report.get("dry_run") else ""
            print(
                f"标签块简化：改写 {simplify_report['rewritten']} 处，"
                f"跳过 {simplify_report['skipped']} 处{suffix}"
            )
        if project_result:
            print(
                f"Maven 工程：{project_result['pom']}"
                f"（依赖 {project_result['dependency_count']} 个，资源 {project_result['resource_count']} 个，"
                f"Lombok 清理 {project_result['lombok_stripped']} 个文件）"
            )
            repo = project_result["repo"]
            if repo["external"]:
                print(
                    f"依赖仓库：{repo['path']}"
                    f"（新增 {repo['added']} 个，复用 {repo['reused']} 个）"
                )
        elif args.with_deps:
            print(f"依赖清单：{out_dir / 'dependencies.json'}")
        for item in decompiled_deps:
            print(f"依赖源码：{out_dir / 'sources-deps' / Path(item['jar']).stem}"
                  f"（{item['java_files']} 个 Java 文件）")

    if not args.list_only and info["class_count"] > 0 and java_count == 0:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
