#!/bin/sh
# Every gate through Stage 2, in order. A gate that isn't run hasn't passed.
set -eu
cd "$(dirname "$0")/.."

tests/stage1.sh
python3 tests/macros/run.py
python3 tests/at06_expand.py
python3 tests/extensions.py
echo "Stage 2: all gates pass"
