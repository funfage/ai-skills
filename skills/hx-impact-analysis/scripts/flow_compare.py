"""同仓库并存的新旧流程对比：范围解析、双侧符号提取、结构差异与共享依赖。

第一版只支持同一仓库内并存的两套流程（例如旧的多家保司 Controller 与新统一
ExternalController）。不比较历史版本 diff，也不跨仓库。语义结论交给
`prompts/flow-compare.md`，本模块只输出可定位的结构差异与证据。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from common import (
    PreflightError,
    SCHEMA_VERSION,
    SKILL_VERSION,
    TEMPLATE_VERSION,
    git,
    iter_source_files,
    module_of,
    read_text,
)
from extract_changes import (
    CLASS_RE,
    CONFIG_PROPS_RE,
    JOB_RE,
    MAPPING_RE,
    TABLE_RE,
    VALUE_RE,
    XML_NAMESPACE_RE,
    XML_STATEMENT_RE,
    _method_ranges,
    _norm,
    _snippet,
)

PACKAGE_RE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.M)
IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)\s*;", re.M)
FEIGN_RE = re.compile(r"@FeignClient\s*\(([^)]*)\)")
URL_RE = re.compile(r"https?://[^\s\"'<>]+")
CLIENT_RE = re.compile(r"\b(RestTemplate|HttpClient|WebClient|OkHttpClient|HttpUtil|HttpUtils)\b")
CONST_RE = re.compile(r"\bstatic\s+final\s+String\s+(\w+)\s*=\s*\"([^\"]*)\"")
FIELD_RE = re.compile(
    r"(?:private|protected|public)\s+(?:static\s+)?(?:final\s+)?([A-Z]\w+)(?:<[^>]*>)?\s+\w+\s*;"
)
NEW_RE = re.compile(r"\bnew\s+([A-Z]\w+)\s*\(")
TYPE_DECL_RE = re.compile(
    r"(?:(abstract)\s+)?(class|interface|enum)\s+(\w+)(?:<[^{};]*>)?([^{};]*)\{",
    re.S,
)
ABSTRACT_METHOD_RE = re.compile(r"\babstract\s+[\w<>\[\],.\s?]+\s+(\w+)\s*\([^;{}]*\)\s*;")
INTERFACE_METHOD_RE = re.compile(
    r"^\s*(?:default\s+|static\s+)?[\w<>\[\],.\s?]+\s+(\w+)\s*\([^;{}]*\)\s*;",
    re.M,
)
SQL_HINT_RE = re.compile(r"(?i)\b(select|insert|update|delete)\b")
CONFIG_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*[:=]\s*(.*)$")
YAML_KEY_RE = re.compile(r"^(\s*)([A-Za-z0-9_.-]+)\s*:(.*)$")
IGNORE_METHODS = {"get", "set", "toString", "equals", "hashCode", "main"}

IGNORED_IMPORT_PREFIXES = (
    "java.",
    "javax.",
    "jakarta.",
    "org.springframework.",
    "lombok.",
    "com.fasterxml.",
    "org.apache.",
    "io.swagger.",
    "org.slf4j.",
    "ch.qos.logback.",
    "com.baomidou.",
    "org.mybatis.",
    "com.google.common.",
    "org.junit.",
    "org.mockito.",
    "cn.hutool.",
)

DIMENSION_KEYWORDS = {
    "异常": ("exception", "error", "throw", "catch"),
    "加密": ("encrypt", "decrypt", "cipher", "sign", "rsa", "aes", "md5", "sha"),
    "token": ("token",),
    "脱敏": ("mask", "desensit", "desensitize", "log"),
    "流水": ("serial", "transaction", "流水"),
    "交易码": ("tradecode", "transcode", "bizcode", "transactioncode", "交易码"),
    "设计模式": ("factory", "strategy", "template", "builder", "adapter", "proxy", "handler"),
    "扩展": ("handler", "factory", "strategy", "processor", "extension"),
}

# 共享依赖只保留真正可能产生并存风险的部分，实体/DTO/工具类等合理复用只计数不展开。
SHARED_KIND_LIMITS = {
    "数据库表": 6,
    "配置键": 6,
    "跨流程依赖": 6,
    "MQ 监听": 4,
    "定时任务": 3,
    "代理出口": 5,
    "工具/公共类": 4,
}
BEHAVIORAL_CLASS_RE = re.compile(
    r"(service|manager|handler|factory|client|token|crypt|process|controller|facade|repository|mapper|dao)",
    re.I,
)
BENIGN_CLASS_RE = re.compile(
    r"(dto|vo|request|response|req|resp|entity|model|constant|enum|util|helper|exception|error|annotation)",
    re.I,
)
SHARED_IMPACT = {
    "数据库表": "并存期间两侧可能同时写入，需确认唯一键、状态字段和清理策略",
    "配置键": "同一配置键被两侧读取，取值或语义变化会同时影响新旧流程",
    "跨流程依赖": "一侧直接引用另一侧类，对侧下线或重构会阻断调用",
    "MQ 监听": "并存期间可能重复消费同一消息",
    "定时任务": "并存期间可能重复执行同一任务",
    "代理出口": "共用出口，限流、超时和熔断可能互相影响",
    "工具/公共类": "行为型公共类被两侧共用，修改会同时影响新旧流程",
}
SHARED_ACTION = {
    "数据库表": "核对表结构、唯一键和写入隔离，补充新旧入口并行写入用例",
    "配置键": "核对两侧读取的配置含义和取值，必要时拆分配置键",
    "跨流程依赖": "解除跨流程引用，或明确旧流程下线顺序和兼容期",
    "MQ 监听": "确认消费组、幂等键和重复消费处理",
    "定时任务": "确认任务互斥或分片策略，避免重复执行",
    "代理出口": "确认限流、超时和熔断阈值是否按入口隔离",
    "工具/公共类": "确认该类变更的兼容性，或下沉为稳定基础组件",
}


def _sym(
    kind: str,
    name: str,
    path: str,
    line: int,
    role: str = "其他",
    detail: str = "",
    value: str | None = None,
    package: str = "",
) -> dict[str, Any]:
    return {
        "kind": kind,
        "name": name,
        "file": path,
        "line": line,
        "role": role,
        "detail": detail,
        "value": value,
        "module": module_of(path),
        "package": package,
    }


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _infer_role(class_name: str, text: str) -> str:
    low = class_name.lower()
    if re.search(r"@(RestController|Controller)\b", text) or "controller" in low:
        return "入口"
    if any(key in low for key in ("service", "manager", "facade", "biz", "orchestrat")):
        return "编排"
    if any(key in low for key in ("handler", "processor", "strategy", "command", "executor")):
        return "处理器"
    if any(key in low for key in ("dto", "request", "response", "req", "resp", "form", "param", "query", "result")) or low.endswith("vo"):
        return "报文"
    if any(key in low for key in ("mapper", "dao", "repository")):
        return "数据访问"
    if any(key in low for key in ("config", "properties", "setting")):
        return "配置"
    if any(key in low for key in ("util", "utils", "helper", "tool")):
        return "工具"
    if any(key in low for key in ("serial", "transaction")) or "流水" in class_name:
        return "流水"
    if any(key in low for key in ("factory", "builder", "adapter", "proxy", "template")):
        return "设计模式"
    return "其他"


def _scope_of(path: str, text: str, flow: dict[str, Any]) -> tuple[bool, str]:
    entries = {str(item) for item in (flow.get("entries") or [])}
    if Path(path).stem in entries:
        return True, "entry"
    for pkg in flow.get("packages") or []:
        package_path = str(pkg).replace(".", "/")
        if package_path and package_path in path:
            return True, "package"
        if pkg and f"package {pkg}" in text:
            return True, "package"
        if pkg and f"{pkg}." in text and path.endswith(".xml"):
            return True, "package"
    return False, ""


def _join_path(base: str, path: str) -> str:
    parts = [part.strip("/") for part in (base, path) if part and part.strip("/")]
    joined = "/".join(parts)
    return "/" + joined if joined else "/"


def _scan_java(
    path: str,
    text: str,
) -> tuple[dict[str, Any], set[str], set[str], set[str]]:
    package_match = PACKAGE_RE.search(text)
    package = package_match.group(1) if package_match else ""
    class_match = CLASS_RE.search(text)
    class_name = class_match.group(1) if class_match else Path(path).stem
    class_line = _line_of(text, class_match.start()) if class_match else 1
    is_entry = bool(re.search(r"@(RestController|Controller)\b", text))
    role = _infer_role(class_name, text)

    symbols: list[dict[str, Any]] = [
        _sym("class", class_name, path, class_line, role=role, detail=package or Path(path).stem, package=package)
    ]

    class_pos = text.find(f"class {class_name}")
    base_path = ""
    apis: list[tuple[int, str]] = []
    for match in MAPPING_RE.finditer(text):
        annotation, args = match.group(1), match.group(2)
        paths = re.findall(r"[\"']([^\"']+)", args)
        route = paths[0] if paths else ""
        line = _line_of(text, match.start())
        if class_pos != -1 and match.start() < class_pos:
            if not base_path:
                base_path = route
            continue
        full = _join_path(base_path, route)
        apis.append((line, f"{annotation} {full}"))
    for line, name in apis:
        symbols.append(_sym("api", name, path, line, role="入口", detail=_snippet(text, line)))

    for start, _end, method in _method_ranges(text):
        if method in IGNORE_METHODS or method == class_name:
            continue
        symbols.append(
            _sym("method", f"{class_name}#{method}", path, start, role=role, detail=_snippet(text, start))
        )

    config_keys: set[str] = set()
    config_prefixes: set[str] = set()
    for match in VALUE_RE.finditer(text):
        config_keys.add(match.group(1).strip())
        symbols.append(_sym("config", match.group(1).strip(), path, _line_of(text, match.start()), role="配置"))
    for match in CONFIG_PROPS_RE.finditer(text):
        prefix = match.group(1).strip()
        config_prefixes.add(prefix)
        symbols.append(_sym("config", prefix, path, _line_of(text, match.start()), role="配置"))

    for match in JOB_RE.finditer(text):
        kind = "mq" if "Listener" in match.group(1) else "job"
        symbols.append(_sym(kind, match.group(1), path, _line_of(text, match.start()), role="任务"))

    for line_no, line in enumerate(text.splitlines(), 1):
        if not SQL_HINT_RE.search(line) or line.lstrip().startswith(("//", "*")):
            continue
        for table in TABLE_RE.findall(line):
            if table.lower() in {"select", "insert", "update", "delete"}:
                continue
            symbols.append(_sym("table", _norm(table), path, line_no, role="数据"))

    for match in CONST_RE.finditer(text):
        name, value = match.group(1), match.group(2)
        symbols.append(_sym("constant", name, path, _line_of(text, match.start()), role="常量", value=value))

    for match in FEIGN_RE.finditer(text):
        args = match.group(1)
        target = re.search(r"(?:name|value)\s*=\s*\"([^\"]+)\"", args)
        label = target.group(1) if target else (re.search(r"https?://[^\s\"']+", args) or [None])[0]
        if label:
            symbols.append(_sym("http", f"FeignClient {label}", path, _line_of(text, match.start()), role="代理出口"))
    for match in URL_RE.finditer(text):
        symbols.append(_sym("http", match.group(0).rstrip(".,;"), path, _line_of(text, match.start()), role="代理出口"))
    for match in CLIENT_RE.finditer(text):
        line = _line_of(text, match.start())
        if line <= len(text.splitlines()) and "import " in text.splitlines()[line - 1]:
            continue
        symbols.append(_sym("http", f"Client {match.group(1)}", path, line, role="代理出口"))

    imports = set(IMPORT_RE.findall(text))
    refs = set(FIELD_RE.findall(text)) | set(NEW_RE.findall(text))
    refs |= {item.split(".")[-1] for item in imports}
    profile = {
        "path": path,
        "class": class_name,
        "package": package,
        "module": module_of(path),
        "role": role,
        "is_entry": is_entry,
        "imports": imports,
        "refs": refs,
        "symbols": _dedupe_symbols(symbols),
    }
    return profile, imports, config_keys, config_prefixes


def _scan_xml(path: str, text: str) -> dict[str, Any]:
    namespace = XML_NAMESPACE_RE.search(text)
    class_name = _norm(namespace.group(1)) if namespace else Path(path).stem
    symbols: list[dict[str, Any]] = [
        _sym("class", class_name, path, _line_of(text, namespace.start()) if namespace else 1, role="数据访问")
    ]
    for line_no, line in enumerate(text.splitlines(), 1):
        statement = XML_STATEMENT_RE.search(line)
        if statement:
            symbols.append(_sym("method", f"{class_name}#{statement.group(2)}", path, line_no, role="数据访问"))
        if SQL_HINT_RE.search(line):
            for table in TABLE_RE.findall(line):
                if table.lower() in {"select", "insert", "update", "delete"}:
                    continue
                symbols.append(_sym("table", _norm(table), path, line_no, role="数据"))
    return {
        "path": path,
        "class": class_name,
        "package": namespace.group(1).rsplit(".", 1)[0] if namespace else "",
        "module": module_of(path),
        "role": "数据访问",
        "is_entry": False,
        "imports": set(),
        "refs": set(),
        "symbols": _dedupe_symbols(symbols),
    }


def _dedupe_symbols(symbols: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str, int]] = set()
    result: list[dict[str, Any]] = []
    for item in symbols:
        key = (item["kind"], item["name"], item["file"], item["line"])
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _flatten_yaml(text: str) -> list[tuple[str, str, int]]:
    items: list[tuple[str, str, int]] = []
    stack: list[tuple[int, str]] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = YAML_KEY_RE.match(line)
        if not match:
            continue
        indent = len(match.group(1))
        key, value = match.group(2), match.group(3).strip()
        while stack and stack[-1][0] >= indent:
            stack.pop()
        full_key = ".".join([item[1] for item in stack] + [key])
        if value:
            items.append((full_key, value, line_no))
        stack.append((indent, key))
    return items


def _config_match(key: str, keys: set[str], prefixes: set[str]) -> bool:
    if key in keys:
        return True
    for prefix in prefixes:
        if key == prefix or key.startswith(prefix + "."):
            return True
    return any(item.startswith(key + ".") for item in keys)


def _scan_configs(
    config_sources: list[tuple[str, str]],
    keys: set[str],
    prefixes: set[str],
) -> list[dict[str, Any]]:
    if not keys and not prefixes:
        return []
    symbols: list[dict[str, Any]] = []
    for path, text in config_sources:
        suffix = Path(path).suffix.lower()
        if suffix in {".yml", ".yaml"}:
            for key, value, line in _flatten_yaml(text):
                if _config_match(key, keys, prefixes):
                    symbols.append(_sym("config", key, path, line, role="配置", detail=value, value=value))
            continue
        for line_no, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            match = CONFIG_LINE_RE.match(line)
            if not match:
                continue
            key, value = match.group(1), match.group(2).strip()
            if _config_match(key, keys, prefixes):
                symbols.append(_sym("config", key, path, line_no, role="配置", detail=value, value=value))
    return _dedupe_symbols(symbols)


def extract_flow(repo: Path, flow: dict[str, Any]) -> dict[str, Any]:
    """扫描仓库，提取单个流程范围内的符号、角色与外部依赖。"""
    entries = {str(item) for item in (flow.get("entries") or [])}
    files: list[dict[str, Any]] = []
    symbols: list[dict[str, Any]] = []
    imports: set[str] = set()
    config_keys: set[str] = set()
    config_prefixes: set[str] = set()
    config_sources: list[tuple[str, str]] = []

    for path, text in iter_source_files(repo):
        suffix = Path(path).suffix.lower()
        if suffix in {".yml", ".yaml", ".properties"}:
            config_sources.append((path, text))
            continue
        in_scope, _reason = _scope_of(path, text, flow)
        if not in_scope:
            continue
        if suffix == ".java":
            profile, file_imports, keys, prefixes = _scan_java(path, text)
            imports |= file_imports
            config_keys |= keys
            config_prefixes |= prefixes
        elif suffix == ".xml":
            profile = _scan_xml(path, text)
        else:
            continue
        files.append(profile)
        symbols.extend(profile["symbols"])

    symbols.extend(_scan_configs(config_sources, config_keys, config_prefixes))
    symbols = _dedupe_symbols(symbols)

    role_counts: dict[str, int] = {}
    for symbol in symbols:
        role_counts[symbol["role"]] = role_counts.get(symbol["role"], 0) + 1

    return {
        "name": flow.get("name") or "未命名流程",
        "entries": sorted(entries),
        "packages": list(flow.get("packages") or []),
        "files": files,
        "symbols": symbols,
        "imports": imports,
        "config_keys": config_keys,
        "config_prefixes": config_prefixes,
        "roles": role_counts,
    }


def _parse_type_list(raw: str) -> list[str]:
    cleaned = re.sub(r"<[^<>]*>", "", raw or "")
    names: list[str] = []
    for item in cleaned.split(","):
        token = item.strip().split()[0] if item.strip() else ""
        name = token.split(".")[-1]
        if name and name not in names:
            names.append(name)
    return names


def _block_end(text: str, open_pos: int) -> int:
    depth = 0
    for index in range(open_pos, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return index + 1
    return len(text)


def extract_type_relations(repo: Path, profile: dict[str, Any]) -> dict[str, Any]:
    """解析流程内 Java 类型的继承、实现和抽象方法，供 AI 判断设计模式。"""
    types: list[dict[str, Any]] = []
    implementations: dict[str, list[str]] = {}
    methods_by_file: dict[str, list[dict[str, Any]]] = {}
    for symbol in profile["symbols"]:
        if symbol["kind"] == "method":
            methods_by_file.setdefault(symbol["file"], []).append(symbol)

    for file in profile["files"]:
        path = file["path"]
        if not path.endswith(".java"):
            continue
        try:
            text = read_text(repo / path)
        except OSError:
            continue
        for match in TYPE_DECL_RE.finditer(text):
            abstract, kind, name, tail = match.groups()
            open_pos = match.end() - 1
            end_pos = _block_end(text, open_pos)
            body = text[open_pos:end_pos]

            extends_match = re.search(r"\bextends\s+([^{]+?)(?=\bimplements\b|$)", tail, re.S)
            implements_match = re.search(r"\bimplements\s+([^{]+)$", tail, re.S)
            extends = _parse_type_list(extends_match.group(1)) if extends_match else []
            implements = _parse_type_list(implements_match.group(1)) if implements_match else []

            abstract_methods = []
            if abstract or kind == "interface":
                for item in ABSTRACT_METHOD_RE.finditer(body):
                    abstract_methods.append({
                        "name": item.group(1),
                        "line": _line_of(text, open_pos + item.start()),
                    })
            interface_methods = []
            if kind == "interface":
                for item in INTERFACE_METHOD_RE.finditer(body):
                    interface_methods.append({
                        "name": item.group(1),
                        "line": _line_of(text, open_pos + item.start()),
                    })

            prefix = f"{name}#"
            public_methods = []
            for symbol in methods_by_file.get(path, []):
                if not symbol["name"].startswith(prefix):
                    continue
                signature = symbol.get("detail", "").strip()
                if not signature.startswith(("public", "protected")):
                    continue
                public_methods.append({
                    "name": symbol["name"].split("#", 1)[1],
                    "line": symbol["line"],
                    "signature": signature,
                })
            for interface in implements:
                implementations.setdefault(interface, []).append(name)

            types.append({
                "class": name,
                "kind": kind,
                "abstract": bool(abstract) or kind == "interface",
                "package": file.get("package", ""),
                "file": path,
                "line": _line_of(text, match.start()),
                "extends": extends,
                "implements": implements,
                "abstract_methods": abstract_methods,
                "interface_methods": interface_methods,
                "public_methods": public_methods[:30],
            })
    return {"types": types, "implementations": implementations}


def _md_cell(value: Any) -> str:
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ")


def render_ai_context(report: dict[str, Any]) -> str:
    """生成给 AI 深读的精简上下文：类型关系、接口实现和关键方法签名。"""
    meta = report["meta"]
    lines = [
        f"# {meta.get('project_name') or '项目'} 新旧流程 AI 分析上下文",
        "",
        "> 用途：配合 `prompts/flow-compare.md` 判断复用性、扩展性和设计模式。",
        "> 约束：所有结论必须引用 `文件:行号`，无法确认的写入待确认。",
        f"> 代码快照：{meta.get('head_ref')}（{str(meta.get('head_sha', ''))[:8]}）；生成时间：{meta.get('generated_at')}",
        "",
        "## 对比范围",
        "",
        "| 侧 | 名称 | 范围类 | 文件数 | 符号数 |",
        "|---|---|---|---|---|",
    ]
    for side, label in (("old", "旧"), ("new", "新")):
        flow = report["flows"][side]
        lines.append(
            f"| {label} | {_md_cell(flow['name'])} | {_md_cell('、'.join(flow['entries'])) or '-'} | "
            f"{flow['file_count']} | {flow['symbol_count']} |"
        )

    for side, label in (("old", "旧"), ("new", "新")):
        flow = report["flows"][side]
        relations = report["type_relations"][side]
        lines.extend([
            "",
            f"## {label}流程：{flow['name']}",
            "",
            "### 类型关系",
            "",
            "| 类型 | 种类 | 抽象 | extends | implements | 抽象/接口方法 | 位置 |",
            "|---|---|---|---|---|---|---|",
        ])
        for item in relations["types"]:
            methods = item["abstract_methods"] or item["interface_methods"]
            method_text = "、".join(method["name"] for method in methods) or "-"
            lines.append(
                f"| {_md_cell(item['class'])} | {item['kind']} | {'是' if item['abstract'] else '否'} | "
                f"{_md_cell('、'.join(item['extends'])) or '-'} | {_md_cell('、'.join(item['implements'])) or '-'} | "
                f"{_md_cell(method_text)} | `{item['file']}:{item['line']}` |"
            )
        lines.extend(["", "### 接口实现", "", "| 接口 | 实现类 |", "|---|---|"])
        if relations["implementations"]:
            for interface, impls in sorted(relations["implementations"].items()):
                lines.append(f"| {_md_cell(interface)} | {_md_cell('、'.join(impls))} |")
        else:
            lines.append("| - | 未发现 implements 关系 |")

        lines.extend(["", "### 关键方法签名", ""])
        for item in relations["types"]:
            if not item["public_methods"] and not item["abstract_methods"]:
                continue
            lines.append(f"#### {item['class']}")
            for method in item["public_methods"]:
                lines.append(f"- `{_md_cell(method['signature'])}` — `{item['file']}:{method['line']}`")
            for method in item["abstract_methods"]:
                lines.append(f"- `abstract {method['name']}()` — `{item['file']}:{method['line']}`")
            lines.append("")

    lines.extend([
        "## 使用提示",
        "",
        "1. 先看 `extends` / `implements`：模板方法通常表现为抽象父类加子类覆写，策略模式表现为接口加多实现。",
        "2. 再结合 `flow-compare.json` 的 `shared_dependencies` 判断并存风险。",
        "3. 每条结论必须引用本文件中的文件路径和行号；无法确认的写入待确认。",
        "",
    ])
    return "\n".join(lines)


def _key(symbol: dict[str, Any]) -> tuple[str, str]:
    return symbol["kind"], symbol["name"]


def _diff_value(symbol: dict[str, Any]) -> str:
    return symbol.get("value") if symbol.get("value") is not None else symbol.get("detail", "")


def _changed_note(old: dict[str, Any], new: dict[str, Any]) -> str:
    if old["kind"] == "class" and old.get("package") != new.get("package"):
        return f"包路径不同：{old.get('package') or '-'} → {new.get('package') or '-'}"
    return "取值不同"


def compare_symbols(
    old_symbols: list[dict[str, Any]],
    new_symbols: list[dict[str, Any]],
) -> dict[str, Any]:
    old_map: dict[tuple[str, str], dict[str, Any]] = {}
    new_map: dict[tuple[str, str], dict[str, Any]] = {}
    for symbol in old_symbols:
        old_map.setdefault(_key(symbol), symbol)
    for symbol in new_symbols:
        new_map.setdefault(_key(symbol), symbol)

    only_old = [old_map[key] for key in old_map if key not in new_map]
    only_new = [new_map[key] for key in new_map if key not in old_map]
    changed: list[dict[str, Any]] = []
    for key in old_map:
        if key not in new_map:
            continue
        old, new = old_map[key], new_map[key]
        if old["kind"] in {"config", "constant", "class"} and _diff_value(old) != _diff_value(new):
            changed.append({
                "kind": key[0],
                "name": key[1],
                "old_file": old["file"],
                "old_line": old["line"],
                "old_value": _diff_value(old),
                "new_file": new["file"],
                "new_line": new["line"],
                "new_value": _diff_value(new),
                "note": _changed_note(old, new),
            })
    return {"only_old": only_old, "only_new": only_new, "changed": changed}


def _shared_symbols(
    old: dict[str, Any],
    new: dict[str, Any],
    kind: str,
    risk: str,
    label: str,
) -> list[dict[str, Any]]:
    old_map: dict[str, dict[str, Any]] = {}
    for symbol in old["symbols"]:
        if symbol["kind"] == kind:
            old_map.setdefault(symbol["name"], symbol)
    result: list[dict[str, Any]] = []
    for symbol in new["symbols"]:
        if symbol["kind"] != kind or symbol["name"] not in old_map:
            continue
        old_symbol = old_map[symbol["name"]]
        if any(item["name"] == symbol["name"] for item in result):
            continue
        result.append({
            "kind": label,
            "name": symbol["name"],
            "risk": risk,
            "old_evidence": f"{old_symbol['file']}:{old_symbol['line']}",
            "new_evidence": f"{symbol['file']}:{symbol['line']}",
            "note": "新旧流程同时使用，并存期间需确认互不影响",
        })
    return result


def shared_dependencies(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """检测两套流程共用的表、配置、MQ、HTTP 出口和工具依赖。"""
    shared: list[dict[str, Any]] = []
    shared.extend(_shared_symbols(old, new, "table", "P0", "数据库表"))
    shared.extend(_shared_symbols(old, new, "config", "P0", "配置键"))
    shared.extend(_shared_symbols(old, new, "mq", "P1", "MQ 监听"))
    shared.extend(_shared_symbols(old, new, "job", "P1", "定时任务"))
    shared.extend(_shared_symbols(old, new, "http", "P1", "代理出口"))

    own_classes = {
        f"{item.get('package')}.{item['class']}"
        for item in old["files"] + new["files"]
        if item.get("package")
    }
    old_fqns = {
        f"{item['package']}.{item['class']}": item["path"]
        for item in old["files"]
        if item.get("package")
    }
    new_fqns = {
        f"{item['package']}.{item['class']}": item["path"]
        for item in new["files"]
        if item.get("package")
    }
    for file in new["files"]:
        for name in sorted(file.get("imports", set()) & set(old_fqns)):
            shared.append({
                "kind": "跨流程依赖",
                "name": name,
                "risk": "P1",
                "old_evidence": old_fqns[name],
                "new_evidence": file["path"],
                "note": "新流程直接引用旧流程类，旧流程下线或改造时需同步处理",
            })
    for file in old["files"]:
        for name in sorted(file.get("imports", set()) & set(new_fqns)):
            shared.append({
                "kind": "跨流程依赖",
                "name": name,
                "risk": "P1",
                "old_evidence": file["path"],
                "new_evidence": new_fqns[name],
                "note": "旧流程直接引用新流程类，需确认是否已具备下线条件",
            })
    old_imports = {item for item in old["imports"] if item not in own_classes}
    new_imports = {item for item in new["imports"] if item not in own_classes}
    for name in sorted(old_imports & new_imports):
        if name.startswith(IGNORED_IMPORT_PREFIXES) or "." not in name:
            continue
        old_file = next((f["path"] for f in old["files"] if name in f.get("imports", set())), "")
        new_file = next((f["path"] for f in new["files"] if name in f.get("imports", set())), "")
        shared.append({
            "kind": "工具/公共类",
            "name": name,
            "risk": "P2",
            "old_evidence": old_file,
            "new_evidence": new_file,
            "note": "两套流程共同引用，修改该类会同时影响新旧流程",
        })
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, Any]] = []
    for item in shared:
        key = (item["kind"], item["name"])
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _dimension_symbols(dimension: str, symbols: list[dict[str, Any]]) -> list[dict[str, Any]]:
    name = dimension.strip()
    lower = name.lower()
    if "入口" in name:
        return [item for item in symbols if item["role"] == "入口" or item["kind"] == "api"]
    if "报文" in name:
        return [item for item in symbols if item["role"] == "报文"]
    if "处理流程" in name:
        return [item for item in symbols if item["role"] in {"编排", "处理器"} and item["kind"] == "method"]
    if "代理出口" in name or "出口" in name:
        return [item for item in symbols if item["kind"] == "http"]
    if "复用" in name:
        return []
    if "可维护" in name:
        return [item for item in symbols if item["kind"] in {"class", "method"}]
    for keyword, needles in DIMENSION_KEYWORDS.items():
        if keyword in name or (keyword == "token" and "token" in lower):
            matched = []
            for item in symbols:
                haystack = re.sub(r"[_\-]", "", f"{item['name']} {item.get('detail', '')}".lower())
                if any(needle in haystack for needle in needles):
                    matched.append(item)
            return matched
    return []


def _names(symbols: list[dict[str, Any]], limit: int = 60) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for item in symbols:
        if item["name"] in seen:
            continue
        seen.add(item["name"])
        result.append(item["name"])
    return result[:limit]


def _dimension_summary(old_items: list[str], new_items: list[str]) -> str:
    if not old_items and not new_items:
        return "两侧均未检索到直接结构化证据"
    if old_items and not new_items:
        return f"仅旧流程存在 {len(old_items)} 项，新流程未检索到对应实现"
    if new_items and not old_items:
        return f"仅新流程存在 {len(new_items)} 项，旧流程未检索到对应实现"
    return f"两侧均有实现（旧 {len(old_items)}、新 {len(new_items)}），需核对语义是否等价"


def _fmt_names(names: list[str], limit: int = 4) -> str:
    unique = list(dict.fromkeys(name for name in names if name))
    if not unique:
        return "-"
    text = "、".join(unique[:limit])
    if len(unique) > limit:
        text += f" 等 {len(unique)} 个"
    return text


def _classes_by_role(profile: dict[str, Any], roles: set[str]) -> list[str]:
    return [item["class"] for item in profile["files"] if item.get("role") in roles]


def _class_evidence(profile: dict[str, Any], name: str) -> str:
    for item in profile["files"]:
        if item["class"] == name:
            return item["path"]
    return ""


def _find_names(
    profile: dict[str, Any],
    pattern: re.Pattern[str],
    kinds: set[str] | None = None,
) -> list[str]:
    result: list[str] = []
    for item in profile["symbols"]:
        if kinds and item["kind"] not in kinds:
            continue
        haystack = f"{item['name']} {item.get('detail', '')}"
        if pattern.search(haystack):
            result.append(item["name"])
    return result


def _patterns(relations: dict[str, Any]) -> list[str]:
    types = relations.get("types") or []
    implementations = relations.get("implementations") or {}
    names = {item.get("class") for item in types}
    patterns: list[str] = []
    abstract_parents = {
        parent
        for item in types
        for parent in item.get("extends", [])
        if parent in names
    }
    if any(item.get("abstract") for item in types) and abstract_parents:
        patterns.append("模板方法")
    if any(len(implementations.get(name, [])) >= 2 for name in implementations):
        patterns.append("策略")
    if any(re.search(r"factory", str(name), re.I) for name in names):
        patterns.append("工厂")
    if any(re.search(r"builder", str(name), re.I) for name in names):
        patterns.append("建造者")
    if any(re.search(r"(adapter|proxy)", str(name), re.I) for name in names):
        patterns.append("适配器/代理")
    return list(dict.fromkeys(patterns))


def _dimension_detail(
    name: str,
    old: dict[str, Any],
    new: dict[str, Any],
    old_rel: dict[str, Any],
    new_rel: dict[str, Any],
    shared: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """按维度生成可读结论；没有结构证据时返回 None，避免输出空话。"""

    def result(old_text: str, new_text: str, difference: str, assessment: str, evidence: str = "") -> dict[str, Any]:
        return {
            "old": old_text,
            "new": new_text,
            "difference": difference,
            "assessment": assessment,
            "evidence": evidence,
            "needs_confirm": True,
        }

    if "入口" in name:
        old_entries = _classes_by_role(old, {"入口"})
        new_entries = _classes_by_role(new, {"入口"})
        old_routes = [item["name"] for item in old["symbols"] if item["kind"] == "api"]
        new_routes = [item["name"] for item in new["symbols"] if item["kind"] == "api"]
        if not (old_entries or old_routes) and not (new_entries or new_routes):
            return None
        difference = f"入口类 {len(old_entries)}→{len(new_entries)}，路由 {len(old_routes)}→{len(new_routes)}"
        if len(new_entries) < len(old_entries):
            assessment = "新流程入口收敛，统一入口可以降低重复接入成本，但需核对路径和鉴权兼容"
        elif len(old_entries) == len(new_entries) and len(old_routes) != len(new_routes):
            assessment = "入口类数量一致，但路由数量变化，重点核对路径、请求方法和报文兼容"
        elif len(old_entries) == len(new_entries):
            assessment = "入口数量和路由数量一致，重点核对 URL、请求方法和报文兼容"
        else:
            assessment = "新流程入口拆分更细，需确认路由分发规则"
        return result(
            f"{_fmt_names(old_entries)}；{_fmt_names(old_routes)}",
            f"{_fmt_names(new_entries)}；{_fmt_names(new_routes)}",
            difference,
            assessment,
            _class_evidence(old, old_entries[0]) if old_entries else "",
        )

    if "报文" in name:
        old_msgs = _classes_by_role(old, {"报文"})
        new_msgs = _classes_by_role(new, {"报文"})
        if not old_msgs and not new_msgs:
            return None
        common = set(old_msgs) & set(new_msgs)
        if common:
            assessment = f"两侧共用 {_fmt_names(sorted(common))}，需核对字段、必填校验和序列化方式未漂移"
        else:
            assessment = "报文模型已更换，需逐字段核对映射关系，重点看必填项和扩展字段"
        return result(
            _fmt_names(old_msgs),
            _fmt_names(new_msgs),
            f"旧 {len(old_msgs)} 个报文类，新 {len(new_msgs)} 个",
            assessment,
            _class_evidence(old, old_msgs[0]) if old_msgs else "",
        )

    if "处理流程" in name:
        old_orch = _classes_by_role(old, {"编排", "处理器"})
        new_orch = _classes_by_role(new, {"编排", "处理器"})
        if not old_orch and not new_orch:
            return None
        old_patterns = _patterns(old_rel)
        new_patterns = _patterns(new_rel)
        if "策略" in new_patterns and "策略" not in old_patterns:
            assessment = "新流程把差异逻辑抽到策略/处理器，编排与具体实现分离，扩展性通常更好"
        elif "模板方法" in new_patterns and "模板方法" not in old_patterns:
            assessment = "新流程引入模板方法，通用步骤集中在父类，需核对子类钩子是否覆盖旧逻辑"
        else:
            assessment = "两侧编排结构相近，重点核对处理步骤、异常分支和事务边界"
        old_text = _fmt_names(old_orch)
        new_text = _fmt_names(new_orch)
        if old_patterns:
            old_text = f"{old_text}（{_fmt_names(old_patterns, 3)}）"
        if new_patterns:
            new_text = f"{new_text}（{_fmt_names(new_patterns, 3)}）"
        return result(
            old_text,
            new_text,
            f"编排/处理器 {len(old_orch)}→{len(new_orch)}",
            assessment,
            _class_evidence(old, old_orch[0]) if old_orch else "",
        )

    if "代理出口" in name or "出口" in name:
        old_http = [item["name"] for item in old["symbols"] if item["kind"] == "http"]
        new_http = [item["name"] for item in new["symbols"] if item["kind"] == "http"]
        if not old_http and not new_http:
            return None
        common = set(old_http) & set(new_http)
        if common:
            assessment = f"存在共用出口 {_fmt_names(sorted(common), 3)}，需确认限流、超时和熔断是否按入口隔离"
        elif len(new_http) > len(old_http):
            assessment = "新流程出口类型或数量增加，需核对代理选择和故障切换"
        else:
            assessment = "出口集合不同，需核对地址、协议和超时配置"
        return result(
            _fmt_names(old_http),
            _fmt_names(new_http),
            f"出口 {len(old_http)}→{len(new_http)}",
            assessment,
        )

    if "交易码" in name:
        pattern = re.compile(r"(trans|trade|bizcode|交易码)", re.I)
        old_codes = _find_names(old, pattern, {"config", "constant"})
        new_codes = _find_names(new, pattern, {"config", "constant"})
        if not old_codes and not new_codes:
            return None
        changed = [
            item for item in compare_symbols(old["symbols"], new["symbols"])["changed"]
            if item["kind"] in {"config", "constant"} and item["old_value"] != item["new_value"]
        ]
        if changed:
            assessment = "同名交易码/配置取值不同，需确认是否为预期映射变更，并同步回归新旧入口"
        else:
            assessment = "交易码项数量和承载方式不同，需核对映射完整性，避免新流程漏配交易"
        return result(
            _fmt_names(old_codes),
            _fmt_names(new_codes),
            f"交易码相关配置/常量 {len(old_codes)}→{len(new_codes)}",
            assessment,
        )

    if "token" in name.lower():
        pattern = re.compile(r"token", re.I)
        old_tokens = _find_names(old, pattern, {"class"})
        new_tokens = _find_names(new, pattern, {"class"})
        if not old_tokens and not new_tokens:
            return None
        assessment = "两侧都有 token 管理，需确认缓存 key、刷新策略和失效时间不会互相覆盖"
        if len(new_tokens) > len(old_tokens):
            assessment = "新流程 token 管理拆分更细，需确认定时刷新和并发刷新不会产生重复 token"
        return result(
            _fmt_names(old_tokens),
            _fmt_names(new_tokens),
            f"token 管理类 {len(old_tokens)}→{len(new_tokens)}",
            assessment,
            _class_evidence(old, old_tokens[0]) if old_tokens else "",
        )

    if "加解密" in name or "加密" in name:
        pattern = re.compile(r"(crypt|encrypt|decrypt|cipher|sm2|sm4|rsa|aes)", re.I)
        old_crypt = _find_names(old, pattern, {"class"})
        new_crypt = _find_names(new, pattern, {"class"})
        if not old_crypt and not new_crypt:
            return None
        assessment = "加解密实现发生变化时，必须用真实报文做新旧互通验证，避免只验证单侧"
        if set(old_crypt) & set(new_crypt):
            assessment = "存在共用加解密工具类，修改会同时影响两侧，需重点回归"
        return result(
            _fmt_names(old_crypt),
            _fmt_names(new_crypt),
            f"加解密类 {len(old_crypt)}→{len(new_crypt)}",
            assessment,
            _class_evidence(old, old_crypt[0]) if old_crypt else "",
        )

    if "异常" in name:
        pattern = re.compile(r"(exception|errorhandler|errorcodes)", re.I)
        old_exc = _find_names(old, pattern, {"class"})
        new_exc = _find_names(new, pattern, {"class"})
        if not old_exc and not new_exc:
            return None
        assessment = "异常处理入口不同，需核对错误码、错误信息和返回报文在两侧是否一致"
        if len(new_exc) > len(old_exc):
            assessment = "新流程增加统一异常处理类，需核对旧流程分散组装的错误码是否全部覆盖"
        return result(
            _fmt_names(old_exc),
            _fmt_names(new_exc),
            f"异常处理类 {len(old_exc)}→{len(new_exc)}",
            assessment,
        )

    if "脱敏" in name:
        pattern = re.compile(r"(mask|desensit)", re.I)
        old_mask = _find_names(old, pattern)
        new_mask = _find_names(new, pattern)
        if not old_mask and not new_mask:
            return None
        assessment = "脱敏字段配置方式不同时，需逐字段核对卡号、证件号、手机号和报文敏感域"
        if len(new_mask) > len(old_mask):
            assessment = "新流程脱敏入口更多，需确认每个三方 Handler 都配置了脱敏字段"
        return result(
            _fmt_names(old_mask),
            _fmt_names(new_mask),
            f"脱敏相关符号 {len(old_mask)}→{len(new_mask)}",
            assessment,
        )

    if "流水" in name:
        pattern = re.compile(r"(serial|journal|jnl|external_data_task|流水)", re.I)
        old_jnl = _find_names(old, pattern, {"class", "table"})
        new_jnl = _find_names(new, pattern, {"class", "table"})
        if not old_jnl and not new_jnl:
            return None
        common = set(old_jnl) & set(new_jnl)
        assessment = "流水登记时机和字段不同，需核对 requestId、状态更新和失败补偿"
        if common:
            assessment = f"存在共用流水对象 {_fmt_names(sorted(common), 3)}，需确认字段写入互不覆盖"
        return result(
            _fmt_names(old_jnl),
            _fmt_names(new_jnl),
            f"流水相关类/表 {len(old_jnl)}→{len(new_jnl)}",
            assessment,
        )

    if "复用" in name:
        risk = [
            item for item in shared
            if item["kind"] in {
                "数据库表", "配置键", "跨流程依赖", "MQ 监听", "定时任务", "代理出口",
                "共享数据访问", "公共业务类", "公共组件",
            }
        ]
        benign = len(shared) - len(risk)
        if risk:
            assessment = f"共享依赖中 {len(risk)} 项需要重点核对，其余 {benign} 项为实体/工具等合理复用"
        else:
            assessment = "共享依赖以实体、工具和公共协议类为主，属于合理复用，未发现强耦合"
        return result(
            f"{len(shared)} 项共享",
            f"{len(risk)} 项风险依赖",
            f"共享 {len(shared)} 项（风险 {len(risk)} / 合理 {benign}）",
            assessment,
            risk[0]["old_evidence"] if risk else "",
        )

    if "扩展" in name:
        pattern = re.compile(r"(handler|factory|strategy|processor|extension)", re.I)
        old_ext = _find_names(old, pattern, {"class"})
        new_ext = _find_names(new, pattern, {"class"})
        old_cfg = len([item for item in old["symbols"] if item["kind"] == "config"])
        new_cfg = len([item for item in new["symbols"] if item["kind"] == "config"])
        if not old_ext and not new_ext and old_cfg == 0 and new_cfg == 0:
            return None
        if len(new_ext) > len(old_ext):
            assessment = "新流程扩展点更多，新增三方或交易更可能通过实现接口或改配置完成"
        elif len(new_ext) < len(old_ext):
            assessment = "旧流程扩展点更多，新流程可能把差异收敛到更少的入口，需核对是否遗漏扩展场景"
        else:
            assessment = "两侧扩展点数量相近，需核对新增一个三方/交易的实际改动范围"
        return result(
            f"{_fmt_names(old_ext)}；配置 {old_cfg} 项",
            f"{_fmt_names(new_ext)}；配置 {new_cfg} 项",
            f"扩展类 {len(old_ext)}→{len(new_ext)}，配置 {old_cfg}→{new_cfg}",
            assessment,
            _class_evidence(old, old_ext[0]) if old_ext else "",
        )

    if "可维护" in name:
        def stats(profile: dict[str, Any]) -> tuple[int, int, int]:
            classes = len(profile["files"])
            methods = len([item for item in profile["symbols"] if item["kind"] == "method"])
            configs = len([item for item in profile["symbols"] if item["kind"] == "config"])
            return classes, methods, configs

        old_stats = stats(old)
        new_stats = stats(new)
        if not any(old_stats) and not any(new_stats):
            return None
        assessment = "两侧规模相近，需结合类职责和变更频率判断维护成本"
        if new_stats[0] <= old_stats[0] and new_stats[2] >= old_stats[2]:
            assessment = "新流程类数量更少、配置项更多，结构上更集中，但需防止配置复杂度转移"
        return result(
            f"{old_stats[0]} 类 / {old_stats[1]} 方法 / {old_stats[2]} 配置",
            f"{new_stats[0]} 类 / {new_stats[1]} 方法 / {new_stats[2]} 配置",
            f"类 {old_stats[0]}→{new_stats[0]}，方法 {old_stats[1]}→{new_stats[1]}，配置 {old_stats[2]}→{new_stats[2]}",
            assessment,
        )

    if "设计模式" in name:
        old_patterns = _patterns(old_rel)
        new_patterns = _patterns(new_rel)
        if not old_patterns and not new_patterns:
            return None
        if set(new_patterns) - set(old_patterns):
            assessment = f"新流程新增 {_fmt_names(sorted(set(new_patterns) - set(old_patterns)))}，结构上更利于扩展"
        elif set(old_patterns) - set(new_patterns):
            assessment = f"旧流程存在 {_fmt_names(sorted(set(old_patterns) - set(new_patterns)))}，新流程未见对应结构"
        else:
            assessment = "两侧识别到的设计模式相同，需核对具体实现是否等价"
        return result(
            _fmt_names(old_patterns),
            _fmt_names(new_patterns),
            f"模式 {len(old_patterns)}→{len(new_patterns)}",
            assessment,
            _class_evidence(old, old["files"][0]["class"]) if old["files"] else "",
        )

    return None


def evaluate_dimensions(
    dimensions: list[str],
    old: dict[str, Any],
    new: dict[str, Any],
    shared: list[dict[str, Any]],
    type_relations: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    results: list[dict[str, Any]] = []
    skipped: list[str] = []
    relations = type_relations or {}
    for dimension in dimensions:
        name = str(dimension).strip()
        if not name:
            continue
        detail = _dimension_detail(
            name,
            old,
            new,
            relations.get("old", {}),
            relations.get("new", {}),
            shared,
        )
        if not detail:
            skipped.append(name)
            continue
        results.append({"name": name, **detail})
    return results, skipped


KEY_DIFF_KINDS = {"class", "api", "config", "http", "table", "mq", "job"}
KEY_DIFF_ROLES = {"入口", "编排", "处理器", "配置", "代理出口", "数据", "流水", "设计模式"}


def _key_diff_items(diff: dict[str, Any], limit: int = 8) -> list[dict[str, Any]]:
    """只保留类、接口、配置、出口、表等关键差异，方法/常量/工具类不铺开。"""
    items: list[dict[str, Any]] = []
    for change, symbols in (("仅旧有", diff["only_old"]), ("仅新有", diff["only_new"])):
        side_count = 0
        for symbol in symbols:
            if side_count >= 4 or len(items) >= limit:
                break
            if symbol["kind"] not in KEY_DIFF_KINDS:
                continue
            if symbol.get("role") not in KEY_DIFF_ROLES:
                continue
            if change == "仅旧有":
                impact = "旧流程仍有实现，新流程未识别到对应类；下线旧流程前需确认调用方和别名映射"
                location_old, location_new = f"{symbol['file']}:{symbol['line']}", "-"
            else:
                impact = "新流程新增实现，旧流程无对应类；属于新增能力或架构调整，需核对是否覆盖旧场景"
                location_old, location_new = "-", f"{symbol['file']}:{symbol['line']}"
            items.append({
                "change": change,
                "kind": symbol["kind"],
                "name": symbol["name"],
                "role": symbol.get("role", ""),
                "old": location_old,
                "new": location_new,
                "impact": impact,
            })
            side_count += 1
    changed_count = 0
    for changed in diff["changed"]:
        if changed_count >= 2 or len(items) >= limit:
            break
        if changed["kind"] not in {"config", "constant"}:
            continue
        items.append({
            "change": "取值不同",
            "kind": changed["kind"],
            "name": changed["name"],
            "role": "",
            "old": f"{changed['old_file']}:{changed['old_line']}（{changed['old_value']}）",
            "new": f"{changed['new_file']}:{changed['new_line']}（{changed['new_value']}）",
            "impact": "同名符号取值不同，需确认是否为预期变更，避免新旧流程行为不一致",
        })
        changed_count += 1
    return items


def _shared_summary(shared: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """拆分风险共享依赖与合理复用，风险项限量输出，合理项只计数。"""
    risk_items: list[dict[str, Any]] = []
    benign = {"实体/DTO": 0, "工具/常量": 0, "其他公共类": 0}
    per_kind: dict[str, int] = {}
    for item in shared:
        kind = item["kind"]
        if kind == "工具/公共类":
            short = item["name"].rsplit(".", 1)[-1]
            if not BEHAVIORAL_CLASS_RE.search(short) or BENIGN_CLASS_RE.search(short):
                if re.search(r"(dto|vo|request|response|entity|model)", short, re.I):
                    benign["实体/DTO"] += 1
                elif re.search(r"(util|helper|constant|enum)", short, re.I):
                    benign["工具/常量"] += 1
                else:
                    benign["其他公共类"] += 1
                continue
            if re.search(r"(repository|mapper|dao)", short, re.I):
                kind = "共享数据访问"
            elif re.search(r"(service|manager|facade)", short, re.I):
                kind = "公共业务类"
            else:
                kind = "公共组件"
        if per_kind.get(kind, 0) >= SHARED_KIND_LIMITS.get(kind, 4):
            continue
        per_kind[kind] = per_kind.get(kind, 0) + 1
        impact = SHARED_IMPACT.get(kind)
        action = SHARED_ACTION.get(kind)
        if kind == "共享数据访问":
            impact = "两侧共用数据访问接口，修改查询或返回结构会同时影响新旧流程"
            action = "评估是否拆出独立数据访问层，或为改动补充双侧回归"
        elif kind == "公共业务类":
            impact = "两侧共用业务类，修改公共逻辑会同时影响新旧流程"
            action = "确认公共逻辑变更的兼容性，必要时复制为流程私有实现"
        elif kind == "公共组件":
            impact = "两侧共用公共组件，修改会同时影响新旧流程"
            action = "确认组件变更的兼容性和发布顺序"
        risk_items.append({
            **item,
            "kind": kind,
            "impact": impact or item.get("note", ""),
            "action": action or "确认并存期间互不影响",
        })
        if len(risk_items) >= 14:
            break
    return risk_items, benign


def _build_issues(
    risk_shared: list[dict[str, Any]],
    key_diff: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    group_kinds = {"公共业务类", "共享数据访问", "公共组件"}
    groups: dict[str, list[dict[str, Any]]] = {}
    for item in risk_shared:
        if item["kind"] in group_kinds:
            groups.setdefault(item["kind"], []).append(item)
            continue
        issues.append({
            "level": item["risk"],
            "item": f"{item['kind']}：{item['name']}",
            "location": item.get("old_evidence") or item.get("new_evidence") or "-",
            "impact": item["impact"],
            "action": item["action"],
            "needs_confirm": True,
        })
    for kind, items in groups.items():
        names = [item["name"].rsplit(".", 1)[-1] for item in items]
        label = "、".join(names[:3])
        if len(names) > 3:
            label += f" 等 {len(names)} 项"
        first = items[0]
        issues.append({
            "level": first["risk"],
            "item": f"{kind}：{label}",
            "location": first.get("old_evidence") or first.get("new_evidence") or "-",
            "impact": first["impact"],
            "action": first["action"],
            "needs_confirm": True,
        })
    for item in key_diff:
        if item["change"] != "取值不同" or len(issues) >= 10:
            continue
        issues.append({
            "level": "P1",
            "item": f"同名{item['kind']}取值不同：{item['name']}",
            "location": item["old"] if item["old"] != "-" else item["new"],
            "impact": item["impact"],
            "action": "确认差异是否为预期，补充新旧入口对照用例",
            "needs_confirm": True,
        })
    old_only_added = 0
    for item in sorted(key_diff, key=lambda value: 0 if value["kind"] == "class" else 1):
        if item["change"] != "仅旧有" or len(issues) >= 10 or old_only_added >= 1:
            continue
        if item["kind"] != "class" or item["role"] not in {"入口", "编排", "处理器"}:
            continue
        issues.append({
            "level": "P2",
            "item": f"旧流程仍有实现：{item['name']}",
            "location": item["old"],
            "impact": "新流程未识别到对应类，可能存在改名、合并或遗漏",
            "action": "确认旧实现的下线顺序，或在新流程补齐对应能力",
            "needs_confirm": True,
        })
        old_only_added += 1
    for index, item in enumerate(issues, 1):
        item["id"] = f"F-{index:02d}"
    return issues


def _executive(
    risk: str,
    key_diff: list[dict[str, Any]],
    risk_shared: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    old: dict[str, Any],
    new: dict[str, Any],
) -> dict[str, Any]:
    if risk == "高":
        conclusion = "存在共享表、配置或跨流程依赖，不建议在未完成隔离验证前直接切换。"
        coexistence = "需先验证共享依赖和关键差异，再评估并存切换"
    elif risk == "中":
        conclusion = "结构上具备并存基础，但存在需要先核对的关键差异。"
        coexistence = "可并存，需完成关键差异和回归验证"
    else:
        conclusion = "未发现高风险共享依赖，结构上具备并存条件。"
        coexistence = "可并存，仍需验证入口和报文兼容"
    top_diff = [f"{item['change']}：{item['name']}" for item in key_diff[:3]]
    top_risk = [f"{item['kind']}：{item['name']}" for item in risk_shared[:3]]
    actions = list(dict.fromkeys(item["action"] for item in issues))[:3]
    return {
        "conclusion": conclusion,
        "coexistence": coexistence,
        "top_differences": top_diff or ["未发现类、接口、配置级关键差异"],
        "top_risks": top_risk or ["未发现需要重点隔离的共享依赖"],
        "actions": actions or ["完成新旧入口基础链路和异常场景回归"],
        "old_scope": f"{len(old['files'])} 个文件 / {len(old['symbols'])} 个符号",
        "new_scope": f"{len(new['files'])} 个文件 / {len(new['symbols'])} 个符号",
    }


ROLE_GRAPH_PRIORITY = {
    "入口": 0,
    "设计模式": 1,
    "编排": 2,
    "处理器": 3,
    "数据访问": 4,
    "流水": 5,
    "代理出口": 6,
}


def build_main_flow_graph(profile: dict[str, Any], limit: int = 10, external_limit: int = 6) -> dict[str, Any]:
    """只画入口可达的主链路，过滤报文、工具、常量和边缘类。"""
    files = profile["files"]
    if not files:
        return {"mermaid": 'flowchart LR\n  empty["未匹配到文件"]', "nodes": 1, "edges": 0, "omitted": 0}

    by_class = {item["class"]: item for item in files}
    allowed = {name: item for name, item in by_class.items() if item.get("role") in ROLE_GRAPH_PRIORITY}
    entries = [item["class"] for item in files if item.get("role") == "入口"]
    if not entries:
        entries = sorted(
            allowed,
            key=lambda name: len(by_class[name].get("refs", set())),
            reverse=True,
        )[:1]
    if not entries:
        entries = [files[0]["class"]]

    selected: list[str] = []
    seen: set[str] = set()
    queue: list[tuple[str, int]] = [(name, 0) for name in entries[:2]]
    while queue and len(selected) < limit:
        current, depth = queue.pop(0)
        if current in seen or current not in allowed:
            continue
        seen.add(current)
        selected.append(current)
        if depth >= 4:
            continue
        refs = sorted(
            by_class[current].get("refs", set()),
            key=lambda name: ROLE_GRAPH_PRIORITY.get(allowed.get(name, {}).get("role", ""), 9),
        )
        for ref in refs:
            if ref in allowed and ref not in seen:
                queue.append((ref, depth + 1))

    if not selected:
        selected = entries[:1]

    ids = {name: f"n{index}" for index, name in enumerate(selected)}
    lines = ["flowchart LR"]
    for name, node in ids.items():
        role = by_class[name].get("role", "其他")
        style = ROLE_STYLE.get(role)
        suffix = f":::{style}" if style else ""
        lines.append(f'  {node}["{_graph_text(name)}<br/>{_graph_text(role, 12)}"]{suffix}')

    edges: set[tuple[str, str]] = set()
    for name in selected:
        for ref in sorted(by_class[name].get("refs", set())):
            if ref not in ids or ref == name:
                continue
            edge = (ids[name], ids[ref])
            if edge in edges:
                continue
            edges.add(edge)
            lines.append(f"  {ids[name]} --> {ids[ref]}")

    external_ids: dict[tuple[str, str], str] = {}
    selected_paths = {by_class[name]["path"] for name in selected}
    for symbol in profile["symbols"]:
        if symbol["kind"] not in {"table", "http", "mq", "job"} or symbol["file"] not in selected_paths:
            continue
        if len(external_ids) >= external_limit:
            break
        key = (symbol["kind"], symbol["name"])
        if key not in external_ids:
            node = f"e{len(external_ids)}"
            label = _graph_text(symbol["name"])
            if symbol["kind"] == "table":
                lines.append(f'  {node}[("{label}")]')
            elif symbol["kind"] == "http":
                lines.append(f'  {node}[/"{label}"/]')
            elif symbol["kind"] == "mq":
                lines.append('  ' + node + '{{"' + label + '"}}')
            else:
                lines.append(f'  {node}(["{label}"])')
            external_ids[key] = node
        owner = next((item["class"] for item in files if item["path"] == symbol["file"]), "")
        if owner in ids:
            edge = (ids[owner], external_ids[key])
            if edge not in edges:
                edges.add(edge)
                lines.append(f"  {ids[owner]} --> {external_ids[key]}")

    lines.extend(f"  {item}" for item in GRAPH_CLASS_DEFS)
    return {
        "mermaid": "\n".join(lines),
        "nodes": len(ids) + len(external_ids),
        "edges": len(edges),
        "omitted": max(0, len(files) - len(selected)),
    }


def _risk_level(shared: list[dict[str, Any]], diff: dict[str, Any]) -> str:
    if any(item["risk"] == "P0" for item in shared):
        return "高"
    if shared or diff["only_old"] or diff["only_new"] or diff["changed"]:
        return "中"
    return "低"


def _build_regression(
    risk_shared: list[dict[str, Any]],
    key_diff: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    regression: list[dict[str, Any]] = []
    hard = [item for item in risk_shared if item["risk"] == "P0"]
    if hard:
        regression.append({
            "priority": "P0",
            "scope": _fmt_names([item["name"] for item in hard], 5),
            "reason": "新旧流程共用表或配置，并存期间存在读写互相影响风险",
            "cases": [
                "新旧入口并行调用，核对共享表写入结果不冲突",
                "核对共享配置键在两侧的含义和取值一致",
                "验证一侧发布/回滚时另一侧仍可用",
            ],
        })
    if any(item["risk"] == "P1" for item in risk_shared) or any(item["change"] == "取值不同" for item in key_diff):
        p1_items = [item for item in risk_shared if item["risk"] == "P1"]
        p1_names = [item["name"] for item in p1_items]
        if not p1_names:
            p1_names = [item["name"] for item in key_diff if item["change"] == "取值不同"]
        if any(item["kind"] == "跨流程依赖" for item in p1_items):
            reason = "新流程直接引用旧流程类型，旧流程改造或下线会阻断新流程"
            cases = [
                "验证旧流程被引用类改造或下线后新流程仍可编译运行",
                "为新流程补充不依赖旧流程类型的对照用例",
                "验证一侧回滚不影响另一侧",
            ]
        else:
            reason = "存在共用出口或同名取值差异"
            cases = ["逐项核对共享出口的限流和超时", "核对同名配置取值", "验证一侧下线或回滚不影响另一侧"]
        regression.append({
            "priority": "P1",
            "scope": _fmt_names(p1_names[:5], 5),
            "reason": reason,
            "cases": cases,
        })
    regression.append({
        "priority": "P2",
        "scope": "新旧入口基础链路",
        "reason": "并存验证的基础项",
        "cases": [
            "分别通过旧入口和新入口发起一笔正常交易",
            "分别验证异常、超时和重复请求场景",
            "比对两侧日志、流水和返回报文",
        ],
    })
    return regression[:4]


def _graph_text(value: Any, limit: int = 80) -> str:
    text = re.sub(r"\s+", " ", str(value)).strip()
    text = text.replace('"', "'").replace("`", "'")
    return text[:limit]


def _safe_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", str(value))


ROLE_STYLE = {
    "入口": "entry",
    "编排": "orchestration",
    "处理器": "handler",
    "数据访问": "data",
    "流水": "serial",
    "代理出口": "egress",
}

GRAPH_CLASS_DEFS = [
    "classDef entry fill:#dbeafe,stroke:#2563eb,color:#1e3a8a;",
    "classDef orchestration fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e;",
    "classDef handler fill:#fef3c7,stroke:#d97706,color:#92400e;",
    "classDef data fill:#ede9fe,stroke:#7c3aed,color:#4c1d95;",
    "classDef serial fill:#dcfce7,stroke:#16a34a,color:#166534;",
    "classDef egress fill:#ffedd5,stroke:#ea580c,color:#9a3412;",
    "classDef oldnode fill:#dbeafe,stroke:#2563eb,color:#1e3a8a;",
    "classDef newnode fill:#dcfce7,stroke:#16a34a,color:#166534;",
    "classDef shared fill:#fee2e2,stroke:#dc2626,color:#991b1b,stroke-width:2px;",
]


def build_flow_graph(profile: dict[str, Any]) -> dict[str, Any]:
    """把单侧流程画成粗粒度链路图：类调用关系 + 表/MQ/出口。"""
    files = profile["files"]
    if not files:
        return {"mermaid": 'flowchart LR\n  empty["未匹配到文件"]', "nodes": 1, "edges": 0}

    owner_by_path = {item["path"]: item["class"] for item in files}
    ids: dict[str, str] = {}
    lines = ["flowchart LR"]
    for index, item in enumerate(files):
        node = f"n{index}"
        ids[item["class"]] = node
        style = ROLE_STYLE.get(item["role"])
        suffix = f":::{style}" if style else ""
        label = f'{_graph_text(item["class"])}<br/>{_graph_text(item["role"], 12)}'
        lines.append(f'  {node}["{label}"]{suffix}')

    edges: set[tuple[str, str]] = set()
    for item in files:
        src = ids.get(item["class"])
        if not src:
            continue
        for ref in sorted(item.get("refs", set())):
            dst = ids.get(ref)
            if not dst or dst == src:
                continue
            edge = (src, dst)
            if edge in edges:
                continue
            edges.add(edge)
            lines.append(f"  {src} --> {dst}")

    external_ids: dict[tuple[str, str], str] = {}
    for symbol in profile["symbols"]:
        if symbol["kind"] not in {"table", "http", "mq", "job"}:
            continue
        key = (symbol["kind"], symbol["name"])
        if key not in external_ids:
            node = f"e{len(external_ids)}"
            label = _graph_text(symbol["name"])
            if symbol["kind"] == "table":
                lines.append(f'  {node}[("{label}")]')
            elif symbol["kind"] == "http":
                lines.append(f'  {node}[/"{label}"/]')
            elif symbol["kind"] == "mq":
                lines.append('  ' + node + '{{"' + label + '"}}')
            else:
                lines.append(f'  {node}(["{label}"])')
            external_ids[key] = node
        owner = owner_by_path.get(symbol["file"])
        if owner in ids:
            edge = (ids[owner], external_ids[key])
            if edge not in edges:
                edges.add(edge)
                lines.append(f"  {ids[owner]} --> {external_ids[key]}")

    lines.extend(f"  {item}" for item in GRAPH_CLASS_DEFS)
    return {
        "mermaid": "\n".join(lines),
        "nodes": len(ids) + len(external_ids),
        "edges": len(edges),
    }


def _owner_from_evidence(profile: dict[str, Any], evidence: str) -> str:
    path = (evidence or "").split(":")[0]
    if not path:
        return ""
    for item in profile["files"]:
        if item["path"] == path:
            return item["class"]
    return ""


def _shared_owners(profile: dict[str, Any], item: dict[str, Any], evidence: str) -> list[str]:
    owner = _owner_from_evidence(profile, evidence)
    if owner:
        return [owner]
    if item["kind"] == "工具/公共类":
        return [f["class"] for f in profile["files"] if item["name"] in f.get("imports", set())]
    if item["kind"] == "跨流程依赖":
        return [
            f["class"]
            for f in profile["files"]
            if f.get("package") and f"{f['package']}.{f['class']}" == item["name"]
        ]
    return []


def build_shared_graph(
    old: dict[str, Any],
    new: dict[str, Any],
    shared: list[dict[str, Any]],
) -> dict[str, Any]:
    """把新旧流程指向同一张表/配置/出口/公共类的依赖画成对照图。"""
    if not shared:
        return {"mermaid": 'flowchart LR\n  none["未发现共享依赖"]', "nodes": 1, "edges": 0}

    priority = {"P0": 0, "P1": 1, "P2": 2}
    items = sorted(shared, key=lambda item: (priority.get(item["risk"], 9), item["kind"], item["name"]))
    limited = items[:20]
    lines = ["flowchart LR"]
    nodes: set[str] = set()
    edges: set[tuple[str, str]] = set()

    def ensure(node: str, label: str, style: str) -> None:
        if node in nodes:
            return
        nodes.add(node)
        lines.append(f'  {node}["{label}"]:::{style}')

    for index, item in enumerate(limited):
        shared_node = f"s{index}"
        ensure(shared_node, f'{_graph_text(item["name"], 56)}<br/>{item["risk"]}', "shared")
        for prefix, profile, evidence, style, role_label in (
            ("o", old, item.get("old_evidence", ""), "oldnode", "旧"),
            ("n", new, item.get("new_evidence", ""), "newnode", "新"),
        ):
            for owner in _shared_owners(profile, item, evidence)[:3]:
                node = f"{prefix}_{_safe_id(owner)}"
                ensure(node, f"{role_label}：{_graph_text(owner)}", style)
                edge = (node, shared_node)
                if edge in edges:
                    continue
                edges.add(edge)
                lines.append(f"  {node} --> {shared_node}")

    if len(items) > len(limited):
        ensure("more", f"还有 {len(items) - len(limited)} 项共享依赖，见表格", "shared")
    lines.extend(f"  {item}" for item in GRAPH_CLASS_DEFS)
    return {"mermaid": "\n".join(lines), "nodes": len(nodes), "edges": len(edges)}


def build_graphs(
    old: dict[str, Any],
    new: dict[str, Any],
) -> dict[str, Any]:
    return {
        "old": {"title": f"{old['name']}主链路", **build_main_flow_graph(old)},
        "new": {"title": f"{new['name']}主链路", **build_main_flow_graph(new)},
    }


def _flow_meta(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": profile["name"],
        "entries": profile["entries"],
        "packages": profile["packages"],
        "file_count": len(profile["files"]),
        "symbol_count": len(profile["symbols"]),
        "roles": profile["roles"],
        "files": [item["path"] for item in profile["files"]],
    }


def flow_preflight(repo: Path) -> dict[str, Any]:
    if not (repo / ".git").exists():
        raise PreflightError(f"{repo} 不是 git 仓库（缺少 .git）")
    git(repo, "rev-parse", "--is-inside-work-tree")
    head = git(repo, "rev-parse", "HEAD", check=False)
    status = git(repo, "status", "--porcelain", check=False)
    return {
        "repo": str(repo),
        "head_ref": "HEAD",
        "head_sha": head,
        "branch": git(repo, "rev-parse", "--abbrev-ref", "HEAD", check=False),
        "dirty": bool(status),
        "dirty_files": status.splitlines()[:50],
    }


def build_flow_report(
    repo: Path,
    flow_config: dict[str, Any],
    project_name: str = "",
    flow_file: str = "",
    detail: str = "concise",
) -> dict[str, Any]:
    old_config = flow_config.get("old_flow") or {}
    new_config = flow_config.get("new_flow") or {}
    if not old_config or not new_config:
        raise PreflightError("flow.yaml 必须同时包含 old_flow 和 new_flow")
    if not (old_config.get("entries") or old_config.get("packages")):
        raise PreflightError("old_flow 至少需要 entries 或 packages")
    if not (new_config.get("entries") or new_config.get("packages")):
        raise PreflightError("new_flow 至少需要 entries 或 packages")

    info = flow_preflight(repo)
    old = extract_flow(repo, old_config)
    new = extract_flow(repo, new_config)
    if not old["files"]:
        raise PreflightError("old_flow 未匹配到任何文件，请检查 entries / packages 配置")
    if not new["files"]:
        raise PreflightError("new_flow 未匹配到任何文件，请检查 entries / packages 配置")
    diff = compare_symbols(old["symbols"], new["symbols"])
    shared = shared_dependencies(old, new)
    type_relations = {
        "old": extract_type_relations(repo, old),
        "new": extract_type_relations(repo, new),
    }
    graphs = build_graphs(old, new)
    dimensions, skipped_dimensions = evaluate_dimensions(
        list(flow_config.get("dimensions") or []),
        old,
        new,
        shared,
        type_relations,
    )
    risk_shared, benign_shared = _shared_summary(shared)
    key_diff = _key_diff_items(diff)
    issues = _build_issues(risk_shared, key_diff)
    risk = _risk_level(shared, diff)

    summary = {
        "risk": risk,
        "old_symbols": len(old["symbols"]),
        "new_symbols": len(new["symbols"]),
        "old_files": len(old["files"]),
        "new_files": len(new["files"]),
        "only_old": len(diff["only_old"]),
        "only_new": len(diff["only_new"]),
        "changed": len(diff["changed"]),
        "shared": len(shared),
        "shared_risk": len(risk_shared),
        "shared_benign": sum(benign_shared.values()),
        "benign_shared": benign_shared,
        "dimensions": len(dimensions),
        "skipped_dimensions": skipped_dimensions,
        "issues": len(issues),
        "key_differences": len(key_diff),
    }

    uncovered = [
        {"item": "跨仓库调用", "reason": "只扫描当前仓库，其他服务通过 RPC/MQ 的调用未知"},
        {"item": "动态路由与反射", "reason": "运行时决定的分发、策略选择无法从静态文本还原"},
        {"item": "配置中心实际值", "reason": "仓库配置不代表各环境运行时生效值"},
        {"item": "灰度与流量切换", "reason": "入口开关、路由比例、回滚策略不在代码内"},
        {"item": "数据迁移与兼容", "reason": "共享表的历史数据、字段兼容性和补数方案未覆盖"},
        {"item": "业务语义等价", "reason": "工具给出结构事实和待核对项，业务规则是否等价仍需按 prompts/flow-compare.md 判断"},
    ]
    if skipped_dimensions:
        uncovered.append({
            "item": "未识别到结构证据的维度",
            "reason": "、".join(skipped_dimensions) + "；代码中没有匹配到可定位的类、配置或表，需人工确认",
        })
    if info.get("dirty"):
        uncovered.append({"item": "未提交修改", "reason": "工作区存在未提交变更，扫描结果包含工作区当前内容"})

    return {
        "schema_version": SCHEMA_VERSION,
        "mode": "flow-compare",
        "detail": detail,
        "meta": {
            "project_name": project_name or repo.name,
            "repo": str(repo),
            "flow_file": flow_file,
            "head_ref": info["head_ref"],
            "head_sha": info["head_sha"],
            "branch": info["branch"],
            "dirty": info["dirty"],
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "skill_version": SKILL_VERSION,
            "schema_version": SCHEMA_VERSION,
            "template_version": TEMPLATE_VERSION,
        },
        "flows": {"old": _flow_meta(old), "new": _flow_meta(new)},
        "summary": summary,
        "executive": _executive(risk, key_diff, risk_shared, issues, old, new),
        "key_differences": key_diff,
        "shared_dependencies": risk_shared,
        "benign_shared": benign_shared,
        "dimensions": dimensions,
        "issues": issues,
        "graphs": graphs,
        "type_relations": type_relations,
        "roles": {"old": old["roles"], "new": new["roles"]},
        "regression": _build_regression(risk_shared, key_diff),
        "uncovered": uncovered,
        # 完整数据保留在 JSON / Excel，默认报告不展开。
        "diff": diff,
    }
