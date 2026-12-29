# NPKASM -- NASM inspired X86-64 Assembler in Nitpick

A clean-room, NASM-inspired x86-64 Intel-syntax assembler written in
Nitpick (`--extra-picky=no-wildx`), with a macro engine built to be at
least as good as NASM's and a macro guide that explains it properly.
The plan is in [`roadmap/plan/`](roadmap/plan/README.md) — six documents,
36 work packages, 25 gates.

**Stage 4 is under way.** WP-26 (layout) and WP-27 (ELF64 relocations)
are complete.
The assembler takes a NASM-profile subset (labels, `section`,
`global`, `extern`, `common`, data and
reserve directives, `equ`, `times`, `align`, `incbin`, `%define`,
`%xdefine`, `%assign`, `%undef`, `%include`, and `%macro` with
arguments, defaults, a greedy tail, ranges, `%0`, `%00`, condition
codes, `%rotate`, `%if` and its family, contexts, `%rep`, `%[...]`
splices, the string operations, and npkasm's own typed parameter
contracts, `%scope`/`%let` and `%for`) and the core instruction set -- the integer
instructions, SSE through AVX2, BMI1/2, floating-point data in five
exactly-rounded formats, native structures, and `%proc` frame
checking -- into an ELF64 object. The tests compare instruction bytes
and relocations with NASM 3.01. The full command line of doc 00 is parsed
from one table that also prints
`--help`; `--json-diag` emits the schema-checked report of the
contracts; every `%include` and `incbin` lookup goes through the
kernel-contained `nfs.open_beneath`. Gates AT-01 (the seed), AT-02
(NIKOS over the seed's checks), AT-25 (the thin path, linked with
`ld.lld` and run), AT-04 (75 token-table rows, 60 wrong tokens) and
AT-03 (42 place-and-trace cases, 1,000 sampled bytes of a 100,000-line
file), AT-06 through AT-13 (expansion text, effective addresses,
directives, `%proc` findings, and 300 instruction forms byte-equal
to the reference's, 735 float conversions against IEEE by way of
CPython) pass. `-E` and `--trace-macro` work. `tests/stage3.sh` runs
every gate through Stage 3.

Layout starts local jumps short and widens branches, displacements and
immediates as needed. `short` fixes a branch at one displacement byte
and `near` fixes it at four. After 64 changing passes the remaining
choices take their long forms. Use `--relax-max-passes=N` to change
that budget (zero removes the cap) and `-w+relax-limit` to report the
fallback. AT-15 checks the 35-pass cascade and 5,000 chained jumps.

The ELF64 writer emits the nine relocation types in doc 03 §4.1.
Ordinary references to defined labels use a section and an offset.
Weak symbols keep their names so a strong definition can replace them.
Use `wrt ..plt` for a PLT call or jump, `[rel sym wrt ..got]` for a GOT
entry, `[rel sym wrt ..gottpoff]` for initial-exec TLS, and
`[fs:sym wrt ..tpoff]` for local-exec TLS. AT-16 compares bytes and
relocations with NASM and GNU `as`, then links and runs all nine types
with a weak override and two threads.

Work remaining includes `-f bin`, `-g`, `-l`, and `.eh_frame` bytes.
Layout follows doc 03 when several encodings would work. For example,
npkasm keeps `jmp near $` wide even when NASM 3.01 shortens it, and
can fit a forward label difference in a byte where NASM uses a dword.
`dy` takes no float (no 256-bit format is named), and `%use smartalign`
uses the Intel SDM long-NOP table where the reference's package
jumps over padding instead.

## Build it and test it

You need LLVM 20.1.8 (`llc`, `opt`, `ld.lld`, under those names in
`LLVM_BIN` or as `llc-20` and friends on PATH), git, and Python 3. For
the gates you also need NASM 3.01, GNU `as` 2.46, Clang 20.1.8, NIKOS,
and a C development environment with POSIX threads.

```sh
scripts/toolchain.sh          # the pinned Nitpick compiler, into .nitpick/
scripts/build.sh src/npkasm.npk
./build/npkasm --help
tests/stage3.sh               # every gate through Stage 3
python3 tests/at15_layout.py  # Stage 4 layout and short branches
python3 tests/at16_reloc.py   # Stage 4 ELF64 relocations and linked TLS
```

`scripts/toolchain.sh` clones the Nitpick commit pinned in
[`tests/tools.toml`](tests/tools.toml) and checks the compiler it
builds by the SHA-256 of its LLVM IR. `NITPICK_REPO` can name a local
checkout instead; it's only read. `scripts/build.sh` is the build of
record, because `npkg` can't yet build a project outside Nitpick's own
tree (plan doc 00).

Apache-2.0. See [`LICENSE`](LICENSE).
