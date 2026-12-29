# 03 — Encoder, Layout, ELF64, Unwind & Line Tables

## 1. Instruction rows

One row is one form of one instruction. A row says everything the encoder needs, so no instruction needs code of its own.

```
InsnDesc {
  mnemonic: MnemId,          // a fixed number from the table's own list, not an interned symbol
  modes: uint8,              // bit 0: 16-bit, bit 1: 32-bit, bit 2: 64-bit
  feature: CpuFeature,       // Base, Sse2 … Sse42, Avx, Avx2, Bmi1, Bmi2, Lzcnt, Popcnt …
  ops: OperandPat[4],        // what each operand accepts
  route: OperandRoute[4],    // where each operand goes: ModRmReg, ModRmRm, VexVvvv, OpcodeLow3,
                             //   Imm0, Imm1, VexIs4, Fixed (named by the opcode, as al or cl)
  enc: EncKind,              // Legacy, Vex
  prefix: uint8,             // mandatory 00, 66, F2 or F3
  map: uint8,                // 0 one byte, 1 0F, 2 0F38, 3 0F3A
  opcode: uint8,
  modrm: ModRmKind,          // None, SlashR, SlashDigit(0..7)
  imm: ImmKind[2],           // each None, Ib, IbSigned, Iw, Id, IdSigned, Iq, Rel8, Rel16, Rel32
  opsize: OpSize,            // O16, O32, O64 (REX.W), Default64, Fixed
  vex_w: VexW,               // W0, W1, WIG
  vex_l: VexL,               // L0, L1, LIG
  vvvv: VvvvUse,             // Used, or Unused (the field must then be 1111b)
  allow: uint8               // bit 0: lock, bit 1: rep, bit 2: repne; lock also needs a memory destination
}
```

- `OpcodeLow3` is separate from ModR/M: `push r8` has no ModR/M, and `bswap` has neither.
- Two immediates are in order, so `enter 16, 0` is `C8 10 00 00` (`Iw`, then `Ib`).
- `Default64` means that the 64-bit form needs no REX.W and that there's no 32-bit form in 64-bit mode (`push`, `pop`, `call`, `jmp`, `ret`, `leave`, `enter`). It isn't said of `jcc`, `loop` or `jrcxz`, which have only a displacement.
- `MnemId` values are written in the table's source and never change meaning between runs.

### Choosing a form

1. Take the rows for the mnemonic, mode and enabled features whose patterns accept the operands.
2. Of those take the shortest encoding. If two have the same length, take the one that's first in the table.
3. `strict byte|word|dword|qword` on an operand limits the candidates to rows that keep that width.

So `add eax, 1` is `83 C0 01` and not the five-byte accumulator form, `add eax, 1000` is `05 E8 03 00 00`, and `add al, 1` is `04 01`. `mov rax, 1` is `B8 01 00 00 00`: writing the lower half clears the upper one, and the table has a row for it. An immediate accepts `IbSigned` when sign-extending the byte gives back the operand's value at the operand's size. If no row fits, the message names the operand that no row accepts.

The table's order is part of the contract, and the 25,000 differential cases (doc 04) are what keep it right.

## 2. Encoding rules

1. **Order of bytes.** `F0`/`F2`/`F3`, segment, `66`, `67`, then REX and the opcode, or VEX and the opcode, then ModR/M, SIB, displacement, immediates. REX comes directly before the opcode or its `0F`. An instruction with VEX may have a segment prefix and `67`, and never `66`, `F0`, `F2`, `F3` or REX.
2. **REX** is `0100WRXB`. `spl`, `bpl`, `sil` and `dil` need one even when all four bits are 0. `ah`, `ch`, `dh` and `bh` can't be used with one: `NPKASM-ENC-004` names both operands.
3. **ModR/M and SIB**, for 32- and 64-bit addresses only:
   - A base whose low three bits are 100 (`rsp`, `r12`) needs a SIB. Without an index the SIB's index field is 100.
   - Index field 100 with `REX.X = 0` means no index. With `REX.X = 1` it's `r12`.
   - A base whose low three bits are 101 (`rbp`, `r13`) can't have `mod = 00`, so a zero displacement is written as one byte.
   - `mod = 00, r/m = 101` without SIB is RIP-relative in 64-bit mode and an absolute 32-bit address otherwise. In a SIB, base 101 with `mod = 00` means no base and a 32-bit displacement.
   - An address with no register that isn't RIP-relative uses the SIB form (`04 25`) in 64-bit mode.
