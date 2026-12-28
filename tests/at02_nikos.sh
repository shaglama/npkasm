#!/bin/sh
# Gate AT-02 (plan doc 05 section 3): NIKOS has run on the seed's entry
# point and reports 0 errors and 0 warnings, and its report is kept at
# tests/seed/nikos-report.txt. Not installed is not passed.
#
# The entry point is seed_checks_hold, which calls every packer, Loc
# constructor and range test the seed checks and asserts each result, so
# SAFE says something about the values. "SAFE" means those checks for
# those functions, and nothing about what they compute (doc 04 section
# 2.1); the values themselves are gate AT-01's business.
#
# NIKOS is looked for in NIKOS_BIN, else in ~/.local/nikos/bin.
set -eu
cd "$(dirname "$0")/.."
. scripts/pins.sh

NIKOS_BIN=${NIKOS_BIN:-$HOME/.local/nikos/bin}
[ -x "$NIKOS_BIN/ikos-analyzer" ] && [ -x "$NIKOS_BIN/ikos-pp" ] && [ -x "$NIKOS_BIN/ikos-report" ] ||
    die "NIKOS is not in $NIKOS_BIN, so AT-02 has not passed"
command -v llvm-as-20 >/dev/null 2>&1 || die "llvm-as-20 is needed for AT-02"

[ -f build/seed.ll ] || scripts/build.sh tests/seed/seed.npk -O0 >/dev/null
llvm-as-20 build/seed.ll -o build/seed.bc
"$NIKOS_BIN/ikos-pp" build/seed.bc -o build/seed.pp.bc
"$NIKOS_BIN/ikos-analyzer" -allow-dbg-mismatch \
    -a=boa -a=dbz -a=nullity -a=sio -a=shc \
    --entry-points="npk.seed.seed_checks_hold" \
    -o build/seed.db build/seed.pp.bc
"$NIKOS_BIN/ikos-report" -s full build/seed.db > tests/seed/nikos-report.txt.new
mv tests/seed/nikos-report.txt.new tests/seed/nikos-report.txt

grep -q "Total number of definite unsafe checks: 0" tests/seed/nikos-report.txt ||
    die "AT-02 FAIL: NIKOS found definite unsafe checks; see tests/seed/nikos-report.txt"
grep -q "Total number of warnings              : 0" tests/seed/nikos-report.txt ||
    die "AT-02 FAIL: NIKOS reported warnings; see tests/seed/nikos-report.txt"
grep -q "The program is SAFE" tests/seed/nikos-report.txt ||
    die "AT-02 FAIL: NIKOS did not report SAFE; see tests/seed/nikos-report.txt"
echo "AT-02 pass: NIKOS reports 0 errors and 0 warnings on seed_checks_hold"
