# 02 — The Clear Guide to `npkasm` Macros (Specification & Developer Cookbook)

> **Why this document exists**: NASM has the best assembler macro engine ever designed—and quite possibly the most confusing macro documentation ever written. Chapter 4 of the NASM manual drops readers into `%$`, `%+`, `%[...]`, `%xdefine`, and `%00` without ever showing a clear mental model of *when* things evaluate or *how* tokens transform step by step.
>
> This document is both the **normative specification** for `npkasm`'s preprocessor and the **user-facing developer guide** that ships as `docs/MACROS.md` in the `npkasm` repository. Every rule has a plain-English mental model, a decision table, a visual expansion trace, and tested recipes.

## 1. The One Mental Model You Need: The 4 Evaluation Phases

Every confusion in NASM macros comes from mixing up **preprocessor time** (text/tokens) with **assembly time** (addresses/bytes). `npkasm` runs four strictly ordered phases on every line:

| Phase | Name | What Exists Here? | Directives / Constructs Evaluated Here |
| :--- | :--- | :--- | :--- |
| **Phase 1** | **Line Join & Tokenize** | Raw UTF-8 text | Trailing `\` joins lines; `;` comments stripped; text split into tokens (`Ident`, `Number`, `String`, `%directive`, `,`, `[...]`). |
| **Phase 2** | **Eager Preprocessor Splices** | Preprocessor tokens & integer vars | `%[expr]` forced evaluation, `%+` token pasting, `%xdefine` / `%assign` / `%let` definition-time values, `%if` / `%rep` / `%for` control flow. |
| **Phase 3** | **Macro Substitution** | Multi-line `%macro` & lazy `%define` | `%macro` arguments (`%1`..`%n`, `%0`, `%00`, `%%local`) substituted; lazy `%define` bodies rescanned (with active-macro recursion guard). |
| **Phase 4** | **Assembly & Relaxation** | Instructions, labels, `$`, `$$`, `equ` | `[rax + rbx*4 + disp]`, `times 510-($-$$)`, `struc` offsets, and branch sizes (`rel8` vs `rel32`). **Note**: `%if` in Phase 2 *cannot* inspect `$ - label` if a relaxable branch sits between them—use `equ` or Phase-4 assembly expressions for label distances! |

## 2. Lazy vs. Eager Single-Line Macros: Which One Should I Use?

Stop guessing between `%define`, `%xdefine`, `%assign`, and `%let`. Pick from this table:

| Directive | Evaluation Timing | Value Kind | Redeclaration | Use When... |
| :--- | :--- | :--- | :--- | :--- |
| `%define A B` | **Lazy** (expanded when `A` is *used*) | Arbitrary tokens | Allowed | Defining instruction aliases, register nicknames, or formulas referencing macros defined *later*. |
| `%xdefine A B` | **Eager** (expanded right now when `A` is *defined*) | Arbitrary tokens | Allowed | Freezing the *current* value of another macro (e.g., snapshotting a counter inside a `%rep` loop). |
| `%assign N expr` | **Eager** (evaluated right now as 64-bit integer) | Signed 64-bit int | Allowed | Loop counters, byte offsets, bitmasks (`%assign OFF OFF + 8`). Errors immediately if `expr` isn't numeric! |
| `%let name = val` *(npkasm)* | **Eager & Lexically Scoped** | Int or tokens | Scoped to `%scope` | Scratch variables inside structured macros—vanishes automatically at `%endscope` so it never pollutes global names! |
| `%[expr]` | **Forced Inline Eager Splice** | Token/Int splice | Inline expression | Forcing evaluation *inside* a name or argument: `reg_%[i]` -> `reg_3`. |

### Visual Trace: Why `%define` vs `%xdefine` Trips People Up in Loops

```nasm
%assign i 0
%define  LAZY_NAME   slot_%[i]      ; stores the unexpanded tokens: slot_ %[i]
%xdefine EAGER_NAME  slot_%[i]      ; evaluates %[i] RIGHT NOW -> stores: slot_0
%assign i 1

dd LAZY_NAME                        ; expands NOW while i=1 -> dd slot_1
dd EAGER_NAME                       ; already frozen at i=0 -> dd slot_0
```

## 3. Multi-Line `%macro` Anatomy — Every Special Token Explained Simply

```nasm
%macro <name> <min_args>[-<max_args>[+]] [(<typed_contract>)]
    ; body