4. **16-bit addresses** have no SIB. `r/m` 000 to 111 is `[bx+si] [bx+di] [bp+si] [bp+di] [si] [di] [bp] [bx]`, and `mod = 00, r/m = 110` is a 16-bit address with no register, so `[bp]` alone takes `mod = 01` with a zero byte.
5. **VEX.** The bits written "not" hold the inverse of the value, taken inside their own width.

| | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| after `C5` | not R | not v3 | not v2 | not v1 | not v0 | L | p1 | p0 |
| after `C4`, first | not R | not X | not B | m4 | m3 | m2 | m1 | m0 |
| after `C4`, second | W | not v3 | not v2 | not v1 | not v0 | L | p1 | p0 |

   In numbers: `C5` is followed by `(R?0:80h) | ((~v & 15) << 3) | (L?4:0) | pp`. `C4` is followed by `(R?0:80h) | (X?0:40h) | (B?0:20h) | map` and then `(W?80h:0) | ((~v & 15) << 3) | (L?4:0) | pp`. `pp` is 0, 1, 2, 3 for no prefix, `66`, `F3`, `F2`. An unused `vvvv` is written as 1111b.

   The two-byte form is used when X, B and W are 0 and the map is 1. For a WIG row W counts as 0.
6. **`tzcnt`, `lzcnt` and `popcnt` aren't VEX instructions.** They're `F3 0F BC`, `F3 0F BD` and `F3 0F B8`, with REX between the F3 and the 0F. `lzcnt` has a CPU flag of its own.

### Known answers

NASM 2.16.01 writes these bytes, and they agree with the diagrams above.

| Source | Bytes | What it settles |
| :--- | :--- | :--- |
| `vpxor ymm1, ymm2, ymm3` | `C5 ED EF CB` | two-byte VEX, L, pp, vvvv |
| `vpxor ymm9, ymm2, ymm3` | `C5 6D EF CB` | R alone still fits in two bytes |
| `vpxor ymm1, ymm2, ymm11` | `C4 C1 6D EF CB` | B needs three bytes |
| `vpxor ymm1, ymm2, [rax+r12*4]` | `C4 A1 6D EF 0C A0` | X, and `r12` as an index |
| `andn rax, rbx, rcx` | `C4 E2 E0 F2 C1` | map 2 and W |
| `shlx rax, rbx, rcx` | `C4 E2 F1 F7 C3` | vvvv is the third operand here |
| `rorx rax, rbx, 5` | `C4 E3 FB F0 C3 05` | map 3, unused vvvv, an immediate |
| `tzcnt rax, rbp` | `F3 48 0F BC C5` | not VEX |
| `lzcnt rax, rbp` | `F3 48 0F BD C5` | not VEX |
| `mov rax, [r13+r12]` | `4B 8B 44 25 00` | REX.X and REX.B with the 101 rule |
| `enter 16, 0` | `C8 10 00 00` | two immediates |
| `jmp near $+300` (`bits 16`) | `E9 29 01` | a 16-bit displacement |
| `mov eax, [ebx+esi]` (`bits 16`) | `66 67 8B 04 33` | both size prefixes |

## 3. Layout

### 3.1 What layout decides

A **latch** is one choice between a short and a long form that depends on an address: a branch (`rel8` or `rel32`; `rel16` in 16-bit mode), a displacement (`disp8` or `disp32`) or an immediate (`Ib` or its long form) whose value contains a difference of labels. Each starts short. A latch goes from short to long and never back.

- A branch to an external symbol, to another section, or with `near` starts long and stays so.
- A branch with `short`, and every `loop`, `loope`, `loopne` and `jrcxz`, has no long form. If its target isn't within reach at the end, that's `NPKASM-LAY-004`.
- A displacement or immediate with a relocation is always long.

### 3.2 One pass

A pass goes through the statements once in order and gives each an offset, using the current latches. Every `times`, `resb`, `align`, `incbin` and `org` count is a critical expression, so it uses only labels above it, whose offsets this same pass has already set. The pass's result therefore depends on the latches alone, and running it again changes nothing.

After the pass every short latch is tested against the new offsets. Those that don't fit become long. If none does, layout is finished.

### 3.3 Why it ends

There are finitely many latches, each changes at most once, and every pass but the last changes at least one. So with N latches there are at most N + 1 passes. In the final layout every short form has been tested against the offsets that are written.

Nothing better than N + 1 holds in general. Take 34 short jumps placed 100 bytes apart, each aimed 129 bytes from its own start and the last one 130. Only the last is out of reach at first. Making it long pushes the one before out of reach, and so on: 34 changing passes and one more. A limit of 32 passes would refuse that correct program.

### 3.4 The limit on work

