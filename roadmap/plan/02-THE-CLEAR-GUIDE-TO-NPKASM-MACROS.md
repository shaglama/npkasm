# 02 — The Clear Guide to `npkasm` Macros (Specification & Developer Cookbook)

> **Why this document exists**: NASM has the best assembler macro engine ever designed—and quite possibly the most confusing macro documentation ever written. Chapter 4 of the NASM manual drops readers into `%$`, `%+`, `%[...]`, `%xdefine`, and `%00` without ever showing a clear mental model of *when* things evaluate or *how* tokens transform step by step.
>
> This document is both the **specification** of `npkasm`'s preprocessor and the guide that ships as `docs/MACROS.md`. What's said here about classic NASM was checked against NASM 2.16.01. Parts marked *(npkasm)* are extensions, and NASM refuses them.

## 1. The Model: Two Times, and One Loop

Most confusion about NASM macros comes from mixing up **preprocessor time** (tokens) with **assembly time** (addresses and bytes).

**Preprocessor time** isn't a row of phases that a line goes through once. It's a loop. For each joined line:

1. **Is it skipped?** Inside a false `%if`, only `%if…`, `%elif…`, `%else` and `%endif` are looked at.
2. **Is it a directive?** Its operands are prepared as that directive wants them. `%define` keeps them as they stand, but `%[…]` in them is worked out now. `%xdefine`, `%assign`, `%if` and `%rep` expand theirs fully first.
3. **Otherwise, expand it.** Single-line macros are replaced from left to right, and what comes out is read again, with the macro that's being expanded switched off inside its own result. `%[…]` is worked out where it stands. `%+` joins its two neighbours after both are expanded, and the joined token is read again.
4. **Is the first word a multi-line macro?** Then its arguments are bound, its body's lines are put in front of the input, and each of them starts again at step 1. `%1` and the like are replaced in a body line **before** step 2 looks at it. That's why `%if %1 == 2` works inside a macro.
5. **What's left** goes to the parser.

**Assembly time** comes after. Instructions, labels, `$`, `$$`, `equ`, `times` and branch sizes live here. The preprocessor can't see any of them: `%if` can't ask about a label or `$` (doc 01 §3.3). For distances between labels use `equ` or an expression in the instruction.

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
%define  SLOT        slot_ %+ i
%define  LAZY_NAME   SLOT           ; stores the word SLOT
%xdefine EAGER_NAME  SLOT           ; expands it now -> stores slot_0
%define  SPLICED     slot_%[i]      ; %[...] doesn't wait, even in a %define -> stores slot_0
%assign i 1

dd LAZY_NAME                        ; expands NOW while i=1 -> dd slot_1
dd EAGER_NAME                       ; already frozen at i=0 -> dd slot_0
dd SPLICED                          ; frozen as well -> dd slot_0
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
| `%0` | The number of arguments this call has **after** defaults are filled in and a greedy tail is joined: a `1-3` macro with two defaults, called with one, sees 3; a `2+` macro called with `1,2,3` sees 2. | `%if %0 == 3` |
| `%00` | Optional label written **on the same line before** the macro call! | `my_buf: zero_words 8` -> inside macro, `%00` is `my_buf`. |
| `%{-1:-1}`, `%{2:-1}` | A range of arguments with commas between; −1 is the last. `%{-1:-1}` is the last one alone, `%{1:-1}` all of them. | `push %{-1:-1}` |
| `%+1`, `%-1` | The argument as a **condition code**, and its opposite. `%-1` isn't "the last argument"; with anything but a condition code it's an error. | `j%-1 %%skip` with `e` gives `jne` |
| `%%loop` | **Macro-hygienic local label**: generates a fresh `..@<call_id>.loop` every time the macro is called, without disturbing outer `.local` labels! | `%%retry: pause / jnz %%retry` |
| `min-max+` (trailing `+`) | Greedy tail: all extra commas from argument `max` onward are bundled into `%{max}` as one raw text chunk (ideal for `db "hello", 10, 0`). | `%macro cstr 2+` (`%1`=label, `%2`=`"hi", 10, 0`) |
| `%rotate 1` / `%rotate -1` | Shifts arguments left (`%2` becomes `%1`, old `%1` goes to the end) or right. | Classic NASM varargs iteration with `%rep %0`. |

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

The extensions use words that classic NASM doesn't have (`%scope`, `%let`, `%for`, `%proc`, and a bracket after the arity), so a source inside the profile of doc 01 means the same with and without them:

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

