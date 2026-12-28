# NPKASM -- NASM inspired X86-64 Assembler in Nitpick

A clean-room, NASM-inspired x86-64 Intel-syntax assembler written in
Nitpick (`--extra-picky=no-wildx`), with a macro engine built to be at
least as good as NASM's and a macro guide that explains it properly.
The plan is in [`roadmap/plan/`](roadmap/plan/README.md) — six documents,
36 work packages, 25 gates.

**Status: Stage 2 is done.** The assembler takes a NASM-profile
subset (labels, `section`, `global`, `extern`, `common`, data and
reserve directives, `equ`, `times`, `align`, `incbin`, `%define`,
`%xdefine`, `%assign`, `%undef`, `%include`, and `%macro` with
arguments, defaults, a greedy tail, ranges, `%0`, `%00`, condition
codes, `%rotate`, `%if` and its family, contexts, `%rep`, `%[...]`
splices, the string operations, and npkasm's own typed parameter
contracts, `%scope`/`%let` and `%for`) for ten instructions (`mov`, `lea`, `call`,
`ret`, `push`, `pop`, `xor`, `add`, `sub`, `jmp`, plus `nop`) into an
ELF64 object whose bytes and relocations equal NASM 3.01's. The full
command line of doc 00 is parsed from one table that also prints
`--help`; `--json-diag` emits the schema-checked report of the
contracts; every `%include` and `incbin` lookup goes through the
kernel-contained `nfs.open_beneath`. Gates AT-01 (the seed), AT-02
(NIKOS over the seed's checks), AT-25 (the thin path, linked with
`ld.lld` and run), AT-04 (75 token-table rows, 60 wrong tokens) and
AT-03 (42 place-and-trace cases, 1,000 sampled bytes of a 100,000-line
file), AT-06 (`-E` output token-equal to the reference's on the macro
sources) and the extension tests pass; `-E` and `--trace-macro` work.
`tests/stage2.sh` runs them all. What isn't built yet is refused by
name, never guessed at: `-f bin`, `-g`, `-l`, short branches, the full
instruction table, and the rest of the plan's stages 3–5.

## Build it and test it

You need LLVM 20.1.8 (`llc`, `opt`, `ld.lld`, under those names in
`LLVM_BIN` or as `llc-20` and friends on PATH), git, and Python 3. For
the gates you also need NASM 3.01, Clang 20.1.8, and NIKOS.

```sh
scripts/toolchain.sh          # the pinned Nitpick compiler, into .nitpick/
scripts/build.sh src/npkasm.npk
./build/npkasm --help
tests/stage2.sh               # every gate through Stage 2
```

`scripts/toolchain.sh` clones the Nitpick commit pinned in
[`tests/tools.toml`](tests/tools.toml) and checks the compiler it
builds by the SHA-256 of its LLVM IR. `NITPICK_REPO` can name a local
checkout instead; it's only read. `scripts/build.sh` is the build of
record, because `npkg` can't yet build a project outside Nitpick's own
tree (plan doc 00).

Apache-2.0. See [`LICENSE`](LICENSE).
