# The Clear Guide to `npkasm` Macros

NASM has one of the strongest assembler macro engines ever designed—and some of
the hardest macro documentation to build a clear mental model from. This guide
explains *when* macros evaluate, *how* tokens transform step by step, what
`npkasm` adds on top of classic NASM, and 12 complete, tested recipes.

Everything about classic NASM here matches NASM 3.01 (and 2.16.01). Sections
marked **(npkasm)** are clean extensions that classic NASM does not recognize:
`%scope`, `%let`, `%for`, `%proc`, and typed parameter contracts after a
macro's arity.

---

## 1. Two Times, and One Loop

Most macro bugs come from confusing **preprocessor time** (tokens) with
**assembly time** (addresses and bytes).

**Preprocessor time** is a single loop. For each backslash-joined source line:

1. **Skip check.** Inside an inactive `%if` branch, only `%if*`, `%elif*`,
   `%else`, and `%endif` are inspected so nesting stays balanced.
2. **Directive check.** Directive operands are prepared as each directive
   expects:
   - `%define` keeps its body lazy (except inline `%[...]` splices, which
     evaluate immediately).
   - `%ifdef` / `%ifndef` inspect the raw macro name without expanding it.
   - `%xdefine`, `%assign`, `%if`, `%rep`, and the string directives expand
     their arguments first.
3. **Single-line expansion.** Single-line macros expand left to right, and the
   result is re-scanned with the currently expanding macro disabled inside its
   own expansion. `%[expr]` evaluates in place. `%+` pastes its two expanded
   neighbours into one token and re-scans it.
4. **Multi-line invocation.** If the first word (after any leading labels) is a
   multi-line `%macro`, its arguments are bound, defaults and greedy tails are
   resolved, typed contracts are checked, and the body lines are pushed onto
   the input stack to start again at step 1. `%1`, `%0`, `%00`, ranges, and
   `%%local` substitute *before* step 2 sees each body line, which is why
   `%if %1 == 2` and `%ifempty %00` work inside macros.
5. **Assembly.** Whatever tokens remain are sent to the statement parser.

**Assembly time** runs afterward. Labels, section offsets, `$`, `$$`, `equ`,
`times`, `align`, and branch widths live here. Preprocessor `%if` cannot test a
label address or `$`; use `equ` or instruction expressions for label
differences.

---

## 2. Lazy vs. Eager Single-Line Macros

| Directive | Timing | Value Kind | Redeclaration | Use When |
| :--- | :--- | :--- | :--- | :--- |
| `%define A B` | **Lazy** (on use) | Arbitrary tokens | Allowed | Aliases, register nicknames, formulas referencing macros defined later |
| `%xdefine A B` | **Eager** (on definition) | Arbitrary tokens | Allowed | Snapshotting a counter or token inside a `%rep` loop |
| `%assign N expr` | **Eager** (64-bit integer) | 64-bit integer | Allowed | Loop counters, offsets, bitmasks (`%assign OFF OFF + 8`); rejects non-numbers immediately |
| `%let name = val` *(npkasm)* | **Eager & lexically scoped** | Int or tokens | Scoped to `%scope` | Temporary scratch values that vanish cleanly at `%endscope` |
| `%[expr]` | **Inline eager splice** | Token/int splice | Inline | Evaluating inside an identifier or operand: `ymm%[lane]` -> `ymm3` |

### Why `%define` vs. `%xdefine` Matters in Loops

```nasm
%assign i 0
%define  SLOT        slot_ %+ i
%define  LAZY_NAME   SLOT           ; stores the token SLOT
%xdefine EAGER_NAME  SLOT           ; expands now -> stores slot_0
%define  SPLICED     slot_%[i]      ; %[...] evaluates now -> stores slot_0
%assign i 1

dd LAZY_NAME                        ; expands while i=1 -> dd slot_1
dd EAGER_NAME                       ; frozen at i=0     -> dd slot_0
dd SPLICED                          ; frozen at i=0     -> dd slot_0
```

