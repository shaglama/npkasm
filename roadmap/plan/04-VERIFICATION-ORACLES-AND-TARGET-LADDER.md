# 04 — How `npkasm` Is Checked, & the Target Ladder

## 1. Pinned tools

`tests/tools.toml` gives the version and SHA-256 of each program a test compares with or runs: NASM, GNU `as`, GDB, `llvm-dwarfdump`, `llvm-objdump`, `ld.lld` 20.1.8, Z3 4.16.0, NIKOS, `npkc` and `npkrt.o`. A tool that's missing or has another version **fails** its gate. A test can't report success by skipping: the runner prints passed, failed and not run, and a gate with a test not run isn't passed.

What each is for:

| Tool | Used for |
| :--- | :--- |
| NASM (one release; which one is an open point, doc 05 §5) | bytes, relocations, `-E` output and listings of class S and T sources |
| GNU `as` | what NASM can't spell: `TPOFF32`; a second opinion on encodings, unwind records and DWARF |
| `llvm-objdump`, `llvm-dwarfdump`, `readelf` | reading files. They don't say what's right, except where `--verify` finds broken structure |
| Intel's manual | the formulas and tables that expected bytes are derived from by hand |

`llvm-mc` isn't an oracle here: it reads another syntax.

## 2. The oracles

### 2.1 Proofs (`tests/proofs.py`)

Three different claims, each with its own method. None stands in for another.

1. **Bit fields.** The LLVM IR that `npkc` writes for `pack_rex`, `pack_modrm`, `pack_sib`, `pack_vex2`, `pack_vex3`, `rex_reg_conflict` and the range tests is turned into bit-vector formulas and compared with formulas written from Intel's diagrams, for all inputs. The translator accepts integer arithmetic, comparisons, `select`, casts, `br`, `phi` and `ret` in functions without loops or memory, and **stops with an error at anything else**. Poison is modelled: a shift by the width or more, and `nsw`/`nuw`/`exact` overflow, make the claim false. The IR is the one before `opt`. For each claim the script also changes the formula and expects a counterexample, so an empty proof can't pass.
2. **Layout.** The step "a latch only goes from short to long, and the number of short ones falls in every pass that isn't the last" is a `decreases` and a set of `ensures` in the Nitpick source, checked by the compiler and by `npkg verify` when that works outside Nitpick's tree. Until then it's a run-time check, and the report says so.
3. **Choosing a form.** This is tested and not proved (2.2).

NIKOS runs on named entry points for array bounds, division, null and the prover check. "SAFE" there means those checks for those functions, and nothing about what they compute.

### 2.2 Comparison with NASM (`tests/diff_nasm.py`)

- 25,000 sources from a generator with a fixed seed, 1,000 for a quick run. Every row of the instruction table occurs at least once with a register and with a memory operand where it has one, and every base and index register with displacements 0, 1, −128, 127, 128, −129 and a symbol.
- Bytes and `(offset, type, symbol or section, addend)` must be equal for class S. For class T the case has its own rule, written in the generator's table. There's no general tolerance for "equivalent" encodings.
- Refusals are compared too: 2,000 cases that NASM refuses must be refused, with the expected code.
- A difference is made smaller automatically and saved as a fixture.

### 2.3 Damaged input (`tests/malformed.py`)

- 100,000 inputs from fixed seeds and a corpus in the repository; every one can be made again from `(seed, number)`.
- Each run has 10 seconds, 1 GiB of memory and 64 MiB of output. Passing one of these is a failure.
- A changed file can still be right. So exit 0 is allowed, and then the reference must agree: same bytes, or a class T or X reason. Exit 1 is allowed with at least one diagnostic. **Exit 2, exit 3, a signal or a limit of the runner is a failure.** Limits inside `npkasm` give exit 1 (doc 00 §2).
- Directed cases beside the random ones: an unclosed `%macro`, a macro that calls itself, `%rep 1000000` nested twice, `times` of 2⁴⁰, an include that includes itself, a file that ends in a string or a backslash.

### 2.4 Debugger and unwinder (`tests/debug_cfi.py`)

- `llvm-dwarfdump --verify` must find nothing.
- GDB runs on a **linked** program with an included file, a macro and code in two sections. The expected list of `file:line` stops is written by hand in the fixture.
- An assembly procedure is called from C and calls back into C, which walks the stack with `_Unwind_Backtrace`; the names must be the expected ones at every instruction of the procedure (GDB `stepi`). The same with `throw` in C++ and a handler above the assembly.

### 2.5 Size and speed (`tests/speed.py`)

A generator with a fixed seed writes 200,000 lines: 70 % instructions, 10 % data, 10 % macro calls, 10 % labels and branches. `/usr/bin/time -v` measures the `npkasm` process itself, built at `-O2`, on that file, three times. The largest resident size must be below 128 MiB. Time is recorded with the machine's name and has no limit until there's a first figure.

## 3. The ladder

Each rung's inputs are in the repository or pinned by commit and hash. "Known answer" says where the expected result comes from.

| Rung | Target | Known answer |
| :---: | :--- | :--- |
| **1** | 400 encoder cases: the table in doc 03 §2 and its neighbours, and refusals | Hand-derived bytes, and the same from NASM |
| **2** | The 12 recipes, and 150 small classic macro sources written for `npkasm` | The answers in doc 02 §5; `nasm -E` with `%line` markers and spacing normalized |
| **3** | A 512-byte boot sector that prints a line | The same bytes as `nasm -f bin`; length 512; last bytes `55 AA`; the text on the screen in QEMU |
| **4** | SHA-256, ChaCha20, `memchr` and `memcpy` with AVX2, called from C | FIPS 180-4 and RFC 8439 vectors; for the two buffer functions a plain C loop over 10,000 seeded buffers with lengths 0 to 4,096, every alignment 0 to 63, and a page that can't be read after the end |
| **5** | `_start`, system call and stack switch routines for a freestanding Nitpick program | The programs from Nitpick's own tests that use them, with the same output and exit code as with the original object |
| **6** | The two inner loops of the game *noom*'s renderer, linked into its C build | The per-tic digests of the unchanged build, 720 of them, and the final one `5135e68678f9937c` |

Rungs 4 to 6 link with `ld.lld` first. Linking with `npkld` is a second run of the same test once `npkld` has passed its own rungs, so a fault in one tool can be told from a fault in the other. The C side is compiled with a pinned Clang first and then with `npkcee`.

The game of rung 6 is pinned by commit in `tests/tools.toml`. Its input recording and the way its digests are made are part of its source: `--demo` and `--trace-hashes`.
