#!/usr/bin/env python3
"""AT-21 (WP-34, doc 04 section 2.2): Differential comparison against NASM 3.01.

Generates 25,000 seeded sources (1,000 with --quick) covering:
  - every 64-bit row of the live instruction table (register and memory forms),
  - every base and index register with displacements 0, 1, -128, 127, 128, -129
    and a symbol,
  - relocations, local branches, data directives, and classic macros,
plus 2,000 refusal cases (200 with --quick) that NASM refuses.

Bytes and (offset, type, symbol_or_section, addend) must equal NASM's exactly
for class S; any mismatch is automatically minimized and saved as a fixture.
"""

import argparse
import concurrent.futures
import os
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from at25_thin import ROOT, ObjectFile, tool

NPKASM = ROOT / "build" / "npkasm"
DUMP_ROWS = ROOT / "build" / "dump_rows.O0"
SPEC_PATH = ROOT / "src" / "contracts" / "encoder_spec.npk"
FAIL_DIR = ROOT / "tests" / "diff_failures"

GPR8_LO = ["al", "cl", "dl", "bl", "spl", "bpl", "sil", "dil",
           "r8b", "r9b", "r10b", "r11b", "r12b", "r13b", "r14b", "r15b"]
GPR8_NOREX = ["al", "cl", "dl", "bl", "ah", "ch", "dh", "bh"]
GPR16 = ["ax", "cx", "dx", "bx", "sp", "bp", "si", "di",
         "r8w", "r9w", "r10w", "r11w", "r12w", "r13w", "r14w", "r15w"]
GPR32 = ["eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi",
         "r8d", "r9d", "r10d", "r11d", "r12d", "r13d", "r14d", "r15d"]
GPR64 = ["rax", "rcx", "rdx", "rbx", "rsp", "rbp", "rsi", "rdi",
         "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15"]
GPR64_IDX = [r for r in GPR64 if r != "rsp"]
GPR32_IDX = [r for r in GPR32 if r != "esp"]
XMM = [f"xmm{i}" for i in range(16)]
YMM = [f"ymm{i}" for i in range(16)]
SEGS = ["es", "ss", "ds", "fs", "gs"]  # cs is invalid as mov dest

DISPS = [0, 1, -128, 127, 128, -129]

MEM_SIZE_PREFIX = {
    "Rm8": "byte", "Mem8": "byte",
    "Rm16": "word", "Mem16": "word",
    "Rm32": "dword", "Mem32": "dword",
    "Rm64": "qword", "Mem64": "qword",
    "RmXmm": "oword", "MemXmm": "oword",
    "RmYmm": "yword", "MemYmm": "yword",
    "Mem": "",
    "MemMoffs": "",
}

# Explicit class T table (doc 03 s.2 & README): npkasm emits legacy prefixes
# in canonical order (F0/F2/F3, segment, 66, 67, mandatory F2/F3), whereas
# NASM 3.01 may permute those exact legacy prefix bytes (e.g. 67 66, 64 F0,
# 67 F0, 66 F2). Accept ONLY identical legacy-prefix multisets where npkasm
# obeys doc 03 s.2 order and every non-prefix byte matches identically.
LEGACY_PFX = frozenset((0xF0, 0xF2, 0xF3, 0x26, 0x2E, 0x36, 0x3E, 0x64, 0x65, 0x66, 0x67))
SEG_PFX = frozenset((0x26, 0x2E, 0x36, 0x3E, 0x64, 0x65))


def _npk_prefix_order_ok(pfxs):
    # Stage: 0=lock/rep(F0/F2/F3), 1=seg, 2=66, 3=67, 4=mandatory F2/F3.
    stage = 0
    for b in pfxs:
        if b == 0xF0:
            s = 0
        elif b in SEG_PFX:
            s = 1
        elif b == 0x66:
            s = 2
        elif b == 0x67:
            s = 3
        elif b in (0xF2, 0xF3):
            s = 0 if stage == 0 else 4
        else:
            return False
        if s < stage:
            return False
        stage = s
    return True


def is_class_t_prefix_order(nasm_bytes, npk_bytes):
    if len(nasm_bytes) != len(npk_bytes) or len(nasm_bytes) < 2:
        return False
    n = len(nasm_bytes)
    i = 0
    matched_any = False
    while i < n:
        if nasm_bytes[i] == npk_bytes[i]:
            i += 1
            continue
        # Back up across any preceding matching legacy prefix bytes (e.g. matching seg).
        start = i
        while start > 0 and nasm_bytes[start - 1] in LEGACY_PFX and nasm_bytes[start - 1] == npk_bytes[start - 1]:
            start -= 1
        end = i
        while end < n and nasm_bytes[end] in LEGACY_PFX and npk_bytes[end] in LEGACY_PFX:
            end += 1
        if end - start < 2 or end - start > 5:
            return False
        p_nasm = nasm_bytes[start:end]
        p_npk = npk_bytes[start:end]
        if sorted(p_nasm) != sorted(p_npk) or not _npk_prefix_order_ok(p_npk):
            return False
        matched_any = True
        i = end
    return matched_any


