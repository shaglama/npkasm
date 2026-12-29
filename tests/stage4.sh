#!/bin/sh
# Every gate through Stage 4, in order. A gate that isn't run hasn't passed.
set -eu
cd "$(dirname "$0")/.."

tests/stage3.sh
if ! build/venv/bin/python -c 'import z3' >/dev/null 2>&1; then
    build/venv/bin/pip install -q z3-solver==4.16.0.0
fi
python3 tests/at08_cookbook.py
python3 tests/at14_bin.py
python3 tests/at15_layout.py
python3 tests/at16_reloc.py
python3 tests/at17_list.py
python3 tests/at18_ehframe.py
python3 tests/at19_dwarf.py
python3 tests/unit_encoder.py
build/venv/bin/python tests/proofs.py
echo "Stage 4: all gates pass"
