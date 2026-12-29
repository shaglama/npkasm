#!/bin/sh
# Every gate through Stage 3, in order. A gate that isn't run hasn't passed.
set -eu
cd "$(dirname "$0")/.."

tests/stage2.sh
python3 tests/at09_ea.py
python3 tests/at10_directives.py
python3 tests/at11_proc.py
python3 tests/at12_insns.py
python3 tests/at13_simd.py
python3 tests/float/at_floats.py
echo "Stage 3: all gates pass"
