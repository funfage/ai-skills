"""反向检索变更符号的引用，生成影响清单与回归范围。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from common import SKILL_VERSION, TEMPLATE_VERSION, iter_source_files, module_of


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _is_test_or_doc(path: str) -> bool:
    lower = path.lower()
    return (
        "/test/" in lower
        or lower.startswith("test/")
        or lower.endswith((".md", ".txt"))
        or lower.startswith(("document/", "doc/", "docs/"))
    )


def _classify_ref(change: dict[str, Any], path: str, text: str) -> tuple[str, str, str]:
    """返回 (影响类型, 优先级, 说明)。"""
    lower = path.lower()
    if _is_test_or_doc(path):
        return "测试/文档", "P2", "测试、文档或建表脚本引用"
    if change["type"] == "api":
        return "入口", "P0", "接口定义或调用路径"
    if change["type"] == "config":
        return "配置", "P1", "配置键引用"
    if change["type"] == "table":
        return "数据", "P0" if path.endswith(".sql") else "P1", "表/字段引用"
    if change["type"] in {"job", "mq"}:
        return "任务/MQ", "P1", "任务或消息监听"
    if "controller" in lower or "@RestController" in text:
        return "入口调用方", "P0", "Controller 调用"
    if "mapper" in lower or "dao" in lower or path.endswith(".xml"):
        return "数据访问", "P1", "Mapper/DAO 调用"
    if "@Scheduled" in text or "Listener" in text:
        return "任务/MQ", "P1", "任务或监听调用"
    if "service" in lower:
        return "调用方", "P1", "Service 调用"
    return "调用方", "P2", "代码引用"


def _confidence(change: dict[str, Any], kind: str) -> str:
    if kind in {"class", "method"}:
        if len(change["name"]) <= 3:
            return "low"
        return "high"
    if kind in {"config", "table"}:
        return "medium"
    return "medium"


def _is_definition_line(line: str, name: str) -> bool:
    stripped = line.strip()
    if stripped.startswith(("import ", "package ")):
        return True
    if re.match(r"^(?:public|protected|private)\s+.*\b" + re.escape(name) + r"\s*\(", stripped):
        return True
    if re.match(r"^[\w<>\[\].,\s]+\s+" + re.escape(name) + r"\s*\([^)]*\)\s*;", stripped):
        return True
    if re.search(r"\b(?:class|interface|enum)\s+" + re.escape(name) + r"\b", stripped):
        return True
    return False


def _search(
    index: list[dict[str, Any]],
    change: dict[str, Any],
    max_refs: int,
    needles: list[str] | None = None,
) -> list[dict[str, Any]]:
    kind = change["type"]
    names = needles or [change["name"]]
    patterns: list[re.Pattern[str]] = []
    for name in names:
        if kind == "api":
            patterns.append(re.compile(r"[\"']" + re.escape(name.split(" ", 1)[-1]) + r"[\"']"))
        elif kind == "method":
            patterns.append(re.compile(r"\b" + re.escape(name) + r"\s*\("))
        elif kind == "table":
            patterns.append(re.compile(r"\b" + re.escape(name) + r"\b", re.IGNORECASE))
        elif kind == "config":
            patterns.append(re.compile(re.escape(name), re.IGNORECASE))
        else:
            patterns.append(re.compile(r"\b" + re.escape(name) + r"\b"))

    impacts: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    file_counts: dict[str, int] = {}
    per_file_limit = 3 if kind == "table" else 6
    for item in index:
        path = item["path"]
        if kind in {"class", "method"} and path == change["file"]:
            continue
        if file_counts.get(path, 0) >= per_file_limit:
            continue
        text = item["text"]
        lines = text.splitlines()
        for pattern in patterns:
            for match in pattern.finditer(text):
                line = _line_of(text, match.start())
                if path == change["file"] and line == change["line"]:
                    continue
                if kind in {"class", "method"} and 1 <= line <= len(lines):
                    if _is_definition_line(lines[line - 1], change["name"]):
                        continue
                stripped = lines[line - 1].strip() if 1 <= line <= len(lines) else ""
                if stripped.startswith(("//", "*", "/*", "#")):
                    continue
                if kind == "api":
                    if path.endswith(".sql"):
                        continue
                    if path != change["file"] and re.match(r"^@(?:Get|Post|Put|Delete|Patch|Request)Mapping\b", stripped):
                        continue
                if (path, line) in seen:
                    continue
                seen.add((path, line))
                file_counts[path] = file_counts.get(path, 0) + 1
                impact_type, priority, note = _classify_ref(change, path, text)
                direction = "直接" if module_of(path) == change.get("module") else "间接"
                confidence = _confidence(change, kind)
                if direction == "间接" and confidence == "high":
                    confidence = "medium"
                impacts.append({
                    "type": impact_type,
                    "object": change["name"],
                    "direction": direction,
                    "impact": f"{note}：{change['detail'] or change['name']}",
                    "evidence": _snippet(text, line),
                    "file": path,
                    "line": line,
                    "confidence": confidence,
                    "priority": priority,
                    "needs_confirm": confidence != "high" or direction == "间接",
                    "source_change": f"{change['type']}:{change['name']}",
                })
                if len(impacts) >= max_refs:
                    return impacts
    return impacts


def _snippet(text: str, line: int, limit: int = 180) -> str:
    lines = text.splitlines()
    if 1 <= line <= len(lines):
        return lines[line - 1].strip()[:limit]
    return ""


def _dedupe(impacts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str, int]] = set()
    result: list[dict[str, Any]] = []
    for item in impacts:
        key = (item["type"], item["object"], item["file"], item["line"])
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _build_regression(impacts: list[dict[str, Any]], changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    regression: list[dict[str, Any]] = []
    for priority in ("P0", "P1", "P2"):
        objects = [item["object"] for item in impacts if item["priority"] == priority]
        if not objects:
            continue
        # 去重并保持稳定顺序
        unique = list(dict.fromkeys(objects))[:12]
        regression.append({
            "priority": priority,
            "scope": "、".join(unique),
            "reason": f"变更涉及 {len(objects)} 个 {priority} 级影响点",
            "cases": [f"覆盖 {obj} 相关正常/异常路径" for obj in unique[:6]],
        })
    if changes:
        regression.insert(0, {
            "priority": "P0",
            "scope": "编译、启动、单元测试",
            "reason": "所有变更的基础验证",
            "cases": ["mvn -q -DskipTests compile", "运行受影响模块单测", "启动应用检查 Bean 初始化"],
        })
    return regression


def _uncovered(context: dict[str, Any]) -> list[dict[str, Any]]:
    items = [
        {"item": "跨仓库调用方", "reason": "当前只索引本仓库，其他服务调用方未知"},
        {"item": "反射、AOP、SPI、动态路由", "reason": "静态文本检索无法完整还原运行时调用"},
        {"item": "配置中心/环境实际值", "reason": "仓库内配置不代表运行时生效值"},
        {"item": "编译与单测", "reason": "本次分析未执行构建和测试"},
    ]
    meta = context.get("meta", {})
    if meta.get("is_shallow"):
        items.append({"item": "浅克隆历史", "reason": "历史不完整，diff 和调用关系可能缺失"})
    if meta.get("dirty"):
        items.append({"item": "未提交修改", "reason": "工作区存在未提交变更，未纳入本次 diff"})
    return items


CHANGE_PRIORITY = {"api": 0, "config": 1, "table": 2, "class": 3, "job": 4, "mq": 5, "method": 6}
BUSINESS_CLASS_RE = re.compile(
    r"(controller|service|repository|mapper|dao|client|config|handler|listener|job|interceptor|filter|facade)",
    re.I,
)
LOW_VALUE_CLASS_RE = re.compile(
    r"(application|response|request|dto|vo$|entity$|model$|enum$|constant|errorcode$|exception$|resource$)",
    re.I,
)


def _class_change_impact(name: str) -> tuple[int, str]:
    """给类变更排序并生成更具体的说明，过滤启动类、DTO、异常等低价值项。"""
    if LOW_VALUE_CLASS_RE.search(name) and not re.search(r"handler", name, re.I):
        return 9, ""
    if re.search(r"controller", name, re.I):
        return 0, "入口类变更，所有调用方和路由需同步"
    if re.search(r"service", name, re.I):
        return 1, "业务服务变更，需核对编排、事务和远程调用"
    if re.search(r"(client|config)", name, re.I):
        return 2, "客户端或配置变更，需核对地址、超时、重试和降级"
    if re.search(r"(repository|mapper|dao)", name, re.I):
        return 3, "数据访问变更，需核对 SQL、返回结构和分页"
    if re.search(r"handler", name, re.I):
        return 4, "处理器变更，需核对策略映射和异常分支"
    return 5, "类结构变更，需核对继承、注入和序列化"


def _key_changes(changes: list[dict[str, Any]], limit: int = 8) -> list[dict[str, Any]]:
    """只保留接口、业务类、配置、表和任务等关键变更，过滤 DTO/异常/启动类。"""
    picked: list[tuple[int, int, dict[str, Any], str]] = []
    for item in changes:
        if item["type"] == "method":
            continue
        impact = {
            "api": "接口路径或方法变更，所有调用方需同步",
            "config": "配置键变更，需核对各环境取值和默认值",
            "table": "表或字段变更，需核对 DDL、数据和兼容性",
            "job": "任务变更，需核对调度和重复执行",
            "mq": "消息监听变更，需核对消费组和幂等",
        }.get(item["type"], "代码变更")
        score = CHANGE_PRIORITY.get(item["type"], 9)
        if item["type"] == "class":
            score, impact = _class_change_impact(item["name"])
            if not impact:
                continue
        picked.append((score, CHANGE_PRIORITY.get(item["type"], 9), item, impact))
    picked.sort(key=lambda value: (value[0], value[1], value[2]["file"], value[2]["line"]))
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for _, _, item, impact in picked:
        key = (item["type"], item["name"])
        if key in seen:
            continue
        seen.add(key)
        result.append({**item, "impact": impact})
        if len(result) >= limit:
            break
    return result


def _key_impacts(
    impacts: list[dict[str, Any]],
    key_changes: list[dict[str, Any]],
    limit: int = 10,
) -> list[dict[str, Any]]:
    """优先展示关键变更对象的影响，避免被通用类名的引用淹没。"""
    order = {"P0": 0, "P1": 1, "P2": 2}
    key_names = {item["name"] for item in key_changes}
    self_keys = {(item["file"], item["line"], item["name"]) for item in key_changes}
    preferred = [
        item for item in impacts
        if item["object"] in key_names
        and item["type"] != "测试/文档"
        and (item["file"], item["line"], item["object"]) not in self_keys
        and not item["impact"].endswith("：变更点")
    ]
    candidates = preferred or [
        item for item in impacts
        if item["type"] != "测试/文档"
        and (item["file"], item["line"], item["object"]) not in self_keys
        and not item["impact"].endswith("：变更点")
    ]
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in sorted(
        candidates,
        key=lambda value: (order.get(value["priority"], 9), 0 if value["direction"] == "直接" else 1, value["id"]),
    ):
        key = (item["object"], item["type"])
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
        if len(result) >= limit:
            break
    return result


def _executive(
    report: dict[str, Any],
    key_changes: list[dict[str, Any]],
    key_impacts: list[dict[str, Any]],
) -> dict[str, Any]:
    summary = report["summary"]
    risk = summary["risk"]
    if risk == "高":
        conclusion = "变更影响入口或数据等高优先级对象，建议修改并完成重点回归后再提交。"
    elif risk == "中":
        conclusion = "变更存在中等影响面，需完成调用方和配置核对。"
    else:
        conclusion = "未发现高优先级影响点，按基础回归验证即可。"
    top_changes = [f"{item['type']}：{item['name']}" for item in key_changes[:3]]
    top_impacts = [f"{item['priority']} {item['type']}：{item['object']}" for item in key_impacts[:3]]
    actions = list(dict.fromkeys(f"覆盖 {item['object']} 相关正常/异常路径" for item in key_impacts))[:3]
    if not actions:
        actions = ["执行编译和受影响模块单测", "验证变更入口的正常和异常路径"]
    meta = report["meta"]
    return {
        "conclusion": conclusion,
        "scope": f"{meta.get('changed_files', 0)} 个文件 / {len(report['changes'])} 个变更符号",
        "top_changes": top_changes or ["未提取到类、接口或配置级变更"],
        "top_impacts": top_impacts or ["未发现明确的下游引用"],
        "actions": actions,
    }


def analyze(
    context: dict[str, Any],
    changes: list[dict[str, Any]],
    repo: Path,
    max_refs: int = 30,
    detail: str = "concise",
) -> dict[str, Any]:
    index = [{"path": path, "text": text} for path, text in iter_source_files(repo)]
    impacts: list[dict[str, Any]] = []

    for change in changes:
        # 变更本身也是一个影响点，保证接口/表/配置变更不会因没有引用而丢失
        impact_type, priority, note = _classify_ref(change, change["file"], change.get("detail", ""))
        impacts.append({
            "type": impact_type,
            "object": change["name"],
            "direction": "直接",
            "impact": f"{note}：变更点",
            "evidence": change.get("detail", ""),
            "file": change["file"],
            "line": change["line"],
            "confidence": "high",
            "priority": priority,
            "needs_confirm": False,
            "source_change": f"{change['type']}:{change['name']}",
        })
        needles = None
        if change["type"] == "config" and "." in change["name"]:
            needles = [change["name"], change["name"].rsplit(".", 1)[-1]]
        impacts.extend(_search(index, change, max_refs, needles=needles))

    impacts = _dedupe(impacts)
    for idx, item in enumerate(impacts, 1):
        item["id"] = f"I-{idx:02d}"

    p0 = sum(1 for item in impacts if item["priority"] == "P0")
    p1 = sum(1 for item in impacts if item["priority"] == "P1")
    p2 = sum(1 for item in impacts if item["priority"] == "P2")
    confirmed = sum(1 for item in impacts if not item["needs_confirm"])
    suspected = len(impacts) - confirmed
    risk = "高" if p0 else ("中" if p1 else "低")

    key_changes = _key_changes(changes)
    key_impacts = _key_impacts(impacts, key_changes)
    key_names = {item["name"] for item in key_changes}
    regression_impacts = [item for item in impacts if item["object"] in key_names] or impacts
    report = {
        "schema_version": "1.0",
        "detail": detail,
        "meta": {
            **context.get("meta", {}),
            "generated_at": context.get("meta", {}).get("generated_at"),
            "project_name": context.get("meta", {}).get("project_name", ""),
            "skill_version": SKILL_VERSION,
            "template_version": TEMPLATE_VERSION,
        },
        "summary": {
            "risk": risk,
            "p0": p0,
            "p1": p1,
            "p2": p2,
            "confirmed": confirmed,
            "suspected": suspected,
            "changes": len(changes),
            "impacts": len(impacts),
            "key_changes": len(key_changes),
            "key_impacts": len(key_impacts),
            "method_changes": len([item for item in changes if item["type"] == "method"]),
        },
        "changes": changes,
        "impacts": impacts,
        "key_changes": key_changes,
        "key_impacts": key_impacts,
        "regression": _build_regression(regression_impacts, changes),
        "uncovered": _uncovered(context),
    }
    report["executive"] = _executive(report, key_changes, key_impacts)
    return report
