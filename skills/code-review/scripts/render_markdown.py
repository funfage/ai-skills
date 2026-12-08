#!/usr/bin/env python3
"""Markdown 报告渲染。"""
from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from common import CONFIDENCE_LABEL, SEVERITY_LABEL


def _env(templates_dir: Path) -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(templates_dir / "markdown")),
        autoescape=select_autoescape(disabled_extensions=("md", "j2")),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["severity_label"] = lambda value: SEVERITY_LABEL.get(str(value), str(value))
    env.filters["confidence_label"] = lambda value: CONFIDENCE_LABEL.get(str(value), str(value))
    env.filters["yes_no"] = lambda value: "是" if value else "否"
    env.filters["md_cell"] = lambda value: str(value or "").replace("|", "\\|").replace("\n", "<br>")
    return env


def render(report: dict, templates_dir: Path, out_path: Path) -> Path:
    env = _env(templates_dir)
    template = env.get_template("report.md.j2")
    text = template.render(**report)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    return out_path
