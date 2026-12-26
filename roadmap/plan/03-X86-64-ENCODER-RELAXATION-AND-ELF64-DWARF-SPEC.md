# 03 — x86-64 Table-Driven Encoder, Monotonic Relaxer & ELF64/DWARF v5 Specification

## 1. Compact Table-Driven x86-64 Instruction Encoder (`src/encode/x86_64.npk`)

Every instruction mnemonic maps to a slice of `InsnDesc` rows in a flat static table (sorted by mnemonic `SymId` and operand specificity so `al/ax/eax/rax, imm` short forms match before generic `r/m, imm`):

```
InsnDesc {
  mnemonic: SymId,
  ops: OperandPat[4],      // Reg8/16/32/64, Rm8..64, Imm8s, Imm8, Imm16, Imm32s, Imm32, Imm64, Xmm, Ymm, XmmMem, YmmMem, Rel8, Rel32
  enc_mode: EncMode,       // Legacy, RexW, Vex2Or3, Lockable
  mand_pfx: uint8,         // 0x00, 0x66, 0xF2, 0xF3
  map_sel: uint8,          // 0 (1-byte), 1 (0F), 2 (0F 38), 3 (0F 3A)
  opcode: uint8,
  modrm_kind: ModRmKind,   // None, SlashR, SlashDigit(0..7), PlusRegLow3
  imm_kind: ImmKind,       // None, Ib, Iw, Id, Iq, Rel8, Rel32
  default_64: bool         // true for push/pop/call/jmp/jcc/ret/enter/leave (no REX.W needed!)
}
```

### Mandatory x86-64 Encoding Corner Cases (Hardware-Critical)
1. **Prefix Emission Order**: `[LOCK/REP F0/F2/F3]` -> `[Segment 2E/3E/26/64(FS)/65(GS)/36]` -> `[Operand-size 66]` -> `[Address-size 67]` -> `[REX 40..4F]` (or `[VEX C5/C4]`, never combined with `REX`/`66`/`F2`/`F3`!) -> `Opcode` -> `ModR/M` -> `SIB` -> `Disp` -> `Imm`.
2. **`REX` + High-Byte Register Hard Rejection**:
   - Uniform low-8 registers (`spl`=4, `bpl`=5, `sil`=6, `dil`=7) force emission of `0x40` bare `REX` even when `W=R=X=B=0`.
   - High-8 registers (`ah`=4, `ch`=5, `dh`=6, `bh`=7) **cannot** coexist with any `REX` prefix (`mov ah, r8b` or `mov sil, ah` -> diagnostic `NPKASM-ENC-004` naming both operands).
3. **`ModR/M` & `SIB` Hardware Exceptions**:
   - Base register `(reg_id & 7) == 4` (`rsp` or `r12`): **must** emit `SIB` (`0x24` = `scale=00, index=100, base=100` when unindexed).
   - Base register `(reg_id & 7) == 5` (`rbp` or `r13`) with `disp == 0` and no symbol relocation: **must** use `Mod = 0b01` with `disp8 = 0x00` (because `Mod=00, R/M=101` means `[rip + disp32]` without SIB, or `[disp32]` with SIB!).
   - RIP-relative `[rip + sym + addend]`: `Mod = 0b00, R/M = 0b101` + 4-byte `disp32`; ELF relocation `r_addend = addend - (4 + imm_bytes_after_disp)`! (Forgetting `- imm_bytes_after_disp` on `cmp dword [rip + flag], 1` is a classic assembler bug; `npkasm` deducts `4 + trailing_imm_len` systematically!)
