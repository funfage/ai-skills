"""渲染 Markdown 影响报告。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined


def render_markdown(report: dict[str, Any], template_path: Path, output: Path) -> None:
    env = Environment(
        loader=FileSystemLoader(str(template_path.parent)),
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=StrictUndefined,
    )
    template = env.get_template(template_path.name)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(template.render(report=report), encoding="utf-8")
