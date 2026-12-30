#!/bin/sh
# Every gate through Stage 5, in order. A gate that isn't run hasn't passed.
set -eu
cd "$(dirname "$0")/.."

tests/stage4.sh
python3 tests/nasm/compare.py
python3 tests/nasm/compare.py -w
python3 tests/diff_macros.py --seed 50 --cases 2400
python3 tests/diff_nasm.py
python3 tests/llvm_decode.py
python3 tests/malformed.py
python3 tests/debug_cfi.py
python3 tests/speed.py
python3 tests/trophies/run.py
echo "Stage 5: all gates pass"
