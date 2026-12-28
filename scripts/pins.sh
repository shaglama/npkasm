# Sourced by the other scripts, from the repository's root. Reads
# tests/tools.toml, and finds the pinned LLVM: in the directory LLVM_BIN
# names when it is set, otherwise under its versioned names on PATH
# (llc-20 and the like). No other place is searched.

pin() { # pin SECTION KEY
    awk -v s="[$1]" -v k="$2" '
        $0 == s { on = 1; next }
        /^\[/   { on = 0 }
        on && $1 == k { gsub(/"/, "", $3); print $3; exit }' tests/tools.toml
}

die() { echo "$0: $*" >&2; exit 1; }

# Sets LLC, OPT and LLD to the three programs of the pinned LLVM, each
# checked to report the pinned version.
want_llvm() {
    want=$(pin llvm version)
    for t in llc opt ld.lld; do
        if [ -n "${LLVM_BIN:-}" ]; then
            p="$LLVM_BIN/$t"
            [ -x "$p" ] || die "there is no $p"
        else
            p=""
            for name in "$t-20" "$t"; do
                if command -v "$name" >/dev/null 2>&1; then p=$name; break; fi
            done
            [ -n "$p" ] || die "LLVM $want's $t is needed; set LLVM_BIN or put $t-20 on PATH"
        fi
        case $t in ld.lld) mark="LLD " ;; *) mark="LLVM version " ;; esac
        v=$("$p" --version 2>/dev/null | sed -n "s/.*$mark\\([0-9.]*\\).*/\\1/p" | head -n 1)
        [ "$v" = "$want" ] || die "$p is version '$v', and $want is pinned"
        case $t in
            llc)    LLC=$p ;;
            opt)    OPT=$p ;;
            ld.lld) LLD=$p ;;
        esac
    done
}