---

## 3. Multi-Line `%macro` Anatomy

```nasm
%macro <name> <min_args>[-<max_args>[+]] [(<typed_contract>)]
    ; body
%endmacro
```

| Token | Meaning | Example |
| :--- | :--- | :--- |
| `%1`, `%2`, `%{10}` | Positional argument (`%{1}0` separates `%1` from `0`) | `mov %1, %2` |
| `%0` | Effective argument count *after* defaults and greedy tail bundling | `%if %0 == 3` |
| `%00` | Leading label written on the same line before the call (if used in the body, the label is not pre-emitted ahead of the body) | `greeting: lstr "hi"` -> `%00` is `greeting` |
| `%{1:-1}`, `%{3:-1}`, `%{-1:-1}` | Comma-separated argument range (`-1` is the last argument) | `%for r in (%{1:-1})` |
| `%+1`, `%-1` | Condition code and its opposite (`e` -> `e` / `ne`; non-CC is an error) | `j%-1 %$else` |
| `%%label` | Macro-hygienic local label (`..@<serial>.label`), does not disturb outer `.local` scope | `%%table:` |
| `min-max+` | Greedy tail: extra comma-separated tokens pack into argument `max` | `%macro cstr 2+` |
| `%rotate N` | Rotates the argument ring left (`N > 0`) or right (`N < 0`) | `%rep %0 / %rotate -1 / pop %1 / %endrep` |

Use `npkasm --trace-macro <name>` to inspect every expansion step and `-E` to
print the fully preprocessed token stream.

---

## 4. `npkasm`'s Three Extensions

### A. Typed `%macro` Parameter Contracts *(npkasm)*

Append `(param: Kind, ...)` after the arity to validate arguments at the **call
site** before expansion:

```nasm
%macro mov_imm 2 (dst: Reg64, val: Imm)
  %if (%2) >= 0 && (%2) <= 0xFFFFFFFF
    mov _r32_%+%1, %2
  %elif (%2) >= -0x80000000 && (%2) <= -1
    mov %1, dword %2
  %else
    mov %1, %2
  %endif
%endmacro
```

Supported kinds (joinable with `|`): `Any`, `Reg8`, `Reg16`, `Reg32`, `Reg64`,
`Xmm`, `Ymm`, `Mem`, `Imm`, `Label`, `Ident`, `Str`, `Expr`.
Passing the wrong operand kind fails at the caller's exact token with
`NPKASM-MAC-021` and a note pointing to the parameter definition.

### B. Lexical `%scope` / `%let` and `%for` *(npkasm)*

- Classic `%push` / `%pop` / `%repl` / `%$name` / `%$$parent` / `%ifctx` /
  `%ifnctx` work in full, and unclosed contexts at EOF report
  `NPKASM-MAC-030`.
- `%scope [tag] ... %endscope` with `%let name = value` provides lexically
  balanced bindings that shadow outer names and restore automatically on exit.
- `%for var in (a, b, c) ... %endfor` iterates directly over comma-separated
  items (including argument ranges like `%{1:-1}`) without `%rotate`.

### C. `%proc` / `%endproc` Stack & Unwind Checking *(npkasm)*

```nasm
%proc hash_buf saves rbx, r12
    push rbp
    mov  rbp, rsp
    push rbx
    push r12
    sub  rsp, 16
    call mix
    add  rsp, 16
    pop  r12
    pop  rbx
    pop  rbp
    ret
%endproc
```

`%proc` defines a global `STT_FUNC` symbol with its exact `st_size`, tracks
CFA (`rsp + n` or `rbp + n`), stack depth, and callee-saved register state
(`rbx`, `rbp`, `r12`–`r15`) to a fixpoint over all internal branches, checks
16-byte stack alignment at `call` (`%callalign N` overrides), checks stack
depth and register restoration at `ret` and tail jumps, checks indirect jumps
(`%jumps_to lbl, ...`), and emits `.eh_frame` unwind records automatically
(omit per-procedure with `nounwind`, or file-wide with `--no-eh-frame`).
Control finding severity with `--abi-check=warn|error|off`.

