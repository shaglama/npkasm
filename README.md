# npkasm

[![CI](https://github.com/shaglama/npkasm/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shaglama/npkasm/actions/workflows/ci.yml)

**npkasm is a NASM-compatible assembler for 16-, 32- and 64-bit x86.** It runs on x86-64 Linux and produces
flat binaries and object files for Linux, Windows, macOS, DOS and other systems. The assembler is written
from scratch in [Nitpick](https://github.com/alternative-intelligence-cp/nitpick) and ships as one static executable.

It targets NASM 3.01 syntax, command-line options and byte encodings. The test suite compares both assemblers on
small programs and on sources from 14 projects, including FFmpeg, dav1d, x264 and the FreeDOS kernel.
[Compatibility notes](docs/NASM.md) explain differences in the files and diagnostics.

## Build and run

On x86-64 Linux, install Git and LLVM **20.1.8** with `llc`, `opt` and `ld.lld`. The scripts look for
`llc-20`, `opt-20` and `ld.lld-20` on `PATH`, then the unversioned names. To select another installation,
set `LLVM_BIN` to the directory containing the unversioned tools.

```sh
git clone https://github.com/shaglama/npkasm.git
cd npkasm
scripts/build.sh src/npkasm.npk
build/npkasm --version
```

The first build runs [scripts/toolchain.sh](scripts/toolchain.sh) to fetch and build the compiler in `.nitpick/`.
It checks the compiler's revision and the hash of its generated LLVM IR against [tests/tools.toml](tests/tools.toml).
Set `NITPICK_REPO` to the path of a local clone to use it as a read-only source. Once built, `build/npkasm`
runs without the compiler, LLVM or NASM. Copy it to a directory on `PATH` to invoke it as `npkasm`.

### Assemble and link a Linux program

Save this as `hello.asm`. It calls the C library's `puts` using the System V AMD64 calling convention.

```nasm
        default rel
        extern  puts
        global  main
main:   sub     rsp, 8
        lea     rdi, [text]
        call    puts wrt ..plt
        xor     eax, eax
        add     rsp, 8
        ret
section .rodata
text:   db      "hello", 0
```

```sh
build/npkasm -f elf64 hello.asm
cc hello.o -o hello
./hello
```

The program prints `hello`. Add `-g -l hello.lst` to the assembly command for DWARF 5 debug information and a listing.

### Write a flat binary

Save this as `tiny.asm`. With no `-f` option, npkasm starts in 16-bit mode and writes just the machine code.

```nasm bin
        mov ax, 0x1234
        ret
```

```sh
build/npkasm -o tiny.bin tiny.asm
od -An -tx1 tiny.bin       # b8 34 12 c3
```

## Features and documentation

| Task | Guide |
|---|---|
| Select an [output format](docs/MANUAL.md#output-formats) | ELF, COFF, Mach-O, OMF, a.out, as86, flat binaries, Intel Hex and Motorola S-records |
| Write [instructions](docs/MANUAL.md#instructions) and [addresses](docs/MANUAL.md#addresses) | From 8086 to AVX-512, AVX10, AMX and APX, including position-independent code |
| Use [macros](docs/MACROS.md) | NASM macros, typed parameters, `%scope`, `%let`, `%for` and [12 tested recipes](docs/MACROS.md#the-cookbook) |
| Check [procedures](docs/MACROS.md#proc) | `%proc` checks stack alignment and saved registers and can generate ELF unwind information |
| Integrate with [build tools](docs/MANUAL.md#dependencies) | Include search, dependency files for GNU make and Watcom wmake, listings and maps |
| [Debug a program](docs/MANUAL.md#debugging-and-unwinding) | DWARF 5, STABS, CodeView and Borland debug records |
| [Understand a diagnostic](docs/DIAGNOSTICS.md) | Message codes, examples, warning controls and [JSON reports](docs/MANUAL.md#warnings-and-errors) |

See the [manual](docs/MANUAL.md) for options, syntax and limits. When migrating from NASM, check
[the differences](docs/NASM.md) first. In particular, npkasm adds `.note.GNU-stack` to ELF objects by default
and emits DWARF 5. NASM's `ieee` and `dbg` output formats are [unsupported](docs/NASM.md#what-nasm-has-and-npkasm-hasnt).

## Test and benchmark

Use Python 3.11 or newer with `venv` and `pip`. The test runner rebuilds the assembler and sets up
`build/venv` for checks that need `jsonschema` or Z3. Some tests fetch pinned sources on their first run.

```sh
python3 tests/all.py -l                      # list the checks
python3 tests/all.py command_line doc_examples
python3 tests/all.py -j 4 -x at02_nikos      # the checks used by GitHub Actions
python3 tests/all.py                         # also run the local NIKOS analysis
python3 tests/speed.py                       # report time and peak memory for the current build
```

The [CI workflow](.github/workflows/ci.yml) splits the suite across three runners with `--part 1/3`, `2/3` and `3/3`.
It runs on pull requests and pushes to `main`. The full suite needs NASM 3.01, GNU binutils 2.46, GDB 17.1,
Clang and LLVM 20.1.8, QEMU and other tools listed in [the setup script](.github/ci/setup-tools.sh) and
[tool pins](tests/tools.toml). Run the full suite before a release. Set `NIKOS_BIN` to the directory containing
the NIKOS tools if they are outside `~/.local/nikos/bin`.

| Check | What it verifies |
|---|---|
| [NASM comparisons](tests/nasm/compare.py) and [preprocessing](tests/nasm/printed.py) | Files, warning classes, expected differences and assembly after `-E` |
| [Command line](tests/command_line.py) | Options, dependency rules, input protection and write failures |
| [Real projects](tests/real.py) | Objects, listings, warnings and debug information from pinned sources. `--all` includes slower cases |
| [Formats](tests/formats.py) and [debugging](tests/debug_cfi.py) | Linking, execution, GDB, `llvm-dwarfdump` and C++ exception unwinding |
| [Instructions](tests/diff_nasm.py), [macros](tests/diff_macros.py) and [decoding](tests/llvm_decode.py) | Generated programs compared with NASM and instruction decoding checked with LLVM |
| [Damaged sources](tests/malformed.py) | 100,000 inputs checked for crashes, hangs and differences in acceptance |
| [Proofs](tests/proofs.py) | Z3 checks the instruction field packers over their input ranges |
| [End-to-end programs](tests/trophies/run.py) | A boot sector, runtime assembly and a game renderer, among others |
| [Performance](tests/speed.py) | Three runs on a fixed 200,000-line source, with peak resident memory below 128 MiB |

## Source guide

| Directory | Responsibility |
|---|---|
| [lex](src/lex), [pp](src/pp), [parse](src/parse) | Tokens, macro expansion and statements |
| [sema](src/sema) | Procedure and ABI checks |
| [encode](src/encode), [layout](src/layout) | Instruction selection, encoding, addresses and branch relaxation |
| [emit](src/emit) | Output formats, debug and unwind records, listings and maps |
| [source](src/source), [driver](src/driver) | Files, dependencies, options, diagnostics, limits and output |
| [contracts](src/contracts) | Types shared by the assembly stages |

The [original design](roadmap/plan/README.md) records the rationale and earlier scope. To regenerate the instruction
table, save [the NASM 3.01 instruction list](https://www.nasm.us/xdoc/3.01/html/nasmaf.html) as `nasmaf.html` and run
`python3 scripts/gen_table.py nasmaf.html` with NASM 3.01 installed. The generator probes the assembler for each
form. Add `--check` to compare the result with the checked-in table without rewriting it.

Edit [tests/diagnostics.txt](tests/diagnostics.txt) and run `python3 scripts/gen_diagnostics.py` to update the
diagnostic guide. The `diagnostics` check runs the examples and verifies the generated document.

## License

[Apache-2.0](LICENSE)
