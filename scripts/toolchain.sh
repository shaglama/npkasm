#!/bin/sh
# Get the pinned Nitpick compiler into .nitpick/ and build it: about a
# minute, once. The clone comes from the repository that tests/tools.toml
# names; NITPICK_REPO can name another (a local checkout's path works, and
# only reads it). Nothing outside .nitpick/ and build/ is written.
set -eu
cd "$(dirname "$0")/.."
. scripts/pins.sh
want_llvm

commit=$(pin nitpick commit)
repo=${NITPICK_REPO:-$(pin nitpick repo)}

if [ ! -d .nitpick/.git ]; then
    rm -rf .nitpick
    git clone --quiet --no-checkout "$repo" .nitpick
    git -C .nitpick checkout --quiet --detach "$commit"
fi
head=$(git -C .nitpick rev-parse HEAD)
[ "$head" = "$commit" ] || die ".nitpick is at $head, and $commit is pinned"
[ -z "$(git -C .nitpick status --porcelain --untracked-files=no)" ] ||
    die ".nitpick has changes in it; it is a pinned copy, not a workspace"

want=$(pin nitpick npkc_ll_sha256)
[ -n "$want" ] || die "no npkc_ll_sha256 in tests/tools.toml"
sum() { sha256sum "$1" | cut -d ' ' -f 1; }

cd .nitpick
mkdir -p build
if [ ! -x build/npkc ] || [ ! -f build/npkrt.o ] || [ ! -f build/npkc.ll ] ||
   [ "$(sum build/npkc.ll)" != "$want" ]; then
    echo "building the Nitpick compiler at $commit"
    asm="$LLC -O0 -filetype=obj -relocation-model=static"
    $asm runtime/npkrt.ll -o build/npkrt.o
    $asm bootstrap/seed/stage1.ll -o build/builder.o
    "$LLD" -static -o build/builder build/builder.o build/npkrt.o
    ./build/builder src/npkc.npk -o build/npkc.ll
    [ "$(sum build/npkc.ll)" = "$want" ] ||
        die "npkc.ll has digest $(sum build/npkc.ll), and $want is pinned"
    $asm build/npkc.ll -o build/npkc.o
    "$LLD" -static -o build/npkc build/npkc.o build/npkrt.o
fi
echo "Nitpick $commit is ready, npkc.ll $want"
