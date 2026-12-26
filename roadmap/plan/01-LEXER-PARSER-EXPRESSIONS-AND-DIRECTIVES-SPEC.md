# 01 — NASM-Compatible Lexer, Effective-Address Algebra & Directives Specification

## 1. Lexical Grammar & Unified Token Model

Following `npkcee`'s simplification (`CHANGES.md` #6), `npkasm` uses **one unified `Tok` enum** across the preprocessor and parser:
- **Comments & Line Continuations**: `;` strips to physical EOL; trailing `\` joins physical lines during `SourcePool` ingest while recording a compact `LineMap` so diagnostics and DWARF `.debug_line` preserve true physical line numbers.
- **Numeric Literals**: Hex (`0x1f`, `1fh`, `$01f` when `$` is followed by digit), binary (`0b1010`, `1010_0011b`), octal (`0o77`, `77q`), decimal (`1_048_576`), and multi-byte character constants (`'ABCD'` packed little-endian into `uint64`, matching NASM).
- **Identifiers & Label Prefixes**: `[A-Za-z_.$?][A-Za-z0-9_.$?#@~]*`.
  - `foo:` sets the active non-local parent symbol `cur_global = "foo"`.
  - `.loop:` expands deterministically to `"foo.loop"` (error `NPKASM-SYN-012` if no preceding global label exists).
  - `..@17.done:` is the reserved namespace produced by macro-local `%%done`, leaving `cur_global` untouched so `.local` labels across macro calls never collide!

## 2. Strict NASM Memory vs Immediate Rule & Effective Address Algebra

1. **Zero MASM Ambiguity**:
   - `mov rax, table` loads the **64-bit address** of `table` (`movabs` or `R_X86_64_64` / `R_X86_64_32S`).
   - `mov rax, [table]` loads the **8-byte memory contents** at `table`.
2. **RIP-Relative Defaulting (`default rel` vs `default abs`)**:
   - Startup mode is `default abs` (for drop-in NASM compatibility; `--rel-default` or `default rel` switches to RIP-relative).
   - Under `default rel`, `[sym + disp]` with no base/index register encodes as `[rip + sym + disp]` (`Mod=00, R/M=101`, `R_X86_64_PC32`, `r_addend = disp - 4` adjusted for trailing immediate bytes!), unless overridden by `[abs sym]` or `fs:`/`gs:` segment prefixes (segment-prefixed TLS accesses like `[fs:0]` stay absolute offset `0`, matching NASM!).
3. **Linear Effective Address Reducer**:
   - Arbitrary linear expressions inside `[...]` reduce to `(base_reg, index_reg, scale ∈ {1,2,4,8}, sym_plus, sym_minus, const_disp)`:
   - `[rax*2]` normalizes to `[base=none, index=rax, scale=2, disp=0]`; `[rax + rax]` normalizes to `[base=rax, index=rax, scale=1]`; `[rsp*1 + rbx]` swaps to `[base=rsp, index=rbx, scale=1]` because `rsp` (`0b100`) cannot occupy the SIB `index` slot!
   - Same-section symbol differences `(label_b - label_a)` fold to exact integer constants during relaxation once offsets stabilize; cross-section differences emit `NPKASM-EXP-009`.

## 3. Data, Reservation, Struct & Section Directives

- **Initialized Data & Reservation**:
  - `db` (1B, accepts UTF-8 strings + byte lists), `dw` (2B), `dd` (4B), `dq` (8B), `dt` (10B), `do` (16B), `dy` (32B).
  - `resb`, `resw`, `resd`, `resq`, `rest`, `reso`, `resy` (valid in `SHT_NOBITS` `.bss` or inside `struc` definitions).
  - `equ`: binds a symbol to a constant or section-relative offset (`msg_len equ $ - msg`).
  - `times <count> <stmt>` & `incbin "path"[, offset[, len]]` (resolved relative to including file directory then `-I` paths via `nfs.open_beneath`).
  - `align <pow2>[, <pad_insn>]` / `alignb <pow2>`: emits multi-byte Intel SDM canonical NOPs (`1..9` bytes: `90`, `66 90`, `0F 1F 00`, ..., `66 0F 1F 84 00 00 00 00 00`) in executable sections and `0x00` in data sections.
- **First-Class `struc` / `endstruc` & `istruc` / `at` / `iend`**:
  - Implemented natively in the parser/preprocessor so `struc Point` defines `Point` (`0`), `Point.x`, `Point.y`, and `Point_size`, while `istruc Point` / `at Point.y, dd 10` / `iend` zero-pads skipped offsets automatically and errors (`NPKASM-STR-004`) if fields are out of offset order or overflow field bounds.
- **Sections & ELF Symbol Directives**:
  - `section <name> [progbits|nobits] [alloc|noalloc] [exec|noexec] [write|nowrite] [align=N]` (with built-in defaults for `.text`, `.rodata`, `.data`, `.bss`, `.tdata`, `.tbss`, `.note.*`, `.init_array`, `.fini_array`).
  - `global sym[:function|:data] [size] [hidden|protected|internal]`, `extern sym`, `weak sym`, `common sym size[:align]`.
