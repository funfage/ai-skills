"""轻量文件缓存：按内容哈希缓存解析结果和规则命中。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

CACHE_DIR_NAME = ".hx-review-cache"
CACHE_VERSION = 1


class FileCache:
    def __init__(self, root: Path) -> None:
        self.root = root / CACHE_DIR_NAME / f"v{CACHE_VERSION}"
        self.enabled = True

    def _file(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self.root / digest[:2] / f"{digest}.json"

    def get(self, key: str) -> Any | None:
        if not self.enabled:
            return None
        path = self._file(key)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if data.get("key") != key:
            return None
        return data.get("value")

    def set(self, key: str, value: Any) -> None:
        if not self.enabled:
            return
        path = self._file(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".tmp")
            temp.write_text(
                json.dumps({"key": key, "value": value}, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(temp, path)
        except OSError:
            return
