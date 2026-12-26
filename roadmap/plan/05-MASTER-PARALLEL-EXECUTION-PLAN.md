# 05 — `npkasm` Work Plan (36 Work Packages, 6 Tracks, 25 Gates)

> **One writer or several.** All shared types live in `src/contracts/*.npk` (`WP-00`..`WP-04`). One writer goes through the stages in order. Several can share the tracks after the thin path (`AT-25`) has passed, each keeping to the files its packages own; §4 says who waits for whom.

## 1. Stages

- **Stage 0 (`WP-00`..`WP-04`, `WP-33`)**: The pinned toolchain and builder, the contracts, and **the thin path**: `src/npkasm.npk` takes a real file through first versions of the pool, lexer, parser, encoder, layout and ELF writer. It knows labels, `section`, `global`, `extern`, `db`, `%define`, one `%macro` with one argument, and ten instructions. Ports are frozen when it passes.
- **Stage 1 (`WP-05`..`WP-09`)**: `SourcePool` and `LineMap`, include search, command line and diagnostics, the whole `Tok` lexer.
- **Stage 2 (`WP-10`..`WP-14`)**: The preprocessor: expressions, single- and multi-line macros, contexts, loops, string functions, then the extensions, `-E` and `--trace-macro`.
- **Stage 3 (`WP-16`..`WP-25`)**: Effective addresses, the parser, directives, structures, `%proc`, the instruction tables and encoder, 16- and 32-bit code. Object output for each new thing works from the day it's added, because the thin path is there.
- **Stage 4 (`WP-15`, `WP-26`..`WP-32`)**: Full layout, relocations, ELF, flat files, listings, unwind tables, line tables, the proofs, and the recipes, which need all of these.
- **Stage 5 (`WP-34`, `WP-35`)**: The large comparisons, damaged input, speed, and rungs 3 to 6.

**First release.** Stages 0 to 4 with SSE2 and rungs 1 to 3 make a useful assembler, and are what "0.1.0" means. SSE3 to AVX2, BMI, and rungs 4 to 6 follow. This cut is a proposal (§5).

**What the thin path hands over.** `WP-33` writes the first, small version of the files it needs. When `AT-25` has passed, each file belongs to the package that the table names, and that package replaces the small version without changing its port.

## 2. Work Package Table (`WP-00`..`WP-35`)