`%proc` checks stack depth, callee-saved restoration, and unwindability on the
control-flow paths it can see; it does not prove arbitrary register values or
red-zone usage.

---

## 5. The 12-Recipe Cookbook

Every recipe below is a standalone, tested file in `tests/macros/` verified by
`python3 tests/at08_cookbook.py` (gate `AT-08`).

| # | File | Topic | Key Guarantees Verified |
| :---: | :--- | :--- | :--- |
| 1 | `tests/macros/cookbook_01.asm` | `save_regs` / `restore_regs` (`%for`, `%{1:-1}`, `%rotate -1`) | Exact bytes `53 41 54 41 55 41 5D 41 5C 5B`; preserves `rbx, r12, r13` |
| 2 | `tests/macros/cookbook_02.asm` | `mov_imm` & `mov_imm_f` shortest 64-bit loads | `mov r32, imm32` (5/6B), `mov r64, dword imm32` (7B), `mov r64, imm64` (10B); `mov_imm` preserves flags; `mov_imm_f` uses `31 C0` / `45 31 C0` for 0 |
| 3 | `tests/macros/cookbook_03.asm` | `linux_sys` syscall wrapper with clobber checks | `getpid` and 3-byte `write` to a pipe run cleanly; `linux_sys 1, rsi, rdi, 3` refused at assembly time |
| 4 | `tests/macros/cookbook_04.asm` | `%proc hash_buf saves rbx, r12` | Exact `.eh_frame` rows at every PC; misaligned `sub rsp, 8` warns `NPKASM-ABI-001`; dropped `pop rbx` warns `NPKASM-ABI-002` |
| 5 | `tests/macros/cookbook_05.asm` | `lstr` length-prefixed string (`%00`, `%ifempty`, `%strlen`) | Qword `14` directly before `greeting`, 15 NUL-terminated bytes after, `greeting.len == 14`; missing label refused |
| 6 | `tests/macros/cookbook_06.asm` | `if_cc` / `else_cc` / `endif_cc` (`%push`, `%ifctx`, `j%-1`) | Nested branches run all 4 paths; unmatched `endif_cc` emits macro's own `%error` |
| 7 | `tests/macros/cookbook_07.asm` | Bottom-tested `while_cc` / `while_test` / `endwhile_cc` | Single branch per turn; verified for 0, 1, and 10 iterations |
| 8 | `tests/macros/cookbook_08.asm` | Compile-time IEEE CRC-32 table (`%rep`, `%assign`) | `crc32_table[1] == 0x77073096`, `[255] == 0x2D02EF8D`, `crc32("123456789") == 0xCBF43926` |
| 9 | `tests/macros/cookbook_09.asm` | Record table with native `struc` / `istruc` | Exact zero-padded 32-byte `.rodata`; oversized field initializer refused with `NPKASM-STR-004` |
| 10 | `tests/macros/cookbook_10.asm` | Relocation-free PIC `jump_table` (`dd tgt - %%table`) | Zero `.text` relocations; verified on indices `0`, `3`, `4`, and `0xFFFFFFFF` |
| 11 | `tests/macros/cookbook_11.asm` | 64-byte aligned `.bss` buffer (`alignb 64`, `resb 4096`) | `SHT_NOBITS` (0 bytes in object), 64-byte aligned at runtime, `scratch_size == 4096` |
| 12 | `tests/macros/cookbook_12.asm` | 4-way unrolled AVX2 sum (`%for`, `ymm%[lane]`) | Exact 4 `vpaddd` bytes (`C5 FD FE 07 ...`); sums match C loop on `0, 31, 32, 33, 4096` elements when host has AVX2 |
