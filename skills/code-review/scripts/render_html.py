#!/usr/bin/env python3
"""HTML 报告渲染：单文件、自包含、可打印。"""
from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from common import CONFIDENCE_LABEL, SEVERITY_LABEL


def _env(templates_dir: Path) -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(templates_dir / "html")),
        autoescape=select_autoescape(enabled_extensions=("html", "htm", "xml", "j2")),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["severity_label"] = lambda value: SEVERITY_LABEL.get(str(value), str(value))
    env.filters["confidence_label"] = lambda value: CONFIDENCE_LABEL.get(str(value), str(value))
    env.filters["yes_no"] = lambda value: "是" if value else "否"
    return env


def render(report: dict, templates_dir: Path, out_path: Path) -> Path:
    env = _env(templates_dir)
    template = env.get_template("report.html.j2")
    css = (templates_dir / "html" / "report.css").read_text(encoding="utf-8")
    text = template.render(css=css, **report)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    return out_path
