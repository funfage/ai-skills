#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
  PYTHON="python3.12"
fi

echo "[1/3] 编译检查"
"$PYTHON" -m compileall -q skills/code-review/scripts

echo "[2/3] 单元测试"
"$PYTHON" -m unittest discover -s skills/code-review/tests -p 'test_*.py' -v

echo "[3/3] 打包检查"
"$PYTHON" skills/code-review/scripts/package_skill.py \
  --skill-dir skills/code-review \
  --out-dir dist \
  --quiet

echo "校验完成"