def load_mnem_names():
    names = {}
    for m in re.finditer(r'pub fixed MnemId:MNEM_([A-Z0-9]+)\s*=\s*MnemId\{\s*i:\s*(\d+)i64\s*\};',
                         SPEC_PATH.read_text()):
        names[int(m.group(2))] = m.group(1).lower()
    return names


def load_rows():
    if not DUMP_ROWS.exists():
        subprocess.run([str(ROOT / "scripts" / "build.sh"), "tests/dump_rows.npk", "-O0"],
                       check=True, capture_output=True)
    out = subprocess.run([str(DUMP_ROWS)], check=True, capture_output=True, text=True).stdout
    names = load_mnem_names()
    rows = []
    for line in out.splitlines():
        parts = line.split()
        idx, mid, modes, enc, osz, allow, ops_s, imms_s = parts
        ops = [o for o in ops_s.split(",") if o != "None"]
        imms = imms_s.split(",")
        rows.append(dict(
            idx=int(idx),
            mnem=names[int(mid)],
            modes=int(modes),
            enc=enc,
            opsize=osz,
            allow=int(allow),
            ops=ops,
            imms=imms,
        ))
    return rows


def pick_imm(rng, kind, mnem=""):
    if kind == "IbOne":
        return "1"
    if kind == "Ib":
        if mnem in ("shl", "shr", "sar", "rol", "ror", "rcl", "rcr", "shld", "shrd", "bt", "bts", "btr", "btc", "rorx"):
            return str(rng.choice([0, 1, 2, 7, 15, 31]))
        if mnem in ("cmpps", "cmppd", "cmpss", "cmpsd", "vcmpps", "vcmppd", "vcmpss", "vcmpsd"):
            return str(rng.choice([0, 1, 2, 5, 7]))
        if mnem in ("vextractf128", "vinsertf128"):
            return str(rng.choice([0, 1]))
        return str(rng.choice([0, 1, 2, 5, 13, 0x1B, 0x7F, 0xFF]))
    if kind == "IbSigned":
        return str(rng.choice([0, 1, -1, 42, 127, -128]))
    if kind == "Iw":
        return str(rng.choice([0, 1, 128, 300, 0x1234, 0x7FFF, 0xFFFF]))
    if kind == "Id":
        return str(rng.choice([0, 1, 128, 1000, 0x12345678, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]))
    if kind == "IdSigned":
        return str(rng.choice([0, 1, -1, 128, -129, 0x12345678, 0x7FFFFFFF, -0x80000000]))
    if kind == "Iq":
        return str(rng.choice([0x100000000, 0x123456789ABCDEF0, -0x100000001]))
    if kind == "Rel8":
        return ".L_short"
    if kind == "Rel32":
        return "ext_sym"
    return "1"


def make_ea(rng, allow_32=False, allow_rel=True, allow_seg=True):
    kind = rng.randrange(12)
    seg = ""
    if allow_seg and rng.randrange(12) == 0:
        seg = rng.choice(["fs:", "gs:"])
    if kind == 0 and allow_rel and not seg:
        d = rng.choice([0, 4, -8, 16])
        return f"[rel cell{d:+d}]" if d else "[rel cell]"
    if kind == 1 and allow_32:
        b = rng.choice(GPR32)
        d = rng.choice([0, 1, -128, 127, 128])
        return f"[{seg}{b}{d:+d}]" if d else f"[{seg}{b}]"
    if kind == 2:
        b = rng.choice(GPR64)
        return f"[{seg}{b}]"
    if kind == 3:
        b = rng.choice(GPR64)
        d = rng.choice(DISPS)
        return f"[{seg}{b}{d:+d}]" if d else f"[{seg}{b}]"
    if kind == 4:
        b = rng.choice(GPR64)
        ix = rng.choice(GPR64_IDX)
        sc = rng.choice([1, 2, 4, 8])
        d = rng.choice([0, 1, -128, 127, 128, -129])
        s = f"{b}+{ix}*{sc}" if sc > 1 else f"{b}+{ix}"
        return f"[{seg}{s}{d:+d}]" if d else f"[{seg}{s}]"
    if kind == 5:
        ix = rng.choice(GPR64_IDX)
        sc = rng.choice([2, 4, 8])
        d = rng.choice([0, 8, -16, 0x100])
        return f"[{seg}{ix}*{sc}{d:+d}]" if d else f"[{seg}{ix}*{sc}]"
    if kind == 6:
        b = rng.choice(GPR64)
        return f"[{seg}{b}+cell]"
    if kind == 7:
        return f"[{seg}abs 0x1234]"
    if kind == 8:
        b = rng.choice(["rsp", "rbp", "r12", "r13"])
        d = rng.choice([0, 1, -128, 127, 128, -129])
        return f"[{seg}{b}{d:+d}]" if d else f"[{seg}{b}]"
    if kind == 9:
        b = rng.choice(["r12", "r13", "rsp", "rbp"])
        ix = rng.choice(["r12", "r13", "rax", "rbx"])
        sc = rng.choice([1, 2, 4, 8])
        d = rng.choice([0, 16, -16])
        return f"[{seg}{b}+{ix}*{sc}{d:+d}]" if d else f"[{seg}{b}+{ix}*{sc}]"
    b = rng.choice(GPR64)
    d = rng.choice([0, 8, -8])
    return f"[{seg}{b}{d:+d}]" if d else f"[{seg}{b}]"


