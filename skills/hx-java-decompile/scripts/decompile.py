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

SKILL_VERSION = "0.2.1"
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


def run_cfr(
    java: str,
    cfr: Path,
    source: Path,
    sources_dir: Path,
    log_path: Path,
    keep_comments: bool = False,
) -> tuple[int, str]:
    sources_dir.mkdir(parents=True, exist_ok=True)
    command = [
        java,
        "-jar",
        str(cfr),
        str(source),
        "--outputdir",
        str(sources_dir),
        "--silent",
        "true",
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
        "- `sources/`：CFR 还原的 Java 源码",
    ]
    if meta.get("unpacked", "-") != "-":
        lines.append(f"- `{meta['unpacked']}/`：解包内容，可用于 `javap` 交叉验证")
    lines += [
        "- `classes.txt`：全部类路径清单",
        "- `decompile.json`：结构化元数据",
        "- `cfr.log`：CFR 执行日志",
        "",
    ]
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
    parser.add_argument("--keep-comments", action="store_true", help="保留 CFR 行号注释")
    parser.add_argument("--llm-export", default=None, help="导出 LLM 改名请求包，如 out/llm-request.json")
    parser.add_argument("--llm-import", default=None, help="导入 LLM 改名映射，支持单个 JSON 或多个 JSON 所在目录")
    parser.add_argument("--quiet", action="store_true", help="只输出最终产物路径")
    return parser


def main() -> int:
    args = build_parser().parse_args()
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
    else:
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
        info = analyze_archive(analyze_root, args.max_packages)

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
            java, cfr, source_for_cfr, sources_dir, out_dir / "cfr.log", args.keep_comments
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
            print(f"源码：{out_dir / 'sources'}")
        if readable_report:
            stats = readable_report["stats"]
            print(
                f"可读源码：{out_dir / 'sources-readable'}"
                f"（改名 {stats['renamed']} 处，回滚 {stats['reverted']} 个文件）"
            )
            if args.llm_export:
                print(f"LLM 请求包：{Path(args.llm_export).expanduser()}")

    if not args.list_only and info["class_count"] > 0 and java_count == 0:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