%endmacro
```

| Token Inside `%macro` | Plain-English Meaning | Concrete Example |
| :--- | :--- | :--- |
| `%1`, `%2`, `%{10}` | Argument 1, Argument 2, Argument 10 (braces disambiguate `%{1}0` from `%10`). | `mov %1, %2` |
| `%0` | Exact number of arguments passed to *this* call. | `%if %0 == 3` |
| `%00` | Optional label written **on the same line before** the macro call! | `my_buf: zero_words 8` -> inside macro, `%00` is `my_buf`. |
| `%-1`, `%-2` | Last argument, second-to-last argument (wraps cleanly with `%rotate`). | `jmp %-1` |
| `%%loop` | **Macro-hygienic local label**: generates a fresh `..@<call_id>.loop` every time the macro is called, without disturbing outer `.local` labels! | `%%retry: pause / jnz %%retry` |
| `min-max+` (trailing `+`) | Greedy tail: all extra commas from argument `max` onward are bundled into `%{max}` as one raw text chunk (ideal for `db "hello", 10, 0`). | `%macro cstr 2+` (`%1`=label, `%2`=`"hi", 10, 0`) |
| `%rotate 1` / `%rotate -1` | Shifts arguments left (`%2` becomes `%1`, old `%1` wraps to `%-1`) or right. | Classic NASM varargs iteration with `%rep %0`. |

### Visual Step-by-Step Expansion Trace (`--trace-macro push_all`)

Input:
```nasm
%macro push_all 1-*
  %rep %0
    push %1
    %rotate 1
  %endrep
%endmacro

push_all rbx, r12, r13
```
What `npkasm --trace-macro push_all` prints:
```text
[trace push_all @ math.asm:8:1] %0 = 3, args = (1: rbx, 2: r12, 3: r13)
  iter 1/3: emits `push rbx`  | %rotate 1 -> args = (1: r12, 2: r13, 3: rbx)
  iter 2/3: emits `push r12`  | %rotate 1 -> args = (1: r13, 2: rbx, 3: r12)
  iter 3/3: emits `push r13`  | %rotate 1 -> args = (1: rbx, 2: r12, 3: r13)
[end trace push_all -> 3 instructions emitted]
```

## 4. `npkasm`'s Three Upgrades Over Classic NASM ("Our Spin")

All three extensions are **100% backward-compatible** with classic NASM files (they activate only when you write the new syntax):

### Upgrade A: Typed `%macro` Parameter Contracts (Call-Site Errors, Not 40-Line Mysteries!)
In classic NASM, if you call a 35-line macro with `[rax]` where it expected a 64-bit register, NASM explodes on line 29 of the macro body (`invalid combination of opcode and operands`) with zero hint of what you passed wrong.

In `npkasm`, add an optional parameter contract after the arity:
```nasm
%macro syscall_3 4 (nr: Imm, a0: Reg64, a1: Reg64|Mem, a2: Reg64|Imm)
    mov eax, %1
    mov rdi, %2
    mov rsi, %3
    mov rdx, %4
    syscall
%endmacro
```
Supported kinds (`|` unions allowed): `Any`, `Reg8`, `Reg16`, `Reg32`, `Reg64`, `Xmm`, `Ymm`, `Mem`, `Imm`, `Label`, `Ident`, `Str`, `Expr`.
If a caller writes `syscall_3 rcx, rdi, rsi, 8`, `npkasm` stops **at the caller's exact token `rcx`**:
```text
io.asm:42:11: error: macro `syscall_3` parameter 1 (`nr`) expects `Imm`, but got 64-bit register `rcx` [NPKASM-MAC-021]
   42 |     syscall_3 rcx, rdi, rsi, 8
      |               ^^^ expected immediate constant (defined at sys.inc:4:21)
