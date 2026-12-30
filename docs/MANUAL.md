# The npkasm manual

npkasm assembles 16-, 32- and 64-bit x86 code into flat binaries and object files for Linux, Windows, macOS, DOS and other systems.
Start with the [build and run examples](../README.md#build-and-run) or use this page as a reference. The assembler targets
[NASM 3.01](https://www.nasm.us/doc/). [NASM.md](NASM.md) describes differences in syntax, options and output.

- [Running it](#running-it)
- [Options](#options)
- [Dependencies](#dependencies)
- [Output formats](#output-formats)
- [A line of source](#a-line-of-source)
- [Numbers, strings and expressions](#numbers-strings-and-expressions)
- [Data](#data)
- [Addresses](#addresses)
- [Instructions](#instructions)
- [Choosing the size of an instruction](#choosing-the-size-of-an-instruction)
- [Sections](#sections)
- [Symbols and other files](#symbols-and-other-files)
- [Position-independent code](#position-independent-code)
- [Flat binaries](#flat-binaries)
- [Structures](#structures)
- [Debugging and unwinding](#debugging-and-unwinding)
- [Listings](#listings)
- [Warnings and errors](#warnings-and-errors)
- [Files that come out the same everywhere](#files-that-come-out-the-same-everywhere)
- [Limits](#limits)

Macros have a guide of their own, [MACROS.md](MACROS.md), and every message is explained in [DIAGNOSTICS.md](DIAGNOSTICS.md).

## Running it

    npkasm -f elf64 hello.asm          # writes hello.o
    npkasm -f bin boot.asm             # writes boot
    npkasm -f elf64 -g -l hello.lst -o build/hello.o hello.asm

Assemble one source file at a time. Use `--` before an input name that starts with a dash. Without `-f` the output is a flat
binary. Without `-o` it goes next to the source with the extension in the [format table](#output-formats).
If that would give it the input's name, npkasm warns and uses `nasm.out` in the working directory.

Give the object, listing, map, dependencies and diagnostics separate paths. npkasm rejects writes over an input
file, including through hard links and symbolic links. This also covers files read by `-@`, `-P`, `%include` and `incbin`.
On assembly errors npkasm normally removes stale output. `--keep-all` disables that cleanup, so check the exit code
before using any file left behind.

| Exit code | |
|---|---|
| 0 | Success. There may have been warnings |
| 1 | A source error or a limit stopped assembly. A listing can still show the errors, and `-E` can print partial text |
| 2 | A command-line error, unreadable main input or output failure |
| 3 | A defect in npkasm. Please report it with the source |

## Options

`npkasm -h` shows the options. A required value can follow a short option directly or as the next word, as in
`-fbin` and `-f bin`. An empty argument such as `-o ""` is an error. Long options take a required value
after `=` or as the next word. Attach optional values to `-g` and `-O`, as in `-gstabs` and `-Ox`.

Options in `NASMENV` come before the command line. Spaces separate the options unless the first character is
something other than `-`. For example, `NASMENV='!-I/usr/my asm!-g'` uses `!` as the separator.

| Option | |
|---|---|
| `-f format` | The [output format](#output-formats) |
| `-o file` | The output |
| `--keep-all` | Leave output files in place on failure |
| `-l file`, `-L flags` | A [listing](#listings), and more in it |
| `-g`, `-F format` | Write [debug information](#debugging-and-unwinding) in the default or specified format |
| `-O0`, `-O1`, `-Ox` | Control [instruction sizes](#choosing-the-size-of-an-instruction). Defaults to `-Ox` |
| `--info`, `-Ov` | Report how many passes layout took |
| `--gprefix`, `--gpostfix`, `--lprefix`, `--lpostfix` | Add text before or after global and external names (`g`) or local names (`l`) |
| `--reproducible` | Omit the name of the source from COFF output |
| `-I dir` | Add a directory to the [include search](MACROS.md#files-and-packages) |
| `-D name=text`, `-U name` | Define or undefine a macro. `-D name` alone makes it empty |
| `-P file` | Include a file before the source |
| `--before=line` | Read a line before the source |
| `--bits=16`, `--bits=32`, `--bits=64` | Set the initial instruction mode independently of `-f` |
| `--pragma=text` | Process `%pragma text` before the source |
| `--no-line` | Ignore `%line` directives |
| `--rel-default` | Begin with `default rel` |
| `-E`, `-e` | Preprocess only, to standard output or the file named by `-o` |
| `-a` | Skip preprocessing |
| `-w+class`, `-w-class`, `-Werror` | [Warnings](#warnings-and-errors) |
| `-M`, `-MD`, `-MF`, `-MT`, `-MQ`, `-MP`, `-MG`, `-MW` | [Dependencies](#dependencies) for GNU make or Watcom wmake |
| `-@ file` | Read more options from a file, one to a line |
| `-s`, `-Z file` | Messages to standard output, or to a file |
| `-Xgnu`, `-Xvc` | Write positions as `file:line:column` or `file(line,column)` |
| `--limit-name=n` | Set a [resource limit](#limits) |
| `-t` | Take some of TASM's syntax |

### npkasm extensions

| Option | |
|---|---|
| `--trace-macro=name` | Show each expansion of a macro, step by step |
| `--abi-check=off\|warn\|error` | Suppress [`%proc`](MACROS.md#proc) findings, warn (default) or treat them as errors |
| `--no-eh-frame` | No unwind information for `%proc` |
| `--no-gnu-stack` | Skip the automatic `.note.GNU-stack` section in ELF objects |
| `--debug-macros=call\|body` | Attribute instructions to the macro call or the macro definition in a debugger |
| `--debug-prefix-map=old=new` | Replace a path prefix in debug information and object file metadata |
| `--json-diag` | Messages as one JSON report ([its schema](../roadmap/plan/npkasm-contracts.schema.json)) |
| `--relax-max-passes=n` | Stop looking for short forms after so many passes |

## Dependencies

To generate a rule for GNU make while assembling, put the following in your makefile. When `hello.asm` includes
`defs.inc`, the rule in `hello.o.d` makes a change to `defs.inc` rebuild `hello.o`.

```make
%.o: %.asm
	npkasm -f elf64 -MD -MP -o $@ $<
-include $(wildcard *.o.d)
```

| Option | Effect |
|---|---|
| `-M`, `-MG` | Only scan dependencies. The rule goes to standard output by default. Both list missing includes as prerequisites, as in NASM 3.01 |
| `-MD [file]` | Also write a rule while assembling or preprocessing. With `-o x.o` the default is `x.o.d`. Without `-o`, `x.asm` gives `x.d` |
| `-MF file` | Choose a destination for the rule |
| `-MT name` | Use this target exactly as given |
| `-MQ name` | Quote the target for the selected make dialect. The last `-MT` or `-MQ` wins |
| `-MP` | Give each prerequisite an empty rule so a removed include doesn't stop make before assembly |
| `-MW` | Use Watcom wmake quoting, `&` continuations and `%null` recipes for `-MP` |

**`-MD` takes the next word as its filename if that word doesn't start with a dash.** Use `-MD -MP hello.asm`,
`hello.asm -MD` or `-MD hello.d hello.asm`. With `-E -MD` and no `-o`, specify `-MT` or `-MQ` to avoid NASM's
literal `(null)` target for standard output.

The rule lists the source, `-P` files, included files, `incbin` inputs and explicit
[`%depend` entries](MACROS.md#files-and-packages) in first-use order, once per spelling. A scan uses the same
include search as assembly. Use `-MD` when a successful assembly is a prerequisite for using the rule.

## Output formats

| `-f` | | Begins in | Output's name |
|---|---|---|---|
| `bin` | A [flat binary](#flat-binaries): the bytes and nothing else | 16 bits | without an extension |
| `ith` | A flat binary as Intel Hex, for ROM programmers | 16 bits | `.ith` |
| `srec` | A flat binary as Motorola S-records | 16 bits | `.srec` |
| `elf64` | An object for 64-bit Linux, the BSDs and others | 64 bits | `.o` |
| `elf32`, `elf` | An object for 32-bit programs there | 32 bits | `.o` |
| `elfx32` | 64-bit code with addresses of 32 bits (the x32 ABI) | 64 bits | `.o` |
| `win64` | An object for 64-bit Windows | 64 bits | `.obj` |
| `win32`, `win` | An object for 32-bit Windows | 32 bits | `.obj` |
| `coff` | An object for DJGPP, 32-bit DOS | 32 bits | `.o` |
| `macho64` | An object for macOS on Intel processors | 64 bits | `.o` |
| `macho32`, `macho` | An object for 32-bit programs there, up to macOS 10.14 | 32 bits | `.o` |
| `obj` | An object for DOS and 16-bit Windows (Microsoft's and Intel's OMF) | 16 bits | `.obj` |
| `obj2` | The same with 32-bit segments, for OS/2 | 32 bits | `.obj` |
| `aout`, `aoutb` | An object for Linux before 1995, or for the BSDs of that time | 32 bits | `.o` |
| `as86` | An object for `ld86`, the linker of the 16-bit C compiler `bcc` and of Minix | 16 bits | `.o` |

Each takes code of any mode after `bits`. `__?OUTPUT_FORMAT?__` is the name that `-f` was given, for `%ifidn`.

In `elf32` and `elfx32` a pointer has 4 bytes: `dd foo` holds one, and `dq foo` is a warning or can't be done. `elf32` keeps the numbers that go with an
address in the field itself, as the i386's linkers want it. Nothing in the source has to change for that.

### Windows

```nasm win64
        default rel
        extern  puts
        global  main
section .text
main:   sub     rsp, 40                 ; room for the callee's four arguments, and alignment
        lea     rcx, [text]
        call    puts
        xor     eax, eax
        add     rsp, 40
        ret
section .rdata
text:   db      "hello", 0
```

    npkasm -f win64 hello.asm && lld-link hello.obj /entry:main /subsystem:console msvcrt.lib

Name the section before the first label: NASM forgets that symbols are in a `.text` that was never named, though npkasm doesn't. A section is `code`,
`data`, `rdata` (only read), `bss` or `info` (for the linker), with `align=n` up to 8192. `.text`, `.data`, `.rdata`, `.bss`, and in `win64` `.pdata` and
`.xdata` are what their names say, and any other is code unless you say so.

| | |
|---|---|
| `section .text$f comdat=2:f` | A section that the linker keeps one of, going by the symbol `f`. The number is COFF's selection: 1 only one may exist, 2 any will do, 3 all have the same size, 4 the same contents, 6 the largest; and 5 goes along with the section of that symbol |
| `dd foo wrt ..imagebase` | How far `foo` is from the start of the program, in 32 bits. In `.pdata` and `.xdata` every `dd` of an address is that |
| `export foo` | A symbol that a DLL gives to others |
| `safeseh handler` *(win32)* | An exception handler that `/safeseh` lets be called |
| `global foo:function` *(npkasm)* | Says that `foo` is a function, which `/guard:cf` goes by |

There's no relocation for an address in less than 32 bits, nor for a distance in 64.

### macOS

```nasm macho64
        default rel
        extern  _puts
        global  _main
section .text
_main:  sub     rsp, 8
        lea     rdi, [text]
        call    _puts
        xor     eax, eax
        add     rsp, 8
        ret
section .rodata
text:   db      "hello", 0
```

    npkasm -f macho64 hello.asm && cc -arch x86_64 hello.o -o hello && ./hello

C's names have a `_` in front there; `--gprefix _` adds it to every global and external symbol. In 64-bit code an address can only be relative
(`default rel`) or have all 8 bytes, as in `mov rax, text` and `dq text`.

A section is called by its segment and its name, `section __DATA,__mine`, with 16 characters for each at most. `.text`, `.data`, `.rodata`, `.bss` and
`.debug_info`, `.debug_abbrev`, `.debug_line` and `.debug_str` stand for the usual ones. Behind the name can come what's in it (`code`, `data`, `mixed`,
`bss` or `zerofill`), `align=n`, and flags for the linker: `no_dead_strip`, `live_support`, `strip_static_syms` and `debug`.

| | |
|---|---|
| `mov rax, [rel foo wrt ..gotpcrel]` | The address of `foo`, from the linker's global offset table |
| `mov rdi, [rel foo wrt ..tlvp]` | Where a thread-local variable is described; `call [rdi]` then gives its address |
| `global foo:private_extern` | A symbol for the other files of this program or library, and not for those that use it |
| `subsections_via_symbols` | Lets the linker leave out or move what's behind a symbol when nothing asks for it. Each global or static label begins a new part: all branches are long then, and one part can't have its distance from another worked out |
| `no_dead_strip foo, bar` | Keeps the sections that these are in, whether something asks for them or not |
| `build_version macos, 11, 0 sdk_version 14, 2` | What the program is for: `macos`, `iossimulator`, `tvossimulator` or `watchossimulator`, the oldest version it runs on, and the SDK's |

The last three are also `%pragma macho subsections_via_symbols` and so on, which the other formats pass over.

### DOS and OS/2

```nasm obj
segment data
text:   db      "hello", 13, 10, "$"
segment stack stack
        resb    256
segment code
..start:                                ; where the program begins
        mov     ax, data                ; the segment's name is where it is
        mov     ds, ax
        mov     dx, text
        mov     ah, 9
        int     0x21
        mov     ax, 0x4C00
        int     0x21
```

Any linker for DOS makes an `.EXE` of that: `npkasm -f obj hello.asm`, then `wlink system dos file hello.obj`, or `tlink hello.obj`.

A program has as many segments as it likes, of 64 KiB each, and an address has two parts: a segment, and how far into it. Behind the name on a
`segment` line can come:

| | |
|---|---|
| `private` `public` `stack` `common` | What the linker does with segments of this name in other files: nothing; puts them behind each other (what it does unless it's told); the same, for the stack; lays them on top of each other |
| `use16` `use32` | What code is in it, which `bits` then is too |
| `align=n` | 1, 2, 4, 16, 256 or 4096. Any other power of two becomes the next bigger of these |
| `class=name` `overlay=name` | For the linker, which puts segments of one class together |
| `absolute=0xB800` | It's at this place in memory, and the linker writes nothing there |
| `use32 flat` | It counts from the start of memory, as in OS/2 |

In an expression, and in `obj` and `obj2` only:

| | |
|---|---|
| `mov ax, data` | A segment's name, or a group's, is where it begins, in 16 bits |
| `mov ax, seg foo` | The segment that `foo` is in, also when `foo` is another file's |
| `mov ax, [foo wrt dgroup]` | How far `foo` is from the start of the segment or group `dgroup` |
| `call far foo` | Its segment and its place there, as in `call seg foo:foo` |

And these are lines of their own:

| | |
|---|---|
| `group dgroup data bss` | Segments that lie within 64 KiB of each other. Addresses in them count from the group's start then |
| `extern foo:wrt dgroup` | Addresses of `foo` count from there without saying so each time |
| `common buffer 8000:far 2` | Reserved once for all files that have it: `near`, or `far`, in elements of 2 bytes |
| `import Sleep kernel32.dll` | Which library has the external symbol. A name or number behind it is what it's called there |
| `export foo Foo 5 resident` | A symbol that a DLL gives to others: its name outside, its number, and `resident`, `nodata` or `parm=n` |
| `uppercase` | Writes all names in capitals, for linkers that want them so |

`obj2` has segments of 32-bit code at multiples of 16, all in the group `FLAT`, and calls `.text`, `.rodata`, `.data` and `.bss` `TEXT32`, `CONST32`,
`DATA32` and `BSS32`.

### Old Unix systems

`aout`, `aoutb` and `as86` have the sections `.text`, `.data` and `.bss`, and no others, and nothing can stand behind their names. `aoutb` knows the
`wrt` words of `elf32` but for thread-local variables, `global foo:function` and `global foo:data 4`; `aout` has the types without the sizes. In
`as86` the label `..start` says where the program begins. None of them has debug information, or an address or a distance in 64 bits.

## A line of source

    label:  instruction operands   ; comment

Each part can be left out. The colon is optional too, but a word alone on its line that isn't an instruction is a label, so a misspelled
`rte` would be one: npkasm warns (`label-orphan`) unless there's a colon. A `\` at the end of a line joins the next one to it.

Names have letters, digits, `_`, `$`, `#`, `@`, `~`, `.` and `?` in them, begin with a letter, `.`, `_`, `?` or `@`, and are case-sensitive;
instructions, registers and directives aren't. `$` in front makes a name of any word, so `$eax` is a label and not the register.

A label that begins with a dot belongs to the last one that doesn't, and can be used again under another:

```nasm
copy:   test ecx, ecx
        jz   .done
.again: mov  al, [rsi+rcx-1]
        mov  [rdi+rcx-1], al
        dec  ecx
        jnz  .again
.done:  ret

fill:   test ecx, ecx
        jz   .done              ; this one is fill.done, the other copy.done
        dec  ecx
        mov  [rdi+rcx], al
        jmp  fill
.done:  ret
```

## Numbers, strings and expressions

```nasm bin
        dd 200, 0200, 0200d, 0d200      ; decimal: a leading 0 changes nothing
        dd 0xc8, 0c8h, 0hc8             ; hexadecimal
        dd 310q, 310o, 0o310, 0q310     ; octal
        dd 11001000b, 0b1100_1000, 1100_1000y   ; binary; _ is for the eye only
        dd 1.5, 0x1.8p0, __?Infinity?__ ; floats, rounded to the size of their place
        db 'it', "it's", `line\n`       ; in `backquotes` there are escapes, as in C
        dd 'abcd'                       ; a string is a number too: 0x64636261
```

Expressions are worked out in 64 bits, with the operators of C. The comparisons are signed, and bind less than `|`, `^` and `&`, so
`flags & 3 == 2` compares `flags & 3`. These are different from C, or new:

| | |
|---|---|
| `/` `%` | Unsigned division and remainder; `//` and `%%` are the signed ones |
| `$` `$$` | Where the statement begins, and where its section does |
| `<=>` | -1, 0 or 1 |
| `^^` | The logical exclusive or, like `&&` and `\|\|` |
| `<<<` `>>>` | A shift left that never warns of what it loses, and a signed shift right |
| `? :` | As in C |

`name equ value` gives a value a name. Unlike a macro it's worked out once, where it stands:

```nasm bin
msg:    db `hello\n`
msglen  equ $ - msg
        mov cx, msglen
```

## Data

| | Byte | Word | Dword | Qword | 80 bits | 16 bytes | 32 bytes | 64 bytes |
|---|---|---|---|---|---|---|---|---|
| Write it | `db` | `dw` | `dd` | `dq` | `dt` | `do` | `dy` | `dz` |
| Reserve it | `resb` | `resw` | `resd` | `resq` | `rest` | `reso` | `resy` | `resz` |

```nasm
section .data
primes: dw 2, 3, 5, 7
zeros:  times 10 dd 0
grid:   db 3 dup (0, 4 dup 0xff), 1     ; dup repeats a value or a list, also inside another
section .bss
buffer: resb 4096
last:   dq ?                            ; the same as resq 1
```

`times n` repeats a whole statement `n` times. `incbin "file", start, length` copies bytes from another
file using the [include search](MACROS.md#files-and-packages). Omit the offset and length for the whole file.

`align n` pads to a multiple of `n` with `nop` instructions, even in data sections. Use `align 16, db 0` for
zero padding and `alignb` for uninitialized space in `.bss`. After `%use smartalign` the assembler can fill a
gap with fewer, longer `nop` instructions.

## Addresses

Brackets make an address. Everything without them is a value, so `mov rax, table` takes the address of `table`, and `mov rax, [table]` what's
stored there.

```nasm
        default rel
        extern table
        mov  eax, [rbx]
        mov  eax, [rbx+rcx*8-4]
        mov  eax, [rbx*5]               ; becomes [rbx+rbx*4]
        mov  eax, [table]               ; relative to rip, because of `default rel`
        mov  eax, [abs table]           ; and this isn't
        mov  eax, [fs:0x28]
        inc  dword [rbx]                ; no register says how much, so a word has to
        lea  rsi, [table]
```

**Use `default rel` for position-independent 64-bit code.** Without it, `[table]` normally uses an absolute
address. `default rel` selects RIP-relative addressing for this operand. Use `[abs table]` for an explicit exception.

A size inside the brackets is that of the displacement: `[byte rbx+4]`, `[dword rbx+4]`. `[nosplit rax*2]` keeps the scale instead of adding
`rax` to itself.

## Instructions

The [instruction table](../src/encode/insn_table.npk) covers legacy x86 through AVX-512, AVX10, AMX and APX.
Operands follow Intel syntax, with the destination first. These examples show masks, rounding, encoding
prefixes and the extra operands and registers available with APX.

```nasm
        vaddps zmm1{k2}{z}, zmm3, [rbx]{1to16}
        vaddps zmm1, zmm2, zmm3, {rn-sae}
        vcmpps k1, zmm1, zmm2, 1
        {vex3} vpaddd xmm1, xmm2, xmm3
        lock add dword [rdi], 1
        add r16, r17, r18               ; APX: a third operand, and registers up to r31
        {nf} add rax, rbx               ; leaves the flags alone
        ccmpz {dfv=cf} rax, 5
```

A prefix alone on its line, such as `o32` or `rep`, is written as it is. `cpu 386` makes an error of every instruction that a 386 doesn't have, and
`cpu noevex` leaves out the EVEX forms of those that have others.

`bits 16`, `bits 32` and `bits 64` say what mode the processor will be in. An ELF64 object begins in 64 bits, a flat binary in 16.

## Choosing the size of an instruction

npkasm takes the shortest form that holds everything: `jmp near_by` becomes 2 bytes, `mov rax, 5` a `mov eax, 5`, `add rbx, 100` one with
a one-byte immediate. When you need another one, say so:

```nasm
        jmp  near there                 ; 5 bytes whatever the distance
        jmp  short there                ; an error if it's too far
        add  rbx, strict dword 100      ; the four-byte immediate
        mov  rax, strict qword 5        ; ten bytes
        mov  eax, [dword rbx+4]
there:  ret
```

`-O0` turns the search off, and `-O1` keeps it to the immediates.

## Sections

```nasm
section .text                           ; code
section .rodata                         ; data that isn't written to
section .data
section .bss                            ; reserved, and zero when the program starts
section .tdata                          ; a copy of its own for each thread, and .tbss
section mine progbits alloc exec nowrite align=32
section .debug_notes noalloc            ; not loaded with the program
section names merge strings             ; the linker keeps one of each string
```

Code goes to `.text` until something else is said. A section can be left and gone back to. The words an ELF section takes are
`alloc`, `exec`, `write`, `tls` and the same with `no` in front, `progbits`, `nobits`, `note`, `preinit_array`, `init_array`, `fini_array`,
`align=n`, and `merge`, `strings` and an element's size.

By default, npkasm adds an empty `.note.GNU-stack` to ELF objects to indicate that the code needs no executable
stack. An explicit section in the source takes precedence. Use `--no-gnu-stack` to disable the automatic section.

## Symbols and other files

```nasm
global  start:function                  ; others may use it
global  table:data (table.end - table)  ; with its size
extern  printf                          ; another file has it
common  shared 64:16                    ; 64 bytes that all files share, at a multiple of 16

section .text
start:  ret
section .data
table:  dq 1, 2, 3
.end:
```

| Directive | |
|---|---|
| `global` | Give a symbol of this file to others. Behind a colon come its type (`function`, `data`, `object`, `notype`), what others may do with it (`hidden`, `protected`, `internal`), `weak`, and its size |
| `extern` | Use a symbol of another file. `extern name:weak` may stay undefined |
| `required` | Like `extern`, but the linker looks for it even if nothing uses it |
| `static` | Say that a symbol is this file's own |
| `weak` *(npkasm)* | `global name:weak` |

## Position-independent code

| | |
|---|---|
| `call foo wrt ..plt` | Call a function that may be in a shared library |
| `mov rax, [rel foo wrt ..got]` | Take the address of such a symbol from the global offset table |
| `mov rax, [rel foo wrt ..gottpoff]` | How far a thread-local variable is from `fs:0`; it may be in a library |
| `mov rax, [fs:foo wrt ..tpoff]` *(npkasm)* | A thread-local variable of the program itself |
| `dq foo wrt ..sym` | An address by the symbol's name, rather than by its place in a section |
| `dd foo - $ wrt ..got` | How far the slot, or with `..plt` the entry, is from here |

32-bit code can't address by `rip`, so it goes by a register that holds the table's address, and by how far things are from that:

| `elf32` only | |
|---|---|
| `add ebx, _GLOBAL_OFFSET_TABLE_ + $$ - here wrt ..gotpc` | Makes the table's address of `here`, which a `call here` and a `pop ebx` gave |
| `mov eax, [ebx+foo wrt ..got]` | Take a symbol's address from the table |
| `lea eax, [ebx+foo wrt ..gotoff]` | The address of something in this file |
| `mov eax, [foo wrt ..tlsie]` | How far a thread-local variable is from `gs:0` |

```nasm
        default rel
        extern  puts, stderr
        global  main
main:   push    rbx
        lea     rdi, [text]
        call    puts wrt ..plt
        mov     rax, [stderr wrt ..got]
        xor     eax, eax
        pop     rbx
        ret
section .rodata
text:   db      "hello", 0
```

    npkasm -f elf64 hello.asm && cc hello.o -o hello

## Flat binaries

`-f bin` writes the bytes and nothing else, for boot sectors, firmware and code that something else loads. `org` says at what address it will stand.

```nasm bin
        org  0x7c00
        bits 16
start:  xor  ax, ax
        mov  ds, ax
        mov  si, text
.next:  lodsb
        test al, al
        jz   $
        mov  ah, 0x0e
        int  0x10
        jmp  .next
text:   db   "it boots", 0
        times 510-($-$$) db 0
        dw   0xaa55
```

`.text` comes first, then the other sections in the order they appear, each at a multiple of 4 bytes, and what's `nobits` last, without
taking room in the file. `section name start=address`, `follows=other`, `vstart=address`, `vfollows=other` and `align=n` say something else, and
`section.name.start` and `section.name.vstart` are what came of it. `[map all file.map]` writes that down.

There's nobody to fill in an address later, so an `extern` can't be used here.

`-f ith` and `-f srec` take the same source and write it as text, each line with the address its bytes belong to. The gap between two sections isn't in there, so a
ROM can have one part at 0 and its reset vector at `start=0xfffffff0`.

## Structures

```nasm
        default rel
struc point
.x:     resd 1
.y:     resd 1
endstruc                                ; now point.x is 0, point.y 4 and point_size 8

section .data
origin: istruc point
        at .x, dd 10
        at .y, dd 20
        iend
section .text
        mov eax, [origin+point.y]
```

`struc name, -8` begins at another offset than 0.

## Debugging and unwinding

Use `-g` for the default debug format or `-F format` to choose one. For example, `npkasm -f elf64 -g hello.asm`
adds source locations for stepping through the program in GDB.

| Output | Default with `-g` | Other choices | Default macro location |
|---|---|---|---|
| `elf32`, `elf64`, `elfx32` | DWARF 5 (`dwarf`) | `stabs` | Call for DWARF, body for STABS |
| `macho32`, `macho64` | DWARF 5 (`dwarf`) | | Call |
| `win32`, `win64` | CodeView (`cv8`) | | Body |
| `obj`, `obj2` | Borland (`borland`) | | Body |

`--debug-macros=call` attributes instructions to the line that invoked the macro. Use `--debug-macros=body`
to step through the lines of the macro definition instead.

To unwind through a function, a debugger or a C++ exception handler needs a description of its stack.
For a [`%proc`](MACROS.md#proc) in `elf64` or `elfx32`, npkasm emits `.eh_frame` even without `-g`.

## Listings

`-l file` writes the source with the address and the bytes of each line next to it, just as NASM does. Bytes in `[ ]` are filled in by the linker,
in `( )` too, as a distance. `-L` followed by letters gives more: `e` the lines after expansion, `m` macro calls with their arguments, `s`
the definitions of single-line macros, `d` counts in decimal, `f` the bodies of `.nolist` macros, `F` what `[list -]` leaves out, and `+` all of it.
In the source, `[list -]` leaves out the lines up to `[list +]`. Warnings and errors stand below their lines, and there's a listing even when
nothing else is written because of them.

## Warnings and errors

    sum.asm:3:1: error: no form of this instruction takes these operands [NPKASM-ENC-001]
         3 | mov [rax], [rbx]
           | ^

Look up the bracketed code in the [diagnostic guide](DIAGNOSTICS.md). A warning also names its class.
Use `-w-number-overflow` to disable that class, `-w+number-overflow` to enable it, or `-w+error=number-overflow`
to treat it as an error. `-Werror` promotes all warnings. In source, place `[warning -number-overflow]`
between `[warning push]` and `[warning pop]` to change the setting for one block.

For an editor or build script, use `npkasm --json-diag -Z report.json -f elf64 hello.asm`. The report follows
[DiagnosticReportV1](../roadmap/plan/npkasm-contracts.schema.json). Read `exitCode` and the `diagnostics` array.
Each entry has a code, severity and message. Source locations start at line 1, column 1. A macro expansion can
also supply `macroTrace`, from the innermost call outwards.

The report goes to standard error unless redirected. `--info` and `--trace-macro` add notes to the same JSON
object. Keep `-s` off when `-E` or `-M` also writes to standard output. If `%line` gives an empty filename or
line zero, JSON uses the physical location. Valid UTF-8 is preserved and each invalid byte is escaped as `\u00XX`.

## Files that come out the same everywhere

For reproducible builds, keep the toolchain, inputs and flags fixed. Check the following sources of variation.

- Set `SOURCE_DATE_EPOCH` to a fixed Unix timestamp for `__?DATE?__` and related macros.
- Use `--debug-prefix-map=/home/me/project=.` to replace a machine-specific path prefix in debug information.
- COFF timestamps are always zero. `--reproducible` also omits the source name from the COFF file record.

## Limits

Set a limit with `--limit-name=n`, for example `--limit-rep=5000`. Use `unlimited` to disable a configurable
limit. The same settings are available in source, for example `%pragma limit rep 5000`.

| Name | At the start | |
|---|---:|---|
| `include-depth` | 64 | Files open at once |
| `macro-levels` | 10000 | Macro calls inside each other |
| `mmacros` | 100000 | Multi-line macros open at once |
| `macro-tokens` | 2²⁸ | Words that macros make |
| `rep` | 1000000 | Turns of a `%rep` |
| `source-bytes` | 2³⁰ | Bytes of source, including each expansion of an included file and each cached `incbin` input |
| `output-bytes` | 2³¹−1 | Bytes in each section, including reserved space, and in the finished binary or object, including metadata |
| `errors` | 100 | Errors before it stops |
| `passes` | none | Layout passes, the same as `--relax-max-passes` |

The hard size limit is 2³¹−1 bytes even with `unlimited`. When a pass limit forces long instructions, layout
still has to settle. A count that moves its own end label can produce [LAY-006](DIAGNOSTICS.md#npkasm-lay-006).