def fixed_reg_for(row):
    m = row["mnem"]
    osz = row["opsize"]
    if m in ("in", "out"):
        return {"Fixed": "al", "O16": "ax", "O32": "eax"}.get(osz, "eax")
    return {"Fixed": "al", "O16": "ax", "O32": "eax", "O64": "rax", "Default64": "rax"}[osz]


def instantiate_row(rng, row, want_mem=False):
    mnem = row["mnem"]
    # Skip moffs and seg-push/pop rows that aren't standard 64-bit / differ in NASM syntax.
    if any(p in ("MemMoffs", "FixedSegEs", "FixedSegCs", "FixedSegSs", "FixedSegDs") for p in row["ops"]):
        return None
    if mnem in ("jcxz", "jecxz"):
        return None
    # Skip 64-bit `in`/`out` port I/O or keep them? NASM supports `in al, 0x60` / `in al, dx` in 64-bit!
    # Check whether we need explicit memory size prefix.
    has_nonmem_sized_reg = any(
        p in ("Reg8", "Reg16", "Reg32", "Reg64", "RegXmm", "RegYmm", "FixedReg")
        for p in row["ops"]
    )
    # Certain instructions always need size prefixes on memory (movzx/movsx/movsxd/crc32/pmovsx/pmovzx/pinsr/pextr/etc.)
    always_size_mem = mnem in (
        "movzx", "movsx", "movsxd", "crc32", "push", "pop", "call", "jmp",
        "inc", "dec", "neg", "not", "mul", "imul", "div", "idiv",
        "shl", "shr", "sar", "rol", "ror", "rcl", "rcr",
        "bt", "bts", "btr", "btc", "seto", "setno", "setb", "setae",
        "sete", "setne", "setbe", "seta", "sets", "setns", "setp", "setnp",
        "setl", "setge", "setle", "setg",
        "cvtsi2ss", "cvtsi2sd", "vcvtsi2ss", "vcvtsi2sd",
        "vcvtpd2ps", "vcvtpd2dq", "vcvttpd2dq",
        "pinsrb", "pinsrw", "pinsrd", "pinsrq", "vpinsrb", "vpinsrw", "vpinsrd", "vpinsrq",
        "pextrb", "pextrw", "pextrd", "pextrq", "vpextrb", "vpextrw", "vpextrd", "vpextrq",
        "pmovsxbw", "pmovsxbd", "pmovsxbq", "pmovsxwd", "pmovsxwq", "pmovsxdq",
        "pmovzxbw", "pmovzxbd", "pmovzxbq", "pmovzxwd", "pmovzxwq", "pmovzxdq",
        "vpmovsxbw", "vpmovsxbd", "vpmovsxbq", "vpmovsxwd", "vpmovsxwq", "vpmovsxdq",
        "vpmovzxbw", "vpmovzxbd", "vpmovzxbq", "vpmovzxwd", "vpmovzxwq", "vpmovzxdq",
        "vbroadcastss", "vbroadcastsd", "vbroadcastf128",
        "mov", "add", "or", "adc", "sbb", "and", "sub", "xor", "cmp", "test",
    )
    # Instructions where NASM does NOT accept oword/yword size keyword (or prefers bare [ea]).
    no_vec_size_kw = mnem in (
        "lea", "clflush", "prefetchnta", "prefetcht0", "prefetcht1", "prefetcht2",
        "ldmxcsr", "stmxcsr", "vldmxcsr", "vstmxcsr",
        "movlps", "movhps", "movlpd", "movhpd", "vmovlps", "vmovhps", "vmovlpd", "vmovhpd",
        "movss", "movsd", "vmovss", "vmovsd",
        "cvtsd2ss", "cvtss2sd", "vcvtsd2ss", "vcvtss2sd",
        "cvtps2pd", "vcvtps2pd", "cvtdq2pd", "vcvtdq2pd",
        "vbroadcastss", "vbroadcastsd", "vbroadcastf128",
        "vpmovsxbw", "vpmovsxbd", "vpmovsxbq", "vpmovsxwd", "vpmovsxwq", "vpmovsxdq",
        "vpmovzxbw", "vpmovzxbd", "vpmovzxbq", "vpmovzxwd", "vpmovzxwq", "vpmovzxdq",
        "pmovsxbw", "pmovsxbd", "pmovsxbq", "pmovsxwd", "pmovsxwq", "pmovsxdq",
        "pmovzxbw", "pmovzxbd", "pmovzxbq", "pmovzxwd", "pmovzxwq", "pmovzxdq",
    )

    # Pick operands cleanly, avoiding AH/CH/DH/BH with REX (use GPR8_LO which is REX-safe).
    ops_out = []
    imm_idx = 0
    is_short_branch = False
    for op_i, p in enumerate(row["ops"]):
        if p == "Reg8":
            ops_out.append(rng.choice(GPR8_LO))
        elif p == "Reg16":
            ops_out.append(rng.choice(GPR16))
        elif p == "Reg32":
            ops_out.append(rng.choice(GPR32))
        elif p == "Reg64":
            ops_out.append(rng.choice(GPR64))
        elif p == "RegXmm":
            ops_out.append(rng.choice(XMM))
        elif p == "RegYmm":
            ops_out.append(rng.choice(YMM))
        elif p == "FixedReg":
            ops_out.append(fixed_reg_for(row))
        elif p == "RegCl":
            ops_out.append("cl")
        elif p == "FixedDx":
            ops_out.append("dx")
        elif p == "RegSeg":
            ops_out.append(rng.choice(SEGS))
        elif p == "FixedSegFs":
            ops_out.append("fs")
        elif p == "FixedSegGs":
            ops_out.append("gs")
        elif p == "Imm":
            ik = row["imms"][imm_idx] if imm_idx < len(row["imms"]) else "Ib"
            imm_idx += 1
            if ik == "Rel8":
                is_short_branch = True
            ops_out.append(pick_imm(rng, ik, mnem))
        elif p.startswith("Mem") or (p.startswith("Rm") and want_mem):
            ea = make_ea(rng, allow_32=(row["opsize"] != "O16" and row["enc"] == "Legacy"),
                         allow_rel=True, allow_seg=True)
            sz_kw = MEM_SIZE_PREFIX.get(p, "")
            if p in ("RmXmm", "MemXmm", "RmYmm", "MemYmm"):
                # For AVX conversions like vcvtpd2ps xmm0, oword/yword [rbx] we MUST state width.
                if mnem in ("vcvtpd2ps", "vcvtpd2dq", "vcvttpd2dq"):
                    ops_out.append(f"{sz_kw} {ea}")
                else:
                    ops_out.append(ea)
            elif no_vec_size_kw:
                ops_out.append(ea)
            elif sz_kw and (always_size_mem or not has_nonmem_sized_reg):
                ops_out.append(f"{sz_kw} {ea}")
            else:
                ops_out.append(ea)
        elif p == "Rm8":
            ops_out.append(rng.choice(GPR8_LO))
        elif p == "Rm16":
            ops_out.append(rng.choice(GPR16))
        elif p == "Rm32":
            ops_out.append(rng.choice(GPR32))
        elif p == "Rm64":
            ops_out.append(rng.choice(GPR64))
        elif p == "RmXmm":
            ops_out.append(rng.choice(XMM))
        elif p == "RmYmm":
            ops_out.append(rng.choice(YMM))
        else:
            return None

    # Special semantic guards where NASM refuses a register combination.
    if mnem == "mov" and len(ops_out) == 2 and ops_out[0] == "cs":
        ops_out[0] = "ds"
    if mnem in ("vmovsd", "vmovss") and len(ops_out) == 2 and not want_mem:
        return None  # NASM requires 3 operands for reg-reg vmovss/vmovsd
    if mnem == "movq" and want_mem and row["ops"] == ["RegXmm", "Rm64"]:
        return None  # covered by RegXmm, Mem64
    if mnem in ("vcvtsd2ss", "vcvtss2sd", "vcvtsi2ss", "vcvtsi2sd", "vsqrtss", "vsqrtsd",
                "vrcpss", "vrsqrtss", "vroundss", "vroundsd") and len(ops_out) == 2:
        return None  # VEX scalar 2-op shorthand not in NASM; 3-op row covers it
    if mnem in ("vextractps", "extractps") and want_mem:
        ops_out[0] = ops_out[0].replace("dword ", "")
    if mnem in ("pextrb", "vpextrb", "pinsrb", "vpinsrb") and want_mem:
        # NASM prefers `byte [ea]` for 8-bit mem.
        pass
    if mnem in ("vmovd", "movd", "vmovq", "movq") and want_mem:
        ops_out = [o.replace("oword ", "").replace("yword ", "") for o in ops_out]
    if mnem == "movsxd" and len(ops_out) == 2 and ops_out[1].startswith("dword "):
        pass
    if mnem == "xchg" and row["opsize"] == "O16" and row["ops"] == ["Rm16", "Reg16"] and want_mem:
        pass
    # Prefix coverage (lock / rep / repne) when allowed.
    pfx = ""
    if (row["allow"] & 1) and want_mem and row["ops"] and row["ops"][0].startswith("Rm") and rng.randrange(4) == 0:
        if mnem != "xchg":  # xchg implicitly locks; lock xchg also valid
            pfx = "lock "
    elif (row["allow"] & 2) and not row["ops"] and rng.randrange(3) == 0:
        pfx = "rep "
    elif (row["allow"] & 4) and not row["ops"] and rng.randrange(3) == 0:
        pfx = "repne "

    line = f"    {pfx}{mnem}" + (f" {', '.join(ops_out)}" if ops_out else "")
    if is_short_branch:
        return f"extern ext_sym\nsection .bss\ncell: resq 1\nsection .text\n.L_short:\n    nop\n{line}\n"
    return f"extern ext_sym\nsection .bss\ncell: resq 1\nsection .text\n{line}\n"


