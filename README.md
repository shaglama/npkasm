# npkasm

[![CI](https://github.com/shaglama/npkasm/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shaglama/npkasm/actions/workflows/ci.yml)

An x86 assembler that reads NASM's language, takes NASM's command line, and writes the same files as NASM 3.01, byte for byte. It's written
from scratch in [Nitpick](https://github.com/alternative-intelligence-cp/nitpick), without a look at NASM's source.

- **16, 32 and 64-bit code**, with every instruction in NASM's list up to AVX-512, AVX10, AMX and APX.
- **Objects for Linux, Windows, macOS and DOS, and flat binaries**: `elf64`, `elf32`, `elfx32`, `win64`, `win32`, `coff`, `macho64`, `macho32`, `obj`, `obj2`, `bin`,
  the older `aout`, `aoutb` and `as86`, Intel Hex and S-records.
- **Debug information** in the form that each format's debuggers read: DWARF 5, STABS, CodeView or Borland's. Listings, linker maps and dependency files for `make` too.
- **NASM's whole macro language**, and more: parameters with types, `%scope`, `%let` and `%for`.
- **`%proc`** checks a function's stack and saved registers while it assembles, and writes the unwind information that debuggers and C++
  exceptions need.
- **Messages with a line, a column and a code**, each [explained](docs/DIAGNOSTICS.md) with an example.
- **Tried on real projects**: FFmpeg, dav1d, x264, SVT-AV1, libvpx, libaom, openh264, libjpeg-turbo, BoringSSL, isa-l, ipsec-mb, Syslinux, the FreeDOS kernel and others come
  out byte for byte as NASM makes them.
- **Fast**: 200,000 lines take 0.7 seconds and 67 MiB. Sources that are mostly macros, like dav1d's, take a tenth of NASM's time.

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

    npkasm -f elf64 hello.asm && cc hello.o -o hello && ./hello

## Documentation

| | |
|---|---|
| [Manual](docs/MANUAL.md) | Options, data, addresses, sections, symbols, flat binaries, limits |
| [Macro guide](docs/MACROS.md) | How macros work, what npkasm adds, and twelve recipes |
| [Messages](docs/DIAGNOSTICS.md) | What each error and warning means, and how to turn warnings off |
| [Next to NASM](docs/NASM.md) | Every known difference, with the reason |
| [The plan](roadmap/plan/README.md) | How npkasm was designed; for its developers |

## What's missing

Two of NASM's output formats: `ieee`, which is broken in NASM itself, and `dbg`, a trace of what goes on inside NASM. Everything else that differs is on purpose, and [NASM.md](docs/NASM.md) says why.

## Build it

You need Linux on x86-64, git, Python 3, and LLVM 20.1.8: `llc`, `opt` and `ld.lld`, as `llc-20` and so on in the `PATH`, or under
their plain names in the folder that `LLVM_BIN` names.

```sh
scripts/toolchain.sh                    # builds the Nitpick compiler into .nitpick/
scripts/build.sh src/npkasm.npk         # writes build/npkasm
build/npkasm --help
```

`build/npkasm` is a single file that you can copy to anywhere. The compiler comes from the commit pinned in
[tests/tools.toml](tests/tools.toml), and is checked against the hash there. `NITPICK_REPO` can name a local clone to take it from; the clone is only read.

## Test it

```sh
python3 tests/all.py                    # everything, some minutes
python3 tests/all.py at16 layout        # only the gates with one of these in their name
python3 tests/all.py -x at02_nikos      # everything but that one
python3 tests/all.py --part 1/3         # a third of it, when three machines share the work
```

GitHub runs everything but `at02_nikos` for each pull request and each push to `main`: hosted runners don't have NIKOS. The
[workflow](.github/workflows/ci.yml) takes its tools from the pins in [.github/ci](.github/ci) and `tests/tools.toml`. Run the rest by hand before a release.

The tests compare npkasm with other tools rather than with files that somebody once looked at, so they need the versions in
[tests/tools.toml](tests/tools.toml): NASM 3.01, GNU binutils 2.46, GDB 17.1, LLVM's tools, QEMU, Z3 and NIKOS. The main ones:

| | |
|---|---|
| `tests/nasm/compare.py` | More than 16,000 small programs through both assemblers: files, warnings and what they print must be the same. `--as elf32` takes them all through another output format |
| `tests/nasm/printed.py` | What `-E` prints of each of those programs assembles to the same bytes |
| `tests/formats.py` | The other output formats: linked, run where that's possible, and their debug information read |
| `tests/real.py` | Fourteen projects that were written for NASM: the same objects, listings, debug information and warnings. It fetches what it needs of them the first time |
| `tests/diff_nasm.py` | Random instructions from every row of the instruction table, and random programs, against NASM |
| `tests/diff_macros.py` | Random macro programs against NASM |
| `tests/llvm_decode.py` | Whether LLVM reads the instructions as they were meant |
| `tests/malformed.py` | 100,000 damaged sources: no crash, no hang, and NASM's verdict |
| `tests/proofs.py` | Z3 proves the functions that pack instruction bytes, for every input |
| `tests/debug_cfi.py` | GDB, `llvm-dwarfdump` and a C++ exception against the debug and unwind information |
| `tests/trophies/run.py` | Programs that run: a boot sector, SHA-256, ChaCha20, the Nitpick runtime's assembly, and a game whose renderer has its inner loops from npkasm |
| `tests/speed.py` | How long 200,000 lines take, and that 128 MiB are enough for them |

## The source

| | |
|---|---|
| `src/lex`, `src/pp`, `src/parse` | From text to statements, by way of the preprocessor |
| `src/sema` | `%proc` |
| `src/encode` | Instructions. `insn_table.npk` is made by `scripts/gen_table.py` |
| `src/layout` | Addresses, sizes, and which short forms fit |
| `src/emit` | Every output format, debug and unwind information, listings, maps |
| `src/source` | Files, messages, warnings, limits |
| `src/driver` | The command line, and writing the files |
| `src/contracts` | The types that all of them share |

The instruction table comes from the list in NASM's manual and from the bytes that the `nasm` program makes of each form:
`python3 scripts/gen_table.py nasmaf.html`, with the [manual's page](https://www.nasm.us/doc/nasmaf.html).
[docs/DIAGNOSTICS.md](docs/DIAGNOSTICS.md) is made by `python3 scripts/gen_diagnostics.py` from the examples in `tests/diagnostics.txt`, and a test runs each of them.

## License

Apache-2.0. See [LICENSE](LICENSE).
