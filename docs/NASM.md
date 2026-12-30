# npkasm next to NASM

npkasm targets NASM 3.01 for x86 flat binaries and object files. This page describes known differences in the
source language, command line, diagnostics and output. For build instructions and examples, start with the
[README](../README.md).

- [How close it is](#how-close-it-is)
- [What NASM has and npkasm hasn't](#what-nasm-has-and-npkasm-hasnt)
- [NASM writes something wrong](#nasm-writes-something-wrong)
- [npkasm refuses, NASM doesn't](#npkasm-refuses-nasm-doesnt)
- [npkasm accepts, NASM doesn't](#npkasm-accepts-nasm-doesnt)
- [Command line and files](#command-line-and-files)
- [Listings](#listings)
- [Messages and warnings](#messages-and-warnings)
- [What only npkasm has](#what-only-npkasm-has)

## How close it is

The tests compare the files produced by both assemblers and check known differences explicitly. For ELF
comparisons they turn off npkasm's automatic `.note.GNU-stack`. They also account for COFF timestamps and
differences in the text of diagnostics. Debug information has separate checks because the DWARF versions differ.

The real-project suite uses pinned versions of FFmpeg, dav1d, x264, SVT-AV1, libvpx, OpenH264, libjpeg-turbo,
BoringSSL, ISA-L, ISA-L_crypto, Intel IPsec MB, Syslinux, the FreeDOS kernel and MikeOS. It tests selected
sources and output formats. Files both tools reject, such as fragments meant for inclusion, are counted separately.

| Suite | What it compares |
|---|---|
| [tests/nasm](../tests/nasm) | Thousands of small programs, one behaviour each: the preprocessor, data, sections, symbols, addresses, layout |
| [tests/real.py](../tests/real.py) | Objects, listings and warnings from the 14 projects above. `--all` adds slower cases and formats |
| [tests/command_line.py](../tests/command_line.py) | Options, filenames, make dependencies and file handling |
| [tests/diff_nasm.py](../tests/diff_nasm.py) | Random instructions in 16, 32 and 64-bit code, from every row of the instruction table, and random programs |
| [tests/diff_macros.py](../tests/diff_macros.py) | Random programs for the preprocessor: joined words, macros in macros, contexts, strings, calls with too few arguments and loose braces |
| [tests/at17_list.py](../tests/at17_list.py) | Listings, line by line, with each set of `-L` flags |

If you find an unlisted difference, please [report it](https://github.com/shaglama/npkasm/issues) with
the smallest source that reproduces it, both version strings, the command lines and the observed outputs.

To try the small programs in another format, run `python3 tests/nasm/compare.py --as elf32`.

In the tables below, the word in the first column marks the programs in `tests/nasm` that show the difference. To see them:

    python3 tests/nasm/compare.py -v | grep '(rolx)'

The suite fails when a word has no program, when a program uses a word that isn't here, and when the two tools agree on a
program that is marked as a difference.

## What NASM has and npkasm hasn't

- **The output format `ieee`**, for LADsoft's old tools. NASM's own is broken in 3.01: it stops with a panic when the source has no `..start`, crashes on lines like
  `mov ax, seg a`, forgets how big a common symbol is, and leaves out the distance of a short jump to another file. There is nothing there to be compatible with.
- **The output format `dbg`**, a trace of what goes on inside NASM. It shows the numbers of NASM's own tables, which no other program has.

`-F stabs`, `-F cv8` for Windows and `-F borland` for `obj` and `obj2` target NASM's records, apart from the
assembler's name and the cases listed below. The default for ELF and Mach-O with `-g` is DWARF 5.
NASM uses an older version. Use `--debug-macros=body` for NASM-style line numbers inside macros.

## NASM writes something wrong

In these NASM ends without an error, or crashes, and what it writes isn't what the source says or can't be linked. npkasm
does what the source says.

### Instructions

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `rolx` | `rolx eax, ebx, 5` | Turns the rotation to the left into a `rorx` by 26 | `rorx` by 27 |
| `disp8-step` | `vmovw xmm5, [esi+32]` | Counts a one-byte displacement of some EVEX instructions in steps of the wrong size, so the address is another | The step that Intel's manual gives; an address that isn't on a step can't be forced to one byte |
| `high-byte` | `salx r9, ah` | Writes another register for `ah`, `ch`, `dh` or `bh` when the instruction has a REX, VEX or EVEX prefix | An error |
| `half-source` | `vcvtph2udq zmm2, ymm3` | Has the size of a source of halves or quadwords wrong: refuses the right one, takes the wrong one | Intel's operand sizes |
| `vrcpph` | `vrcpph xmm5, xmm6` | Encodes a third register, and the processor refuses the instruction | The encoding without it |
| `vcvtusi2ss` | `vcvtusi2ss xmm27, xmm4, r8, {rd-sae}` | Writes `vcvtusi2sh` | `vcvtusi2ss` |
| `sae-scalar` | `vgetexpsh xmm5, xmm7, {sae}` | Refuses it | Intel has it |
| `register-minus` | `mov eax, ebx-1` | Drops the `-1` and says nothing, though `ebx+1` is an error | An error |
| `short-vcmp` | `vcmpsh k4, xmm2, 293` | Takes the mask register's number for a source that was left out | An error |
| `nf-mul` | `{nf} mul edi, r14d, edi` | Writes a `mulx`, which has another result | The `{nf}` form of `imul` with three operands |
| `ccmp-range` | `ccmpl -1, rdx, r30` | Takes -16 to -1 for the four flags, and the sign spills into the condition: another instruction | An error: the flags are 0 to 15 |
| `dfv-comma` | `ccmpl {dfv=of,} rdx, r30` | Forgets the flags in front of the last comma, and takes a comma with nothing in front | An error |
| `evex-vmovq` | `{evex} vmovq xmm1, [ebx]` | In 32-bit code, or there with `cpu novex`, writes a form that needs 64-bit code | The form that 32-bit code has |
| `writes-nothing` | `enqcmd ebp, zword [ebx+32]` | In 16-bit code, writes no bytes at all, and says nothing | The instruction |
| `enqcmd-size` | `enqcmd edx, [di-129]` | Has the address sizes of `enqcmd`, `enqcmds` and `movdir64b` wrong | The first operand is as wide as the address |
| `amx-16` | `t2rpntlvwz1 tmm4, [127]` | Writes a 16-bit address with a SIB byte, which there isn't | An error |
| `mode-64` | `rcl al, rcx` | Takes 64-bit registers in 16-bit and 32-bit code, and writes what's left of the instruction without them | An error |
| `fwait` | `xrelease fwait` | Takes `fwait` for a prefix, and writes it before the others | The prefix comes first, as written |
| `nop-opcode` | `nop ext-$, ax, di` | Leaves the opcode itself to the linker | An error |
| `o16-rdpid` | `o16 rdpid rax` at `-O0` | Leaves out the `o16` that it writes with `-Ox` | Writes it always |
| `notrack` | `notrack jmp rax` | Takes the word for a label or drops it, and never writes the `3E` byte, so with CET the processor stops the program | Writes it |

### Branches

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `branch-number` | `jmp 1` (elf64) | Writes the distance from the section's start, without a relocation, so it's wrong once linked | A relocation to the address 1 |
| `branch-size` | `bits 16`, `o32 jmp $+70000` | Writes the prefix for the other size, but the distance of the mode's own size, so the next bytes run as code | The distance has the size that the prefix says |
| `o16-branch` | `bits 64`, `ja word $` | Jumps around a 16-bit `jmp`, which 64-bit code doesn't have; Intel and AMD processors read it differently | An error |
| `repne-jcc` | `repne jz $` | Turns the condition around and jumps around a `jmp`, with the prefix on the wrong one of the two | An error; write `bnd jz $` |
| `reach` | `jz short l`, `call l+0x100000000`, too far away | In a flat binary, cuts the distance to what fits, with a warning or without one | An error: the branch would go somewhere else |
| `far-register` | `jmp far rax` | Writes the near `jmp rax`, with a warning | An error |

### Expressions and symbols

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `spaceship` | `dq -5 <=> 5` | 0; its manual says -1 | -1 |
| `wide-scale` | `mov rax, [rbx*0x100000002]` | Looks at the lower 32 bits of the scale only, and writes `rbx*2` | An error |
| `negated-label` | `mov eax, [rbx-x]`, `y equ -x` | Loses the label: writes the number alone | The right value in a flat binary, and a relocation or an error in an object |
| `byte-disp` | `mov rax, [byte rbx+e]` (elf64) | Leaves the relocation out | Writes an `R_X86_64_8` |
| `weak` | `dd $-w`, `w` a weak symbol | Uses this file's `w`, though the linker may choose another | An error where no relocation can say it |
| `common-size` | `common a 5 + 3`, `common a eax` | A size of 5: it stops reading at the space, and doesn't look at the rest. A register is a size too: its number inside NASM | 8, and an error for the register |
| `type-func` | `global f:func` | Leaves the symbol without a type, or gives an error, because only `function` is the word; the manual doesn't say | The same as `global f:function` |
| `type-words` | `global a:foo 5` | Takes any word for a symbol's type, and ignores the rest | An error for a word that means nothing; spaces around the `:` are fine |
| `tls-type` | `mov rax, [rel foo wrt ..gottpoff]` | Doesn't mark `foo` as thread-local, and `ld` refuses the object: "TLS definition mismatches non-TLS reference" | Marks it |
| `wrt-number` | `call 0 wrt ..plt` | Writes no relocation | An error: `wrt` needs a symbol |
| `sym-addend` | `dd foo+2 wrt ..sym` (elf32) | Forgets the 2 | Adds it |
| `wrt-narrow` | `dw foo wrt ..gotpc` | Writes a 32-bit relocation into two bytes or one | An error |
| `two-sections` | `delta equ e-$`, used in another section | Writes the relocation as if `$` were in that other section | An error |
| `nobits-code` | An instruction in `.bss` | Leaves out the bytes, but keeps their relocations, which a linker can't apply | Leaves out both |

### COFF objects

These are in `win64`, `win32` and `coff`, unless a format is named.

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `coff-text` | `main: nop` without a `section` line in front | Says of the symbols in `.text` that another file has them | They're in `.text` |
| `coff-narrow` | `dw foo`, `mov ax, foo` (win64) | Writes a relocation for four bytes over two or one | An error: COFF has none that small |
| `coff-distance` | `dq foo-$` (win64), `db foo-$`, `jmp short foo`, with `foo` elsewhere | Writes no bytes for it, and says nothing | An error |
| `coff-equ` | `b equ foo+5`, then `dd b` or `dd foo`, with `foo` another file's | Asks the linker for a symbol `b`, which nobody has | `foo+5`, and `foo` |
| `cv8-first-line` | `nop` in front of any `section` line (win64), with `-g` | Forgets the line of the first code in `.text`, when nothing has named that section | Has it |
| `cv8-sections` | Code in another section than `.text`, with `-g` | Counts its lines as if they were in `.text` | A table for each section with code |
| `coff-seg` | `mov ax, seg foo` (win64) | Writes the symbol's address, in too many bytes | An error: there are no segments |
| `coff-bss` | `section x bss comdat=2:foo` | Writes the reserved bytes into the file | Leaves them out, as of any `bss` |
| `coff-comdat` | `extern foo` next to `comdat=2:foo` | Has the symbol in the table twice, once as another file's | Once |

### Mach-O objects

These are in `macho64` and `macho32`.

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `macho-pieces` | `subsections_via_symbols`, with code in front of the first global symbol, or a `section` line for the section it's already in | Takes what's behind the last global symbol of a section for what's in front of the first, so nothing tells the linker of a call from one to the other; and puts the symbols behind such a `section` line at the wrong place | A relocation, and the right place |
| `macho-keep` | `no_dead_strip foo` | An error, however it's written. Which one changes from run to run, and a few runs in a thousand take it: it goes by memory it never set | What the manual says: the section with `foo` in it stays |
| `macho-call` | `db 0x0f`, then `call foo` (macho64) | Goes by the bytes in front to tell what's a call, and writes the relocation for data | The one for a call |

### a.out and as86 objects

These are in `aout`, `aoutb` and `as86`, unless a format is named.

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `aout-distance` | `db foo-$`, `jmp short foo`, with `foo` elsewhere; in `as86` also `jmp 5` and `dw 5-$` | Writes no bytes for it, and says nothing | An error |
| `aout-got` | `dd foo wrt ..got`, with `foo` this file's own; `dw foo wrt ..got`, `..gotoff` or `..plt` (aoutb) | Asks for the place of some other symbol, or cuts it to 16 bits | An error |
| `as86-size` | More than 64 KiB in `.text`, or in `.data` and `.bss` | Writes the lower 16 bits of the size | An error |

### OMF objects

These are in `obj` and `obj2`.

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `omf-default` | Code in front of the first `segment` line | Puts it into the first segment that the source names; when there is none, forgets the segment's alignment | It has a segment of its own, `__NASMDEFSEG`, as the manual says |
| `omf-absolute` | `dw seg x`, with `x` in a segment with `absolute=0xB800` | Writes 0 | `0xB800` |
| `borland-untyped` | A label right in front of another one, of an `incbin` or of the segment's end, with `-g` | Its type is whatever was in memory, and can be another in each run | It has none |

### Preprocessor

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `nasm-crashes` | `[pragma foo]`, `%exitrep` outside a `%rep`, `incbin "f",0,-1`, `mov word [rel here+2 wrt ..got], 3`, a parameter `=a/z` | Ends with a segmentation fault or a panic | An error, or what the manual says |
| `nasm-hangs` | `%clear define`, `%aliases off` with an alias defined | Never ends | What the manual says |
| `endless-macro` | `%define a x%+b (a)` | Joining makes it go over the line again, and there's another `a` each time: it stops after some thousands of them, now with an error and now without | An error |
| `quoted-section` | `section '.text'` (elf64) | Makes a section with the quotes in its name, which is no code | The section `.text` |
| `ifdifi` | `%ifdifi a,B`, `%isdifi(a,b)` | Never true, and `%ifndifi` neither | An error: there is no such directive; `%ifnidni` is the one |
| `elif` | `%elif DEBGU`, a name nobody defined; `%elifidn` with nothing behind it | Skips the rest of the `%if`, its `%else` too, without a word | An error |
| `pre-lines` | `__LINE__`, or code, in a macro of a file that `-P` brings in | Has no line numbers for that file: `__LINE__` is 0, and so are the lines in the listing and in debug information | The lines they are on |
| `require-missing` | `%require "nofile"` | Goes on without the file, and says nothing | An error, as for `%include` |
| `said-once` | `x%isidn():`, `db x%strlen(` | Finds what's wrong with a function's call, and forgets it when it goes over the line again, as after a `%+` or a name with a function right behind it | An error |
| `arg-offset` | `%arg a:word` without a `%stacksize` | Counts on from the pass before, so where an argument is depends on how many passes there were: here `[ebp+24]` | `[ebp+8]`, as with `%stacksize flat` |
| `tok-splice` | `%tok('%[x]')`, with `x` a macro | Leaves the `%[x]` as it is, and no instruction can use that | What `x` stands for goes in there |
| `float-state` | `[float down]`, then `__?FLOAT?__` | Still says `near` | Says `down` |

## npkasm refuses, NASM doesn't

What NASM takes here means nothing, or something else than it looks like.

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `vector-size` | `vpaddd ymm1, ymm0, qword ymm2`, `movaps xmm1, dword xmm2` | An error, or the form for storing, though both operands are registers | A warning: the size isn't the register's, and is ignored |
| `half-line` | `[segment]`, `istruc:`, `db %$`, `mov eax, &2[rbx]`, `db 1 ) garbage` | Reads as much of the line as it understands | An error at the first thing that has no meaning |
| `prefix-data` | `rep resb 1` | Writes the prefix, and then reserves the byte | An error. In front of `db` and its like, as in `es db 0`, it's dropped with a warning; NASM drops it without one |
| `macro-count` | `%macro p 2.g` | Takes 2, and the rest for a default | An error: only `.nolist` can stand right behind the count |
| `contract` | `%macro m 1 (x: 1)` | Takes `(x: 1)` for the second argument's default | An error: a name and a colon behind the `(` begin a contract, and this isn't one |
| `open-brace` | `db 5 %{ 3` | Forgets the brace, with a warning, and takes the rest for a remainder: 2 | The same warning, and an error |
| `negative-count` | `resb -1` | Reserves nothing | An error |
| `odd-place` | `section e align=0x8000000000000000`, `comdat=8:foo` | Ignores the alignment, or writes a selection that doesn't exist | An error |
| `global-equ` | `b equ x+5`, `global b`, with `x` another file's symbol | Makes `b` a symbol that yet another file must define, so linking fails | An error |
| `forward-scale` | `mov eax, [ebx+ecx*(b-a)]`, with `a` and `b` below | Takes the scale from a later pass | An error: the value is needed here |
| `forward-align` | `section .text align=a`, with `a` defined below | Takes some other alignment | An error: the value is needed here |
| `dotdot-extern` | `extern ..foo` | Makes a symbol that no other tool can define | An error: names with `..` are the assembler's own |

## npkasm accepts, NASM doesn't

A source that uses one of these doesn't assemble with NASM.

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `first-pass` | `resb e-f` with `e` and `f` below, when their distance is settled | An error in its first pass | The number |
| `clear` | `%clear`, then `struc`, `section .data` | The directives are macros, and are gone too | Directives aren't macros |
| `struc-inside` | `%define %$strucname other` inside a `struc` | `%$strucname` is what `endstruc` goes by | It can be read, but `endstruc` knows the name by itself |
| `rounding-place` | `vcvtsi2sd xmm6, xmm7, {rz-sae}, rax` | Refuses it, though it's the manual's own example: for each instruction `{rz-sae}` and `{sae}` have one place | Takes them anywhere among the operands |
| `mib-sum` | `bndstx [rdi*8+cell+4], bnd2` | Refuses a sum with a label in it behind a scaled register that stands alone, though it takes the label and the number | Writes it |
| `bfloat16` | `dw __bfloat16__(1.5)` | Only `__?bfloat16?__` works, though the manual gives both | Both |
| `wrt-tpoff` | `mov rcx, [e wrt ..tpoff]` | Doesn't know `..tpoff` | An `R_X86_64_TPOFF32`, for thread-local variables of a program |
| `wrt-here` | `mov eax, &foo wrt ..got`, with `foo` local to the file | An error or a panic, or for `..sym` a relocation to the global symbol before it | The relocation, to the local symbol |
| `wrt-distance` | `nop`, `dd foo-$ wrt ..got` | Takes it only where a section begins | Takes it anywhere |
| `weak-directive` | `weak foo`, `[weak foo]` | Has no such directive; it writes `global foo:weak` | The same as `global foo:weak`, or `extern foo:weak` for a symbol that's `extern` |
| `cv8-nofile` | `%line 5 nofile.c` in `win32` or `win64`, with `-g` | An error, because it can't work out the file's digest | A file without one |
| `coff-manual` | `global f:function`, `dd f wrt ..symtab` (win32, win64); `dd f wrt ..imagebase` (win32) | An error, though the first two are in its manual | What the manual says: that `f` is a function, its number in the symbol table, how far it is from the image's start |
| `takes-more` | `a: b: nop`; `%ifdef %1` with nothing for the `%1`; `[zword rbx]` with `-t`; a `notrack` among other prefixes; a prefix without an instruction; `dd __float32__(1)`, without a point; `db -"a"`; a list that ends with another list, `db 2 dup (0, 3 dup (1))`, which its manual allows; `%local` without a context, or without a `%$localsize` in it; `dd x-y` where the distance is settled later; a layout that NASM gives up looking for; `align=0x10` in a COFF file; in `macho64`, the address of a place without a label in front of it, and `subsections_via_symbols` behind the code; `[subsections_via_symbols]` | An error | What it says |

## Command line and files

- **Exit codes.** npkasm returns 1 for source errors, 2 for command-line errors, an unreadable main input or a
  failure writing output, and 3 for an internal failure. See [Running it](MANUAL.md#running-it).
- **`.note.GNU-stack`.** npkasm adds an empty section to ELF objects unless the source supplies one.
  `--no-gnu-stack` disables the automatic section. How a missing section affects the resulting program depends on the linker.
- **After errors** npkasm normally removes stale output. `--keep-all` disables that cleanup.
- **File aliases.** npkasm refuses to write over an input, including an include, binary input or response file
  it has read. This covers symbolic links and hard links to regular files. Two outputs must also be distinct.
- **`-E`** says which lines come from `--before`, `-D` and `-P`; NASM counts them to line 0 of the source. It keeps `align`, `struc` and `%use smartalign`, which NASM
  replaces with what its macros make of them. And it follows `bits`, `default`, `float` and `section`, so that `%if __BITS__ == 64` goes the way it goes without `-E`; in
  NASM `__BITS__` is 0 then. [tests/nasm/printed.py](../tests/nasm/printed.py) checks round trips through `-E`.
- **Include files and `incbin`** are sought in the current directory, then in each `-I` directory. If none of
  these contains the file, npkasm also looks beside the file that asks for it. This applies to
  [dependency scans](MANUAL.md#dependencies) too. `%iffile` and `%isfile` test the path as given.
- **Limits.** `--limit-*` and `%pragma limit` have NASM's names, and `--limit-macro-levels` (10000), `--limit-mmacros` (100000) and
  `--limit-rep` (1000000) its numbers. npkasm adds `--limit-include-depth` (64), `--limit-source-bytes` (1 GiB),
  `--limit-output-bytes` (2³¹−1 bytes) and `--limit-errors` (100). `--limit-macro-tokens` defaults to 268435456.
  `--limit-eval`, `--limit-lines` and `--limit-stalled-passes` do nothing, because npkasm has no such limits. A number that can't be
  read is an error, as in `--limit-rep=zz`. `%rep`s inside each other may come to 16777216 turns together, or to `--limit-rep` if
  that's more; macros of one line can stand 4000 deep in each other's arguments, and those of one line may go over 16777216
  tokens together; a call has at most 4 million tokens as arguments.
- **Sizes.** The output limit applies to each section and to the complete output file including headers,
  debug information and any conversion to Intel Hex or S-records. A section or file of 2 GiB or more is always an error.
- **`[map]`.** The report has NASM's words, columns and numbers. NASM writes without end when `[map symbols]` meets a section
  name of more than 65 characters; npkasm writes the name and goes on.
- **A disk that's full**, or a folder that can't be written to, is an error for every file npkasm writes: the output, the listing, the
  map, and the dependencies. What was half written is removed.
- **The time in a COFF file.** NASM writes when the object was made into its header, unless it's told `--reproducible`; npkasm always writes 0. That
  option also leaves out the source's name, in both.
- **Reproducible files.** With `SOURCE_DATE_EPOCH` set, the date and time macros take their value from it.
- **`-t`** (TASM compatibility) does what NASM's manual says of it: `@@name` is a local label, a size in brackets is the operand's, and
  `if`, `ifdef`, `ifndef`, `elif`, `else`, `endif`, `include`, `arg` and `local` need no `%`.

## Listings

`-l` gives NASM's columns and NASM's lines, and `-Ld`, `-Le`, `-Lf`, `-Lm` and `-Ls` add what they add there. These differ:

- In npkasm directives like `section` and `struc` aren't macros. So `-Lm` and `-Le` show no expansion for them, and `-Ls` doesn't
  list their macros, nor the ones a `%use` package brings.
- With errors in the source there's a listing too, with each error below its line. NASM writes one only when the errors come up in its
  last pass; with `-Lp` it writes one in every pass, and npkasm needs no such option.
- `-Lb` has nothing to show, because what a `%use` package brings is built in. `-Lw` tells NASM to write each line out at once; npkasm
  writes the whole listing at the end.
- Data in a NOBITS section shows no bytes, because none are written.

## Messages and warnings

- The text of the messages is npkasm's own. Each has a code such as `NPKASM-ENC-001`, and a column.
- Warnings have NASM's class names, and `-w`, `-W` and `[warning]` work with them as in NASM. These are npkasm's own:
  `size-guessed`, `hint-nop` and `incbin-range`, the `abi-` classes for `%proc`, and four that are off until they're asked for:
  `pp-context-open` and `struc-open` for a `%push`, `struc` or `istruc` that never ends, `orphan-local` for a `.local` label before
  any other, and `relax-limit`. [DIAGNOSTICS.md](DIAGNOSTICS.md) lists every class and every message.
- A `%{` without its `}` is of the class `pp-open-braces`, as NASM's manual says; NASM says `pp-open-brackets`, the class of `%[`.
- npkasm warns where NASM is silent: when a `section` line of a COFF file has a word that means nothing there, when a 64-bit displacement is cut, when an address doesn't fit where a flat binary holds it,
  when a comparison of two numbers 2^63 or more apart gives the wrong sign, and when something at a line's end is ignored.
  It warns in an `%elif`'s condition as in an `%if`'s, where NASM says nothing.
- NASM's classes `directive-garbage-eol`, `forward`, `label-redef-late`, `phase`, `pragma-empty`, `pragma-na`,
  `prefix-badmode-o64` and `prefix-bnd` can be named, but npkasm gives no such warning: what they are about is an error, or
  can't happen.

## What only npkasm has

`%proc`, `%let`, `%scope`, `%for`, typed macro parameters, contracts, and call-frame information written from a `%proc`. A source that uses
these isn't one for NASM. [MACROS.md](MACROS.md) describes them.
