#!/usr/bin/env python3
"""把 hx-architecture-analysis 打成平台可导入的 zip，并生成 sha256。

自包含实现：不依赖仓库内其它 skill 的 common.py，也不依赖 PyYAML。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

INCLUDE = ["SKILL.md", "requirements.txt", "references", "scripts", "templates", "prompts", "schema"]
EXCLUDE_DIRS = {"__pycache__", ".pytest_cache", ".git"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo"}

DEFAULT_VERSION = "0.1.0"
DEFAULT_SCHEMA_VERSION = "1.0"


def read_skill_meta(skill_dir: Path) -> dict[str, str]:
    """平台只要求 SKILL.md，元数据从其 YAML front matter 的顶层标量读取。"""
    text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    if not text.startswith("---"):
        return meta
    end = text.find("\n---", 4)
    if end == -1:
        return meta
    for raw in text[4:end].splitlines():
        line = raw.rstrip()
        if not line or line.startswith((" ", "\t", "-", "#")) or ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta


def _collect(skill_dir: Path) -> list[Path]:
    files: list[Path] = []
    for item in INCLUDE:
        path = skill_dir / item
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            for child in path.rglob("*"):
                if child.is_file() and not any(part in EXCLUDE_DIRS for part in child.parts):
                    if child.suffix not in EXCLUDE_SUFFIXES:
                        files.append(child)
    return sorted(set(files))


def package(skill_dir: Path, out_dir: Path, version: str | None = None) -> tuple[Path, Path]:
    skill_dir = skill_dir.expanduser().resolve()
    out_dir = out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    meta = read_skill_meta(skill_dir)
    name = meta.get("name") or skill_dir.name
    version = version or meta.get("version") or DEFAULT_VERSION

    files = _collect(skill_dir)
    if not files:
        raise SystemExit(f"skill 目录没有可打包文件：{skill_dir}")

    stage = Path(tempfile.mkdtemp(prefix=f"{name}-{version}-"))
    try:
        for source in files:
            target = stage / source.relative_to(skill_dir)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

        manifest = {
            "name": name,
            "version": version,
            "schema_version": meta.get("schema_version") or DEFAULT_SCHEMA_VERSION,
            "template_version": meta.get("template_version") or version,
            "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "files": [
                str(p.relative_to(stage)) for p in sorted(stage.rglob("*")) if p.is_file()
            ],
        }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        zip_path = out_dir / f"{name}-{version}.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(stage).as_posix())
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    checksum_path = out_dir / f"{name}-{version}.sha256"
    checksum_path.write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
    return zip_path, checksum_path


def main() -> int:
    parser = argparse.ArgumentParser(description="打包 hx-architecture-analysis skill")
    parser.add_argument("--skill-dir", default="skills/hx-architecture-analysis")
    parser.add_argument("--out-dir", default="dist")
    parser.add_argument("--version", default=None)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    zip_path, checksum_path = package(Path(args.skill_dir), Path(args.out_dir), args.version)
    if not args.quiet:
        print(f"打包完成：{zip_path}")
        print(f"校验文件：{checksum_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