A contract looks at the argument's tokens after expansion, and at nothing that needs an address. `Imm` is an expression the preprocessor can work out now; `Label` is one identifier that isn't a register; `Expr` is any expression, labels included; `Mem` is a bracket with an optional size in front.
If a caller writes `syscall_3 rcx, rdi, rsi, 8`, `npkasm` stops **at the caller's exact token `rcx`**:
```text
io.asm:42:11: error: macro `syscall_3` parameter 1 (`nr`) expects `Imm`, but got 64-bit register `rcx` [NPKASM-MAC-021]
   42 |     syscall_3 rcx, rdi, rsi, 8
      |               ^^^ expected immediate constant (defined at sys.inc:4:21)
```

### Upgrade B: Lexical `%scope ... %endscope` + `%let` + `%for` (Goodbye Broken `%push` Stacks!)
Classic NASM's context stack (`%push if_ctx` / `%$else_lbl` / `%pop`) is global and mutable: if an inner macro calls `%exitrep` or forgets `%pop` on one `%if` branch, every later macro in the file sees the wrong stack. NASM says nothing even at the end of the file; `npkasm` warns there about each context still open (`NPKASM-MAC-030`), with the place of its `%push`.
- `npkasm` supports classic `%push`/`%pop`/`%repl`/`%$name`/`%$$parent` in full, **AND** introduces:
  1. **`%scope [tag] ... %endscope` + `%let var = value`**: Lexically balanced block scopes verified by the preprocessor parser; `%let` bindings shadow cleanly and auto-pop even across `%exitrep`.
  2. **`%for reg in (r15, r14, r13, r12, rbx) ... %endfor`**: Direct tuple iteration without manual `%rep %0` + `%rotate -1` mental gymnastics!

### Upgrade C: `%proc` / `%endproc`: Stack Alignment and Unwind Tables
Calling a C function with `rsp` misaligned by 8 bytes often ends in a crash inside it, at the first aligned SSE store.

```nasm
%proc name [saves reg, reg, ...] [locals N]
    ...
%endproc
```

**What it does.** It emits `global name:function (end - name)`, follows the stack from the first instruction to the last, and writes the unwind record (doc 03 §4.3). The programmer still writes every instruction: `%proc` adds none.

**What it follows.** For each place in the procedure it keeps a state:

| Part | Values |
| :--- | :--- |
| `cfa` | `rsp + n`, `rbp + n`, or unknown. At entry `rsp + 8`. |
| `depth` | `CFA − rsp` in bytes, or unknown. At entry 8. |
| each of `rbx rbp r12 r13 r14 r15` | untouched, saved at `CFA − n`, or changed without a save |

Known effects: `push` and `pop` of a 64-bit register, immediate or memory; `sub`, `add` and `lea` of `rsp` by a constant; `mov rbp, rsp`; `mov rsp, rbp`; `lea rsp, [rbp - n]`; `leave`; `mov` of a callee-saved register to or from `[rsp + n]` or `[rbp - n]` in the frame. `and rsp, -16` (or −32, −64) makes `depth` unknown but the alignment known, and is allowed once `cfa` is on `rbp`. Anything else that writes `rsp` makes `depth` unknown.

**Joins.** The states are carried along every `jmp` and `jcc` to a label in the same procedure until nothing changes. Two states that meet must agree; where they don't, that part becomes unknown.

**What it checks.**

- At `call`: `depth % 16 == 0`. If it's unknown, that's a finding of its own. `call` may be told `%callalign 32` for callees that take 32-byte vectors on the stack.
- At `ret`: `depth` is 8 and each callee-saved register is untouched or restored from its own slot.
- At a `jmp` to a label outside the procedure (a tail call): the same as at `ret`.
- At `jmp reg` or `jmp [mem]`: a finding, unless `%jumps_to label, label…` lists where it goes.
- A register in `saves` that's never saved, or a callee-saved register that's written and not in `saves`.
- Falling off `%endproc`.

`--abi-check=warn` (the default) and `error` differ only in severity. A `cfa` that's unknown is an error in both, because the unwind record would be wrong; `%proc name nounwind` leaves the record out and turns that check off. The check knows nothing about the values in registers or the red zone, and says so in its documentation.

**It isn't a proof** that a procedure follows the ABI. It's a check of the stack's depth, of saved registers on the paths it can see, and of the unwind record.

## 5. The Cookbook