def build_address_matrix():
    """Doc 04 s.2.2: every base and index register with displacements
    0, 1, -128, 127, 128, -129 and a symbol."""
    sources = []
    # Every base x every displacement + symbol.
    for base in GPR64:
        for d in DISPS:
            ea = f"[{base}{d:+d}]" if d else f"[{base}]"
            sources.append(f"section .bss\ncell: resq 1\nsection .text\n    mov rax, {ea}\n")
        sources.append(f"section .bss\ncell: resq 1\nsection .text\n    mov rax, [{base}+cell]\n")
    # Every index x scale (1,2,4,8) x every displacement + symbol (with & without base).
    for idx in GPR64_IDX:
        for sc in (1, 2, 4, 8):
            base = GPR64[(GPR64_IDX.index(idx) + sc) % len(GPR64)]
            for d in DISPS:
                term = f"{base}+{idx}*{sc}" if sc > 1 else f"{base}+{idx}"
                ea = f"[{term}{d:+d}]" if d else f"[{term}]"
                sources.append(f"section .bss\ncell: resq 1\nsection .text\n    mov r9, {ea}\n")
            sources.append(f"section .bss\ncell: resq 1\nsection .text\n    mov r9, [{base}+{idx}*{sc}+cell]\n")
        for sc in (2, 4, 8):
            for d in (0, 1, -128, 127, 128, -129):
                ea = f"[{idx}*{sc}{d:+d}]" if d else f"[{idx}*{sc}]"
                sources.append(f"section .bss\ncell: resq 1\nsection .text\n    mov rax, {ea}\n")
    # Every 32-bit base & index.
    for b32 in GPR32:
        sources.append(f"section .bss\ncell: resq 1\nsection .text\n    mov eax, [{b32}]\n")
        sources.append(f"section .bss\ncell: resq 1\nsection .text\n    mov eax, [{b32}+16]\n")
    return sources


