#!/usr/bin/env bash
# Gets what tests/all.py needs onto a GitHub-hosted Ubuntu 26.04 runner, by the pins in pins.env, requirements.txt and
# tests/tools.toml: LLVM, Clang, NASM, GDB and QEMU from Ubuntu's archive, the Nitpick compiler built from source in
# .nitpick/ unless the cache had it, and the Python packages in build/venv. What isn't as it's pinned stops it, also when
# it comes from the cache.
#
# NPKASM_CI_SKIP_APT=1 is for a trial on one's own machine, without root: the packages are fetched and checked, but not
# installed, and what's there already has to be of the same versions.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
. scripts/pins.sh # pin, die
. .github/ci/pins.env

sha_of() { sha256sum "$1" | cut -d ' ' -f 1; }
check_sha() { # FILE SHA256
    local got
    got=$(sha_of "$1")
    [ "$got" = "$2" ] || die "$1 has digest $got, and $2 is pinned"
}

# 1. The packages
folder=$(mktemp -d)
debs=()
while read -r sha path; do
    [ -n "$sha" ] || continue
    file=$folder/${path##*/}
    for from in $UBUNTU_MIRRORS; do
        if curl -fsSL --retry 3 --connect-timeout 15 -o "$file" "$from/$path"; then break; fi
    done
    [ -f "$file" ] || die "no mirror has $path"
    check_sha "$file" "$sha"
    debs+=("$file")
done <<<"$DEBS"
echo "${#debs[@]} packages fetched, and they're the pinned ones"
if [ "${NPKASM_CI_SKIP_APT:-0}" != 1 ]; then
    sudo apt-get update -qq
    # shellcheck disable=SC2086 # a list of words
    sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends --reinstall --allow-downgrades \
        "${debs[@]}" $OTHER_PACKAGES >/dev/null
fi
is_version() { # SECTION COMMAND...: the gates refuse another version too, but later
    local section=$1 want got
    shift
    want=$(pin "$section" version)
    got=$("$@" 2>&1) || true
    case $got in *"$want"*) echo "$section $want" ;; *) die "$section $want is pinned, and this is ${got%%$'\n'*}" ;; esac
}
for name in llc-20 opt-20 ld.lld-20 llvm-mc-20 llvm-dwarfdump-20; do is_version llvm "$name" --version >/dev/null; done
is_version llvm llc-20 --version
is_version clang clang-20 --version
is_version nasm nasm -v
is_version gnu_as as --version
is_version gdb gdb --version
command -v qemu-system-x86_64 >/dev/null || die "there's no qemu-system-x86_64"

# 2. The Nitpick compiler
commit=$(pin nitpick commit)
if [ ! -d .nitpick/.git ]; then
    git init -q .nitpick
    git -C .nitpick fetch -q --depth 1 "$(pin nitpick repo)" "$commit"
    git -C .nitpick checkout -q --detach FETCH_HEAD
fi
scripts/toolchain.sh # which checks the commit, the checkout and the compiler's IR
check_sha .nitpick/build/npkc "$NPKC_SHA256"
check_sha .nitpick/build/npkrt.o "$NPKRT_O_SHA256"
echo "the compiler and its runtime are the pinned ones"

# 3. The Python packages
if [ ! -d build/venv ]; then
    python3 -m venv build/venv
    build/venv/bin/pip install -q --disable-pip-version-check --no-deps --only-binary=:all: --require-hashes \
        -r .github/ci/requirements.txt
fi
build/venv/bin/python -c 'import jsonschema, z3; print("z3", z3.get_version_string())'