```

### Upgrade B: Lexical `%scope ... %endscope` + `%let` + `%for` (Goodbye Broken `%push` Stacks!)
Classic NASM's context stack (`%push if_ctx` / `%$else_lbl` / `%pop`) is global and mutable: if an inner macro calls `%exitrep` or forgets `%pop` on one `%if` branch, every subsequent macro in the file sees a corrupted stack and fails at EOF!
- `npkasm` supports classic `%push`/`%pop`/`%repl`/`%$name`/`%$$parent` in full, **AND** introduces:
  1. **`%scope [tag] ... %endscope` + `%let var = value`**: Lexically balanced block scopes verified by the preprocessor parser; `%let` bindings shadow cleanly and auto-pop even across `%exitrep`.
  2. **`%for reg in (r15, r14, r13, r12, rbx) ... %endfor`**: Direct tuple iteration without manual `%rep %0` + `%rotate -1` mental gymnastics!

### Upgrade C: `%proc` / `%endproc` System V AMD64 Stack-Alignment & `.eh_frame` Guard
The #1 crash in hand-written x86-64 Linux assembly is calling a C/runtime function with `rsp` misaligned by 8 bytes (`movaps` segfault inside `printf` or `malloc`).
- On x86-64 System V entry, `call` pushed an 8-byte return address, so `rsp % 16 == 8` (`stack_delta = 8`).
- `%proc name [saves rbx, r12]` tracks `push` (`+8`), `pop` (`-8`), `sub rsp, K` (`+K`), and `add rsp, K` (`-K`):
  - Emits `global name:function` + automatic ELF `st_size` (`end - name`) + automatic `.eh_frame` CIE/FDE DWARF unwind info!
  - Immediately warns or errors (`--abi-check=error`) if any `call` is reached with `stack_delta % 16 != 0` or if `ret` is reached without restoring saved callee-saved registers!

## 5. The 12-Recipe Tested `npkasm` Macro Cookbook

Every recipe below is part of `tests/macros/cookbook_*.asm` (Gate `AT-08`) and verified byte-for-byte:

1. **Symmetric Multi-Register Save & Reverse Restore (`%for`)**:
   ```nasm
   %macro save_regs 1-*
     %for r in (%*)
       push r
     %endfor
   %endmacro
   %macro restore_regs 1-*
     %rep %0
       %rotate -1
       pop %1
     %endrep
   %endmacro
   ```
2. **Typed Constant-Optimal 64-Bit Load (`mov_imm`)**: Uses `xor reg32, reg32` for `0`, 5-byte `mov reg32, imm32` when `0 < val <= 0xFFFFFFFF`, 7-byte sign-extended `mov reg64, imm32s` when `-0x80000000 <= val < 0`, and 10-byte `movabs` otherwise.
3. **Zero-Boilerplate Linux x86-64 Syscall Wrapper (`linux_sys` 1–6 args)**: Maps `rdi, rsi, rdx, r10, r8, r9` (preventing the classic `rcx` vs `r10` syscall bug!) with typed argument checks.
4. **ABI-Checked System V Procedure (`%proc` + auto `.eh_frame`)**:
   ```nasm
   %proc hash_buf saves rbx, r12
       push rbp
       mov  rbp, rsp
       push rbx
       push r12
       sub  rsp, 8          ; total delta = 8(entry)+8+8+8+8 = 40? Wait -> caught immediately by %proc!
   ```
   *(Fixing `sub rsp, 16` brings total delta to `48`, `48 % 16 == 0`, passing `--abi-check=error`!)*
5. **Length-Prefixed & NUL-Terminated String Literal (`%00` + `%strlen`)**:
   ```nasm
   %macro lstr 1 (text: Str)
     %strlen %%n %1
     %00:
       dq %%n
       db %1, 0
   %endmacro
   greeting: lstr "The Quiet Ward"   ; defines greeting, greeting.len == 14, and NUL byte!
   ```
6. **Structured `if_cc` / `else_cc` / `endif_cc` (Classic `%push` + Safe Helper)**: Demonstrates clean context-stack label pairing (`%$if_false`, `%$if_end`) with human-readable error messages via `%ifctx`.
7. **Zero-Overhead `while_cc` Loop Macro**: Places condition at loop bottom (`jmp %%cond` -> `%%body:` -> `%%cond: j<cc> %%body`), saving one taken branch per iteration.
8. **Compile-Time Sine / CRC32 Lookup Table Generator (`%rep` + `%assign`)**: Precomputes 256 `dd` entries purely in Phase 2 (`crc = (crc >> 1) ^ (0xEDB88320 * (crc & 1))`).
9. **Struct Array Initializer DSL (`struc` + `istruc` + `%macro`)**: Emits packed table rows with compile-time field-width assertions.
10. **Dense O(1) Relative Jump Table (`switch_u32` via `dd target - %%table`)**: Position-independent PIC/PIE-safe 32-bit signed offset dispatch table (`movsxd rax, dword [r8 + rdi*4]` / `add rax, r8` / `jmp rax`).
11. **Cache-Line Aligned Arena Buffer (`aligned_bss 64, scratch, 4096`)**: Combines `alignb` + `resb` + exported `scratch_end` / `scratch_size` constants.
12. **AVX2 4x-Unrolled Vector Kernel Generator (`%scope` + `%for` + `%[lane]`)**: Synthesizes `ymm%[0..3]` register names dynamically via `ymm%[lane]` token splicing without a single copy-pasted line.
