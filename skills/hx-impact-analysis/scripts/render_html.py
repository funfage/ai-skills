"""渲染 HTML 影响报告。"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined


def render_html(
    report: dict[str, Any],
    template_path: Path,
    output: Path,
    asset_dir: Path | None = None,
) -> None:
    env = Environment(
        loader=FileSystemLoader(str(template_path.parent)),
        autoescape=True,
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=StrictUndefined,
    )
    template = env.get_template(template_path.name)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(template.render(report=report), encoding="utf-8")
    if asset_dir and asset_dir.is_dir():
        target = output.parent / "assets"
        target.mkdir(parents=True, exist_ok=True)
        for item in sorted(asset_dir.iterdir()):
            if item.is_file():
                shutil.copy2(item, target / item.name)