| WP ID | Stage / Track | Tier | Owned Paths | Ports (`Consumed -> Provided`) | Deliverables & Gate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `WP-00` | `Stage 0` | `TIER-S` | `scripts/toolchain.sh`, `scripts/build.sh`, `tests/tools.toml` | `NONE -> NONE` | Pinned Nitpick, `npkrt.o` and tools, checked by hash; `npkc --extra-picky=no-wildx` builder; the seed and its gate as §3 asks (`AT-01`, `AT-02`) |
| `WP-01` | `Stage 0` | `TIER-M` | `src/contracts/handles.npk`, `src/contracts/loc.npk` | `NONE -> PORT-01` | 12 `int64` handles + 64-bit `Loc` split (`AT-01`) |
| `WP-02` | `Stage 0` | `TIER-M` | `src/contracts/diag_catalog.npk`, `src/contracts/session.npk` | `PORT-01 -> PORT-02` | Every `NPKASM-*` code as a row, CLI options, limits, single `Session` (`AT-01`) |
| `WP-03` | `Stage 0` | `TIER-H` | `src/contracts/encoder_spec.npk`, `src/contracts/tokens.npk` | `PORT-01 -> NONE` | `Tok`, `MacroParamKind`, `AsmRelocKind`, `InsnDesc` with its routes, bit packers with VEX3 (`AT-02`, `AT-12`) |
| `WP-04` | `Stage 0` | `TIER-M` | `src/contracts/ast.npk` | `PORT-01, PORT-02 -> NONE` | `Operand`, `EffAddr`, `Expr`, `Value`, `Stmt`, `Section`, `Fixup`, `CfiOp` (`AT-25`) |
| `WP-05` | `Stage 1 / Track A` | `TIER-M` | `src/driver/cli.npk`, `src/driver/diag_json.npk` | `PORT-01, PORT-02 -> NONE` | NASM-compatible CLI + `--json-diag` backtrace formatter (`AT-03`) |
| `WP-06` | `Stage 1 / Track A` | `TIER-M` | `src/source/pool.npk` | `PORT-01, PORT-02 -> PORT-03` | Single `SourcePool`, backslash-newline join, `LineMap`, limits of `Loc` (`AT-03`) |
| `WP-07` | `Stage 1 / Track A` | `TIER-S` | `src/source/include_search.npk` | `PORT-03 -> NONE` | `-I` / `%include` / `incbin` `nfs.open_beneath` resolver (`AT-03`) |
| `WP-08` | `Stage 1 / Track B` | `TIER-M` | `src/lex/lexer.npk` | `PORT-02, PORT-03 -> PORT-04` | Unified `Tok` scanner, hex/bin/char literals, `%` tokens (`AT-04`) |
| `WP-09` | `Stage 1 / Track B` | `TIER-S` | `src/lex/reg_keywords.npk` | `PORT-01 -> NONE` | Perfect lookup for GPR8..64, `xmm`/`ymm`, `rip`, size keywords (`AT-04`) |
| `WP-10` | `Stage 2 / Track B` | `TIER-M` | `src/pp/expr_eval.npk` | `PORT-04 -> NONE` | The expression rules of doc 01 §3 for constants, shared with the parser (`AT-05`) |
| `WP-11` | `Stage 2 / Track B` | `TIER-H` | `src/pp/macro_core.npk` | `PORT-03, PORT-04, WP-10 -> PORT-05` | `%define`, `%xdefine`, `%+`, `%[...]`, `%macro`, `%00`, ranges, condition codes, `%rotate`, `%%local` (`AT-05`, `AT-06`) |
| `WP-12` | `Stage 2 / Track B` | `TIER-M` | `src/pp/ctx_and_loops.npk` | `PORT-05 -> NONE` | `%push`/`%pop`/`%repl`/`%$`, `%if*`, `%rep`/`%exitrep` (`AT-06`) |
| `WP-13` | `Stage 2 / Track B` | `TIER-S` | `src/pp/str_ops.npk` | `PORT-05 -> NONE` | `%strlen`, `%substr`, `%strcat`, `%defstr`, `%deftok` (`AT-06`) |
| `WP-14` | `Stage 2 / Track B` | `TIER-H` | `src/pp/macro_typed.npk` | `PORT-05 -> PORT-06` | Typed `%macro` contracts, `%scope`/`%let`, `%for`, `--trace-macro`, `-E` (`AT-07`) |
| `WP-15` | `Stage 4 / Track F` | `TIER-M` | `docs/MACROS.md`, `tests/macros/` | `PORT-06, PORT-08, PORT-11, PORT-12 -> NONE` | The macro guide and its 12 recipes with runners and answers (`AT-08`) |
| `WP-16` | `Stage 3 / Track C` | `TIER-M` | `src/parse/ea_algebra.npk` | `PORT-04, WP-10 -> NONE` | The address rules of doc 01 §4 (`AT-09`) |
| `WP-17` | `Stage 3 / Track C` | `TIER-H` | `src/parse/parser.npk` | `PORT-04, PORT-06, WP-16 -> PORT-07` | Statement parser, `.local` labels, `$`/`$$`, `equ`, critical expressions, `times` (`AT-09`, `AT-10`) |
| `WP-18` | `Stage 3 / Track C` | `TIER-M` | `src/parse/directives.npk` | `PORT-07 -> NONE` | `db..dy`, `resb..resy`, `section`, `global`, `extern`, `common`, `align` (`AT-10`) |
| `WP-19` | `Stage 3 / Track C` | `TIER-M` | `src/parse/struc_dsl.npk` | `PORT-07 -> NONE` | Native `struc`/`endstruc` & `istruc`/`at`/`iend` builder (`AT-10`) |
| `WP-20` | `Stage 3 / Track C` | `TIER-H` | `src/sema/proc_abi.npk` | `PORT-07 -> PORT-08` | The states, joins and checks of doc 02 §4, and `CfiOp` lists (`AT-11`) |
| `WP-21` | `Stage 3 / Track D` | `TIER-H` | `src/encode/table_gpr.npk` | `PORT-01, WP-03 -> NONE` | `InsnDesc` rows for GPR, ALU, branches and system instructions, `tzcnt`, `lzcnt`, `popcnt` (`AT-12`) |
| `WP-22` | `Stage 3 / Track D` | `TIER-M` | `src/encode/table_simd_vex.npk` | `PORT-01, WP-03 -> NONE` | `InsnDesc` rows for SSE..SSE4.2, AVX, AVX2, BMI1, BMI2 (`AT-13`) |
| `WP-23` | `Stage 3 / Track D` | `TIER-H` | `src/encode/x86_64.npk` | `PORT-07, WP-21, WP-22 -> PORT-09` | Choosing a form, prefixes, REX, VEX, ModR/M, SIB, immediates, fields for fixups (`AT-12`, `AT-13`) |
| `WP-24` | `Stage 3 / Track D` | `TIER-S` | `src/encode/nop_pad.npk` | `PORT-09 -> NONE` | Canonical 1..9-byte Intel SDM multi-byte NOP generator (`AT-12`) |
| `WP-25` | `Stage 3 / Track D` | `TIER-M` | `src/encode/legacy_16_32.npk` | `PORT-09 -> NONE` | `bits 16` / `bits 32` operand/address override rules for `-f bin` (`AT-14`) |
| `WP-26` | `Stage 4 / Track E` | `TIER-H` | `src/layout/relax.npk` | `PORT-07, PORT-09 -> PORT-10` | Doc 03 §3: latches, passes, the work limit, last checks (`AT-15`) |
| `WP-27` | `Stage 4 / Track E` | `TIER-M` | `src/emit/reloc_x64.npk` | `PORT-09, PORT-10 -> NONE` | The nine relocations of doc 03 §4.1, which symbol, which need none; used by `WP-29`, `WP-30`, `WP-31` (`AT-16`) |
| `WP-28` | `Stage 4 / Track E` | `TIER-M` | `src/emit/flat_bin_list.npk` | `PORT-10 -> NONE` | `-f bin` (`org`) contiguous image emitter & `-l` hex+macro listing (`AT-14`, `AT-17`) |
| `WP-29` | `Stage 4 / Track E` | `TIER-H` | `src/emit/elf64.npk` | `PORT-10, PORT-12, WP-27, WP-30 -> PORT-11` | The object file of doc 03 §4.2, with the bytes and fixups of the unwind and debug sections put in (`AT-16`) |
| `WP-30` | `Stage 4 / Track E` | `TIER-M` | `src/emit/eh_frame.npk` | `PORT-08, PORT-10 -> NONE` | `.eh_frame` bytes and fixups (`AT-18`) |
| `WP-31` | `Stage 4 / Track E` | `TIER-H` | `src/emit/debug_sections.npk` | `PORT-10 -> PORT-12` | The DWARF 5 sections of doc 03 §4.4 as bytes and fixups (`AT-19`) |
| `WP-32` | `Stage 4 / Track F` | `TIER-M` | `tests/unit_encoder.py`, `tests/proofs.py` | `PORT-09, PORT-10 -> NONE` | 400 encoder cases and the proofs of doc 04 §2.1; its first part runs from Stage 0 on (`AT-12`, `AT-20`) |
| `WP-33` | `Stage 0` | `TIER-H` | `src/npkasm.npk`, `tests/thin/` | `PORT-01, PORT-02 -> NONE` | The thin path, `failsafe`, and from then on the program's top level; every later package adds its part to it (`AT-25`) |
| `WP-34` | `Stage 5` | `TIER-H` | `tests/diff_nasm.py`, `tests/malformed.py`, `tests/debug_cfi.py`, `tests/speed.py` | `PORT-11, PORT-12 -> NONE` | The comparisons of doc 04 §2.2 to §2.5. Their small versions exist from Stage 0 (`AT-18`, `AT-19`, `AT-21`..`AT-23`) |
| `WP-35` | `Stage 5` | `TIER-H` | `tests/trophies/` | `PORT-11, PORT-12 -> NONE` | Rungs 3 to 6 of doc 04 §3 (`AT-14`, `AT-24`) |

