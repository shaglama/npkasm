# Diagnostics

Every message npkasm has, what it means, and a program that brings it out.
<!-- Made by scripts/gen_diagnostics.py from tests/diagnostics.txt and the source. Don't edit it here. -->

A message says where, how bad, what, and which one it is:

```
sum.asm:3:1: error: no form of this instruction takes these operands [NPKASM-ENC-001]
     3 | mov [rax], [rbx]
       | ^
```

For a macro expansion, the primary location points to the outer call. [`--json-diag`](MANUAL.md#warnings-and-errors)
includes the expansion trace. `-Xvc` writes places as `sum.asm(3,1)`, `-s` sends messages to standard output and `-Zfile` to a file.

| | |
|---|---|
| **error** | Assembly failed. See [exit codes and file cleanup](MANUAL.md#running-it) |
| **warning** | Assembly can continue. The message ends with its class, as in `-w+number-overflow` |
| **note** | Extra context, `%note` or, in JSON reports, messages from `--info` or `--trace-macro` |

## Warning classes

`-w-CLASS` (or `-Wno-CLASS`) turns a class off, `-w+CLASS` on, `-w+error=CLASS` (or `-Werror=CLASS`) makes
it an error, and `-w+error` all of them. In the source, `[warning -CLASS]`, `[warning +CLASS]`,
`[warning error=CLASS]` and `[warning *CLASS]` (as at the start) do the same from there on, and
`[warning push]` and `[warning pop]` go around a stretch of lines. A name's first words stand for all of its
kind: `pp` for every class that starts with `pp-`. `all` is every class there is. The names are NASM's where
NASM has the class; [NASM.md](NASM.md) lists the few of NASM's that npkasm never gives.

| Class | At the start | Messages |
|---|---|---|
| `abi-align` | on | [ABI-001](#npkasm-abi-001) |
| `abi-depth` | on | [ABI-003](#npkasm-abi-003) |
| `abi-end` | on | [ABI-005](#npkasm-abi-005) |
| `abi-indirect` | on | [ABI-006](#npkasm-abi-006) |
| `abi-restore` | on | [ABI-002](#npkasm-abi-002) |
| `abi-saves` | on | [ABI-007](#npkasm-abi-007) |
| `db-empty` | on | [SYN-011](#npkasm-syn-011) |
| `ea-absolute` | on | [EA-006](#npkasm-ea-006) |
| `ea-dispsize` | on | [EA-007](#npkasm-ea-007) |
| `float-denorm` | off | [EXP-007](#npkasm-exp-007) |
| `float-overflow` | on | [EXP-005](#npkasm-exp-005) |
| `float-toolong` | on | [EXP-010](#npkasm-exp-010) |
| `float-underflow` | off | [EXP-006](#npkasm-exp-006) |
| `hint-nop` | on | [ENC-013](#npkasm-enc-013) |
| `implicit-abs-deprecated` | on | [EA-008](#npkasm-ea-008) |
| `incbin-range` | on | [SRC-004](#npkasm-src-004) |
| `label-orphan` | on | [SYN-008](#npkasm-syn-008) |
| `label-redef` | off | [SYN-016](#npkasm-syn-016) |
| `number-deprecated-hex` | on | [LEX-007](#npkasm-lex-007) |
| `number-overflow` | on | [LEX-006](#npkasm-lex-006) [EXP-003](#npkasm-exp-003) [EXP-008](#npkasm-exp-008) [EA-005](#npkasm-ea-005) [OUT-003](#npkasm-out-003) |
| `number-shift` | on | [EXP-002](#npkasm-exp-002) |
| `obsolete-nop` | on | [ENC-022](#npkasm-enc-022) |
| `obsolete-removed` | on | [ENC-020](#npkasm-enc-020) |
| `obsolete-valid` | on | [ENC-021](#npkasm-enc-021) |
| `orphan-local` | off | [SYN-012](#npkasm-syn-012) |
| `other` | on | [EXP-015](#npkasm-exp-015) [LEX-005](#npkasm-lex-005) [LEX-004](#npkasm-lex-004) [SYN-013](#npkasm-syn-013) [SYN-010](#npkasm-syn-010) [CLI-004](#npkasm-cli-004) [CLI-005](#npkasm-cli-005) [EA-009](#npkasm-ea-009) [ENC-019](#npkasm-enc-019) |
| `pp-context-open` | off | [MAC-030](#npkasm-mac-030) |
| `pp-else-elif` | on | [MAC-015](#npkasm-mac-015) |
| `pp-else-else` | on | [MAC-033](#npkasm-mac-033) |
| `pp-empty-braces` | on | [MAC-029](#npkasm-mac-029) |
| `pp-environment` | on | [MAC-025](#npkasm-mac-025) |
| `pp-macro-def-case-single` | on | [MAC-031](#npkasm-mac-031) |
| `pp-macro-def-greedy-single` | on | [MAC-032](#npkasm-mac-032) |
| `pp-macro-def-param-single` | error | [MAC-011](#npkasm-mac-011) |
| `pp-macro-defaults` | on | [MAC-019](#npkasm-mac-019) |
| `pp-macro-params-legacy` | on | [MAC-017](#npkasm-mac-017) [MAC-037](#npkasm-mac-037) |
| `pp-macro-params-multi` | on | [MAC-016](#npkasm-mac-016) |
| `pp-macro-params-single` | on | [MAC-036](#npkasm-mac-036) |
| `pp-macro-redef-multi` | on | [MAC-018](#npkasm-mac-018) |
| `pp-open-braces` | on | [MAC-027](#npkasm-mac-027) |
| `pp-open-brackets` | on | [MAC-028](#npkasm-mac-028) |
| `pp-open-string` | on | [MAC-026](#npkasm-mac-026) |
| `pp-rep-negative` | on | [MAC-006](#npkasm-mac-006) |
| `pp-sel-range` | on | [MAC-012](#npkasm-mac-012) |
| `pp-trailing` | on | [MAC-013](#npkasm-mac-013) |
| `pragma-bad` | off | [SYN-019](#npkasm-syn-019) |
| `pragma-unknown` | off | [SYN-017](#npkasm-syn-017) |
| `prefix-hint-dropped` | on | [ENC-017](#npkasm-enc-017) |
| `prefix-hle` | on | [ENC-016](#npkasm-enc-016) |
| `prefix-invalid` | on | [ENC-018](#npkasm-enc-018) |
| `prefix-lock-error` | on | [ENC-010](#npkasm-enc-010) |
| `prefix-lock-xchg` | on | [ENC-015](#npkasm-enc-015) |
| `prefix-opsize` | on | [ENC-012](#npkasm-enc-012) |
| `prefix-seg` | on | [ENC-014](#npkasm-enc-014) |
| `ptr` | on | [SYN-014](#npkasm-syn-014) |
| `regsize` | on | [ENC-011](#npkasm-enc-011) |
| `relax-limit` | off | [LAY-005](#npkasm-lay-005) |
| `reloc-abs-byte` | off | [REL-002](#npkasm-rel-002) |
| `reloc-abs-dword` | off | [REL-004](#npkasm-rel-004) |
| `reloc-abs-qword` | off | [REL-005](#npkasm-rel-005) |
| `reloc-abs-word` | off | [REL-003](#npkasm-rel-003) |
| `reloc-rel-byte` | off | [REL-006](#npkasm-rel-006) |
| `reloc-rel-dword` | off | [REL-008](#npkasm-rel-008) |
| `reloc-rel-qword` | off | [REL-009](#npkasm-rel-009) |
| `reloc-rel-word` | off | [REL-007](#npkasm-rel-007) |
| `section-alignment-rounded` | on | [SYN-020](#npkasm-syn-020) |
| `size-guessed` | on | [ENC-009](#npkasm-enc-009) |
| `struc-open` | off | [MAC-035](#npkasm-mac-035) |
| `unknown-warning` | off | [CLI-006](#npkasm-cli-006) |
| `user` | on | [MAC-022](#npkasm-mac-022) |
| `warn-stack-empty` | on | [SYN-018](#npkasm-syn-018) |
| `zeroing` | on | [SYN-007](#npkasm-syn-007) |
| `zext-reloc` | on | [REL-010](#npkasm-rel-010) |

## Defects

### NPKASM-GEN-001

**a defect in npkasm** (error)

npkasm found that something it worked out twice came out differently. The output is not written, and the exit code is 3. Please report it, with the source.

## Command line

### NPKASM-CLI-001

**a wrong command line** (error)

Two input files, two output names, an option without its value, or no input at all.

With `-o a.o -o b.o`:

```nasm
nop
```

### NPKASM-CLI-002

**npkasm has no such option** (error)

See `npkasm -h` for the options there are.

With `--no-such-option`:

```nasm
nop
```

### NPKASM-CLI-003

**npkasm has no such output format** (error)

`-f elf64` writes an object file for a Linux linker, and `-f bin` a flat binary; `npkasm -h` lists the others.

With `-f a.out`:

```nasm
nop
```

### NPKASM-CLI-004

**there is no limit of this name** (warning `other`)

The option is ignored. `npkasm -h` lists the limits.

With `--limit-line=100`:

```nasm
nop
```

### NPKASM-CLI-005

**the output would have the source's own name, and gets another** (warning `other`)

The [default output name](MANUAL.md#output-formats) would match the source, for example with `-f bin plain` or `-f elf64 input.o`. npkasm uses `nasm.out` instead. Pick a distinct path with `-o`.

```nasm
nop
```

### NPKASM-CLI-006

**there is no warning of this name** (warning `unknown-warning`, off at the start)

The name behind `-w` or in `[warning ...]` isn't one of the warning classes. Nothing changes.

With `-w+all`:

```nasm
[warning -no-such-class]
nop
```

### NPKASM-CLI-007

**layout** (note)

With `--json-diag`, `--info` or `-Ov` adds the layout pass count to the report as a note.

With `--json-diag --info`:

```nasm
jmp $
```

### NPKASM-CLI-008

**macro trace** (note)

With `--json-diag`, each line from `--trace-macro` appears as a note in the report.

With `--json-diag --trace-macro=step`:

```nasm
%macro step 0
    nop
%endmacro
step
```

## Limits

### NPKASM-LIM-001

**a file or expansion is too big to name a place in** (error)

A place in the source is kept as 31 bits for the file or macro call, and 32 bits for the place in it. A source of 4 GiB, or two thousand million macro calls, is more than that.

### NPKASM-LIM-002

**too many files are open at once** (error)

Check for a file that includes itself, directly or through another file. Use `%require` or an `%ifndef` guard to prevent repeated inclusion. `--limit-include-depth` sets the limit (64).

```nasm
%include "t.asm"
```

### NPKASM-LIM-003

**too many macro calls are open at once** (error)

Most often an `%rmacro` that never stops calling itself. `--limit-macro-levels` sets the limit (10000).

```nasm
%rmacro again 0
  again
%endmacro
again
```

### NPKASM-LIM-004

**the preprocessor has made too many tokens** (error)

`--limit-macro-tokens` sets how many tokens macros may make in one run.

With `--limit-macro-tokens=20`:

```nasm
%rep 100
  nop
  ret
%endrep
```

### NPKASM-LIM-005

**one repetition has too many turns** (error)

`--limit-rep` sets how many turns one `%rep` may take (1000000).

```nasm
%rep 2000000
%endrep
```

### NPKASM-LIM-006

**too many source bytes have been read** (error)

`--limit-source-bytes` sets how much may be read, include files counted each time.

With `--limit-source-bytes=8`:

```nasm
nop
nop
nop
```

### NPKASM-LIM-007

**a section or the output file exceeds the byte limit** (error)

`--limit-output-bytes` bounds each section and the finished file, including headers, padding and debug information.

With `--limit-output-bytes=1000`:

```nasm
times 2000 nop
```

### NPKASM-LIM-008

**that's enough errors; this is the last one shown** (error)

`--limit-errors` sets how many are shown.

With `--limit-errors=1`:

```nasm
mov
push
```

### NPKASM-LIM-009

**too many macro calls come out of one line of the source** (error)

One line of the source has called a macro that called others, and so on, too many times. `--limit-mmacros` sets the limit (100000).

With `--limit-mmacros=10`:

```nasm
%rmacro both 1
  %if %1
    both %1-1
    both %1-1
  %endif
%endmacro
both 5
```

## Source files

### NPKASM-SRC-001

**the file can't be read** (error)

The source file isn't there, or you may not read it.

### NPKASM-SRC-002

**the file can't be found** (error)

An `%include`, `incbin` or `%depend` names a file that's neither beside the file that asks for it, nor in the current folder, nor in a folder given with `-I`.

```nasm
%include "nowhere.inc"
```

### NPKASM-SRC-004

**this incbin asks for more than the file has, and gets what's there** (warning `incbin-range`)

The place to start from, or the length, goes past the end of the file.

```nasm
incbin "two.dat", 1, 5
```

## Characters, numbers and strings

### NPKASM-LEX-001

**this character starts no token** (error)

A character that's no part of any name, number, string or operator.

```nasm
mov ax, #5
```

### NPKASM-LEX-002

**this string doesn't end on its line** (error)

A string ends on the line it starts on. Write a newline into one as `\n` between backquotes.

```nasm
db "one, 2
```

### NPKASM-LEX-003

**this is no number** (error)

A number starts with a digit, and has only the digits of its base: `0x1F`, `1Fh`, `0b101`, `101b`, `0o17`, `17q`, `15d`, `1.5e3`. One that ends in `h` needs a 0 in front if it would start with a letter: `0FFh`.

```nasm
dw 12z4
```

### NPKASM-LEX-004

**a NUL byte ends its line here; is this a text file?** (warning `other`)

npkasm reads text. A NUL byte is taken for the end of its line, as NASM does.

```nasm
nop \0 ret
```

### NPKASM-LEX-005

**only the first 8 bytes of a string count in an expression** (warning `other`)

A string in an expression is a number, whose lowest byte is the string's first. More than 8 bytes don't fit. `db` with only the string takes all of it.

```nasm
dq "123456789"+0
```

### NPKASM-LEX-006

**this number needs more than 64 bits; the low 64 are kept** (warning `number-overflow`)

Write a longer number with `do`, `dy` or `dz` as a float, or in pieces.

```nasm
dq 0x1_0000_0000_0000_0001
```

### NPKASM-LEX-007

**$ in front of a hexadecimal number is deprecated; write 0x** (warning `number-deprecated-hex`)

`$1F` looks like the name `1F` with a `$` in front. `0x1F` can't be misread.

With `-w+all`:

```nasm
dw $1F
```

## Preprocessor

### NPKASM-MAC-001

**the wrong number of arguments for this macro** (error)

The macro is defined, but not for this many arguments. `%macro name 1-3` takes one to three, `1-*` one or more, and a `+` gives the last one all that's left.

```nasm
%macro pair 2
  db %1, %2
%endmacro
x: pair 1, 2, 3
```

### NPKASM-MAC-002

**a block opened here doesn't end** (error)

An `%if`, `%rep`, `%macro` or `%comment` without its end.

```nasm
%if 1
nop
```

### NPKASM-MAC-003

**npkasm has no such %directive** (error)

The word behind the `%` isn't one the preprocessor knows.

```nasm
%defin five 5
```

### NPKASM-MAC-004

**this %directive ends nothing that's open** (error)

An `%endif`, `%else`, `%endrep`, `%endmacro` or the like without its beginning, or `at` or `iend` without `istruc`.

```nasm
%endif
```

### NPKASM-MAC-005

**%error** (error)

The source itself says so.

```nasm
%error this needs a bigger buffer
```

### NPKASM-MAC-006

**a repetition count below 0 counts as 0** (warning `pp-rep-negative`)

The lines between are left out.

```nasm
%rep 2-5
nop
%endrep
```

### NPKASM-MAC-007

**a condition code is needed here** (error)

`%+1` and `%-1` stand for a condition code given as an argument, and for its opposite: `e`, `nz`, `ae` and so on.

```nasm
%macro unless 2
  j%-1 %2
%endmacro
unless big, $
```

### NPKASM-MAC-009

**there is no context for this %$name to stand in** (error)

`%$name` belongs to the context that `%push` opened last, `%$$name` to the one around that.

```nasm
%define %$size 4
```

### NPKASM-MAC-010

**this isn't how the preprocessor wants it** (error)

The directive wants something else behind it: a name, a number, a string, a comma.

```nasm
%define 5 five
```

### NPKASM-MAC-011

**a macro of this name has a parameter list and this one hasn't, or the other way around** (error `pp-macro-def-param-single`)

`%define f 1` and `%define f(x) x` can't both be. Take the first away with `%undef`, or give them different names.

```nasm
%define half(x) x/2
%define half 5
```

### NPKASM-MAC-012

**%sel has no such choice** (warning `pp-sel-range`)

The first argument of `%sel` says which of the others to take, from 1 up, or from -1 down.

```nasm
dw 5 %sel(4, +1, +2, +3)
```

### NPKASM-MAC-013

**the line goes on from here, and the rest is ignored** (warning `pp-trailing`)

The rest of the line is no part of the directive.

```nasm
%if 1
%else otherwise
%endif
```

### NPKASM-MAC-015

**this comes after the %else, and is ignored** (warning `pp-else-elif`)

Only one of an `%if`'s parts is assembled, and `%else` comes last.

```nasm
%if 0
%else
  nop
%elif 1
  ret
%endif
```

### NPKASM-MAC-016

**this isn't a call: the macro of this name takes another number of arguments** (warning `pp-macro-params-multi`)

The macro is defined, but not for this many arguments, so the word is taken for what it would be without the macro.

```nasm
%macro ret 1
  nop
%endmacro
ret
```

### NPKASM-MAC-017

**the empty argument after the last comma is dropped** (warning `pp-macro-params-legacy`)

`m 1,` gives the macro one argument, as it did in old versions of NASM. With `%pragma preproc sane_empty_expansion` it's two, and `m 1, {}` is always two.

```nasm
%macro one 1
  db %1
%endmacro
one 5,
```

### NPKASM-MAC-018

**this macro is defined again** (warning `pp-macro-redef-multi`)

The later definition counts. `%unmacro` takes away the earlier one.

With `-w+all`:

```nasm
%macro one 0
  db 1
%endmacro
%macro one 0
  db 2
%endmacro
```

### NPKASM-MAC-019

**this macro has more defaults than optional parameters** (warning `pp-macro-defaults`)

`%macro name 1-2 a, b` has one optional parameter and two defaults.

```nasm
%macro store 1-2 0, 1
  db %1, %2
%endmacro
```

### NPKASM-MAC-020

**npkasm has no such %use package** (error)

The packages are `altreg`, `smartalign`, `fp`, `ifunc`, `masm` and `vtern`.

```nasm
%use smartalgin
```

### NPKASM-MAC-021

**this argument doesn't match the macro's contract** (error)

A typed macro says what each argument has to be: `Reg64`, `Imm`, `Mem`, `Str`, `Label` and so on; see docs/MACROS.md.

```nasm
%macro load 2 (dst: Reg64, val: Imm)
  mov %1, %2
%endmacro
bits 64
load eax, 5
```

### NPKASM-MAC-022

**%warning** (warning `user`)

The source itself says so.

```nasm
%warning this path is slow
```

### NPKASM-MAC-023

**%fatal** (error)

The source itself says so, and that there's no use in going on.

```nasm
%fatal no such machine
```

### NPKASM-MAC-024

**%note** (note)

The source itself says so.

```nasm
%note built for testing
```

### NPKASM-MAC-025

**the environment has no variable of this name, so nothing stands here** (warning `pp-environment`)

`%!NAME` stands for what the environment has under that name.

```nasm
db 'x', %!NO_SUCH_NAME
```

### NPKASM-MAC-026

**this string doesn't end on its line** (warning `pp-open-string`)

The string ends with the line. It's an error where the string is used, and a warning in the text of a message or a line that's ignored.

```nasm
%null it's nothing
```

### NPKASM-MAC-027

**%{ has no }, and is taken to go on to the line's end** (warning `pp-open-braces`)

A brace opens a parameter's name, as in `%{1}` or `%{1:3}`.

```nasm
%macro one 1
  db %{1
%endmacro
one 5
```

### NPKASM-MAC-028

**%[ has no ], and is taken to go on to the line's end** (warning `pp-open-brackets`)

What stands between `%[` and `]` is expanded at once.

```nasm
%define n 4
%assign half %[n
dw half
```

### NPKASM-MAC-029

**%{} is just the operator %** (warning `pp-empty-braces`)

Something between the braces is probably missing.

```nasm
dw 7 %{} 4
```

### NPKASM-MAC-030

**this %push context is still open at the end of the file** (warning `pp-context-open`, off at the start)

A `%pop` is missing.

With `-w+all`:

```nasm
%push block
nop
```

### NPKASM-MAC-031

**this macro hides one that only differs in whether its name's case counts** (warning `pp-macro-def-case-single`)

`%idefine` makes a macro whose name can be written in any case, so it stands in front of the older one of that name.

With `-w+all`:

```nasm
%define size 1
%idefine Size 2
```

### NPKASM-MAC-032

**an earlier macro of this name takes any number of arguments, and this one hides it for some** (warning `pp-macro-def-greedy-single`)

The earlier macro ends its parameters with a `+`.

With `-w+all`:

```nasm
%define show(first, rest+) first
%define show(one, two, three) two
```

### NPKASM-MAC-033

**this comes after the %else, and is ignored** (warning `pp-else-else`)

An `%if` has one `%else`.

```nasm
%if 1
  nop
%else
%else
%endif
```

### NPKASM-MAC-034

**this stands for something only in a macro** (error)

`%1`, `%0`, `%%name` and `%00` stand for something only between `%macro` and `%endmacro`.

```nasm
dw %1
```

### NPKASM-MAC-035

**a block opened here doesn't end** (warning `struc-open`, off at the start)

A `struc` or `istruc` without its end; it's ended here.

With `-w+all`:

```nasm
struc point
  .x resd 1
  .y resd 1
```

### NPKASM-MAC-036

**this isn't a call: no single-line macro of this name takes that many arguments** (warning `pp-macro-params-single`)

A single-line macro with parameters, or a function such as `%strlen()`, is called with a number of arguments it doesn't take. The name stays as text, as in NASM, and most often another error follows.

```nasm
%define sum(a, b) ((a) + (b))
%defstr said sum(1, 2, 3)
  db said
```

### NPKASM-MAC-037

**what stood behind this macro's name came to nothing: it's called without arguments** (warning `pp-macro-params-legacy`)

Nothing is left of what stands behind the macro's name, though something stood there. The macro is called with no arguments: `%0` is 0 and each parameter is empty.

```nasm
%define nothing
%macro bytes 1-*
  db %0
%endmacro
  bytes nothing
```

## Statements and symbols

### NPKASM-SYN-001

**this token can't stand here** (error)

Something else was expected where the arrow points, or nothing more.

```nasm
mov ax, ]
```

### NPKASM-SYN-002

**the line should have ended here** (error)

What stands here is no part of the line before it. A comma or an operator may be missing.

```nasm
dw 5 6
```

### NPKASM-SYN-003

**npkasm knows no such instruction or directive** (error)

A slip in the name, or a macro that isn't defined.

```nasm
mvo ax, 5
```

### NPKASM-SYN-004

**this symbol is defined twice with different values** (error)

A label stands for one place, and an `equ` for one value. In macros, `%%name` makes a new label for each call; `.name` belongs to the ordinary label above it.

```nasm
again: nop
again: ret
```

### NPKASM-SYN-005

**this symbol is never defined** (error)

Nothing defines the name, and there's no `extern` for it. Upper and lower case differ in names.

```nasm
jmp Start
start:
```

### NPKASM-SYN-006

**the processor named by `cpu` has no such mode** (error)

`cpu 386` and the like leave out what that processor hasn't got, its modes included.

```nasm
cpu 286
bits 32
```

### NPKASM-SYN-007

**reserved space outside a NOBITS section writes zeros** (warning `zeroing`)

`resb` in a section that has its bytes in the file.

```nasm
db 1
resb 4
```

### NPKASM-SYN-008

**a name alone on its line is a label; put a colon behind it if that's what it is** (warning `label-orphan`)

A misspelt instruction without operands looks just like a label.

```nasm
bits 64
sycall
```

### NPKASM-SYN-009

**only reserved space (resb and its kin) can stand here** (error)

Behind `absolute`, and between `struc` and `endstruc`, there is no place for bytes.

```nasm
struc point
  .x dd 0
endstruc
```

### NPKASM-SYN-010

**this attribute is ignored** (warning `other`)

npkasm knows the word, and it has no use here.

With `-f elf64`:

```nasm
section .text align=16 nonsense
```

### NPKASM-SYN-011

**there are no values on this line** (warning `db-empty`)

Nothing is written.

```nasm
db
```

### NPKASM-SYN-012

**a .local label before any ordinary label** (warning `orphan-local`, off at the start)

The label gets the plain name `.loop`, and belongs to nothing.

With `-w+all`:

```nasm
.loop: nop
```

### NPKASM-SYN-013

**a NOBITS section holds no bytes, so these are ignored** (warning `other`)

The program loader fills such a section with zeros, and the file has only its length. Use `resb`, or another section.

With `-f elf64`:

```nasm
section .bss
db 5
```

### NPKASM-SYN-014

**`ptr` is only a name here, not a word of the address; `%use masm` makes it one** (warning `ptr`)

MASM's `dword ptr [x]` is written `dword [x]` here.

```nasm
ptr: dw 0
```

### NPKASM-SYN-015

**only a global symbol is weak or strong** (error)

`global f:weak` makes a symbol weak. One that only this file sees can't be.

With `-f elf64`:

```nasm
static f:weak
f: ret
```

### NPKASM-SYN-016

**this name has been defined already, as the same place** (warning `label-redef`, off at the start)

The second one changes nothing.

With `-w+all`:

```nasm
start:
start:
```

### NPKASM-SYN-017

**npkasm has no such %pragma** (warning `pragma-unknown`, off at the start)

It's ignored, as pragmas for other tools have to be.

With `-w+all`:

```nasm
%pragma asm nonsense
```

### NPKASM-SYN-018

**no [warning push] is left for this pop** (warning `warn-stack-empty`)

Each `[warning pop]` goes with a `[warning push]` above it.

```nasm
[warning pop]
```

### NPKASM-SYN-019

**a limit is a number, or `unlimited`** (warning `pragma-bad`, off at the start)

`%pragma limit rep 5000`, for instance.

With `-w+all`:

```nasm
%pragma limit rep many
```

### NPKASM-SYN-020

**this format has no such alignment, so the next bigger one is taken** (warning `section-alignment-rounded`)

An OMF segment begins at a multiple of 1, 2, 4, 16, 256 or 4096.

With `-f obj`:

```nasm
segment code align=32
```

## Expressions

### NPKASM-EXP-001

**division by zero** (error)

The divisor of `/`, `//`, `%` or `%%` is zero.

```nasm
dw 100 / (5 - 5)
```

### NPKASM-EXP-002

**only the low 6 bits of a shift count are used** (warning `number-shift`)

The processor does the same with a 64-bit shift. The result is probably not what was meant.

```nasm
dq 1 << 64
```

### NPKASM-EXP-003

**this value is cut to fit** (warning `number-overflow`)

The low bytes are kept. Values from the lowest signed to the highest unsigned one fit: -128 to 255 for a byte.

```nasm
db 300
```

### NPKASM-EXP-004

**this division overflows** (error)

-2^63 divided by -1 is 2^63, which has no place in 64 bits.

```nasm
dq (-1 << 63) // -1
```

### NPKASM-EXP-005

**this float is too big, and is written as infinity** (warning `float-overflow`)

A `dw` holds floats up to 65504, `dd` up to 3.4e38, `dq` up to 1.8e308.

```nasm
dd 1e39
```

### NPKASM-EXP-006

**this float is too small, and is written as zero** (warning `float-underflow`, off at the start)

A bigger size may hold it.

With `-w+all`:

```nasm
dd 1e-60
```

### NPKASM-EXP-007

**this float is so small that it loses precision** (warning `float-denorm`, off at the start)

Below 1.2e-38 a `dd` has fewer and fewer digits, below 2.2e-308 a `dq`.

With `-w+all`:

```nasm
dd 1e-40
```

### NPKASM-EXP-008

**these are 2^63 or more apart, so comparing them gives the wrong answer** (warning `number-overflow`)

`<`, `>`, `<=`, `>=` and `<=>` go by the sign of the difference, as NASM's do.

With `-w+all`:

```nasm
dq (1 << 63) < 1
```

### NPKASM-EXP-009

**these two values can't be combined so** (error)

Two addresses can't be added, and one can't be multiplied: the linker has no way to say that. The distance between two labels of one section is a number, and takes part in anything.

With `-f elf64`:

```nasm
a: dq a + a
```

### NPKASM-EXP-010

**this number has more than 52 digits** (warning `float-toolong`)

The digits beyond make no difference to any float.

With `-w+all`:

```nasm
dq 0.12345678901234567890123456789012345678901234567890123456789
```

### NPKASM-EXP-011

**this must be known here, and it names something defined below** (error)

The count of a `times` or `resb`, or the condition of an `%if`, settles where everything below it stands.

```nasm
times count nop
count equ 5
```

### NPKASM-EXP-012

**labels and $ have no value while only the preprocessor runs (-E)** (error)

With `-E` nothing is assembled, so no label has a place.

With `-E`:

```nasm
start: nop
%if $ - start > 5
%endif
```

### NPKASM-EXP-013

**the preprocessor needs this value now, and nothing above defines it** (error)

`%assign` and `%if` are worked out while the source is read, so what they name must stand above them.

```nasm
%assign n later + 1
later equ 5
```

### NPKASM-EXP-014

**ilog2 wants a power of two** (error)

`ilog2e` insists on it. `ilog2f` rounds down, and `ilog2c` up.

```nasm
%use ifunc
dw ilog2e(100)
```

### NPKASM-EXP-015

**this isn't a power of two, so its ilog2 is rounded** (warning `other`)

`ilog2f` rounds down without a warning, and `ilog2c` rounds up.

```nasm
%use ifunc
dw ilog2w(100)
```

## Addresses

### NPKASM-EA-002

**this address can't be written as base + index*scale + value** (error)

An address has at most a base, an index times 1, 2, 4 or 8, and a value; `esp` and `rsp` are never an index. 16-bit ones have `bx` or `bp`, and `si` or `di`.

With `-f elf64`:

```nasm
mov eax, [rax + rbx*3]
```

### NPKASM-EA-003

**base and index must both be 64-bit, or both 32-bit** (error)

There's no such address. Extend the smaller register first, with `movsxd` or `mov`.

With `-f elf64`:

```nasm
mov eax, [rax + ebx]
```

### NPKASM-EA-004

**write [rel symbol] for a RIP-relative address** (error)

`rip` isn't a register to calculate with: the distance is worked out for you.

With `-f elf64`:

```nasm
default rel
mov eax, [rip + value]
value: dd 5
```

### NPKASM-EA-005

**this displacement is cut to fit** (warning `number-overflow`)

An address has at most 32 bits for it, or 16 with 16-bit registers. Values there have a sign.

With `-f elf64`:

```nasm
mov eax, [rbx + 0x123456789]
```

### NPKASM-EA-006

**a number is no RIP-relative address, so this one is absolute** (warning `ea-absolute`)

Only what moves together with the code can be reached by a distance from it.

With `-f elf64`:

```nasm
mov eax, [rel 0x1000]
```

### NPKASM-EA-007

**this size does nothing to an address without registers** (warning `ea-dispsize`)

`byte` and `dword` say how long the value beside a register is.

With `-f elf64 -w+all`:

```nasm
mov eax, [abs byte 5]
```

### NPKASM-EA-008

**this address is absolute, because nothing says otherwise; write `default rel` or `default abs`** (warning `implicit-abs-deprecated`)

64-bit code can reach a symbol by its distance from `rip`, which is shorter and can be loaded anywhere, or by its address. `default rel` at the top of the file is what most programs want.

With `-f elf64`:

```nasm
mov eax, [value]
value: dd 5
```

### NPKASM-EA-009

**an address with registers can't be RIP-relative, and isn't** (warning `other`)

`rel` is ignored. Take the address into a register first: `lea rcx, [rel table]`.

With `-f elf64`:

```nasm
mov eax, [rel rbx + 5]
```

## Structures

### NPKASM-STR-004

**this at goes backwards, or its value is longer than its place** (error)

The `at` lines of an `istruc` come in the order of the `struc`, and each has as much room as there.

```nasm
struc pair
  .a resb 1
  .b resb 1
endstruc
istruc pair
  at .a, db 1, 2, 3
  at .b, db 4
iend
```

## `%proc`

### NPKASM-ABI-001

**the stack is misaligned at this call** (warning `abi-align`)

System V AMD64 requires 16-byte stack alignment before a call. At entry the frame is 8 bytes deep, so an odd number of 64-bit pushes or `sub rsp, 8` makes it right. If the call has a stricter requirement, specify it with `%callalign` before the call.

With `-f elf64`:

```nasm
%proc f
  call g
  ret
%endproc
extern g
```

### NPKASM-ABI-002

**a callee-saved register isn't as it was at entry** (warning `abi-restore`)

rbx, rbp and r12 to r15 belong to the caller. Push them at the beginning and pop them at the end. Also given when `rsp` isn't back where it was.

With `-f elf64`:

```nasm
%proc f
  push rbx
  mov ebx, edi
  pop rax
  ret
%endproc
```

### NPKASM-ABI-003

**the stack's depth isn't known here** (warning `abi-depth`)

Something was added to rsp that isn't a plain number, so nothing can be said about its value here.

With `-f elf64`:

```nasm
%proc f
  push rbp
  mov rbp, rsp
  sub rsp, rax
  call g
  leave
  ret
%endproc
extern g
```

### NPKASM-ABI-004

**the frame's start isn't known, so no unwind record can be right** (error)

An exception or a debugger couldn't find the way back from here. Set up `rbp` as a frame pointer before you change rsp by something that isn't a plain number.

With `-f elf64`:

```nasm
%proc f
  sub rsp, rax
.on: jmp .on
%endproc
```

### NPKASM-ABI-005

**control falls off the end of this %proc** (warning `abi-end`)

The last instruction isn't a `ret`, a `jmp`, or anything else that never goes on. Put a `ud2` behind a call that doesn't come back.

With `-f elf64`:

```nasm
%proc f
  xor eax, eax
%endproc
```

### NPKASM-ABI-006

**this jump has an unknown target** (warning `abi-indirect`)

Put `%jumps_to .a, .b` before an indirect jump so the checker can follow each path. Check the spelling and scope of each label. An external target counts as a tail call.

With `-f elf64`:

```nasm
%proc f
  jmp rax
%endproc
```

### NPKASM-ABI-007

**the saves list and the body disagree** (warning `abi-saves`)

`%proc name saves rbx, r12` says which registers the procedure keeps, and it keeps others.

With `-f elf64`:

```nasm
%proc f saves rbx
  push r12
  mov r12, rdi
  pop r12
  ret
%endproc
```

## Instructions

### NPKASM-ENC-001

**no form of this instruction takes these operands** (error)

The instruction exists, but not with this number of operands, or with operands of these kinds. Memory to memory is the usual case.

With `-f elf64`:

```nasm
mov [rax], [rbx]
```

### NPKASM-ENC-002

**this prefix doesn't go with this instruction** (error)

`rep`, `lock`, `bnd`, `a32` and the like each go with some instructions only.

With `-f elf64`:

```nasm
bnd mov eax, 5
```

### NPKASM-ENC-004

**a high byte register can't be used where a REX byte is needed** (error)

`ah`, `bh`, `ch` and `dh` have the numbers that `spl`, `bpl`, `sil` and `dil` have as soon as an instruction needs a REX prefix, as r8 to r15 and 64-bit operands do.

With `-f elf64`:

```nasm
mov ah, r8b
```

### NPKASM-ENC-005

**the sizes of these operands don't go together** (error)

A size word in front of the address says how much memory is meant: `movzx eax, byte [rax]`.

With `-f elf64`:

```nasm
movzx eax, [rax]
```

### NPKASM-ENC-006

**this instruction or operand doesn't exist in this mode** (error)

Some instructions are gone from 64-bit code, and 64-bit registers are only there. `bits 64` is the default for elf64, `bits 16` for bin.

```nasm
mov rax, 5
```

### NPKASM-ENC-007

**`cpu` says that the processor doesn't have this instruction** (error)

`cpu 286` and the like leave out what came later. `cpu default` takes everything again.

```nasm
cpu 8086
shl ax, 4
```

### NPKASM-ENC-008

**this instruction can't be written with these {decorations} or registers** (error)

Masks (`{k1}`, `{z}`), rounding (`{rn-sae}`), broadcast (`{1to16}`) and registers 16 to 31 each go only with instructions that have a bit for them.

With `-f elf64`:

```nasm
vpxor ymm0{k1}, ymm1, ymm2
```

### NPKASM-ENC-009

**this address needs a size word; the first form there is was taken** (warning `size-guessed`)

`dword [x]` and its like say how much memory is meant.

With `-w+all`:

```nasm
nop [5]
```

### NPKASM-ENC-010

**lock has no use here, and the processor refuses it** (warning `prefix-lock-error`)

Only an instruction that reads memory and writes it again can be locked.

With `-f elf64`:

```nasm
lock mov [rax], ebx
```

### NPKASM-ENC-011

**this isn't the register's size, and is ignored** (warning `regsize`)

A size in front of a register does nothing, and this is another one than its own.

With `-f elf64`:

```nasm
mov word eax, 5
```

### NPKASM-ENC-012

**this size prefix isn't the size of the operands, and wins over them** (warning `prefix-opsize`)

`o16`, `o32` and `o64` go in front of an instruction that has no operand to tell its size.

With `-f elf64`:

```nasm
o16 movsd
```

### NPKASM-ENC-013

**only 0x0D and 0x18 to 0x1F are nop's opcodes** (warning `hint-nop`)

The first operand of `nop ax, di` and its like is an opcode.

With `-f elf64`:

```nasm
nop 5, ax, di
```

### NPKASM-ENC-014

**64-bit code takes no notice of this segment** (warning `prefix-seg`)

Only `fs` and `gs` do something in 64-bit code.

With `-f elf64 -w+all`:

```nasm
mov eax, [es:rbx]
```

### NPKASM-ENC-015

**xchg locks memory by itself, so lock adds nothing** (warning `prefix-lock-xchg`)

It can be left out.

With `-f elf64 -w+all`:

```nasm
lock xchg [rbx], eax
```

### NPKASM-ENC-016

**xacquire and xrelease do nothing here** (warning `prefix-hle`)

They go in front of a locked instruction that writes to memory.

With `-f elf64`:

```nasm
xacquire mov eax, 5
```

### NPKASM-ENC-017

**this prefix does nothing here, so it's left out** (warning `prefix-hint-dropped`)

`bnd` and the branch hints `{pt}` and `{pn}` go with some jumps only.

With `-f elf64`:

```nasm
{pt} jmp $+100
```

### NPKASM-ENC-018

**this prefix makes another instruction of this one** (warning `prefix-invalid`)

0xF2, 0xF3 and 0x66 are a part of many newer opcodes.

With `-f elf64`:

```nasm
rep sfence
```

### NPKASM-ENC-019

**this prefix is written twice** (warning `other`)

Once is enough.

```nasm
cs cs mov ax, [bx]
```

### NPKASM-ENC-020

**processors no longer have this instruction** (warning `obsolete-removed`)

It can be assembled, and does something else today or nothing at all.

```nasm
bits 32
mov tr3, eax
```

### NPKASM-ENC-021

**this processor has the instruction, and later ones don't** (warning `obsolete-valid`)

The `cpu` line names an old processor, and the instruction is one it had.

With `-w+all`:

```nasm
cpu 8086
pop cs
```

### NPKASM-ENC-022

**processors no longer have this instruction, and do nothing for it** (warning `obsolete-nop`)

It does no harm, and nothing else.

With `-f elf64`:

```nasm
pcommit
```

## Layout

### NPKASM-LAY-001

**this branch's target is out of reach** (error)

A jump or call reaches 2^31 bytes at most, and 32767 in 16-bit code. Go through a register, or closer.

```nasm
bits 64
jmp near $ + 0x90000000
```

### NPKASM-LAY-002

**this address is out of reach of a distance in 32 bits** (error)

An address that goes by its distance from `rip` reaches 2^31 bytes at most.

```nasm
bits 64
mov eax, [rel $ + 0x90000000]
```

### NPKASM-LAY-003

**a section or file is longer than 2^31 - 1 bytes** (error)

Distances are kept in 32 bits everywhere.

With `-f elf64`:

```nasm
section .bss
resb 1 << 31
```

### NPKASM-LAY-004

**this short branch's target is out of reach** (error)

`loop`, `jcxz` and `jmp short` reach from 128 bytes back to 127 ahead of the next instruction.

```nasm
jmp short out
times 200 nop
out:
```

### NPKASM-LAY-005

**layout took its long forms at the pass limit** (warning `relax-limit`, off at the start)

The code works and may be longer than it has to be. `--relax-max-passes` sets the limit; without it there is none.

With `-w+all --relax-max-passes=1`:

```nasm
jmp one
times 61 nop
jmp two
times 61 nop
one: jmp three
times 61 nop
two: nop
times 70 nop
three:
```

### NPKASM-LAY-006

**the labels never settle: a count or a test goes by places that it moves itself** (error)

Here `later` is one byte further than itself.

```nasm
resb later - $
nop
later:
```

## Relocations

### NPKASM-REL-001

**npkasm writes no relocation for this** (error)

elf64 has relocations for a symbol's address in 8 to 64 bits, and for its distance from here. It has none for half an address, a multiple of one, or a segment.

With `-f elf64`:

```nasm
mov ax, seg start
start:
```

### NPKASM-REL-002

**the linker has to fill in a place of one byte here** (warning `reloc-abs-byte`, off at the start)

The address isn't known before linking, and will hardly fit.

With `-f elf64 -w+all`:

```nasm
start: db start
```

### NPKASM-REL-003

**the linker has to fill in a place of 2 bytes here** (warning `reloc-abs-word`, off at the start)

The address isn't known before linking, and has to be below 65536.

With `-f elf64 -w+all`:

```nasm
start: dw start
```

### NPKASM-REL-004

**the linker has to fill in a place of 4 bytes here** (warning `reloc-abs-dword`, off at the start)

The address isn't known before linking, and has to be below 4 GiB, which it isn't in a position-independent program.

With `-f elf64 -w+all`:

```nasm
start: dd start
```

### NPKASM-REL-005

**the linker has to fill in a place of 8 bytes here** (warning `reloc-abs-qword`, off at the start)

A position-independent program has to be patched for this when it's loaded.

With `-f elf64 -w+all`:

```nasm
start: dq start
```

### NPKASM-REL-006

**the linker has to fill in a distance of one byte here** (warning `reloc-rel-byte`, off at the start)

The other end isn't in this file, and has to be within 127 bytes.

With `-f elf64 -w+all`:

```nasm
extern other
jmp short other
```

### NPKASM-REL-007

**the linker has to fill in a distance of 2 bytes here** (warning `reloc-rel-word`, off at the start)

The other end isn't in this file, and has to be within 32767 bytes.

With `-f elf64 -w+all`:

```nasm
extern other
dw other - $
```

### NPKASM-REL-008

**the linker has to fill in a distance of 4 bytes here** (warning `reloc-rel-dword`, off at the start)

This is how calls and `[rel ...]` get to other files, so it's nothing to worry about.

With `-f elf64 -w+all`:

```nasm
extern other
call other
```

### NPKASM-REL-009

**the linker has to fill in a distance of 8 bytes here** (warning `reloc-rel-qword`, off at the start)

The other end isn't in this file.

With `-f elf64 -w+all`:

```nasm
extern other
dq other - $
```

### NPKASM-REL-010

**an address has fewer bits than this in this format, so the upper ones are zero** (warning `zext-reloc`)

`elf32` addresses have 32 bits, and where a segment begins has 16 in `obj`. A wider field gets one all the same, and zeros above it.

With `-f elf32`:

```nasm
start: dq start
```

## Output

### NPKASM-OUT-001

**the output file can't be written** (error)

The folder isn't there, the disk is full, or you may not write there.

With `-o nowhere/t.bin`:

```nasm
nop
```

### NPKASM-OUT-002

**the output format has no place for this** (error)

A flat binary has no symbols and no relocations: every address has to be known.

```nasm
extern other
jmp other
```

### NPKASM-OUT-003

**this address doesn't fit its field, and is cut** (warning `number-overflow`)

In a flat binary, an address is `org` plus the distance from the beginning.

```nasm
org 0xfff0
times 32 nop
here: dw here
```

### NPKASM-OUT-004

**too many sections for one object file** (error)

An ELF file has room for 65279, relocations and tables included.

With `-f elf64`:

```nasm
%assign i 0
%rep 65300
  section part%[i]
  %assign i i+1
%endrep
```

### NPKASM-OUT-005

**this section can't be placed** (error)

Sections of a flat binary are placed with `start=`, `vstart=`, `follows=`, `vfollows=` and `align=`. Two can't have the same bytes, or each follow the other.

```nasm
section one follows=two
nop
section two follows=one
nop
```

### NPKASM-OUT-006

**this would overwrite an input file** (error)

Choose a different destination. The source, included files, binary inputs and response files are protected even through symbolic links and hard links.

With `-o t.asm`:

```nasm
nop
```

### NPKASM-OUT-007

**two outputs would use the same file** (error)

Give the assembled file, listing, map, dependencies and messages separate paths. Here the listing would replace the binary.

With `-o out -l ./out`:

```nasm
nop
```