Twelve recipes, each a file `tests/macros/cookbook_NN.asm` that assembles as it stands, with a small runner and its expected answers beside it (gate `AT-08`). What a recipe promises, what it changes, and its answers are part of the recipe.

**1. Save and restore registers.** `%for` is an extension; `%{1:-1}` is NASM's.

```nasm
%macro save_regs 1-*
  %for r in (%{1:-1})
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
`save_regs rbx, r12, r13` then `restore_regs rbx, r12, r13` → `53 41 54 41 55 41 5D 41 5C 5B`.

**2. The shortest 64-bit load.** `mov_imm dst: Reg64, val: Imm`. It never changes the flags, as `mov` doesn't.

| Value | Form | `rax` | `r8` |
| :--- | :--- | :--- | :--- |
| 0 to 0xFFFFFFFF | `mov r32, imm32` | `B8 01 00 00 00` | `41 B8 01 00 00 00` |
| −2³¹ to −1 | `mov r64, imm32` | `48 C7 C0 FF FF FF FF` | `49 C7 C0 FF FF FF FF` |
| any other | `mov r64, imm64` | 10 bytes | 10 bytes |

`mov_imm_f` is the same but writes `xor r32, r32` for 0 (`31 C0`, `45 31 C0`), and its name and contract say that it changes the flags.

**3. System calls.** `linux_sys nr, a1 … a6` loads `rax, rdi, rsi, rdx, r10, r8, r9` in that order. An argument that names one of these registers after it has been loaded is refused at the call. It changes `rcx`, `r11` and `rax`. Answer: `getpid` twice gives the same number; `write` of 3 bytes to a pipe gives 3 and those bytes; `linux_sys 1, rsi, rdi, 3` is refused.

**4. A checked procedure.** Entry leaves `depth` at 8. Four pushes make 40, so 8 more bytes make 48.

```nasm
%proc hash_buf saves rbx, r12
    push rbp            ; 16
    mov  rbp, rsp
    push rbx            ; 24
    push r12            ; 32
    sub  rsp, 16        ; 48, and 48 % 16 == 0
    call mix
    add  rsp, 16
    pop  r12
    pop  rbx
    pop  rbp
    ret
%endproc
```
With `sub rsp, 8` and `add rsp, 8` the depth at `call mix` is 40, and `NPKASM-ABI-001` stands at the `call`. Without `pop rbx` the finding is at `ret`. The unwind record's rows for this procedure are written out in the fixture.

**5. A string with its length in front.**

```nasm
%macro lstr 1 (text: Str)
  %ifempty %00
    %error "lstr needs a label in front"
  %else
    %strlen %%n %1
    dq %%n
    %00: db %1, 0
    %00.len equ %%n
  %endif
%endmacro
greeting: lstr "The Quiet Ward"
```
The qword 14 stands directly before `greeting`; `greeting` is the first letter; `greeting.len` is 14; 15 bytes follow. A call without a label is refused.

**6. `if_cc` / `else_cc` / `endif_cc`** with `%push`, `%ifctx` and the opposite condition `j%-1`. Answers: both ways of the branch run, nested once; an `endif_cc` with no `if_cc` gives the macro's own message.

**7. `while_cc`** with its test at the bottom. Answers: 0, 1 and 10 turns.

**8. A CRC-32 table** by `%rep` and `%assign`: `crc = (crc >> 1) ^ (0xEDB88320 * (crc & 1))`, eight times for each of 256 entries. Answers: entry 1 is `77073096`, entry 255 is `2D02EF8D`, and the CRC of `123456789` is `CBF43926`.

**9. Rows of a structure** by `struc` and `istruc`. Answers: the section's bytes, written out; a value too wide for its field is refused.

**10. A jump table** of `dd target - table`. The macro compares the index with the number of targets, unsigned, and goes to `default` when it's too big. Table and targets are in one section, so the differences need no relocation. Answers: index 0, the last, one more than the last, and 0xFFFFFFFF.

**11. An aligned buffer in `.bss`** with `alignb` and `resb`. Answers: the symbol's address is a multiple of 64, `scratch_size` is 4096, and the object has no bytes for it.

**12. An unrolled AVX2 loop** with `%for` and `ymm%[lane]`. Answers: the four loads' bytes, and a sum of 32-bit numbers over 0, 31, 32, 33 and 4,096 elements against a plain loop. It runs only where the CPU has AVX2, and the test says when it was skipped.
