# npkasm next to NASM

npkasm aims to be a drop-in replacement for NASM 3.01 for x86 code in ELF64 objects and flat binaries: the same source, the
same command line, and the same file, byte for byte. This page lists where the two part, and why.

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

The rule is that npkasm does what NASM does. A difference stays only when NASM's way gives a program that doesn't do what
its source says, when NASM crashes, or when npkasm can take more than NASM without changing what NASM takes.

Three suites compare the two tools with each other, and all of them look at the whole output file and at the warnings:

| Suite | What it compares |
|---|---|
| [tests/nasm](../tests/nasm) | Thousands of small programs, one behaviour each: the preprocessor, data, sections, symbols, addresses, layout |
| [tests/diff_nasm.py](../tests/diff_nasm.py) | Random instructions in 16, 32 and 64-bit code, from every row of the instruction table, and random programs |
| [tests/at17_list.py](../tests/at17_list.py) | Listings, line by line, with each set of `-L` flags |

In the tables below, the word in the first column marks the programs in `tests/nasm` that show the difference. To see them:

    python3 tests/nasm/compare.py -v | grep '(rolx)'

The suite fails when a word has no program, when a program uses a word that isn't here, and when the two tools agree on a
program that is marked as a difference. So these tables can't go stale.

## What NASM has and npkasm hasn't

- **Output formats other than `elf64` and `bin`.** There is no `elf32`, `elfx32`, `win32`, `win64`, `coff`, `macho32`,
  `macho64`, `obj`, `as86`, `ith`, `srec` or `dbg`. 16-bit and 32-bit code can be assembled into both formats there are.
- **STABS** debug information (`-F stabs`). `-F dwarf` writes DWARF 5; NASM writes DWARF 2 to 5 depending on its version.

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
| `short-vcmp` | `vcmpsh k4, xmm2, 293` | Takes the mask register's number for a source that was left out | An error |
| `nf-mul` | `{nf} mul edi, r14d, edi` | Writes a `mulx`, which has another result | The `{nf}` form of `imul` with three operands |
| `evex-vmovq` | `{evex} vmovq xmm1, [ebx]` | In 32-bit code, writes a form that needs 64-bit code | The form that 32-bit code has |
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
| `reach` | `jz short l`, too far away | In a flat binary, cuts the distance to what fits, with a warning or without one | An error: the branch would go somewhere else |
| `far-register` | `jmp far rax` | Writes the near `jmp rax`, with a warning | An error |

### Expressions and symbols

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `spaceship` | `dq -5 <=> 5` | 0; its manual says -1 | -1 |
| `negated-label` | `mov eax, [rbx-x]`, `y equ -x` | Loses the label: writes the number alone | The right value in a flat binary, and a relocation or an error in an object |
| `byte-disp` | `mov rax, [byte rbx+e]` (elf64) | Leaves the relocation out | Writes an `R_X86_64_8` |
| `weak` | `dd $-w`, `w` a weak symbol | Uses this file's `w`, though the linker may choose another | An error where no relocation can say it |
| `common-size` | `common a 5 + 3` | A size of 5: it stops reading at the space, and doesn't look at the rest | 8 |
| `type-words` | `global a:foo 5` | Takes any word for a symbol's type, and ignores the rest | An error for a word that means nothing; spaces around the `:` are fine |
| `tls-type` | `mov rax, [rel foo wrt ..gottpoff]` | Doesn't mark `foo` as thread-local, and `ld` refuses the object: "TLS definition mismatches non-TLS reference" | Marks it |
| `wrt-number` | `call 0 wrt ..plt` | Writes no relocation | An error: `wrt` needs a symbol |
| `wrt-narrow` | `dw foo wrt ..gotpc` | Writes a 32-bit relocation into two bytes or one | An error |
| `two-sections` | `delta equ e-$`, used in another section | Writes the relocation as if `$` were in that other section | An error |
| `local-first` | `global .b` before any label, then `a:` and `.b:` | Exports nothing and says nothing: the `.b` that comes later is `a.b` | Says so |
| `nobits-code` | An instruction in `.bss` | Leaves out the bytes, but keeps their relocations, which a linker can't apply | Leaves out both |

### Preprocessor

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `nasm-crashes` | `[pragma foo]`, `%exitrep` outside a `%rep`, `incbin "f",0,-1`, `mov word [rel here+2 wrt ..got], 3`, a parameter `=a/z` | Ends with a segmentation fault or a panic | An error, or what the manual says |
| `nasm-hangs` | `%clear define`, `%aliases off` with an alias defined | Never ends | What the manual says |
| `ifdifi` | `%ifdifi a,B`, `%isdifi(a,b)` | Never true, and `%ifndifi` neither | An error: there is no such directive; `%ifnidni` is the one |
| `elif` | `%elifidn` with nothing behind it | Skips the rest of the `%if` without a word | An error |
| `idn-spaces` | `%ifidn a , a` | False: a space before the comma counts | True: spaces around the parts don't count, as elsewhere |
| `float-state` | `[float down]`, then `__?FLOAT?__` | Still says `near` | Says `down` |

