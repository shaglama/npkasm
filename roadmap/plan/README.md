# `npkasm` — Clean-Room NASM-Inspired x86-64 Assembler Written in Nitpick (`Master Blueprint`)

**`npkasm`** is a zero-libc, clean-room x86-64 Intel-syntax assembler written **100% in `--extra-picky=no-wildx` Nitpick (`.npk`)**. It covers a stated part of NASM's language (the profile in doc 01 §1)—strict `sym` (address/immediate) vs `[sym]` (memory dereference) clarity, `default rel` RIP-relative ergonomics, flat binary `org` boot-sector support, and NASM's expressive preprocessor/macro engine—while adding three extensions and a macro guide:

1. **Typed Macro Contracts & Lexical `%scope` Hygiene**: Classic `%define`/`%xdefine`/`%macro`/`%push`/`%rep` work out of the box, plus opt-in typed parameter signatures (`%macro mov_imm 2 (dst: Reg64, val: Imm)`), non-leaking `%scope ... %endscope` + `%let`, `%for item in (...)`, and full multi-frame macro expansion backtraces (`--trace-macro <name>`, `-E`).
2. **Static System V AMD64 ABI & Stack-Alignment Guard (`%proc` / `%endproc`)**: Follows `rsp` and the saved registers along the paths of a procedure to catch misalignment at `call` and callee-saved registers (`rbx`, `rbp`, `r12`..`r15`) that aren't restored, and writes the `.eh_frame` records. What it can't follow it reports as unknown (doc 02 §4).
3. **Direct Native ELF64 `.o` + DWARF v5 `.debug_line` Emission**: Objects that `ld.lld` links today and `npkld` later, so that assembling and linking no longer need LLVM.

## 1. Blueprint Manifest & Reading Order

| File | Scope & Engineering Purpose |
| :--- | :--- |
| [`00-ARCHITECTURE-AND-NITPICK-STRESS-MATRIX.md`](./00-ARCHITECTURE-AND-NITPICK-STRESS-MATRIX.md) | The pipeline, command line, limits, diagnostics and shared types, `npkcee` (`FINDINGS.md` & `CHANGES.md`) lessons applied (`int64` handles, single `Session`, single `SourcePool`, `Loc` 64-bit split), frozen **12-Port Catalog (`PORT-01`..`PORT-12`)**, and the risks met on the way. |
| [`01-LEXER-PARSER-EXPRESSIONS-AND-DIRECTIVES-SPEC.md`](./01-LEXER-PARSER-EXPRESSIONS-AND-DIRECTIVES-SPEC.md) | **The compatibility profile**, tokens, expressions and their value classes, critical expressions, effective addresses, data, structures, sections and symbols. |
| [`02-THE-CLEAR-GUIDE-TO-NPKASM-MACROS.md`](./02-THE-CLEAR-GUIDE-TO-NPKASM-MACROS.md) | **Flagship Macro Reference & Developer Cookbook**: How a line is expanded, lazy and eager macros, traces, `%push` and `%scope`, typed parameters, what `%proc` checks, and **12 recipes with their answers**. |
| [`03-X86-64-ENCODER-RELAXATION-AND-ELF64-DWARF-SPEC.md`](./03-X86-64-ENCODER-RELAXATION-AND-ELF64-DWARF-SPEC.md) | Instruction rows and how a form is chosen, REX, ModR/M, SIB and VEX with known answers, layout and why it ends, the nine relocations, ELF64, `.eh_frame`, DWARF 5, flat files, listings. |
| [`04-VERIFICATION-ORACLES-AND-TARGET-LADDER.md`](./04-VERIFICATION-ORACLES-AND-TARGET-LADDER.md) | Pinned tools, what is proved and what is tested, comparison with NASM, damaged input, the debugger and unwinder, and the **6-rung ladder** with the source of each answer. |
| [`05-MASTER-PARALLEL-EXECUTION-PLAN.md`](./05-MASTER-PARALLEL-EXECUTION-PLAN.md) | Stages, **36 work packages**, 25 gates with their answers, dependencies, and the open points. |
| [`npkasm-contracts.schema.json`](./npkasm-contracts.schema.json) | JSON Schema (2020-12) with three entry points: `DiagnosticReportV1` for `--json-diag`, `DifferentialManifestV1` for doc 04 §2.2, and `WorkspaceConfigV1`. A validator is pointed at one of them; the root accepts any of the three. |
| [`npkasm-workspace.toml`](./npkasm-workspace.toml) | Reference TOML 1.0 toolchain & verification suite configuration (`llvm = "20.1.8"`, `z3 = "4.16.0"`). |

## 2. Status

The plan has been carried out: all its packages are built, all its gates pass (`python3 tests/all.py`), and so do the six rungs of the ladder, up to
*noom* with its renderer's inner loops from npkasm. These documents are kept as they were written, because the source and the tests point into them, and because they say why
things are as they are.

Where they differ from the program, the program and [`docs/`](../../docs) are right. The rule changed on the way: the plan covers a part of NASM's
language, and npkasm now does everything as NASM 3.01 does, unless [docs/NASM.md](../../docs/NASM.md) gives a reason. So these are out of date here:

| The plan says | It is |
| :--- | :--- |
| ELF64 is the default format | A flat binary is, as with NASM |
| A profile: some instructions, directives and warnings are left out | Every instruction up to APX and AMX, all of NASM's directives, preprocessor functions, packages and warning classes |
| `66` in front of `67`, and other choices of doc 03 §2 | NASM's order and NASM's choice of forms |
| After 64 passes the rest takes long forms | As many passes as it takes; `--relax-max-passes` sets a number |
| Instruction rows written by hand, in `table_gpr.npk` and `table_simd_vex.npk` | `insn_table.npk`, made by `scripts/gen_table.py` |
| `%include` looks next to the asking file first | In the current folder and those of `-I` first, as NASM does |
| The options and limits of doc 00 | [docs/MANUAL.md](../../docs/MANUAL.md#limits) |
| `flat_bin_list.npk` | `flat_bin.npk`, `listing.npk` and `map.npk` |
| `elf64.npk` | `elf.npk`, which writes ELF32 as well |
| Comparison with NASM 2.16.01 | With 3.01 |