4. **2-Byte (`0xC5`) vs 3-Byte (`0xC4`) VEX Selection**:
   - Emit 2-byte `0xC5 [~R | ~vvvv<<3 | L<<2 | pp]` whenever `!X && !B && !W && map_sel == 1 (0x0F)`.
   - Otherwise emit 3-byte `0xC4 [~R | ~X<<1 | ~B<<2 | map_sel] [W<<7 | ~vvvv<<3 | L<<2 | pp]`.
   - Covers AVX/AVX2 (`vmovdqa`, `vmovdqu`, `vpxor`, `vpaddb/w/d/q`, `vpcmpeqb`, `vpmovmskb`, `vpbroadcastb/d/q`, `vzeroupper`) and BMI1/BMI2 (`andn`, `bextr`, `blsi`, `blsmsk`, `blsr`, `tzcnt`, `lzcnt`, `bzhi`, `pdep`, `pext`, `rorx`, `sarx`, `shlx`, `shrx`).

## 2. Monotonic Multi-Pass Relaxation Engine (`src/layout/relax.npk`)

1. **Pass 0 (Optimistic Sizing)**: Every local intra-section `jmp`/`jcc` without an explicit `near` keyword starts with `is_wide = false` (`rel8`: 2 bytes for `eb`/`7x`), while external/cross-section branches start `is_wide = true` (`rel32`: 5 bytes for `e9`, 6 bytes for `0f 8x`).
2. **Pass `k >= 1` (Monotone Widening)**:
   - Re-evaluate section byte offsets, `align` padding lengths, `times` counts, and label addresses.
   - For every branch `i`, compute `delta = target_off - (insn_off + insn_size)`. If `!insn[i].is_wide` and `(delta < -128 || delta > 127)`, set `insn[i].is_wide = true` (**monotone latch: never resets to `false`**).
   - Repeat until a full pass flips `0` latches **and** all label offsets match the previous pass.
3. **Guaranteed Termination**: Because `N` branch latches can flip `false -> true` at most `N` times, convergence takes `2..5` passes on normal code. Only pathological negative-feedback directives like `times (16 - ($ - $$))` shrinking when an upstream branch widens can oscillate; `--relax-max-passes=32` halts cleanly and pinpoints the oscillating `times`/`align` line (`NPKASM-LAY-003`).

## 3. ELF64 `.o`, Relocations, `.eh_frame` CFI & DWARF v5 `.debug_line`

- **ELF64 Relocatable Object (`ET_REL`, `EM_X86_64 = 62`)**:
  - Deterministic section order: `[0] NULL`, user content sections (`.text`, `.rodata`, `.data`, `.bss`, etc.), `[.eh_frame]`, `[.debug_line]`, `.rela.<sec>` (`SHT_RELA`, `sh_link = .symtab`, `sh_info = target_sec`), `.symtab` (all `STB_LOCAL` symbols first including `STT_FILE` and `STT_SECTION` symbols, `sh_info = first_global_idx`), `.strtab`, `.shstrtab`.
  - Complete relocation emission (`Elf64_Rela` with explicit `r_addend`): `R_X86_64_64` (`1`), `R_X86_64_PC32` (`2`), `R_X86_64_GOT32` (`3`), `R_X86_64_PLT32` (`4`, used for `call extern_fn` and `jmp extern_fn`), `R_X86_64_GOTPCREL` (`9`, `sym wrt ..gotpcrel`), `R_X86_64_32` (`10`), `R_X86_64_32S` (`11`), `R_X86_64_GOTTPOFF` (`22`, `wrt ..gottpoff`), `R_X86_64_TPOFF32` (`23`, `wrt ..tpoff`).
- **DWARF v5 `.debug_line` (`-g`)**:
  - Self-contained DWARF v5 line-number program header (`version = 5`, `address_size = 8`, `LNCT_path` directory/file tables) + state-machine opcodes (`DW_LNE_set_address` with `R_X86_64_64` to `.text`, `DW_LNS_advance_pc`, `DW_LNS_advance_line`, `DW_LNS_copy`, `DW_LNE_end_sequence`) so GDB steps line-by-line through `.asm` files!
- **Flat Binary (`-f bin`) & Annotated Listing (`-l`)**:
  - `-f bin` honors `org <base_vma>`, supports `bits 16` / `bits 32` / `bits 64`, lays out initialized sections contiguously with zero-fill alignment gaps, and rejects unresolved `extern` symbols (`NPKASM-OUT-002`).
