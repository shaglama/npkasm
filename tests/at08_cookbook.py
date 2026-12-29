#!/usr/bin/env python3
"""AT-08 (WP-15, doc 02 s.5): Assemble, inspect, link, and run all 12
cookbook recipes in tests/macros/cookbook_01.asm .. cookbook_12.asm,
checking every byte pattern, symbol, unwind row, refusal, and runtime answer.
"""

import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

from at25_thin import ROOT, ObjectFile, tool

NPKASM = ROOT / "build" / "npkasm"
MACROS = ROOT / "tests" / "macros"


def run(*cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=30)


def sym_map(o):
    return {s["name"]: s for s in o.symbols}


def sec_by_name(o, name):
    return next(s for s in o.sections if s["name"] == name)


def host_has_avx2():
    try:
        return "avx2" in Path("/proc/cpuinfo").read_text().split()
    except OSError:
        return False


def main():
    clang = tool("clang-20", ["--version"], "20.1.8")
    lld = tool("ld.lld-20", ["--version"], "20.1.8")
    dwarfdump = tool("llvm-dwarfdump-20", ["--version"], "20.1.8")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        objs = []
        for idx in range(1, 13):
            src = MACROS / f"cookbook_{idx:02d}.asm"
            obj = tmp / f"cookbook_{idx:02d}.o"
            r = run(NPKASM, "-felf64", src, "-o", obj)
            assert "warning:" not in r.stderr, f"{src.name} warned:\n{r.stderr}"
            objs.append(obj)

        # Recipe 1: exact push/pop bytes 53 41 54 41 55 41 5D 41 5C 5B
        o1 = ObjectFile(objs[0])
        text1 = sec_by_name(o1, ".text")["data"]
        p1 = sym_map(o1)["r1_pair"]["value"]
        assert text1[p1:p1 + 10].hex() == "5341544155415d415c5b", text1[p1:p1 + 10].hex()

        # Recipe 2: exact bytes for rax/r8 small, neg, big, and mov_imm_f zero
        o2 = ObjectFile(objs[1])
        t2 = sec_by_name(o2, ".text")["data"]
        s2 = sym_map(o2)
        assert t2[s2["r2_rax_small"]["value"]:s2["r2_rax_small"]["value"] + 5].hex() == "b801000000"
        assert t2[s2["r2_r8_small"]["value"]:s2["r2_r8_small"]["value"] + 6].hex() == "41b801000000"
        assert t2[s2["r2_rax_neg"]["value"]:s2["r2_rax_neg"]["value"] + 7].hex() == "48c7c0ffffffff"
        assert t2[s2["r2_r8_neg"]["value"]:s2["r2_r8_neg"]["value"] + 7].hex() == "49c7c0ffffffff"
        assert t2[s2["r2_rax_big"]["value"]:s2["r2_rax_big"]["value"] + 10].hex() == "48b88877665544332211"
        assert t2[s2["r2_r8_big"]["value"]:s2["r2_r8_big"]["value"] + 10].hex() == "49b88877665544332211"
        assert t2[s2["r2_rax_zero_f"]["value"]:s2["r2_rax_zero_f"]["value"] + 2].hex() == "31c0"
        assert t2[s2["r2_r8_zero_f"]["value"]:s2["r2_r8_zero_f"]["value"] + 3].hex() == "4531c0"

        # Recipe 3 refusal: linux_sys 1, rsi, rdi, 3 clobbers rdi before reading it
        bad3 = tmp / "bad3.asm"
        bad3.write_text((MACROS / "cookbook_03.asm").read_text() + "\n    linux_sys 1, rsi, rdi, 3\n")
        r3 = subprocess.run([NPKASM, "-felf64", bad3, "-o", tmp / "bad3.o"], capture_output=True, text=True)
        assert r3.returncode == 1 and "NPKASM-MAC-005" in r3.stderr, r3.stderr

        # Recipe 4: exact .eh_frame rows + ABI warnings on misaligned / unrestored variants
        dump4 = run(dwarfdump, "--eh-frame", objs[3]).stdout
        rows4 = [ln.strip() for ln in dump4.splitlines() if re.match(r"^\s*0x[0-9a-f]+:\s+CFA=", ln)]
        assert rows4 == [
            "0x0: CFA=RSP+8: RIP=[CFA-8]",
            "0x1: CFA=RSP+16: RBP=[CFA-16], RIP=[CFA-8]",
            "0x4: CFA=RBP+16: RBP=[CFA-16], RIP=[CFA-8]",
            "0x5: CFA=RBP+16: RBX=[CFA-24], RBP=[CFA-16], RIP=[CFA-8]",
            "0x7: CFA=RBP+16: RBX=[CFA-24], RBP=[CFA-16], R12=[CFA-32], RIP=[CFA-8]",
            "0x16: CFA=RBP+16: RBX=[CFA-24], RBP=[CFA-16], RIP=[CFA-8]",
            "0x17: CFA=RBP+16: RBP=[CFA-16], RIP=[CFA-8]",
            "0x18: CFA=RSP+8: RIP=[CFA-8]",
        ], rows4
        src4 = (MACROS / "cookbook_04.asm").read_text()
        m4 = tmp / "m4.asm"
        m4.write_text(src4.replace("sub  rsp, 16", "sub  rsp, 8").replace("add  rsp, 16", "add  rsp, 8"))
        rm4 = subprocess.run([NPKASM, "-felf64", m4, "-o", tmp / "m4.o"], capture_output=True, text=True)
        assert "NPKASM-ABI-001" in rm4.stderr and "call mix" in rm4.stderr, rm4.stderr
        u4 = tmp / "u4.asm"
        u4.write_text(src4.replace("    pop  rbx\n", ""))
        ru4 = subprocess.run([NPKASM, "-felf64", u4, "-o", tmp / "u4.o"], capture_output=True, text=True)
        assert "NPKASM-ABI-002" in ru4.stderr and "rbx" in ru4.stderr, ru4.stderr

        # Recipe 5: length qword 14 before greeting, 15 bytes after, greeting.len == 14, refusal without label
        o5 = ObjectFile(objs[4])
        ro5 = sec_by_name(o5, ".rodata")["data"]
        s5 = sym_map(o5)
        assert s5["greeting"]["value"] == 8 and s5["greeting.len"]["value"] == 14
        assert ro5 == struct.pack("<Q", 14) + b"The Quiet Ward\0", ro5.hex()
        bad5 = tmp / "bad5.asm"
        bad5.write_text((MACROS / "cookbook_05.asm").read_text().replace("greeting: ", ""))
        r5 = subprocess.run([NPKASM, "-felf64", bad5, "-o", tmp / "bad5.o"], capture_output=True, text=True)
        assert r5.returncode == 1 and "lstr needs a label in front" in r5.stderr, r5.stderr

        # Recipe 6 refusal: unmatched endif_cc produces macro's own message
        bad6 = tmp / "bad6.asm"
        bad6.write_text((MACROS / "cookbook_06.asm").read_text() + "\n    endif_cc\n")
        r6 = subprocess.run([NPKASM, "-felf64", bad6, "-o", tmp / "bad6.o"], capture_output=True, text=True)
        assert r6.returncode == 1 and "endif_cc with no matching if_cc" in r6.stderr, r6.stderr

        # Recipe 8: CRC-32 table entries 1 and 255
        o8 = ObjectFile(objs[7])
        ro8 = sec_by_name(o8, ".rodata")["data"]
        assert len(ro8) == 256 * 4
        tbl = struct.unpack("<256I", ro8)
        assert tbl[1] == 0x77073096 and tbl[255] == 0x2D02EF8D, (hex(tbl[1]), hex(tbl[255]))

        # Recipe 9: exact 32-byte .rodata, and a value that runs into the next `at` (NPKASM-STR-004)
        o9 = ObjectFile(objs[8])
        ro9 = sec_by_name(o9, ".rodata")["data"]
        want_ro9 = (
            struct.pack("<IHHQ", 0x11223344, 0x00A5, 0, 0x0102030405060708)
            + struct.pack("<IHHQ", 7, 0, 0, 42)
        )
        assert ro9 == want_ro9, (ro9.hex(), want_ro9.hex())
        bad9 = tmp / "bad9.asm"
        bad9.write_text((MACROS / "cookbook_09.asm").read_text().replace(
            "at Item.flags, dw 0x00A5", "at Item.flags, dq 0x12345678"))
        r9 = subprocess.run([NPKASM, "-felf64", bad9, "-o", tmp / "bad9.o"], capture_output=True, text=True)
        assert r9.returncode == 1 and "NPKASM-STR-004" in r9.stderr, r9.stderr

        # Recipe 10: zero relocations in .text
        o10 = ObjectFile(objs[9])
        assert ".text" not in o10.relocs, o10.relocs

        # Recipe 11: .bss is SHT_NOBITS (0 bytes on disk), align=64, scratch at 64, scratch_size == 4096
        o11 = ObjectFile(objs[10])
        bss11 = sec_by_name(o11, ".bss")
        s11 = sym_map(o11)
        assert bss11["type"] == 8 and bss11["data"] == b"" and bss11["align"] == 64, bss11
        assert s11["scratch"]["value"] == 64 and s11["scratch_size"]["value"] == 4096, s11

        # Recipe 12: exact bytes of the four unrolled vpaddd loads
        o12 = ObjectFile(objs[11])
        t12 = sec_by_name(o12, ".text")["data"]
        at12 = sym_map(o12)["r12_sum_avx2.four_loads"]["value"]
        assert t12[at12:at12 + 19].hex() == "c5fdfe07c5f5fe4f20c5edfe5740c5e5fe5f60", t12[at12:at12 + 19].hex()

        # Link and execute all 12 recipes together!
        exe = tmp / "cookbook_run"
        run(clang, f"--ld-path={shutil.which(lld)}", "-O2", "-Wall", "-Wextra", "-Werror",
            "-no-pie", MACROS / "cookbook_runner.c", *objs, "-o", exe)
        avx2 = host_has_avx2()
        run(exe, *(["--avx2"] if avx2 else []))

    avx_note = "AVX2 runtime verified" if avx2 else "AVX2 runtime skipped (host CPU lacks AVX2)"
    print(f"AT-08 pass: all 12 cookbook recipes assembled, checked, linked and run ({avx_note})")


if __name__ == "__main__":
    main()
