#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
  PYTHON="python3.12"
fi

SKILLS=(hx-code-review hx-impact-analysis hx-java-decompile hx-gateway-analysis hx-architecture-analysis hx-java-bank-security-audit)

echo "[1/4] 编译检查"
for skill in "${SKILLS[@]}"; do
  "$PYTHON" -m compileall -q "skills/$skill/scripts"
done

echo "[2/4] 单元测试"
for skill in "${SKILLS[@]}"; do
  "$PYTHON" -m unittest discover -s "skills/$skill/tests" -p 'test_*.py' -v
done

echo "[3/4] 打包检查"
for skill in "${SKILLS[@]}"; do
  "$PYTHON" "skills/$skill/scripts/package_skill.py" \
    --skill-dir "skills/$skill" \
    --out-dir dist \
    --quiet
done

echo "[4/4] 基准回归"
"$PYTHON" "skills/hx-code-review/scripts/benchmark.py"

echo "校验完成"
