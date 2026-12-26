# 00 — `npkasm` Architecture, `npkcee` Lessons & Nitpick Stress Matrix

## 1. Architectural Role & Lessons Incorporated from `npkcee`

`npkcee` (`14,000` LOC across `51` `.npk` files) proved that `--extra-picky=no-wildx` Nitpick scales cleanly to production language frontends with zero miscompiles (`FINDINGS.md`). `npkasm` incorporates every operational lesson discovered during `npkcee`'s build:

1. **Out-of-Tree Build of Record (`scripts/build.sh`)**: Because `npkg` currently checks `runtime/npkrt.ll` relative to the project root (`FINDINGS.md` #1), `npkasm` builds via a deterministic 20-line `scripts/build.sh` (`npkc src/npkasm.npk -o build/npkasm.ll --extra-picky=no-wildx` -> `opt -O2 -S` -> `llc -O2 -filetype=obj -relocation-model=static` -> `ld.lld -static -o build/npkasm build/npkasm.o .nitpick/build/npkrt.o`), and switches to **`npkld -static`** and **`npkmake --elide`** as those tools come online.
2. **`int64`-Backed Distinct Handle Types (`CHANGES.md` #9)**: Every table index (`FileId`, `ExpId`, `SymId`, `MacroId`, `ScopeId`, `SecId`, `StmtId`, `InsnId`, `RelocId`, `LabelId`, `StrId`, `ProcId`) wraps `int64` with slot `0` reserved as dummy sentinel (`NO_*`), matching Nitpick `List<T>` indexing with zero fallible narrowing conversions.
3. **Single `Session` + Single Append-Only `SourcePool` (`CHANGES.md` #2, #3, #9)**: Backslash-newline (`\` + `
`) joining runs once on file load while recording physical line starts; all file bytes, `%+` pasted tokens, and expanded macro bodies live in one `List<uint8>` pool. Every token carries a 64-bit `Loc` (`>= 0` for `(file_id << 32) | byte_offset`, `< 0` for `~((exp_id << 32) | tok_idx)`), giving O(1) macro-expansion backtraces without binary search.
4. **Iterative Work-Stacks & Nitpick Syntax Guardrails (`FINDINGS.md` #2–#5, `CHANGES.md` #29)**:
   - Statement lists, `%rep` unrolls, `%for` loops, `%if/%elif` chains, and macro expansions run on explicit heap `List<Frame>` stacks (`include_depth <= 64`, `macro_depth <= 256`) so adversarial inputs never trigger `StackExhausted`.
   - Never place `
` inside backtick templates (use `"...
"`), always parenthesize `is (c) : a : b` after operators or inside `for` ranges, qualify enum variants as `Enum.Variant`, and label loops whenever `break` sits inside a `pick` arm.

## 2. End-to-End Pipeline & CLI Contract

```
Input .asm -> Eager Line-Join & SourcePool -> 4-Phase Macro/PP Engine (-E / --trace-macro)
  -> Unified Token Stream -> Parser & %proc SysV ABI Tracker
  -> Table-Driven x86-64 Bytecode Encoder (Legacy/REX/VEX/ModRM/SIB)
  -> Monotonic Multi-Pass Branch & Displacement Relaxer
  -> Output Emitter: ELF64 .o (+ .rela.* + .eh_frame + DWARF v5 .debug_line) | Flat -f bin | -l Listing
```

### CLI Surface & Exit Codes (`0` / `1` / `2` / `3`)
- Standard NASM flags: `-f <elf64|bin>` (default `elf64`), `-o <out>`, `-l <listing>`, `-g` (DWARF v5 `.debug_line` + `.eh_frame`), `-I <dir>`, `-D <name>[=<val>]`, `-U <name>`, `-p <preinclude>`, `-w+all`, `-w+error` / `-Werror`.
- `npkasm` introspection & safety flags:
  - `-E` / `--expand`: Preprocess only; emit expanded assembly with `; @from macro:file:line` annotations.
  - `--trace-macro <name>`: Print step-by-step argument binding, eager `%[...]`/`%xdefine` splices, `%rotate` shifts, and emitted tokens for `<name>`.
  - `--abi-check=<off|warn|error>`: Controls `%proc`/`%endproc` SysV stack-alignment (`rsp % 16` before `call`) and callee-saved register preservation checks (default `warn`).
  - `--relax-max-passes=<N>`: Cap on monotonic relaxation passes (default `32`), reporting exact oscillating `times ($ - $$)` / `align` locations instead of NASM's generic EOF phase error.
  - `--json-diag`: Emit structured JSON diagnostics conforming to `npkasm-contracts.schema.json`.
- Exit codes: `0` clean output; `1` assembly/macro/ABI error; `2` CLI usage or file I/O failure; `3` internal `npkasm` invariant defect (`failsafe`).

## 3. Frozen 12-Port Catalog (`PORT-01`..`PORT-12`)

All shared types live exclusively in `src/contracts/*.npk`; implementation modules communicate across these 12 frozen ports (supporting either 6-track multi-agent parallel build or single-writer sequential build):

| Port ID | Contract Module / Interface | Owner WP | Primary Path |
| :--- | :--- | :--- | :--- |
| `PORT-01` | `HandlesAndLocV1` (`FileId`..`ProcId`, `Loc` 64-bit split) | `WP-01` | `src/contracts/handles.npk` |
| `PORT-02` | `DiagAndSessionV1` (`DiagSeverity`, `NPKASM-*` codes, `Session`) | `WP-02` | `src/contracts/session.npk` |
| `PORT-03` | `SourcePoolAndLineMapV1` (line-join loader, `Expansion` chain) | `WP-06` | `src/source/pool.npk` |
| `PORT-04` | `UnifiedTokenStreamV1` (`Tok`, register/size/directive lexing) | `WP-08` | `src/lex/lexer.npk` |
| `PORT-05` | `ClassicNasmMacroEngineV1` (`%define`, `%xdefine`, `%macro`, `%push`, `%rep`) | `WP-11` | `src/pp/macro_core.npk` |
| `PORT-06` | `TypedScopedMacroExtV1` (typed params, `%scope`/`%let`, `%for`, `--trace-macro`) | `WP-14` | `src/pp/macro_typed.npk` |
| `PORT-07` | `AsmAstAndConstExprV1` (statements, `$`/`$$` algebra, `struc`/`istruc`, `equ`) | `WP-17` | `src/parse/parser.npk` |
| `PORT-08` | `SysvProcAbiCheckerV1` (`%proc`/`%endproc` `rsp%16`, callee-saved, CFI ops) | `WP-20` | `src/sema/proc_abi.npk` |
| `PORT-09` | `X8664TableEncoderV1` (`InsnDesc`, `REX`/`ModRM`/`SIB`/`VEX` packers) | `WP-23` | `src/encode/x86_64.npk` |
| `PORT-10` | `MonotonicRelaxLayoutV1` (`rel8->rel32`, `disp8->disp32`, `times`/`align` solver) | `WP-26` | `src/layout/relax.npk` |
| `PORT-11` | `Elf64AndBinEmitterV1` (`Elf64_Ehdr`/`Shdr`/`Sym`/`Rela`, `-f bin`, `-l` list) | `WP-29` | `src/emit/elf64.npk` |
| `PORT-12` | `Dwarf5LineAndEhFrameV1` (DWARF v5 `.debug_line` + `.eh_frame` CIE/FDE) | `WP-31` | `src/emit/dwarf_cfi.npk` |

## 4. Nitpick Compiler, Z3 & NIKOS Stress Matrix

| Subsystem | Nitpick Feature Exercised | Failure Risk & Engineered Mitigation |
| :--- | :--- | :--- |
| `REX`/`ModRM`/`SIB`/`VEX` bit packers | `uint8` shifts, masks, `pure never fails` | `ShiftRange` / bit-inversion errors -> bounded `& 7u8` / `& 15u8` masks proved equivalent to Intel SDM formulas via Z3 + NIKOS (`npkasm_seed.npk`). |
| 64-bit EA & `$ - $$` constant folding | `int64` / `uint64` mixed immediate algebra | Legitimate two's-complement wrap (`0xffffffff80000000` vs `-0x80000000`) -> wrapping `+%`/`-%`/`*%` for raw bit-patterns + explicit `fits_i8`/`fits_i32s`/`fits_u32` range gates. |
| Nested `%macro` + `%rep` + `%for` | `List<Token>` growth while reading macro bodies | Borrow aliasing during `list_push` -> copy-out `(body_start, body_len)` `int64` slices into `Session.macro_tokens`, zero borrowed views held across pushes. |
| Monotonic branch relaxation | `while` `decreases` termination obligations | Non-terminating `rel8 <-> rel32` oscillation -> strict monotone boolean `is_wide` lattice (`widen_count <= insn_count`) + explicit `--relax-max-passes` bound. |