def make_compound_source(rng, rows64):
    """Multi-feature source combining instructions, relocations, local
    branches, data, and classic macros."""
    kind = rng.randrange(5)
    if kind == 0:
        # Multi-instruction block with local forward & backward jumps.
        n_mid = rng.choice([0, 1, 5, 40, 130])
        jcc = rng.choice(["jmp", "je", "jne", "jl", "jg", "ja", "jbe"])
        insns = []
        for _ in range(3):
            r = rng.choice(rows64)
            s = instantiate_row(rng, r, want_mem=bool(rng.randrange(2)))
            if s and ".L_short" not in s:
                insns.append(s.splitlines()[-1])
        body = "\n".join(insns) if insns else "    nop"
        return (
            "extern ext_sym\nsection .bss\ncell: resq 1\nsection .text\n"
            f".back:\n{body}\n    {jcc} .fwd\n    times {n_mid} nop\n.fwd:\n    {jcc} .back\n"
        )
    if kind == 1:
        # Relocations: PLT, GOT, RIP-rel, abs, data PC32/PC64.
        addend = rng.choice([0, 1, -4, 16, -128, 0x1000])
        choice = rng.randrange(6)
        sym = rng.choice(["ext_sym", "glob_dat"] if choice in (0, 1) else ["ext_sym", "loc_dat", "glob_dat"])
        add_s = f"{addend:+d}" if addend else ""
        if choice == 0:
            insn = f"    call {sym} wrt ..plt"
        elif choice == 1:
            insn = f"    mov rax, [rel {sym} wrt ..got]"
        elif choice == 2:
            insn = f"    lea rax, [rel {sym}{add_s}]"
        elif choice == 3:
            insn = f"    mov qword [rel {sym}{add_s}], 0x1234"
        elif choice == 4:
            insn = f"    mov rax, {sym}{add_s}"
        else:
            insn = f"    mov eax, {sym}{add_s}"
        return (
            "extern ext_sym\nsection .data\nglobal glob_dat\nloc_dat: dq 1\nglob_dat: dq 2\n"
            f"    dd {sym}-$ {add_s}\n    dq {sym}-$ {add_s}\n"
            f"section .text\n{insn}\n"
        )
    if kind == 2:
        # Classic macro + %rep + %assign + data.
        n = rng.randint(1, 8)
        step = rng.randint(1, 15)
        reg = rng.choice(GPR64)
        return (
            f"%macro add_n 2\n    add %1, %2\n%endmacro\n"
            f"section .text\n"
            f"%assign _k 1\n%rep {n}\n    add_n {reg}, _k\n%assign _k _k + {step}\n%endrep\n"
            f"section .rodata\n    db \"seed\", {n}, {step}, 0\n"
        )
    if kind == 3:
        # Single random row (register or memory).
        for _ in range(16):
            r = rng.choice(rows64)
            s = instantiate_row(rng, r, want_mem=bool(rng.randrange(2)))
            if s:
                return s
    # Fallback: pair of random instructions.
    lines = []
    for _ in range(2):
        for _ in range(16):
            r = rng.choice(rows64)
            s = instantiate_row(rng, r, want_mem=bool(rng.randrange(2)))
            if s and ".L_short" not in s:
                lines.append(s.splitlines()[-1])
                break
    return "extern ext_sym\nsection .bss\ncell: resq 1\nsection .text\n" + "\n".join(lines) + "\n"


