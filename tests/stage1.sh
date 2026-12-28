#!/bin/sh
# Every gate through Stage 1, in order. A gate that isn't run hasn't passed.
set -eu
cd "$(dirname "$0")/.."

if [ ! -x build/venv/bin/python ]; then
    python3 -m venv build/venv
    build/venv/bin/pip install -q jsonschema==4.26.0
fi

tests/stage0.sh
build/venv/bin/python tests/at03_places.py
python3 tests/at04_lex.py
echo "Stage 1: all gates pass"
