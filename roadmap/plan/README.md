# `npkasm` — Clean-Room NASM-Inspired x86-64 Assembler Written in Nitpick (`Master Blueprint`)

**`npkasm`** is a zero-libc, clean-room x86-64 Intel-syntax assembler written **100% in `--extra-picky=no-wildx` Nitpick (`.npk`)**. It preserves everything systems programmers love about NASM—strict `sym` (address/immediate) vs `[sym]` (memory dereference) clarity, `default rel` RIP-relative ergonomics, flat binary `org` boot-sector support, and NASM's expressive preprocessor/macro engine—while adding **three high-leverage Nitpick upgrades** and **a macro reference guide written for human beings**:

1. **Typed Macro Contracts & Lexical `%scope` Hygiene**: Classic `%define`/`%xdefine`/`%macro`/`%push`/`%rep` work out of the box, plus opt-in typed parameter signatures (`%macro mov_imm 2 (dst: Reg64, val: Imm)`), non-leaking `%scope ... %endscope` + `%let`, `%for item in (...)`, and full multi-frame macro expansion backtraces (`--trace-macro <name>`, `-E`).
2. **Static System V AMD64 ABI & Stack-Alignment Guard (`%proc` / `%endproc`)**: Tracks symbolic `rsp` deltas across `push`/`pop`/`sub rsp`/`add rsp` to catch `rsp % 16` misalignment before `call` and un-restored callee-saved registers (`rbx`, `rbp`, `r12`..`r15`) at assembly time, while auto-generating `.eh_frame` DWARF CFI unwind records.
3. **Direct Native ELF64 `.o` + DWARF v5 `.debug_line` Emission**: First Nitpick-native machine-code emitter in the toolchain, feeding **`npkld`** directly and unlocking a 100% LLVM-independent native x86-64 assembly + link path alongside **`npkcee`** and **`npkmake`**.

## 1. Blueprint Manifest & Reading Order

| File | Scope & Engineering Purpose |
| :--- | :--- |
| [`00-ARCHITECTURE-AND-NITPICK-STRESS-MATRIX.md`](./00-ARCHITECTURE-AND-NITPICK-STRESS-MATRIX.md) | Single-binary static zero-libc pipeline, `npkcee` (`FINDINGS.md` & `CHANGES.md`) lessons applied (`int64` handles, single `Session`, single `SourcePool`, `Loc` 64-bit split), frozen **12-Port Catalog (`PORT-01`..`PORT-12`)**, and `npkc` / Z3 / `NIKOS` stress matrix. |
| [`01-LEXER-PARSER-EXPRESSIONS-AND-DIRECTIVES-SPEC.md`](./01-LEXER-PARSER-EXPRESSIONS-AND-DIRECTIVES-SPEC.md) | Intel `dest, src` syntax, strict `sym` vs `[sym]` memory rule, `default rel`/`abs`, effective address algebra `[base + index*scale + disp]`, `.local` & `..@` macro-local labels, `$`/`$$` expression folding, `db..dy`/`resb..resy`, `times`, `incbin`, `align`, `struc`/`istruc`, and `bits 64/32/16`. |
| [`02-THE-CLEAR-GUIDE-TO-NPKASM-MACROS.md`](./02-THE-CLEAR-GUIDE-TO-NPKASM-MACROS.md) | **Flagship Macro Reference & Developer Cookbook**: The 4 evaluation phases, Lazy vs Eager decision matrix, visual step-by-step expansion traces, `%push`/`%pop` context stack vs lexical `%scope`/`%let`/`%for`, typed `%macro` contracts, `%proc` ABI checks, and **12 tested real-world macro recipes**. |
| [`03-X86-64-ENCODER-RELAXATION-AND-ELF64-DWARF-SPEC.md`](./03-X86-64-ENCODER-RELAXATION-AND-ELF64-DWARF-SPEC.md) | Declarative `InsnDesc` bytecode table, `REX` (`spl..dil` vs `ah..bh` hard-conflict detector), `ModR/M` + `SIB` (`[rsp]`/`[r12]` forced `0x24`, `[rbp]`/`[r13]` forced `disp8=0`, `[rip+sym]`), 2/3-byte `VEX` (AVX/AVX2/BMI1/BMI2), monotonic multi-pass branch relaxation, ELF64 `.o` + 10 `Elf64_Rela` relocations, `.eh_frame`, DWARF v5 `.debug_line`, `-f bin`, and `-l` listings. |
| [`04-VERIFICATION-ORACLES-AND-TARGET-LADDER.md`](./04-VERIFICATION-ORACLES-AND-TARGET-LADDER.md) | Z3 bitvector proofs over `REX`/`ModR/M`/`SIB`/`VEX` packers & relaxation monotonicity, differential instruction+relocation oracle vs `nasm -f elf64` + `llvm-objdump -d -r`, 100k malformed-ASM zero-ICE fuzzer, GDB stepping/unwind oracle, and **6-Rung Trophy Ladder**. |
| [`05-MASTER-PARALLEL-EXECUTION-PLAN.md`](./05-MASTER-PARALLEL-EXECUTION-PLAN.md) | 6-stage roadmap (`Stage 0`..`Stage 5`), **6 zero-collision tracks (`Tracks A`..`F`)** + single-writer fast-path notes, **36 work packages (`WP-00`..`WP-35`)**, **12 ports (`PORT-01`..`PORT-12`)**, and **24 acceptance gates (`AT-01`..`AT-24`)**. |
| [`npkasm-contracts.schema.json`](./npkasm-contracts.schema.json) | Draft 2020-12 JSON Schema validating `--json-diag` multi-frame macro diagnostics, differential encoding manifests, and workspace configs. |
| [`npkasm-workspace.toml`](./npkasm-workspace.toml) | Reference TOML 1.0 toolchain & verification suite configuration (`llvm = "20.1.8"`, `z3 = "4.16.0"`). |
| [`check_npkasm_plan.py`](./check_npkasm_plan.py) | Zero-dependency Python 3.11+ verifier checking schemas, TOML parity, 36 WPs, zero parallel path collisions, 12-port ownership, 24 acceptance gates, and `.npk` Phase-0 seed parity under `python3 -Werror -B`. |
| [`phase0-seed/`](./phase0-seed/PHASE0-DISPATCH-BRIEF.md) | Live `npkc --extra-picky=no-wildx` compiled & `NIKOS`-proved `SAFE` Phase-0 Nitpick seed (`src/contracts/*.npk`, `src/npkasm_seed.npk`, `verify_seed.sh`). |

## 2. One-Command Verification (Runs Offline Today)

```bash
python3 -Werror -B check_npkasm_plan.py
bash phase0-seed/verify_seed.sh
```