def build_refusal_cases(rng, count):
    """Generate `count` invalid cases that NASM refuses, with expected
    NPKASM diagnostic subsystem codes."""
    cases = []
    hi8 = ["ah", "ch", "dh", "bh"]
    rex8 = ["spl", "bpl", "sil", "dil", "r8b", "r9b", "r10b", "r11b", "r12b", "r13b", "r14b", "r15b"]
    rex_mem = ["[r8]", "[r9+8]", "[r12]", "[r13+4]", "[rax+r12]", "[rbx+r15*2]"]

    templates = [
        # 0: high-byte + REX (ENC-004)
        lambda: (f"section .text\n    mov {rng.choice(hi8)}, {rng.choice(rex8)}\n", ("ENC-004",)),
        lambda: (f"section .text\n    mov {rng.choice(rex8)}, {rng.choice(hi8)}\n", ("ENC-004",)),
        lambda: (f"section .text\n    add {rng.choice(hi8)}, {rng.choice(rex_mem)}\n", ("ENC-004",)),
        lambda: (f"section .text\n    cmp {rng.choice(rex_mem)}, {rng.choice(hi8)}\n", ("ENC-004",)),
        # 4: bad EA (EA-002 / EA-003)
        lambda: (f"section .text\n    mov rax, [rsp*{rng.choice([2, 4, 8])}]\n", ("EA-002",)),
        lambda: ((lambda r: (f"section .text\n    mov rax, [{r[0]}+{r[1]}+{r[2]}]\n", ("EA-002",)))(rng.sample(GPR64, 3))),
        lambda: ((lambda r: (f"section .text\n    mov rax, [{r[0]}*{rng.choice([3, 5, 7, 9])}+{r[1]}]\n", ("EA-002",)))(rng.sample(GPR64, 2))),
        lambda: (f"section .text\n    mov rax, [{rng.choice(GPR32)}+{rng.choice(GPR64)}]\n", ("EA-003",)),
        lambda: (f"section .text\n    mov rax, [{rng.choice(GPR64)}*{rng.choice([6, 7, 10, 16])}]\n", ("EA-002",)),
        lambda: (f"section .text\n    mov rax, [rsp+rsp]\n", ("EA-002",)),
        # 10: bad operand combinations & invalid prefixes (ENC-001 / ENC-002)
        lambda: (f"section .text\n    mov {rng.choice(GPR8_LO)}, {rng.choice(GPR16)}\n", ("ENC-001",)),
        lambda: (f"section .text\n    add {rng.choice(GPR32)}, {rng.choice(GPR64)}\n", ("ENC-001",)),
        lambda: (f"section .text\n    mov [{rng.choice(GPR64)}], [{rng.choice(GPR64)}]\n", ("ENC-001",)),
        lambda: (f"section .text\n    lea {rng.choice(GPR64)}, {rng.choice(GPR64)}\n", ("ENC-001",)),
        lambda: (f"section .text\n    push {rng.choice(GPR32)}\n", ("ENC-001",)),
        lambda: (f"section .text\n    pop {rng.choice(GPR32)}\n", ("ENC-001",)),
        lambda: (f"section .text\n    shl {rng.choice(GPR64)}, {rng.choice(['al', 'bl', 'dl', 'r8b'])}\n", ("ENC-001",)),
        lambda: (f"section .text\n    vpxor {rng.choice(XMM)}, {rng.choice(YMM)}, {rng.choice(XMM)}\n", ("ENC-001",)),
        lambda: (f"section .text\n    andn {rng.choice(GPR64)}, {rng.choice(GPR32)}, {rng.choice(GPR64)}\n", ("ENC-001",)),
        lambda: (f"section .text\n    movbe {rng.choice(GPR64)}, {rng.choice(GPR64)}\n", ("ENC-001",)),
        lambda: (f"section .text\n    push {rng.choice(GPR8_LO)}\n", ("ENC-001",)),
        lambda: (f"section .text\n    in {rng.choice(GPR64)}, dx\n", ("ENC-001",)),
        lambda: (f"section .text\n    vmovntdq {rng.choice(XMM)}, {rng.choice(XMM)}\n", ("ENC-001",)),
        # 23: undefined symbol / unknown mnemonic (SYN-005 / SYN-003)
        lambda: (f"section .text\n    mov rax, no_such_sym_{rng.randint(1, 9999)}\n", ("SYN-005",)),
        lambda: (f"section .text\n    bogus_op_{rng.randint(1, 9999)} rax, rbx\n", ("SYN-003",)),
    ]
    for i in range(count):
        fn = templates[i % len(templates)]
        cases.append(fn())
    return cases


