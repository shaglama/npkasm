# 05 — `npkasm` Master Execution Plan (36 Work Packages, 6 Tracks, 24 Gates)

> **Single-Writer vs Multi-Agent Note (incorporating `npkcee` `CHANGES.md` #1)**: All shared types live in `src/contracts/*.npk` (`WP-00`..`WP-04`). If a single agent executes this plan sequentially, proceed straight down `Stage 0 -> Stage 5` without ceremony; if dispatched across multiple parallel CLI workers, `Tracks A..F` (`WP-05`..`WP-32`) own strictly disjoint file paths (`0` path collisions, enforced mechanically by `check_npkasm_plan.py`).

## 1. Stage Roadmap (`Stage 0`..`Stage 5`)

- **Stage 0 (`WP-00`..`WP-04`)**: Frozen contracts (`handles.npk`, `loc.npk`, `encoder_spec.npk`, `diag_catalog.npk`, `session.npk`), `scripts/build.sh`, CLI skeleton, and NIKOS seed proof.
- **Stage 1 (`WP-05`..`WP-10`)**: `SourcePool` + line-join `LineMap`, unified `Tok` lexer (registers, sizes, directives, numbers), constant expression folder, and core statement parser.
- **Stage 2 (`WP-11`..`WP-16`)**: 4-phase NASM macro processor (`%define`/`%xdefine`/`%assign`, `%macro`, `%push`/`%pop`, `%if*`, `%rep`, `%include`) + `npkasm` upgrades (typed `%macro`, `%scope`/`%let`, `%for`, `-E`, `--trace-macro`, and `docs/MACROS.md` 12-recipe suite).
- **Stage 3 (`WP-17`..`WP-25`)**: Full EA reducer (`[base + index*scale + disp]`, `default rel`/`abs`), `struc`/`istruc`/`times`/`incbin`/`align`, `%proc`/`%endproc` SysV stack & callee-saved checker, and declarative x86-64 encoder (GPR, ALU, control, SSE2..SSE4.2, AVX/AVX2/BMI1/BMI2 VEX).
- **Stage 4 (`WP-26`..`WP-32`)**: Monotonic multi-pass relaxer, ELF64 `.o` + 10 `Elf64_Rela` relocations, `-f bin` (`bits 16/32/64` + `org`), `-l` listing, `.eh_frame` CIE/FDE, and DWARF v5 `.debug_line`.
- **Stage 5 (`WP-33`..`WP-35`)**: Z3 IR bitvector proofs, 25k differential `nasm` oracle, 100k malformed zero-ICE fuzzer, and Rungs 3–6 trophy targets (`npkcee` + `npkld` + `noom` lockstep).

## 2. Work Package Table (`WP-00`..`WP-35`)

| WP ID | Stage / Track | Tier | Owned Paths | Ports (`Consumed -> Provided`) | Deliverables & Gate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `WP-00` | `Stage 0` | `TIER-S` | `scripts/build.sh` | `NONE -> NONE` | Out-of-tree `npkc --extra-picky=no-wildx` builder (`AT-01`) |
| `WP-01` | `Stage 0` | `TIER-M` | `src/contracts/handles.npk`, `src/contracts/loc.npk` | `NONE -> PORT-01` | 12 `int64` handles + 64-bit `Loc` split (`AT-01`) |
| `WP-02` | `Stage 0` | `TIER-M` | `src/contracts/diag_catalog.npk`, `src/contracts/session.npk` | `PORT-01 -> PORT-02` | `NPKASM-*` catalog, CLI options, single `Session` (`AT-01`) |
| `WP-03` | `Stage 0` | `TIER-H` | `src/contracts/encoder_spec.npk`, `src/contracts/tokens.npk` | `PORT-01 -> NONE` | Frozen `Tok`, `MacroParamKind`, `AsmRelocKind`, bit packers (`AT-02`) |
| `WP-04` | `Stage 0` | `TIER-M` | `src/contracts/ast.npk` | `PORT-01, PORT-02 -> NONE` | Frozen `Operand`, `EffAddr`, `Stmt`, `Section`, `Reloc` (`AT-02`) |
| `WP-05` | `Stage 1 / Track A` | `TIER-M` | `src/driver/cli.npk`, `src/driver/diag_json.npk` | `PORT-01, PORT-02 -> NONE` | NASM-compatible CLI + `--json-diag` backtrace formatter (`AT-03`) |
| `WP-06` | `Stage 1 / Track A` | `TIER-M` | `src/source/pool.npk` | `PORT-01, PORT-02 -> PORT-03` | Single `SourcePool`, eager `\`-`
` join, `LineMap` (`AT-03`) |
| `WP-07` | `Stage 1 / Track A` | `TIER-S` | `src/source/include_search.npk` | `PORT-03 -> NONE` | `-I` / `%include` / `incbin` `nfs.open_beneath` resolver (`AT-03`) |
| `WP-08` | `Stage 1 / Track B` | `TIER-M` | `src/lex/lexer.npk` | `PORT-02, PORT-03 -> PORT-04` | Unified `Tok` scanner, hex/bin/char literals, `%` tokens (`AT-04`) |
| `WP-09` | `Stage 1 / Track B` | `TIER-S` | `src/lex/reg_keywords.npk` | `PORT-01 -> NONE` | Perfect lookup for GPR8..64, `xmm`/`ymm`, `rip`, size keywords (`AT-04`) |
| `WP-10` | `Stage 2 / Track B` | `TIER-M` | `src/pp/expr_eval.npk` | `PORT-04 -> NONE` | 64-bit `%if` / `%assign` / `%eval` constant expression evaluator (`AT-05`) |
| `WP-11` | `Stage 2 / Track B` | `TIER-H` | `src/pp/macro_core.npk` | `PORT-03, PORT-04 -> PORT-05` | `%define`, `%xdefine`, `%+`, `%[...]`, `%macro`, `%00`, `%rotate`, `%%local` (`AT-05`, `AT-06`) |
| `WP-12` | `Stage 2 / Track B` | `TIER-M` | `src/pp/ctx_and_loops.npk` | `PORT-05 -> NONE` | `%push`/`%pop`/`%repl`/`%$`, `%if*`, `%rep`/`%exitrep` (`AT-06`) |
| `WP-13` | `Stage 2 / Track B` | `TIER-S` | `src/pp/str_ops.npk` | `PORT-05 -> NONE` | `%strlen`, `%substr`, `%strcat`, `%defstr`, `%deftok` (`AT-06`) |
| `WP-14` | `Stage 2 / Track B` | `TIER-H` | `src/pp/macro_typed.npk` | `PORT-05 -> PORT-06` | Typed `%macro` contracts, `%scope`/`%let`, `%for`, `--trace-macro`, `-E` (`AT-07`) |
| `WP-15` | `Stage 2 / Track F` | `TIER-M` | `docs/MACROS.md`, `tests/macros/` | `PORT-05, PORT-06 -> NONE` | Developer Macro Guide + 12-recipe executable cookbook suite (`AT-08`) |
| `WP-16` | `Stage 3 / Track C` | `TIER-M` | `src/parse/ea_algebra.npk` | `PORT-04, PORT-06 -> NONE` | Linear `[base + index*scale + disp]` reducer & `default rel` (`AT-09`) |
| `WP-17` | `Stage 3 / Track C` | `TIER-H` | `src/parse/parser.npk` | `PORT-04, PORT-06 -> PORT-07` | Statement parser, `.local` labels, `$`/`$$`, `equ`, `times` (`AT-09`, `AT-10`) |
| `WP-18` | `Stage 3 / Track C` | `TIER-M` | `src/parse/directives.npk` | `PORT-07 -> NONE` | `db..dy`, `resb..resy`, `section`, `global`, `extern`, `common`, `align` (`AT-10`) |
| `WP-19` | `Stage 3 / Track C` | `TIER-M` | `src/parse/struc_dsl.npk` | `PORT-07 -> NONE` | Native `struc`/`endstruc` & `istruc`/`at`/`iend` builder (`AT-10`) |
| `WP-20` | `Stage 3 / Track C` | `TIER-H` | `src/sema/proc_abi.npk` | `PORT-07 -> PORT-08` | `%proc`/`%endproc` SysV `rsp%16` & callee-saved verifier + CFI IR (`AT-11`) |
| `WP-21` | `Stage 3 / Track D` | `TIER-H` | `src/encode/table_gpr.npk` | `PORT-01 -> NONE` | Declarative `InsnDesc` table for base x86-64 GPR/ALU/branch/system (`AT-12`) |
| `WP-22` | `Stage 3 / Track D` | `TIER-M` | `src/encode/table_simd_vex.npk` | `PORT-01 -> NONE` | `InsnDesc` rows for SSE..SSE4.2 + VEX AVX/AVX2/BMI1/BMI2 (`AT-13`) |
| `WP-23` | `Stage 3 / Track D` | `TIER-H` | `src/encode/x86_64.npk` | `PORT-07, PORT-08 -> PORT-09` | Prefix/REX/VEX/ModRM/SIB/Imm encoder & `ah`+REX / SIB `0x24` rules (`AT-12`, `AT-13`) |
| `WP-24` | `Stage 3 / Track D` | `TIER-S` | `src/encode/nop_pad.npk` | `PORT-09 -> NONE` | Canonical 1..9-byte Intel SDM multi-byte NOP generator (`AT-12`) |
| `WP-25` | `Stage 3 / Track D` | `TIER-M` | `src/encode/legacy_16_32.npk` | `PORT-09 -> NONE` | `bits 16` / `bits 32` operand/address override rules for `-f bin` (`AT-14`) |
| `WP-26` | `Stage 4 / Track E` | `TIER-H` | `src/layout/relax.npk` | `PORT-07, PORT-09 -> PORT-10` | Monotonic multi-pass `rel8->rel32`/`disp8->disp32` & `times` solver (`AT-15`) |
| `WP-27` | `Stage 4 / Track E` | `TIER-M` | `src/emit/reloc_x64.npk` | `PORT-09, PORT-10 -> NONE` | 10 x86-64 `Elf64_Rela` calculators (including trailing-imm RIP fixup) (`AT-16`) |
| `WP-28` | `Stage 4 / Track E` | `TIER-M` | `src/emit/flat_bin_list.npk` | `PORT-10 -> NONE` | `-f bin` (`org`) contiguous image emitter & `-l` hex+macro listing (`AT-14`, `AT-17`) |
| `WP-29` | `Stage 4 / Track E` | `TIER-H` | `src/emit/elf64.npk` | `PORT-10 -> PORT-11` | Deterministic ELF64 `.o` (`Ehdr`, `Shdr`, `.symtab`, `.strtab`, `.rela.*`) (`AT-16`) |
| `WP-30` | `Stage 4 / Track E` | `TIER-M` | `src/emit/eh_frame.npk` | `PORT-08, PORT-10 -> NONE` | `.eh_frame` CIE + FDE DWARF CFI byte serializer (`AT-18`) |
| `WP-31` | `Stage 4 / Track E` | `TIER-H` | `src/emit/dwarf_cfi.npk` | `PORT-10, PORT-11 -> PORT-12` | DWARF v5 `.debug_line` line-number program state machine (`-g`) (`AT-19`) |
| `WP-32` | `Stage 4 / Track F` | `TIER-M` | `tests/unit_encoder.py`, `tests/proofs.py` | `PORT-09, PORT-10 -> NONE` | 400 encoder micro-tests + Z3 LLVM-IR bitvector proofs (`AT-20`) |
| `WP-33` | `Stage 5` | `TIER-M` | `src/npkasm.npk` | `PORT-01, PORT-02, PORT-03, PORT-04, PORT-05, PORT-06, PORT-07, PORT-08, PORT-09, PORT-10, PORT-11, PORT-12 -> NONE` | Top-level `npkasm` binary wiring & `failsafe` exit contract (`AT-21`) |
| `WP-34` | `Stage 5` | `TIER-H` | `tests/diff_nasm.py`, `tests/malformed.py`, `tests/debug_cfi.py` | `PORT-11, PORT-12 -> NONE` | 25k `nasm` diff oracle, 100k malformed zero-ICE fuzzer, GDB oracle (`AT-21`..`AT-23`) |
| `WP-35` | `Stage 5` | `TIER-H` | `tests/trophies/` | `PORT-11, PORT-12 -> NONE` | Rung 3–6 trophies: 512B boot sector, AVX2 crypto, `npkrt`, `noom` kernel (`AT-24`) |

## 3. Acceptance Gates (`AT-01`..`AT-24`)

| Gate ID | Verification Command / Pass Criterion |
| :--- | :--- |
| `AT-01` | `bash phase0-seed/verify_seed.sh` compiles under `npkc --extra-picky=no-wildx` and passes `-O0 == -O2`. |
| `AT-02` | `NIKOS` proves `npk.npkasm_seed.nikos_proof_harness` `SAFE` (`0` unsafe checks, `0` warnings). |
| `AT-03` | `SourcePool` line-join & `Loc` physical/virtual backtrace tests pass on 100k-line synthetic input. |
| `AT-04` | Unified `Tok` lexer round-trips every x86-64 register, size specifier, numeric base, and `%` directive. |
| `AT-05` | `%define` (lazy) vs `%xdefine` (eager) vs `%assign` vs `%[...]` vs `%+` pass 80 preprocessor unit cases. |
| `AT-06` | Multi-line `%macro` (`%0`, `%00`, `%-1`, `+`, `%rotate`, `%%local`), `%push`/`%pop`, and `%rep` match `nasm -E`. |
| `AT-07` | Typed `%macro` contracts, `%scope`/`%let`, `%for`, and `--trace-macro` pass positive & call-site error tests. |
| `AT-08` | All 12 recipes in `docs/MACROS.md` (`02-THE-CLEAR-GUIDE-TO-NPKASM-MACROS.md`) assemble and pass runtime checks. |
| `AT-09` | EA reducer normalizes `[rsp*1+rbx]`, `[rax*2]`, `default rel` `[sym+8]`, and `[fs:0]` identically to NASM. |
| `AT-10` | `db..dy`, `resb..resy`, `equ`, `times`, `incbin`, `align`, and `struc`/`istruc` pass layout assertions. |
| `AT-11` | `%proc` `--abi-check=error` rejects misaligned `call` (`rsp % 16 != 0` pre-call) and un-restored `rbx`/`r12..r15`. |
| `AT-12` | Core GPR/ALU/branch encoder passes 400 bitfield micro-tests (`[rsp]` `0x24`, `[rbp]` `disp8=0`, `ah`+REX error). |
| `AT-13` | SSE2..SSE4.2 and 2/3-byte VEX (AVX/AVX2/BMI1/BMI2) instructions match `nasm -f elf64` byte-for-byte. |
| `AT-14` | Rung 3: 512-byte `bits 16` + `org 0x7c00` boot sector (`-f bin`) matches `nasm -f bin` SHA-256 byte-for-byte. |
| `AT-15` | Monotonic relaxer converges on 5,000 chained short/near branches and pinpoints oscillating `times` at pass cap. |
| `AT-16` | ELF64 `.o` relocations (including RIP-relative instructions with trailing immediates) match `nasm` + `llvm-objdump -r`. |
| `AT-17` | `-l` listing emitter outputs verified hex columns, section offsets, and `<macro>` expansion markers. |
| `AT-18` | `.eh_frame` CIE/FDE passes `llvm-dwarfdump --eh-frame` and C++ / C unwind backtrace tests. |
| `AT-19` | `-g` DWARF v5 `.debug_line` passes `llvm-dwarfdump --verify` and batch GDB line-by-line `next` stepping. |
| `AT-20` | Z3 bitvector proofs (`tests/proofs.py`) verify `REX`/`ModRM`/`SIB`/`VEX` packers and monotonic relaxer invariants. |
| `AT-21` | 25,000 randomized instruction/addressing tests in `tests/diff_nasm.py` pass with `0` discrepancies vs `nasm`. |
| `AT-22` | 100,000 mutated/corrupted inputs in `tests/malformed.py` produce `0` exit-code-3 internal defects or crashes. |
| `AT-23` | `npkasm` compiles cleanly with `--extra-picky=no-wildx` and `< 128 MiB` RSS on 200k-line generated `.asm` files. |
| `AT-24` | Rungs 4–6 pass: SysV AVX2/SHA-256 library, freestanding `npkrt` link via `npkld`, and `noom` 720-tic lockstep (`2102df0305e182c1`). |
