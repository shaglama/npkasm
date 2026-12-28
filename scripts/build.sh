#!/bin/sh
# Build one program: scripts/build.sh PROGRAM.npk [-O0]
#
# The result is build/PROGRAM, or build/PROGRAM.O0 for the unoptimised
# build. This is the build of record: npkg can only build Nitpick itself
# (plan doc 00 section 1). Run scripts/toolchain.sh first; this script
# runs it for you when the compiler is not there yet.
set -eu
cd "$(dirname "$0")/.."
. scripts/pins.sh

[ $# -ge 1 ] || die "usage: scripts/build.sh PROGRAM.npk [-O0]"
[ -x .nitpick/build/npkc ] && [ -f .nitpick/build/npkrt.o ] || scripts/toolchain.sh
want_llvm

out=build/$(basename "$1" .npk)
mkdir -p build
if [ "${2:-}" = -O0 ]; then
    out=$out.O0
    .nitpick/build/npkc "$1" -o "$out.ll" --extra-picky=no-wildx
    "$LLC" -O0 -filetype=obj -relocation-model=static "$out.ll" -o "$out.o"
else
    .nitpick/build/npkc "$1" -o "$out.ll" --extra-picky=no-wildx
    "$OPT" -O2 -S "$out.ll" -o "$out.opt.ll"
    "$LLC" -O2 -filetype=obj -relocation-model=static "$out.opt.ll" -o "$out.o"
fi
"$LLD" -static -o "$out" "$out.o" .nitpick/build/npkrt.o
echo "built $out"