`--relax-max-passes` (default 64) limits work and never refuses a program. When it's reached, every latch that is still short and isn't forced short becomes long at once, and one more pass finishes. `-w+relax-limit` says so. The output is right, and a few bytes longer than it could be.

There's no "oscillating `times`" diagnostic, because §3.2 leaves nothing that can oscillate. The forward reference that would cause it, such as `times (16-(end-$$)) db 0` above `end:`, is refused where it stands (`NPKASM-EXP-011`).

### 3.5 Last checks

After the last pass each field is checked: every `rel8`, `rel16`, `rel32`, `disp8` and `disp32` holds its value, and no section or file is longer than 2³¹ − 1 bytes.

## 4. ELF64 objects

### 4.1 Relocations

`P` is where the field stands, `S` the symbol, `A` the addend. For an instruction targeting a symbol relative to RIP, subtract 4 and the number of immediate bytes that follow the field from the written offset. For an explicit difference like `sym-$`, add the field offset back to the difference's constant part. All items on the line share one `$`, but each has its own `P`. The field itself holds zero and the RELA record carries the full addend.

| Type | Source | Field | Value and check by the linker |
| :--- | :--- | :--- | :--- |
| `R_X86_64_64` (1) | `dq sym`; `mov r64, sym` | 8 | S+A |
| `R_X86_64_PC32` (2) | `[rel sym]`; `call`, `jmp`, `jcc sym`; `dd sym-$` | 4 | S+A−P, signed 32 |
| `R_X86_64_PLT32` (4) | `call`, `jmp sym wrt ..plt` | 4 | L+A−P, signed 32 |
| `R_X86_64_GOTPCREL` (9) | `[rel sym wrt ..got]` | 4 | G+GOT+A−P, signed 32 |
| `R_X86_64_32` (10) | `dd sym`, `mov r32, sym`, `[r32+sym]` | 4 | S+A, unsigned 32 |
| `R_X86_64_32S` (11) | `[abs sym]`, `[r64+sym]`, `mov r64, dword sym`, `push sym` | 4 | S+A, signed 32 |
| `R_X86_64_GOTTPOFF` (22) | `[rel sym wrt ..gottpoff]` | 4 | signed 32 |
| `R_X86_64_TPOFF32` (23) | `[fs:sym wrt ..tpoff]` | 4 | signed 32 |
| `R_X86_64_PC64` (24) | `dq sym-$` | 8 | S+A−P |

These nine are all that `npkasm` writes. `RelNone` in the contract is a marker for "no relocation" and never reaches a file. `R_X86_64_GOT32` (3) isn't written: no source form in the profile needs it. A relocation of 8 or 16 bits (`dw sym`, `jmp short extern`), the general- and local-dynamic TLS forms and every other type are refused by name.

- Ordinary relocations against local, global and hidden definitions name the section symbol and include the definition's offset in the addend. Weak, external and common references name the symbol itself.
- Explicit `wrt` relocations always name the symbol itself, even for a definition in the same section. The linker selects a PLT entry, GOT slot or TLS offset for that symbol. AT-16 checks this distinction against NASM 3.01 and GNU `as` 2.46.
- Ordinary PC-relative references within one section are resolved during assembly, except for weak symbols (doc 01 §1). This includes differences in data.
- `NPKASM-REL-002` means the final addend exceeds the field's range. Signed dwords accept −2³¹ through 2³¹−1. `R_X86_64_32` accepts −2³¹ through 2³²−1 so that offsets such as `sym-1` work. Both eight-byte types accept any 64-bit pattern. The linker checks the final relocated value separately.

### 4.2 The file

- `ET_REL`, `EM_X86_64`, section 0 null. Then the content sections in the order of their first appearance, `.eh_frame`, the debug sections, one `.rela.*` for each section that needs one, `.symtab`, `.strtab`, `.shstrtab`. An empty section that the source names is kept.
- Each section has the type, flags, alignment and entry size of doc 01 §6. NOBITS has a size and no bytes. `.rela.*` has entry size 24, `sh_link` the symbol table, `sh_info` its target and the flag `SHF_INFO_LINK`. `.symtab` has entry size 24 and `sh_info` the index of the first symbol that isn't local. Weak symbols count as not local.
- Symbols: null, `STT_FILE` (index `SHN_ABS`), a section symbol for each content section, local labels, then global, weak, undefined and common ones in the order of the source. `equ` symbols are `SHN_ABS`; `common` ones are `SHN_COMMON` with the alignment as value.
- 65,280 sections or more are refused (`NPKASM-OUT-004`).
- `.note.GNU-stack` with no flags is added unless the source has one, so that a linked program doesn't get an executable stack. It's class T: NASM adds none.

