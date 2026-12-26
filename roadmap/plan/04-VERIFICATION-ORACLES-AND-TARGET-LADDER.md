# 04 — `npkasm` Verification Oracles & 6-Rung Trophy Ladder

## 1. Four Automated Verification Oracles

1. **Z3 Bitvector Encoder & Relaxation Proof Suite (`tests/proofs.py`)**:
   - Translates `npkasm`'s emitted LLVM IR for `pack_rex`, `pack_modrm`, `pack_sib`, `pack_vex2`, `pack_vex3`, `rex_reg_conflict`, and `relax_branch_is_wide` into Z3 (`4.16.0`) bitvector formulas (matching `npkcee`'s `tests/tools/ir_terms.py` methodology from `CHANGES.md` #21!), proving 100% equivalence against Intel SDM Volume 2 bit-layout specifications across all register/scale/mode combinations.
2. **Differential Byte & Relocation Oracle vs `nasm` + `llvm-mc` (`tests/diff_nasm.py`)**:
   - Generates 25,000 instruction & addressing permutations (every GPR/XMM/YMM register `0..15`, `[rsp]`, `[r12]`, `[rbp]`, `[r13]`, `[rip + sym + disp]`, trailing-immediate RIP instructions `cmp dword [rip + x], 7`, 2/3-byte VEX, `struc`/`istruc`, `times`, `align`) and runs both `npkasm -f elf64` and `nasm -f elf64`.
   - Compares disassembled instruction mnemonics/operands and `.rela.*` `(r_offset, r_type, sym_name, r_addend)` tuples via `llvm-objdump -d -r` (accepting alternate equivalent NOP encodings only where `align` is tested, and requiring byte-for-byte `.text` equality on instruction tests!).
3. **100,000 Malformed-Assembly Zero-ICE Fuzzer (`tests/malformed.py`)**:
   - Mutates valid `.asm` and macro-heavy files (unclosed `%macro`, recursive `%define`, deep `%rep 1000000`, invalid UTF-8, `REX`+`ah`, oscillating `times`, truncated strings); asserts every single input exits cleanly with `1` (diagnostic) or `2` (limit cap), **zero** exit `3` defects and **zero** unhandled crashes.
4. **GDB DWARF v5 Stepping & `%proc` Unwind Oracle (`tests/debug_cfi.py`)**:
   - Assembles multi-procedure `%proc` assembly with `npkasm -f elf64 -g`, links with C test harness, runs batch `gdb --batch` (`break`, `stepi`, `next`, `bt`, `info frame`) and `llvm-dwarfdump --verify`, asserting exact file:line correspondence and clean C -> ASM -> C backtrace unwinding.

## 2. The 6-Rung Real-World Trophy Ladder

| Rung | Target | What Must Pass |
| :---: | :--- | :--- |
| **Rung 1** | **Encoder & Edge-Case Micro-Suite (`400` cases)** | `[rsp]`/`[r12]` SIB `0x24`, `[rbp]`/`[r13]` `disp8=0`, `[rip+sym]` with trailing immediates, `spl..dil` vs `ah..bh`, 2/3-byte VEX, monotonic short/near branch chains. |
| **Rung 2** | **12-Recipe Macro Cookbook & Classic NASM Torture** | All 12 recipes in `02-THE-CLEAR-GUIDE-TO-NPKASM-MACROS.md` + 150 classic NASM macro regressions (`%define` vs `%xdefine`, `%00`, `%rotate`, `%%local`, `%push`/`%pop`, `%scope`, `%for`, typed error traps). |
| **Rung 3** | **512-Byte Freestanding x86 Boot Sector (`-f bin`)** | `bits 16` + `org 0x7c00` + BIOS print loop + `times 510-($-$$) db 0` + `dw 0xaa55` verified **byte-for-byte identical** (`512` bytes, SHA-256 match) to `nasm -f bin`. |
| **Rung 4** | **SysV AMD64 Crypto & AVX2 Kernel Library** | Clean-room x86-64 SHA-256, ChaCha20, and AVX2 `memchr`/`memcpy` written with `%proc` (`--abi-check=error`) + typed macros, linked into a `npkcee`-compiled C17 test runner and passing 10,000 randomized buffer vectors. |
| **Rung 5** | **Freestanding Nitpick Runtime (`npkrt` Assembly Parity)** | Assembles freestanding Linux x86-64 `_start`, `syscall`, and stack-switch routines, linked statically with **`npkld -static`** into a zero-libc executable passing full signal/stack stress tests. |
| **Rung 6** | **`noom` x86-64 Software Column/Span Kernel Lockstep** | Hot fixed-point `Q16.16` wall/floor inner loop of `noom` ("The Quiet Ward") written in `npkasm`, linked with `npkcee` C17 modules via `npkld`, matching `noom-npk` across all **720 tics (`digest=2102df0305e182c1`, 0 bytes diff)**. |
