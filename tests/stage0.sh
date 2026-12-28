#!/bin/sh
# Every Stage 0 gate, in order. A gate that isn't run hasn't passed.
set -eu
cd "$(dirname "$0")/.."

tests/at01_seed.sh
tests/at02_nikos.sh
scripts/build.sh tests/contracts/contracts.npk >/dev/null
out=$(./build/contracts)
[ "$out" = "npkasm contracts: all types round-trip" ] || {
    echo "contracts FAIL: printed '$out'"
    exit 1
}
echo "contracts pass: every shared type builds and reads back"
scripts/build.sh src/npkasm.npk >/dev/null
python3 tests/at25_thin.py
python3 tests/thin/smoke.py
echo "Stage 0: all gates pass"