### 4.3 Unwind tables

- `.eh_frame` is written when the file has at least one `%proc`, with or without `-g`. `--no-eh-frame` leaves it out. Ordinary labels get no unwind records.
- One CIE per file: version 1, augmentation `zR`, code alignment 1, data alignment −8, return address register 16, pointer encoding `pcrel|sdata4` (`1B`), and the first rules `DW_CFA_def_cfa rsp, 8` and `DW_CFA_offset rip, 1`. Padded with `DW_CFA_nop` to a multiple of 8.
- One FDE per `%proc`: the start is an `R_X86_64_PC32` against the text section's symbol, the length a plain number. The rules follow the ABI state of doc 02 §4: `DW_CFA_advance_loc*` to the end of each instruction that changes something, then `def_cfa_offset`, `def_cfa_register` or `offset`. DWARF register numbers are `rax` 0, `rdx` 1, `rcx` 2, `rbx` 3, `rsi` 4, `rdi` 5, `rbp` 6, `rsp` 7, `r8`–`r15` 8–15.
- The section ends without a zero terminator; the linker and CRT add it.

### 4.4 Line tables (`-g`)

A line table alone isn't enough. GDB 15 finds the lines of a linked program with DWARF 5 from GNU `as`; with the `.debug_info`, `.debug_abbrev` and `.debug_aranges` taken out and the line table left in, it says "No line number information available". So `-g` writes:

| Section | Contents |
| :--- | :--- |
| `.debug_abbrev` | one abbreviation, a compile unit without children |
| `.debug_info` | one DWARF 5 compile unit: `DW_AT_stmt_list`, `DW_AT_name`, `DW_AT_comp_dir`, `DW_AT_producer`, `DW_AT_language` (`DW_LANG_Mips_Assembler`), and `low_pc`/`high_pc`, or `DW_AT_ranges` when there's code in more than one section |
| `.debug_line` | the DWARF 5 line program |
| `.debug_line_str`, `.debug_str` | its strings |
| `.debug_aranges` | one range for each section with code |
| `.debug_rnglists` | only with more than one code section |

- **Header.** Version 5, address size 8, minimum instruction length 1, `line_base` −5, `line_range` 14, `opcode_base` 13. Directory 0 is the compile directory and file 0 the main source. Directories have `DW_LNCT_path` as `line_strp`; files have `DW_LNCT_path` and `DW_LNCT_directory_index` as `udata`.
- **Program.** One sequence for each section with code: `set_address` with `R_X86_64_64` against that section's symbol, rows, `end_sequence` at its end. A row is written at each instruction whose line differs from the one before, with `is_stmt` set.
- **Which line.** An instruction from a macro belongs to the line of the outermost call. `--debug-macros=body` gives the line in the macro's body instead. Included files are files of their own.
- `DW_AT_comp_dir` and names are written as `--debug-prefix-map` leaves them, so that builds in two directories can be the same.

The emitter for objects owns all fixups. The two debug writers hand it bytes and a list of `(offset, kind, symbol, addend)`.

## 5. Flat files (`-f bin`)

- `org n` sets the address of the first byte. It adds nothing to the file. Once only, before any code.
- Order in the file: `.text`, then other PROGBITS sections in the order of the source, each at the next multiple of its alignment (4 unless it says otherwise), gaps filled with zeros. NOBITS sections come after the last byte: they have addresses and no bytes. A label's address is `org` plus its offset in that order.
- `extern`, `common`, `global`, `wrt` and `-g` are errors here (`NPKASM-OUT-002`). An address must fit its field: `dw label` needs one below 65,536.
- `bits 16` and `bits 32`: the default sizes change, a `66` or `67` is added for the other size, near branches are `rel16` in 16-bit code, and REX, VEX with 64-bit registers and RIP-relative addresses are refused.

## 6. Listings (`-l`)

The layout is the reference's, so the same source can be compared line by line:

```
     8                                  m 5
     6 00000003 B805000000          <1>  mov eax,%1
     9 00000008 07<rep 3h>              times 3 db 7
    10 0000000B 616263646566676869-     db "abcdefghijklmnopqrstu"
    10 00000014 6A6B6C6D6E6F707172-
```

Columns: line number, right-aligned to 6; section offset in 8 hex digits; up to 9 bytes, with `-` when more follow, and a field under a relocation is never split over two lines; the macro depth as `<n>`; the source line. Bytes under a relocation are in `[ ]` when absolute and in `( )` when relative. A line from a macro has the line number it has in the macro's body.