## npkasm refuses, NASM doesn't

What NASM takes here means nothing, or something else than it looks like.

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `half-line` | `[segment]`, `istruc:`, `db %$`, `mov eax, &2[rbx]`, `db 1 ) garbage` | Reads as much of the line as it understands | An error at the first thing that has no meaning |
| `open-brace` | `db %{` | Ignores the line, with a warning | The same warning, and an error, because nothing is left after `db` |
| `negative-count` | `resb -1` | Reserves nothing | An error |
| `odd-place` | `section e align=0x8000000000000000` | Ignores the alignment | An error |
| `forward-align` | `section .text align=a`, with `a` defined below | Takes some other alignment | An error: the value is needed here |
| `struc-in-struc` | `struc` inside a `struc`, `%pop` inside one | Loses the outer one | An error at the inner one |
| `dotdot-extern` | `extern ..foo` | Makes a symbol that no other tool can define | An error: names with `..` are the assembler's own |

## npkasm accepts, NASM doesn't

A source that uses one of these doesn't assemble with NASM.

| Word | Source | NASM 3.01 | npkasm |
|---|---|---|---|
| `first-pass` | `resb e-f` with `e` and `f` below, when their distance is settled | An error in its first pass | The number |
| `clear` | `%clear`, then `struc`, `section .data` | The directives are macros, and are gone too | Directives aren't macros |
| `bfloat16` | `dw __bfloat16__(1.5)` | Only `__?bfloat16?__` works, though the manual gives both | Both |
| `wrt-tpoff` | `mov rcx, [e wrt ..tpoff]` | Doesn't know `..tpoff` | An `R_X86_64_TPOFF32`, for thread-local variables of a program |
| `wrt-here` | `mov eax, &foo wrt ..got`, with `foo` local to the file | An error or a panic | The relocation, to the local symbol |
| `takes-more` | `a: b: nop`; a `notrack` among other prefixes; a prefix without an instruction; `dd x-y` where the distance is settled later | An error | What it says |

## Command line and files

- **Exit code.** NASM ends with 1 for every failure. npkasm ends with 1 when the source has errors, 2 when the command line is
  wrong or a file can't be read or written, and 3 for a defect in npkasm itself.
- **`.note.GNU-stack`.** npkasm adds this empty section to an ELF object. Without it a linker makes the program's stack
  executable, or warns. `--no-gnu-stack` leaves it out, and then the file is NASM's, byte for byte. An object that
  has the section already is left as it is.
- **No output after errors.** NASM can leave a listing behind, or an old object. npkasm writes the files only when all went well.
- **Include files** are looked for as NASM does it: from the current folder, then in each `-I` folder. If the file is in none of
  them, npkasm also looks next to the file that asks for it.
- **Limits.** `--limit-*` has the same names. `--limit-include-depth` is 64 unless set, and `--limit-macro-levels` 256; NASM has no
  limit on the first and 10000 for the second. A number that can't be read is an error, as in `--limit-rep=zz`.
- **Sizes.** A section or a file of 2 GiB or more is an error.
- **Reproducible files.** With `SOURCE_DATE_EPOCH` set, the date and time macros take their value from it.
- **`-t`** (TASM compatibility) does what NASM's does for the size words in brackets and the directives; other TASM ideas are errors.

## Listings

`-l` gives NASM's columns and NASM's lines, and `-Ld`, `-Le`, `-Lf`, `-Lm` and `-Ls` add what they add there. These differ:

- In npkasm directives like `section` and `struc` aren't macros. So `-Lm` and `-Le` show no expansion for them, and `-Ls` doesn't
  list their macros, nor the ones a `%use` package brings.
- `-Lb`, `-Lp` and `-Lw` are accepted, and do nothing.
- Data in a NOBITS section shows no bytes, because none are written.

## Messages and warnings

- The text of the messages is npkasm's own. Each has a code such as `NPKASM-ENC-001`, and a column.
- Warnings have NASM's class names, and `-w`, `-W` and `[warning]` work with them as in NASM. These are npkasm's own:
  `size-guessed`, `hint-nop` and `incbin-range`.
- npkasm warns where NASM is silent: when a 64-bit displacement is cut, when an address doesn't fit where a flat binary holds it,
  when a comparison of two numbers 2^63 or more apart gives the wrong sign, and when something at a line's end is ignored.
- NASM's classes `forward`, `phase`, `unknown-warning`, `float-toolong`, `label-redef`, `label-redef-late`, `prefix-bnd`,
  `prefix-badmode-o64`, `pragma-*`, `reloc-abs-*`, `reloc-rel-*`, `section-alignment-rounded` and `zext-reloc` can be named, but npkasm
  gives no such warning.

## What only npkasm has

`%proc`, `%let`, `%scope`, `%for`, typed macro parameters, contracts, and call-frame information written from a `%proc`. A source that uses
these isn't one for NASM. [MACROS.md](MACROS.md) describes them.
