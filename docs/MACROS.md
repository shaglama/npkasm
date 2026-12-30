# The clear guide to npkasm's macros

npkasm has NASM's macro language, down to its corner cases, and [chapter 5 of NASM's manual](https://www.nasm.us/doc/nasm05.html) is the
reference for both. This guide is about the part that a reference leaves out: when things happen, in what order, and why a macro does
something else than it seems to say. Then it shows what npkasm adds, and ends with twelve recipes.

- [Two times](#two-times)
- [Macros of one line](#macros-of-one-line)
- [Joining](#joining)
- [Macros of many lines](#macros-of-many-lines)
- [Conditions](#conditions)
- [Loops](#loops)
- [Contexts](#contexts)
- [Functions and strings](#functions-and-strings)
- [Files and packages](#files-and-packages)
- [What the assembler tells a macro](#what-the-assembler-tells-a-macro)
- [Finding out what a macro does](#finding-out-what-a-macro-does)
- [Traps](#traps)
- [Parameters with types](#parameters-with-types) *(npkasm)*
- [`%scope`, `%let` and `%for`](#scope-let-and-for) *(npkasm)*
- [`%proc`](#proc) *(npkasm)*
- [The cookbook](#the-cookbook)

*(npkasm)* marks what NASM doesn't have. The rest assembles to the same bytes with both.

## Two times

The preprocessor works on **words**. It reads a line, replaces the macros in it, and hands on what comes of it. The assembler works on
**addresses and bytes**, and gets to see only what the preprocessor has left. So `%assign` counts while the source is read, and `equ`
and `times` belong to the assembler.

This is what happens to a line:

1. A `\` at its end joins the next line to it, and its comment goes.
2. In the body of a `%macro` that's being expanded, the parameters are filled in: `%1`, `%0`, `%%name`.
3. In a branch of an `%if` that isn't taken, it's dropped, whatever is in it.
4. A line that begins with a `%directive` is carried out. Each directive decides for itself whether macros in it are replaced first: `%define` keeps
   them as they are, `%ifdef` looks at the name, `%assign`, `%xdefine`, `%if` and `%rep` replace them.
5. In any other line, the macros of one line are replaced.
6. If it begins with the name of a macro of many lines, perhaps behind a label, the lines of its body take its place, and each of them begins at 1.
7. What's left goes to the assembler.

The preprocessor knows the labels that stand further up, and how far they are from each other, but no address:

```nasm bin
table:  db 1, 2, 3
%if $ - table > 2                       ; a distance is a number
        db 4
%endif
```

`%if table > 5` is an error, because nobody knows yet where `table` will be, and so is a name that comes further down.

## Macros of one line

| | When its text is worked out | |
|---|---|---|
| `%define name text` | Each time it's used | For names, formulas, and whatever depends on something that changes |
| `%xdefine name text` | Where it's defined | To hold on to what something is now |
| `%assign name expression` | Where it's defined, to a number | For counting |
| `%defstr name text` | Where it's defined, to a string | `%defstr s a b` is `'a b'` |
| `%deftok name 'text'` | Where it's defined, to words | The way back |
| `%defalias name other` | Each time it's used | Another name for a macro; what's done to one is done to the other |

`%undef name` forgets one. `%idefine`, `%ixdefine` and so on make names for which case doesn't matter.

```nasm bin
%assign i 0
%define  later  i
%xdefine now    i
%assign i 1
        db later, now                   ; 1, 0
```

A macro can have parameters. Macros with the same name and another number of parameters live side by side, but not with one that has none:

```nasm bin
%define at(row, column) (row)*80 + (column)
%define at(row)         at(row, 0)
        dw at(1, 2), at(3)              ; 82, 240
```

**Put parentheses around parameters and results.** What's replaced are words: without the ones above, `at(1+1, 0)` would be `1+1*80`.

While a macro is being replaced, its own name means nothing, so `%define mov mov` does no harm. Any other macro in its text is replaced, also one that
was defined later.

What stands in front of a parameter in the definition says how the argument comes in:

| | |
|---|---|
| `%define f(=x)` | Worked out to a number, once |
| `%define f(&x)` | Made a string, after its macros have been replaced |
| `%define f(&&x)` | The same, but what is a string already stays as it is |
| `%define f(x, y+)` | `y` takes all the arguments that are left, with their commas |
| `%define f(!x)` | Keeps the spaces and braces around it |

A `/` behind a parameter with `=` says how to write the number: with `%define f(=n/x) n`, `f(255)` is `0xff`. The letters are those of a number's
prefix, such as `b`, `q`, `d` and `x`, and `u` or `s` for whether it has a sign.

Braces hold an argument with a comma in it together: `f({a, b}, c)` has two arguments. In a macro's text, `%,` is a comma that's only there when something
stands behind it.

## Joining

Two words that end up next to each other stay two words, but there are ways to make one of them:

```nasm bin
%assign n 3
%define reg(x) r %+ x                   ; %+ joins its neighbours
        bits 64
        mov reg(8), 1                   ; r8
        vaddps ymm%[n], ymm0, ymm1      ; %[ ] is replaced on the spot, wherever it stands
%macro bump 1
count_%1:                               ; a parameter joins what it touches
        inc dword [rel %{1}_total]      ; and { } say where its name ends
%endmacro
        bump hits
hits_total: dd 0
```

`%+` works after the macros next to it have been replaced: with `%define a x` and `%define b y`, `a %+ b` is `xy`, and if there's a macro
called `xy`, it's replaced too. `%[ ]` works where nothing else is replaced, as in the text of a `%define`, and there it's worked out
at the definition:

```nasm bin
%assign i 0
%define  name1  slot_%+i                ; later: slot_ and whatever i is then
%define  name2  slot_%[i]               ; at once: slot_0
%assign i 1
slot_0: db 0
slot_1: db 1
        dw name1 - slot_0, name2 - slot_0       ; 1, 0
```

## Macros of many lines

```nasm bin
        bits 64
%macro  clear 1-*                       ; one argument, or any number of them
  %rep %0                               ; %0 is how many there are
        xor %1, %1
    %rotate 1                           ; the second one becomes %1, and so on
  %endrep
%endmacro
        clear eax, ecx, edx
```

What can stand behind the name:

| | |
|---|---|
| `%macro m 2` | Two arguments |
| `%macro m 1-3 rax, 8` | One to three. `rax` is the second when there's none, `8` the third |
| `%macro m 1-*` | One or more |
| `%macro m 2+` | The second one takes the rest of the line, commas and all |
| `%macro m 0.nolist` | Its lines aren't shown in listings |

`%imacro` makes a name for which case doesn't matter. One name can have several macros, for different numbers of arguments, and it can be an instruction's: `push` with two arguments can be a
macro, and `push rax` goes on being the instruction. `%unmacro m 2` forgets one of them.

In the body:

| | |
|---|---|
| `%1`, `%2`, `%{10}` | An argument |
| `%{2:4}`, `%{2:-1}`, `%{-1:1}` | Several, with commas between them; -1 is the last one, and they can run backwards |
| `%0` | How many there are, defaults included |
| `%00` | The label in front of the call. A macro that uses it has to place the label itself |
| `%%name` | A name that's new in each call |
| `%+1`, `%-1` | The first argument as a condition (`e`, `nz`, `ae`), and the opposite one |
| `%?`, `%??` | The macro's name, as it was written in the call and as it was defined. `%?_end` is the name with `_end` behind it |
| `%rotate n` | Moves the arguments on by n; a negative n moves them back |
| `%exitmacro` | Leaves the macro |

```nasm bin
        bits 64
%macro  skip_if 1
        j%+1 %%over                     ; %%over is another label each time
        int3
  %%over:
%endmacro
        skip_if e
        skip_if ne

%macro  string 1+                       ; "a", 10 is one argument here
  %00:  db %%end - %%text
  %%text: db %1
  %%end:
%endmacro
hello:  string "hello", 10
```

Arguments are separated by commas. Spaces around them go, and braces hold one with a comma together, as in `m {a, b}, c`.

## Conditions

`%if` ... `%elif` ... `%else` ... `%endif`. Each of these has a form with `n` for *not* (`%ifndef`), and one for `%elif` (`%elifdef`):

| | True when |
|---|---|
| `%if expression` | It isn't zero |
| `%ifdef name` | There's a macro of one line of that name |
| `%ifmacro name 2` | There's one of many lines, for two arguments |
| `%ifidn a, b` | Both are the same words, once macros are replaced; `%ifidni` for any case |
| `%ifempty text` | Nothing is there |
| `%ifid`, `%ifnum`, `%ifstr` | It begins with a name, a number, a string |
| `%iftoken text` | It's a single word |
| `%ifctx name` | The top [context](#contexts) has that name |
| `%ifenv name` | The environment has that variable; `%!name` is what's in it |
| `%iffile "name"` | There's such a file to include |
| `%ifdirective name` | The assembler has such a directive |
| `%ifusable name`, `%ifusing name` | A [package](#files-and-packages) is there, or is in use |

All of them exist as functions too: `%isdef(name)` is 1 or 0, and `%cond(%isnum(x), a, b)` takes one of two texts.

## Loops

`%rep n` ... `%endrep` repeats lines, and `%exitrep` leaves the loop. The count is taken once, at the start:

```nasm bin
%assign i 1
%rep 100
  %if i > 200
    %exitrep
  %endif
        dw i
  %assign i i*3
%endrep                                 ; 1, 3, 9, 27, 81
```

A loop doesn't count by itself: `%assign` does. npkasm also has [`%for`](#scope-let-and-for), which goes through a list.

## Contexts

Macros that belong together, such as the beginning and the end of a block, need names that they share and nobody else has. `%push` opens a
context, `%pop` closes it, and `%$name` is a label or a macro that belongs to it:

```nasm bin
        bits 64
%macro  if_ 1
  %push if_
        j%-1 %$else                     ; to the else, when the condition isn't true
%endmacro
%macro  else_ 0
  %ifnctx if_
    %error "else_ without if_"
  %endif
        jmp %$end
  %$else:
  %define %$has_else
%endmacro
%macro  endif_ 0
  %ifndef %$has_else
    %$else:
  %endif
  %$end:
  %pop if_
%endmacro

        test eax, eax
        if_ z
          mov ecx, 1
          test edx, edx
          if_ s
            neg edx
          endif_
        else_
          mov ecx, 2
        endif_
```

`%$$name` is the one in the context around it, and `%repl name` renames the context.

A label `%$name` means what it says only as long as its context is the top one. Passed to a macro that opens a context, it becomes that one's label. So such a macro
should take hold of its argument first: `%%target equ %1`, then `%push`. `struc` and `istruc` open a context too.

## Functions and strings

Functions stand in the middle of a line, and can stand in each other:

| | |
|---|---|
| `%eval(e)`, `%hex(e)`, `%num(e, digits, base)`, `%abs(e)` | A number as decimal, hexadecimal, or how you like |
| `%cond(e, a, b)`, `%sel(n, a, b, c)`, `%selbits(a, b, c)` | One of several texts: by a condition, by a number, by `bits` |
| `%count(a, b, c)`, `%find(x, a, b)`, `%findi` | How many; which one is x, or 0 |
| `%map(macro, a, b, c)` | A macro of one line, for each argument |
| `%str(text)`, `%tok('text')` | Words to a string, and back |
| `%strlen(s)`, `%strcat(s, t)`, `%substr(s, from, count)` | Strings; the first character is number 1 |
| `%chr(n)`, `%ord(s, n)`, `%hs2b('90 cc')`, `%b2hs(s, ':')` | Characters and numbers; hexadecimal digits to bytes, and back |
| `%is...(...)` | The [conditions](#conditions) |
| `%pathsearch("f")`, `%realpath("f")`, `%depend("f")` | Files |

```nasm bin
%define square(x) ((x)*(x))
        db %map(square, 1, 2, 3)        ; 1, 4, 9
%substr rest 'assembler' 3,-1           ; from the third to the last
        db rest, %strlen(rest)
%strcat path 'src/', 'main', '.c'
        db path
```

`%strlen`, `%substr` and `%strcat` are also directives that define a macro, as above. A string in `` `backquotes` `` has its escapes replaced first.

## Files and packages

`%include "file"` reads another file in its place, from the current folder or one named with `-I`. To let it be included twice without harm, put it between
`%ifndef file_inc`, `%define file_inc` and `%endif`.

`%use name` reads a package that comes with the assembler:

| | |
|---|---|
| `altreg` | Other names for registers: `r0` to `r7`, `r0h`, `al` as `r0l` |
| `smartalign` | `align` with long `nop`s, and `alignmode` |
| `fp` | `float32(1.5)` and so on, `Inf`, `NaN` |
| `ifunc` | `ilog2e(x)` and its kin: logarithms for `align` and shifts |
| `masm` | `proc`, `endp`, `ptr`, `segment` behind its name, and more for sources from MASM |
| `vtern` | `A`, `B` and `C` for the number of `vpternlogd`: `B & (A | ~C)` |

## What the assembler tells a macro

| | |
|---|---|
| `__?LINE?__`, `__?FILE?__` | Where we are |
| `__?BITS?__`, `__?PTR?__` | 16, 32 or 64, and the size word of an address: `word`, `dword` or `qword` |
| `__?OUTPUT_FORMAT?__`, `__?DEBUG_FORMAT?__` | `elf64` or `bin`, `dwarf` or `null` |
| `__?DEFAULT?__` | What `default` says now |
| `__?DATE?__`, `__?TIME?__`, `__?UTC_DATE?__`, `__?POSIX_TIME?__` ... | When the assembler was started |
| `__?SECT?__` | The section directive we're under, to go back to it |
| `__?NASM_VERSION_ID?__`, `__?NASM_MAJOR?__` ... | 3.01, the version whose language this is |

`%line n file` changes what `__?LINE?__` and the messages say, for sources that a program writes. `%clear` forgets macros, `%aliases off` ignores those of `%defalias`, and
`%pragma limit rep 5000` and the like set [limits](MANUAL.md#limits). `%require "file"` is an `%include` that does nothing the second time.

## Finding out what a macro does

`npkasm -E` prints the source as the assembler gets it. `--trace-macro=name` shows each call:

    [trace push2 @ t.asm:7:1] %0 = 2, args = (1: rax, 2: 3)
      emits `push rax`
      emits `push 3 + two`
    [end trace push2]

An error inside a macro names the line in the body, and then each call that led there. `%error`, `%warning` and `%note` are yours to use in the same way, and `%fatal` stops
at once.

## Traps

- **`%define` where `%assign` or `%xdefine` was meant.** `%define n n+1` doesn't count: it says `n+1`, with an `n` that means nothing.
- **A missing argument isn't an empty one.** `m` has no argument, and `m {}` has one that's empty. The empty one after a last comma, as in `m a,`, is dropped with a warning.
- **Braces keep a comma only when they're around a whole argument.** `m k{1,2}` has two: the second is `2}`, and the first reads on until its braces are even, `k{1,2}`. Write `m {k{1,2}}`.
- **The wrong number of arguments** makes a call something else: a label, or an instruction. There's a warning (`pp-macro-params-multi`).
- **A macro of one line without its parentheses isn't a call**, and stays as it is. So does one with another number of arguments, with a warning.
- **`%1` twice is evaluated twice.** `%macro m 1` with `mov eax, %1` and `add ebx, %1` reads memory twice for `m [rcx]`.
- **A space in front of the comma counts** in `%ifidn`: `%ifidn a ,a` is false. How many there are between two words makes no difference.
- **`%if x` with a macro that's empty** is an error, and `%if` with a name nobody defined too. Ask `%ifdef` or `%ifempty` first.
- **A number behind a parameter**: `%10` is the tenth argument. The first one and a zero is `%{1}0`.
- **`%` as an operator** wants spaces around it: `a % 3`. `%3` is a parameter.
- **A label in a macro that's used twice** is defined twice. Write `%%name`, and not `.name`: that one would also end the reach of the caller's.
- **A label `%$name` in an argument** belongs to the [context](#contexts) that's open when it's used, not to the one where it was written.
- **Words that nobody replaced** end up as labels: a call of a macro that was never defined, alone on its line, is one. The warning is `label-orphan`.

## Parameters with types

*(npkasm)* Behind the number of arguments, a `%macro` can say what each has to be. A call with something else is an error at the call, rather than somewhere in the body:

```nasm bin npkasm
        bits 64
%macro mov_imm 2 (dst: Reg64, val: Imm)
  %if (%2) >= 0 && (%2) <= 0xFFFFFFFF
        mov %1, %2
  %else
        mov %1, strict qword %2
  %endif
%endmacro
        mov_imm rax, 5
```

`mov_imm eax, 5` would give:

    t.asm:9:17: error: this argument doesn't match the macro's contract: macro mov_imm parameter 1 (`dst`) expects Reg64, but got 32-bit register `eax` [NPKASM-MAC-021]

The kinds are `Reg8`, `Reg16`, `Reg32`, `Reg64`, `Xmm`, `Ymm`, `Mem`, `Imm`, `Label`, `Ident`, `Str`, `Expr` and `Any`, and `Reg64|Mem` takes either. The names are for the
reader: in the body it's still `%1` and `%2`.

## `%scope`, `%let` and `%for`

*(npkasm)* `%let name = value` defines a macro that's gone at the `%endscope`, where whatever it hid comes back. The value is worked out at once.

`%for` goes through a list, with macros replaced, so that a range of arguments can be one:

```nasm bin npkasm
        bits 64
%macro save 1-*
  %for r in (%{1:-1})
        push r
  %endfor
%endmacro
        save rbx, r12, r13

%scope
  %let size = 4 * 8
        sub rsp, size
%endscope
```

## `%proc`

*(npkasm)* A function between `%proc` and `%endproc` is followed along all its branches while it's assembled:

```nasm npkasm
        extern mix
%proc hash_buf saves rbx, r12
        push rbx
        push r12
        sub  rsp, 8
        call mix
        add  rsp, 8
        pop  r12
        pop  rbx
        ret
%endproc
```

It makes `hash_buf` a global symbol with a function's type and size, and checks that

- the stack is at a multiple of 16 bytes at each `call` ([ABI-001](DIAGNOSTICS.md#npkasm-abi-001)); `%callalign n` in front of a call says another number,
- `rbx`, `rbp` and `r12` to `r15` are what they were at each `ret` or jump to another function ([ABI-002](DIAGNOSTICS.md#npkasm-abi-002)),
- the stack is as deep at a label whichever way one gets there, and empty at the end.

`saves` lists the registers that the function puts on the stack. After a jump through a register or a table, `%jumps_to a, b` says where it can go. What goes wrong is a warning; `--abi-check=error`
makes it an error, and `--abi-check=off` stops the checking.

For each `%proc` there's also unwind information in `.eh_frame`, for each of its instructions: a debugger can walk up the stack from anywhere, and a C++ exception can pass through.
`%proc name nounwind` or `--no-eh-frame` leaves it out.

`%proc` follows `push`, `pop`, `call`, `ret`, `leave`, and what adds to `rsp` or `rbp`. It doesn't know what else is in a register, or whether memory below `rsp` is in use.

## The cookbook

Twelve sources in [tests/macros](../tests/macros), each of which is assembled, linked and run by `python3 tests/at08_cookbook.py`:

| | | |
|---:|---|---|
| 1 | [`save_regs`, `restore_regs`](../tests/macros/cookbook_01.asm) | Push a list of registers and pop it backwards: `%for`, `%{1:-1}`, `%rotate -1` |
| 2 | [`mov_imm`](../tests/macros/cookbook_02.asm) | The shortest way to load a number, with a parameter's type |
| 3 | [`linux_sys`](../tests/macros/cookbook_03.asm) | A system call that checks which registers it would overwrite |
| 4 | [`hash_buf`](../tests/macros/cookbook_04.asm) | `%proc`, with its unwind information |
| 5 | [`lstr`](../tests/macros/cookbook_05.asm) | Strings with their length in front: `%00`, `%strlen` |
| 6 | [`if_cc`, `else_cc`, `endif_cc`](../tests/macros/cookbook_06.asm) | Blocks with contexts and `j%-1` |
| 7 | [`while_cc`](../tests/macros/cookbook_07.asm) | Loops with their test at the end |
| 8 | [A CRC-32 table](../tests/macros/cookbook_08.asm) | Computed with `%rep` and `%assign` |
| 9 | [Records](../tests/macros/cookbook_09.asm) | `struc` and `istruc` |
| 10 | [`jump_table`](../tests/macros/cookbook_10.asm) | A switch without relocations |
| 11 | [An aligned buffer](../tests/macros/cookbook_11.asm) | `alignb` and `resb` in `.bss` |
| 12 | [A sum with AVX2](../tests/macros/cookbook_12.asm) | An unrolled loop: `%for`, `ymm%[lane]` |
