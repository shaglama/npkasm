# 00 — `npkasm` Architecture, `npkcee` Lessons & Nitpick Stress Matrix

## 1. Architectural Role & Lessons Incorporated from `npkcee`

`npkcee` (`14,000` LOC across `51` `.npk` files) showed that Nitpick under `--extra-picky=no-wildx` carries a language front end of that size, and no wrong code from the compiler turned up (its `FINDINGS.md`). `npkasm` takes over what was learned there:

1. **Out-of-Tree Build of Record (`scripts/build.sh`)**: Because `npkg` currently checks `runtime/npkrt.ll` relative to the project root (`FINDINGS.md` #1), `npkasm` builds via a deterministic 20-line `scripts/build.sh` (`npkc src/npkasm.npk -o build/npkasm.ll --extra-picky=no-wildx` -> `opt -O2 -S` -> `llc -O2 -filetype=obj -relocation-model=static` -> `ld.lld -static -o build/npkasm build/npkasm.o .nitpick/build/npkrt.o`). A script `scripts/toolchain.sh` fetches the pinned Nitpick commit into `.nitpick/` and builds `npkc` and `npkrt.o` there; no other path is searched, and both files' SHA-256 are checked. Moving to `npkld` or `npkmake` is a later change with its own gate, and `--elide` needs `npkg verify --record` to work outside Nitpick's tree first.
2. **`int64`-Backed Distinct Handle Types (`CHANGES.md` #9)**: Every table index (`FileId`, `ExpId`, `SymId`, `MacroId`, `ScopeId`, `SecId`, `StmtId`, `InsnId`, `RelocId`, `LabelId`, `StrId`, `ProcId`) wraps `int64` with slot `0` reserved as dummy sentinel (`NO_*`), matching Nitpick `List<T>` indexing with zero fallible narrowing conversions.
3. **Single `Session` + Single Append-Only `SourcePool` (`CHANGES.md` #2, #3, #9)**: Backslash-newline (`\` + `\n`) joining runs once on file load while recording physical line starts; all file bytes, `%+` pasted tokens, and expanded macro bodies live in one `List<uint8>` pool. Every token carries a 64-bit `Loc` (`>= 0` for `(file_id << 32) | byte_offset`, `< 0` for `~((exp_id << 32) | tok_idx)`), so finding what a token came from takes one lookup. A whole trace of *d* calls takes *d* lookups.

   **Limits.** A `file_id` or `exp_id` is 1 to 2³¹ − 1, an offset or token index 0 to 2³² − 1. `NO_LOC` is the value 0, which no real place has because ids begin at 1. The constructors don't mask: the pool refuses the file or expansion that would pass a limit (`NPKASM-LIM-001`) before any `Loc` is made for it, and the constructors carry that as a `requires`. Each reader requires its own kind of `Loc`, so asking an expansion for a file offset is a proof failure and not a wrong number. Fixtures: id 1, id 2³¹ − 1, offset 0, offset 2³² − 1, and one past each.

   **What a pasted or included token points to.** An included file is a file of its own, and the record of each `%include` holds the `Loc` of the directive. A token made by `%+` or `%[…]` points to an expansion entry whose parent is the place of the operator. A trace is listed from the innermost place to the outermost call.
4. **Iterative Work-Stacks & Nitpick Syntax Guardrails (`FINDINGS.md` #2–#5, `CHANGES.md` #29)**:
   - Statement lists, `%rep` unrolls, `%for` loops, `%if/%elif` chains, and macro expansions run on explicit heap `List<Frame>` stacks (`include_depth <= 64`, `macro_depth <= 256`), so depth of input doesn't become depth of calls. Limits on the amount of work are in §2.
   - Never place `\n` inside a backtick template (use `"...\n"`), always parenthesize `is (c) : a : b` after operators or inside `for` ranges, qualify enum variants as `Enum.Variant`, and label loops whenever `break` sits inside a `pick` arm.

## 2. End-to-End Pipeline & CLI Contract

```
Input .asm -> Eager Line-Join & SourcePool -> 4-Phase Macro/PP Engine (-E / --trace-macro)
  -> Unified Token Stream -> Parser & %proc SysV ABI Tracker
  -> Table-Driven x86-64 Bytecode Encoder (Legacy/REX/VEX/ModRM/SIB)
  -> Layout: one-way latches for branches, displacements and immediates
  -> Output Emitter: ELF64 .o (+ .rela.* + .eh_frame + DWARF v5 .debug_line) | Flat -f bin | -l Listing
```

### CLI Surface & Exit Codes (`0` / `1` / `2` / `3`)
- Standard NASM flags: `-f <elf64|bin>` (default `elf64`; NASM's is `bin`), `-o <out>`, `-l <listing>`, `-g` (the DWARF 5 sections of doc 03 §4.4), `-I <dir>`, `-D <name>[=<val>]`, `-U <name>`, `-p <preinclude>`, `-w+all`, `-w+error` / `-Werror`.
- `npkasm` introspection & safety flags:
  - `-E` / `--expand`: Preprocess only; emit expanded assembly with `; @from macro:file:line` annotations.
  - `--trace-macro <name>`: Print step-by-step argument binding, eager `%[...]`/`%xdefine` splices, `%rotate` shifts, and emitted tokens for `<name>`.
  - `--abi-check=<off|warn|error>`: Controls `%proc`/`%endproc` SysV stack-alignment (`rsp % 16` before `call`) and callee-saved register preservation checks (default `warn`).
  - `--relax-max-passes=<N>`: After this many layout passes (default `64`) every open choice takes its long form (doc 03 §3.4). It never refuses a program.
  - `--rel-default`: Start in `default rel`. A `default abs` in the source still changes it back.
  - `--no-eh-frame`, `--debug-macros=<call|body>`, `--debug-prefix-map=<old>=<new>`, `--allow-absolute-include`: see docs 03 and 01.
  - `--limit-<name>=<N>`: Changes a limit of the table below.
  - `--json-diag`: Emit structured JSON diagnostics conforming to `npkasm-contracts.schema.json`.
- Exit codes: `0` clean output; `1` an error in the source, a limit reached included; `2` a wrong command line or a file that can't be read or written; `3` a defect in `npkasm` (`failsafe`). No output file is left behind unless the exit code is 0: the output is written beside its final name and renamed.

This list is the only one; `--help` and the parser are made from the same table in `src/driver/cli.npk`.

### Limits

| Limit | Default | Counts |
| :--- | ---: | :--- |
| `include-depth` | 64 | files open at once |
| `macro-depth` | 256 | calls open at once |
| `tokens` | 2²⁸ | tokens made by the preprocessor in all |
| `rep` | 2²⁴ | turns of one `%rep` or `%for` |
| `source-bytes` | 2³⁰ | bytes read, each `%include` and `incbin` counted every time |
| `output-bytes` | 2³¹ − 1 | bytes of one section, NOBITS included |
| `errors` | 100 | errors printed before stopping |

Reaching one is an error at the statement that reached it (`NPKASM-LIM-*`), with exit code 1.

### Diagnostics

A diagnostic has a code, a severity, a message and, when it's about source, a place. Usage and file errors have no place, so `file`, `line` and `column` are left out of their JSON. A place may carry notes, each with its own place: the definition of the macro whose contract failed, the first definition of a doubled symbol. The macro trace is separate from the notes and runs from the innermost call outward. Every code is one row in `src/contracts/diag_catalog.npk` with its number, severity and text, and `docs/DIAGNOSTICS.md` is made from that table; a test checks that each code is raised by at least one fixture.

The seed program's own exit codes (81 to 99) are for the seed only and aren't part of this contract.

## 3. Frozen 12-Port Catalog (`PORT-01`..`PORT-12`)

All shared types live exclusively in `src/contracts/*.npk`; implementation modules communicate across these 12 ports. A port is frozen once doc 05's thin path has run through it, and not before:

| Port ID | Contract Module / Interface | Owner WP | Primary Path |
| :--- | :--- | :--- | :--- |
| `PORT-01` | `HandlesAndLocV1` (`FileId`..`ProcId`, `Loc` 64-bit split) | `WP-01` | `src/contracts/handles.npk` |
| `PORT-02` | `DiagAndSessionV1` (`DiagSeverity`, `NPKASM-*` codes, `Session`) | `WP-02` | `src/contracts/session.npk` |
| `PORT-03` | `SourcePoolAndLineMapV1` (line-join loader, `Expansion` chain) | `WP-06` | `src/source/pool.npk` |
| `PORT-04` | `UnifiedTokenStreamV1` (`Tok`, register/size/directive lexing) | `WP-08` | `src/lex/lexer.npk` |
| `PORT-05` | `ClassicNasmMacroEngineV1` (`%define`, `%xdefine`, `%macro`, `%push`, `%rep`) | `WP-11` | `src/pp/macro_core.npk` |
| `PORT-06` | `TypedScopedMacroExtV1` (typed params, `%scope`/`%let`, `%for`, `--trace-macro`) | `WP-14` | `src/pp/macro_typed.npk` |
| `PORT-07` | `AsmAstAndConstExprV1` (statements, `$`/`$$` algebra, `struc`/`istruc`, `equ`) | `WP-17` | `src/parse/parser.npk` |
| `PORT-08` | `SysvProcAbiCheckerV1` (`%proc`/`%endproc` state per instruction, and `CfiOp` lists) | `WP-20` | `src/sema/proc_abi.npk` |
| `PORT-09` | `X8664TableEncoderV1` (`InsnDesc`, `REX`/`ModRM`/`SIB`/`VEX` packers) | `WP-23` | `src/encode/x86_64.npk` |
| `PORT-10` | `MonotonicRelaxLayoutV1` (latches for branches, displacements and immediates; `times`/`align` offsets) | `WP-26` | `src/layout/relax.npk` |
| `PORT-11` | `Elf64AndBinEmitterV1` (`Elf64_Ehdr`/`Shdr`/`Sym`/`Rela`, `-f bin`, `-l` list) | `WP-29` | `src/emit/elf64.npk` |
| `PORT-12` | `DebugSectionsV1` (bytes and fixup lists of the DWARF 5 sections and `.eh_frame`) | `WP-31` | `src/emit/debug_sections.npk` |

### The shared types

These are what the ports pass. Their full Nitpick declarations are WP-01 to WP-04, and each has a fixture that builds one and reads it back.

| Type | Fields |
| :--- | :--- |
| `Tok` | `kind`, `loc`, `text_off`, `text_len` (into the pool), `num: uint64`, `space_before: bool` |
| `Expr` | a list of nodes: `op`, `lhs`, `rhs`, `value: uint64`, `sym`, `loc` |
| `Value` | `class` (`Abs`, `Sec`, `Ext`, `Diff`), `bits: uint64`, `sec`, `sym`, `place` |
| `EffAddr` | `base`, `index`, `scale`, `disp: ExprId`, `rel: bool`, `wrt`, `seg`, `width` (free, byte, dword, qword), `addr_size` |
| `Operand` | `kind` (`Reg`, `Mem`, `Imm`), `reg`, `ea`, `imm: ExprId`, `size`, `strict: bool`, `loc` |
| `Stmt` | `kind`, `sec`, `label`, `insn` or data list, `times: ExprId`, `loc`, `bits` |
| `Encoded` | up to 15 bytes, their count, up to 2 fields `(at, width, kind, value, bytes_after)` |
| `Fixup` | `sec`, `off: uint64` (bytes), `kind: AsmRelocKind`, `sym`, `addend: int64` |
| `CfiOp` | `proc`, `after_off: uint64` (bytes from the start of the `%proc`), `op`, `reg`, `value: int64` |
| `Section` | `name`, `type`, `flags`, `align`, `entsize`, `bytes`, `size: uint64` |

Offsets and sizes are bytes; alignments are the number itself and not its logarithm.

## 4. Nitpick Compiler, Z3 & NIKOS Stress Matrix

| Subsystem | Nitpick Feature Exercised | Failure Risk & Engineered Mitigation |
| :--- | :--- | :--- |
| `REX`/`ModRM`/`SIB`/`VEX` bit packers | `uint8` shifts, masks, `pure never fails` | `ShiftRange` / bit-inversion errors -> bounded `& 7u8` / `& 15u8` masks to be proved equal to formulas written separately from Intel's manual (doc 04 §1). |
| 64-bit EA & `$ - $$` constant folding | `int64` / `uint64` mixed immediate algebra | Legitimate two's-complement wrap (`0xffffffff80000000` vs `-0x80000000`) -> wrapping `+%`/`-%`/`*%` for raw bit-patterns + explicit `fits_i8`/`fits_i32s`/`fits_u32` range gates. |
| Nested `%macro` + `%rep` + `%for` | `List<Token>` growth while reading macro bodies | Borrow aliasing during `list_push` -> copy-out `(body_start, body_len)` `int64` slices into `Session.macro_tokens`, zero borrowed views held across pushes. |
| Layout | `while` `decreases` termination obligations | A loop that doesn't end -> latches only go from short to long, and the measure is the number still short (doc 03 §3.3). |
