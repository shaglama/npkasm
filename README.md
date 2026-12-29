# NPKASM -- NASM inspired X86-64 Assembler in Nitpick

A clean-room, NASM-inspired x86-64 Intel-syntax assembler written in
Nitpick (`--extra-picky=no-wildx`), with a macro engine built to be at
least as good as NASM's and a macro guide that explains it properly.
The plan is in [`roadmap/plan/`](roadmap/plan/README.md) — six documents,
36 work packages, 25 gates.

**Stage 4 is complete.** Stages 0 through 4 (`WP-00`–`WP-33`, all gates
`AT-01`–`AT-20` and `AT-25`, Rungs 1–3) pass in `tests/stage4.sh`.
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

Flat binary output (`-f bin`) places `.text` first, then other PROGBITS
sections in source order aligned to their alignment (4 by default) with
zero gaps, and NOBITS sections at the end for addresses without bytes.
`org` sets the base address before any code, `bits 16` and `bits 32`
switch operand/address sizes and near-branch widths while refusing
64-bit-only features, and out-of-range addresses fail with
`NPKASM-OUT-003`. AT-14 matches NASM 3.01 on 16-, 32- and 64-bit flat
binaries and boots a 512-byte boot sector in QEMU.

Listings (`-l <file>`) follow NASM's column layout with macro/include
nesting depth, `<rep>`/`<res>`/`<bin>` markers, and unsplit `[ ]`
absolute and `( )` relative relocation fields. AT-17 compares listings
line for line against NASM 3.01.

Unwind tables (`.eh_frame`) are emitted automatically for every
non-`nounwind` `%proc` (omitted with `--no-eh-frame`), with one CIE
(`zR`, `pcrel|sdata4`) and one FDE per procedure tracking CFA and
callee-saved register state across prologues, early returns, and
epilogues. AT-18 checks Recipe 4's exact CIE/FDE bytes and rows,
verifies `_Unwind_Backtrace` and GDB 17.1 `stepi` backtraces at every
instruction across three `%proc` styles, and unwinds a C++ exception
with callee-saved registers intact.

Debug information (`-g`) writes DWARF 5 `.debug_abbrev`, `.debug_info`,
`.debug_line`, `.debug_line_str`, `.debug_str`, `.debug_aranges`, and
(when code spans more than one section) `.debug_rnglists`. By default
instructions from a macro map to the outermost call line;
`--debug-macros=body` maps them to the macro body line instead, and
`--debug-prefix-map=<old>=<new>` rewrites path prefixes so builds in
different directories match byte for byte. AT-19 verifies the objects
with `llvm-dwarfdump-20 --verify`, checks GDB 17.1 stops in both macro
modes across an `%include`d file and two executable sections, and checks
prefix-mapped reproducibility.

Encoder verification (WP-32) runs 636 cases in `tests/unit_encoder.py`
(Rung 1 / AT-12: doc 03's known answers, 64-/32-/16-bit GPR/SIMD/VEX/BMI
neighbours against NASM 3.01, and refusals) and Z3 4.16.0 bit-vector
equivalence proofs over unoptimized `npkc` LLVM IR in `tests/proofs.py`
(AT-20: 14 packers and range tests, each with a mutant counterexample
and poison/unsupported-IR self-tests).

The macro guide ships in [`docs/MACROS.md`](docs/MACROS.md) alongside
12 standalone cookbook recipes in `tests/macros/cookbook_01.asm`–`12.asm`.
AT-08 assembles, inspects, links, and runs every recipe (including
runtime AVX2 verification when supported by the host CPU).

Work remaining is Stage 5 (`WP-34`, `WP-35`): the 25,000-case
differential NASM fuzzer (`AT-21`), 100,000-input malformed-source
corpus (`AT-22`), 200,000-line size/speed benchmark (`AT-23`), and
Rungs 4–6 (`AT-24`).
Layout and prefix order follow doc 03 when several encodings would work.
For example, npkasm emits `66` before `67` when both size prefixes
appear (matching doc 03 §2 where NASM 3.01 writes `67 66`), keeps
`jmp near $` wide even when NASM 3.01 shortens it, and can fit a forward
label difference in a byte where NASM uses a dword.
`dy` takes no float (no 256-bit format is named), and `%use smartalign`
uses the Intel SDM long-NOP table where the reference's package
jumps over padding instead.

## Build it and test it

You need LLVM 20.1.8 (`llc`, `opt`, `ld.lld`, `llvm-dwarfdump`, under
those names in `LLVM_BIN` or as `llc-20` and friends on PATH), git, and
Python 3. For the gates you also need NASM 3.01, GNU `as` 2.46, Clang
20.1.8, GDB 17.1, NIKOS 2.5.2, QEMU (`qemu-system-x86_64`), Z3 4.16.0
(installed automatically into `build/venv`), and a C/C++ development
environment with POSIX threads.

```sh
scripts/toolchain.sh          # the pinned Nitpick compiler, into .nitpick/
scripts/build.sh src/npkasm.npk
./build/npkasm --help
tests/stage4.sh               # every gate through Stage 4 (AT-01..AT-20, AT-25)
```

`scripts/toolchain.sh` clones the Nitpick commit pinned in
[`tests/tools.toml`](tests/tools.toml) and checks the compiler it
builds by the SHA-256 of its LLVM IR. `NITPICK_REPO` can name a local
checkout instead; it's only read. `scripts/build.sh` is the build of
record, because `npkg` can't yet build a project outside Nitpick's own
tree (plan doc 00).

Apache-2.0. See [`LICENSE`](LICENSE).