def compare_one(args):
    td, idx, source, nasm = args
    src = Path(td) / f"c{idx}.asm"
    oa = Path(td) / f"a{idx}.o"
    ob = Path(td) / f"b{idx}.o"
    src.write_text(source)
    ra = subprocess.run([str(NPKASM), str(src), "-o", str(oa)], capture_output=True, text=True)
    rb = subprocess.run([nasm, "-f", "elf64", str(src), "-o", str(ob)], capture_output=True, text=True)
    # Clean up files right away to keep /tmp tiny across 25,000 cases.
    def cleanup():
        for p in (src, oa, ob):
            try:
                p.unlink()
            except OSError:
                pass
    if rb.returncode != 0:
        # Generator produced something NASM itself rejected: report so generator stays clean.
        cleanup()
        return ("ORACLE_REJECT", idx, source, rb.stderr.strip(), ra.returncode, ra.stderr.strip())
    if ra.returncode != 0:
        cleanup()
        return ("NPKASM_REJECT", idx, source, ra.returncode, ra.stderr.strip())
    fa = ObjectFile(oa)
    fb = ObjectFile(ob)
    cleanup()
    ca = {k: v[3] for k, v in fa.content().items() if k != ".note.GNU-stack" and v[3]}
    cb = {k: v[3] for k, v in fb.content().items() if k != ".note.GNU-stack" and v[3]}
    if ca != cb:
        # Check explicit documented class T rule (doc 03 s.2 legacy prefix order only).
        if ca.keys() == cb.keys() and all(
            ca[k] == cb[k] or is_class_t_prefix_order(cb[k], ca[k]) for k in ca
        ):
            if fa.relocs == fb.relocs:
                return ("CLASS_T", idx)
        return ("BYTES_DIFF", idx, source, {k: v.hex() for k, v in cb.items()}, {k: v.hex() for k, v in ca.items()})
    if fa.relocs != fb.relocs:
        return ("RELOC_DIFF", idx, source, fb.relocs, fa.relocs)
    return ("OK", idx)


def check_refusal_one(args):
    td, idx, source, want_codes, nasm = args
    src = Path(td) / f"r{idx}.asm"
    oa = Path(td) / f"ra{idx}.o"
    ob = Path(td) / f"rb{idx}.o"
    src.write_text(source)
    ra = subprocess.run([str(NPKASM), str(src), "-o", str(oa)], capture_output=True, text=True)
    rb = subprocess.run([nasm, "-f", "elf64", str(src), "-o", str(ob)], capture_output=True, text=True)
    for p in (src, oa, ob):
        try:
            p.unlink()
        except OSError:
            pass
    if rb.returncode == 0:
        return ("ORACLE_ACCEPTED", idx, source)
    if ra.returncode != 1:
        return ("BAD_RC", idx, source, ra.returncode, ra.stderr.strip())
    if not any(f"NPKASM-{c}" in ra.stderr for c in want_codes):
        return ("WRONG_CODE", idx, source, want_codes, ra.stderr.strip())
    return ("OK", idx)


