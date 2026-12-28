#!/bin/sh
# Gate AT-01 (plan doc 05 section 3): the seed builds at -O0 and -O2 with
# the pinned tools, and each build prints exactly the expected line and
# exits 0. The answer is the text in tests/seed/expected.txt.
set -eu
cd "$(dirname "$0")/.."

scripts/build.sh tests/seed/seed.npk -O0 >/dev/null
scripts/build.sh tests/seed/seed.npk >/dev/null

fail=0
for prog in build/seed.O0 build/seed; do
    out=$("$prog") || { echo "AT-01 FAIL: $prog exited $?"; fail=1; continue; }
    want=$(cat tests/seed/expected.txt)
    if [ "$out" != "$want" ]; then
        echo "AT-01 FAIL: $prog printed '$out', want '$want'"
        fail=1
    fi
done
[ "$fail" -eq 0 ] || exit 1
echo "AT-01 pass: seed at -O0 and -O2 prints the expected line and exits 0"