## 3. Gates

A gate has a command, a fixture in the repository and a stated answer. "From" says when it first runs in full; a small version of `AT-12`, `AT-16`, `AT-19` and `AT-21` runs from the thin path on.

| Gate | From | Passes when | Where the answer comes from |
| :--- | :---: | :--- | :--- |
| `AT-01` | 0 | The seed builds at `-O0` and `-O2` with the pinned tools, and **each** build prints exactly the expected line and exits 0 | The text in the fixture |
| `AT-02` | 0 | NIKOS has run and reports 0 errors and 0 warnings on the named entry points, and its report is kept. **Not installed is not passed.** The entry points include one that asserts each result with a proof check, so "SAFE" says something about the values | Hand-worked values |
| `AT-03` | 1 | 40 cases of joined lines, includes and nested calls give the right file, line, column and trace; a 100,000-line file from a generator maps back at 1,000 sampled bytes; the limits of `Loc` (doc 00 §1) | Hand-worked; the generator knows its own lines |
| `AT-04` | 1 | Every row of the token table lexes to its kind and value, and 60 wrong tokens give their codes | The table in the fixture |
| `AT-05` | 2 | 80 preprocessor cases, among them every operator's precedence and every line of doc 01 §3.2 | `nasm -E` for class S, by hand for the rest |
| `AT-06` | 2 | The classic macro sources | `nasm -E`, `%line` and spacing normalized |
| `AT-07` | 2 | Typed parameters, `%scope`, `%let`, `%for`, `--trace-macro`: output tokens, and for wrong calls the code, place, note and trace | By hand |
| `AT-08` | 4 | The 12 recipes assemble and run | Doc 02 §5 |
| `AT-09` | 3 | 120 addresses give the reference's bytes, and 40 are refused with their codes | NASM; doc 01 §1 and §4 |
| `AT-10` | 3 | Data, space, `equ`, `times`, `incbin`, `align`, `struc`: bytes, offsets and refusals | NASM; by hand for class T and X |
| `AT-11` | 3 | 40 procedures: a misaligned call, each callee-saved register (`rbx`, `rbp`, `r12`–`r15`) lost, an early return, two paths that disagree, a loop, an unknown write to `rsp`, `and rsp`, a tail call; 15 right ones give no finding | By hand: the state after each instruction is in the fixture |
| `AT-12` | 3 | The 400 encoder cases of rung 1 | Hand-derived, and NASM |
| `AT-13` | 3 | Every SIMD and VEX row, register and memory form, with registers above 7 in each place | NASM |
| `AT-14` | 4 | Rung 3 | NASM; doc 04 §3 |
| `AT-15` | 4 | 5,000 chained branches; the 34-jump cascade of doc 03 §3.3 takes 35 passes with no limit, and assembles with the default one and with 4; −128, 127, −129 and 128; `short`, `loop` and `jrcxz` out of reach; `align` and `times` between; a forward reference in `times` | The widths and offsets worked out by a separate 40-line program, and by hand for the small ones |
| `AT-16` | 4 | Every row of doc 03 §4.1 with trailing immediates of 0, 1, 2 and 4 bytes; local, global, weak, hidden and external symbols; then a real link and run of each, TLS included | NASM; GNU `as` for `TPOFF32`; by hand for the weak rule |
| `AT-17` | 4 | Listings with macros, `times`, long data and relocations | NASM's listing of the same source |
| `AT-18` | 4 | Unwind records and doc 04 §2.4's two walks | The rows of recipe 4 by hand; the expected names |
| `AT-19` | 4 | `llvm-dwarfdump --verify` and the debugger's stops | The list of stops in the fixture |
| `AT-20` | 4 | Doc 04 §2.1, each with its changed formula that must fail | Formulas from Intel's manual |
| `AT-21` | 5 | Doc 04 §2.2, no difference left open | NASM |
| `AT-22` | 5 | Doc 04 §2.3 | The rules there |
| `AT-23` | 5 | Doc 04 §2.5 | 128 MiB |
| `AT-24` | 5 | Rungs 4, 5 and 6, each reported by itself | Doc 04 §3 |
| `AT-25` | 0 | **The thin path.** One source with a macro call, data, a call to an external function and a load from another section becomes an object. `ld.lld` links it with a C object; the program prints one line and exits 7. The object's bytes and relocations equal NASM's | NASM and the expected line |