def minimize_and_save(td, seed, idx, source, nasm):
    """Delta-debug a failing source to minimal lines and save under tests/diff_failures/."""
    lines = source.splitlines(keepends=True)
    cur = list(lines)
    changed = True
    while changed and len(cur) > 1:
        changed = False
        for i in range(len(cur)):
            cand = cur[:i] + cur[i + 1:]
            res = compare_one((td, f"min_{idx}_{i}", "".join(cand), nasm))
            if res[0] not in ("OK", "CLASS_T", "ORACLE_REJECT"):
                cur = cand
                changed = True
                break
    FAIL_DIR.mkdir(parents=True, exist_ok=True)
    out = FAIL_DIR / f"fail_seed{seed}_case{idx}.asm"
    out.write_text("".join(cur))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261228)
    ap.add_argument("--count", type=int, default=25000)
    ap.add_argument("--refusals", type=int, default=2000)
    ap.add_argument("--quick", action="store_true", help="1,000 positive + 200 refusal cases")
    ap.add_argument("--workers", type=int, default=min(16, os.cpu_count() or 4))
    args = ap.parse_args()
    if args.quick:
        args.count = 1000
        args.refusals = 200

    nasm = tool("nasm", ["-v"], "3.01")
    rng = random.Random(args.seed)
    all_rows = load_rows()
    rows64 = [r for r in all_rows if (r["modes"] & 4) != 0]

    # 1. Build positive corpus: every 64-bit row (reg + mem) + addressing matrix + random compound sources.
    sources = []
    covered_rows = 0
    for r in rows64:
        has_rm = any(p.startswith("Rm") for p in r["ops"])
        has_mem_only = any(p.startswith("Mem") for p in r["ops"])
        emitted = False
        if not has_mem_only:
            s = instantiate_row(rng, r, want_mem=False)
            if s:
                sources.append(s)
                emitted = True
        if has_rm or has_mem_only:
            s = instantiate_row(rng, r, want_mem=True)
            if s:
                sources.append(s)
                emitted = True
        if emitted:
            covered_rows += 1

    if not args.quick:
        sources.extend(build_address_matrix())
    while len(sources) < args.count:
        sources.append(make_compound_source(rng, rows64))
    if args.quick and len(sources) > args.count:
        # In --quick keep a seeded sample of count cases while still exercising diverse rows.
        rng.shuffle(sources)
        sources = sources[:args.count]

    refusals = build_refusal_cases(rng, args.refusals)

    diffs = []
    class_t = 0
    oracle_rejects = []
    refusal_bad = []

    with tempfile.TemporaryDirectory() as td:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            pos_tasks = [(td, i, s, nasm) for i, s in enumerate(sources)]
            for res in ex.map(compare_one, pos_tasks):
                tag = res[0]
                if tag == "OK":
                    continue
                if tag == "CLASS_T":
                    class_t += 1
                    continue
                if tag == "ORACLE_REJECT":
                    oracle_rejects.append(res)
                else:
                    diffs.append(res)

            ref_tasks = [(td, i, s, codes, nasm) for i, (s, codes) in enumerate(refusals)]
            for res in ex.map(check_refusal_one, ref_tasks):
                if res[0] != "OK":
                    refusal_bad.append(res)

        if diffs:
            saved = []
            for d in diffs[:5]:
                saved.append((d, minimize_and_save(td, args.seed, d[1], d[2], nasm)))
            msg = [f"AT-21 FAIL: {len(diffs)} mismatches out of {len(sources)} cases:"]
            for d, path in saved:
                msg.append(f"  [{d[0]}] case #{d[1]} saved to {path}: {d[3:]}")
            sys.exit("\n".join(msg))

        if oracle_rejects:
            msg = [f"AT-21 generator bug: NASM rejected {len(oracle_rejects)} generated cases:"]
            for r in oracle_rejects[:15]:
                msg.append(f"  case #{r[1]}: {r[2].strip()!r} -> nasm: {r[3]}")
            sys.exit("\n".join(msg))

        if refusal_bad:
            msg = [f"AT-21 FAIL: {len(refusal_bad)} refusal mismatches out of {len(refusals)}:"]
            for r in refusal_bad[:15]:
                msg.append(f"  {r}")
            sys.exit("\n".join(msg))

    print(
        f"AT-21 pass: {len(sources)} differential sources match NASM 3.01 "
        f"({covered_rows}/{len(rows64)} 64-bit table rows, {class_t} class-T prefix order), "
        f"{len(refusals)} refusals verified (seed={args.seed})"
    )


if __name__ == "__main__":
    main()