## 4. Who waits for whom

Beyond the ports in the table, these packages need each other's modules directly:

- `WP-10` → `WP-11`, `WP-16`, `WP-17` (one evaluator for both times).
- `WP-16` → `WP-17`. `WP-03` → `WP-21`, `WP-22` → `WP-23`.
- `WP-20` → `WP-30` → `WP-29`. `WP-31` → `WP-29`. `WP-27` → `WP-29`, `WP-30`, `WP-31`.
- `WP-24`, `WP-25` → `WP-26`, `WP-28`.
- `WP-29`, `WP-30`, `WP-31`, `WP-14` → `WP-15`.

So Tracks A, B and D can go side by side after the thin path. Track C needs `WP-10` and the lexer. Track E needs C and D. Separate files keep writers from overwriting each other; they don't make the work independent.

`WP-29` puts the object together. `WP-33` puts the program together, and whoever finishes a package adds it there and runs `AT-25` and every earlier gate.

## 5. Open points

| | Question | Proposal |
| :--- | :--- | :--- |
| 1 | Which NASM release is the reference? | 3.01. The behaviour this plan relies on is the same in 2.16.01, which Ubuntu 24.04 ships, so 2.16.01 is the fallback where a build from source isn't wanted. |
| 2 | Is "0.1.0" the cut in §1? | Yes: 64-bit and 16-bit code, SSE2, the macro engine, `%proc`, objects, line tables and rungs 1 to 3. |
| 3 | Where are the source, input recording and digest procedure of *noom* pinned for rung 6? | Name a public commit, or leave rung 6 out of the ladder until there is one. |

## 6. The seed

The seed program that goes with `WP-00` isn't part of this plan's text. What it owes before `AT-01` and `AT-02` count:

- a build directory that the script makes itself, and removes only if it made it;
- the pinned tools and no search of `PATH` or of anyone's home directory;
- exact output and exit code for both builds, and a NIKOS step that fails when it can't run;
- `pack_vex3`, ModR/M and the limits of `Loc` among the checked values, with the known answers of doc 03 §2.
