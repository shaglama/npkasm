#!/usr/bin/env python3
"""AT-12 (core set): instruction encodings against the oracle.

Each case is one instruction. Branches aim at an external symbol, so
both assemblers must use the 32-bit form. AT-15 covers short branches.
The whole corpus assembles in one file per side and the .text contents
must agree byte for byte — with the failing line named by counting.
"""

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from at25_thin import ObjectFile

CASES = [
    # the ALU group at several sizes and shapes
    "or rax, rbx", "or eax, 5", "or al, 0xff", "or byte [rbx], 1",
    "adc rax, qword [r12+8]", "adc edx, ecx", "sbb rax, -1", "sbb ax, 300",
    "and rsp, -16", "and eax, 0x7fffffff", "cmp rax, rbx", "cmp byte [rdi], 0",
    "cmp qword [rel cell], 42", "test al, al", "test rax, rax", "test eax, 1",
    "test word [rbx], 0x8000", "xchg rax, rbx", "xchg eax, ecx", "xchg r8, rax",
    "xchg bl, bh", "xchg qword [rbx], rax",
    # one-operand groups
    "inc rax", "inc dword [rbx]", "dec ecx", "neg rax", "not byte [rsi]",
    "mul rbx", "mul byte [rbx]", "div rcx", "idiv qword [rbp-8]",
    "imul rbx", "imul rax, rbx", "imul rax, qword [rbx], 7", "imul eax, dword [rbx], -3",
    "imul rax, 1000",
    # shifts and rotates
    "shl rax, 1", "shl rax, cl", "shl rax, 63", "shr dword [rbx], 4",
    "sar rax, cl", "rol eax, 8", "ror bl, 1", "rcl rax, 1", "rcr ax, cl",
    "shld rax, rbx, 7", "shld qword [rbx], rcx, cl", "shrd eax, ebx, 3",
    # bit tests and scans
    "bt rax, 63", "bt qword [rbx], rcx", "bts dword [rbx], 4", "btr rax, rbx",
    "btc eax, 31", "bsf rax, rbx", "bsr eax, dword [rbx]", "tzcnt rax, rcx",
    "lzcnt eax, ebx", "popcnt rax, qword [rbx]",
    # extending moves and swaps
    "movzx eax, byte [rbx]", "movzx rax, word [rbx]", "movzx r8d, bl",
    "movsx rax, byte [rsi]", "movsx eax, bx", "movsxd rax, dword [rbx]",
    "movsxd r8, eax", "bswap rax", "bswap ecx",
    "cmpxchg qword [rbx], rcx", "xadd dword [rbx], eax", "lock xadd qword [rbx], rax",
    "movbe rax, qword [rbx]", "movbe qword [rbx], rax", "crc32 rax, qword [rbx]",
    "crc32 eax, byte [rsi]",
    # conditionals (external target: both write the 32-bit branch)
    "je ext_t", "jne ext_t", "ja ext_t", "jbe ext_t", "jg ext_t", "jle ext_t",
    "js ext_t", "jnp ext_t", "sete al", "setne byte [rbx]", "seta r8b",
    "cmove rax, rbx", "cmovl eax, dword [rbx]", "cmovg r8, r9",
    # flags and miscellany
    "pushf", "popf", "lahf", "sahf", "clc", "stc", "cmc", "cld", "std",
    "syscall", "sysret", "cpuid", "rdtsc", "lfence", "mfence", "sfence",
    "pause", "int3", "int 0x80", "ud2", "leave", "enter 16, 0", "retf", "retf 8",
    "cbw", "cwde", "cdqe", "cwd", "cdq", "cqo", "xlat",
    "movsb", "movsw", "movsd", "movsq", "rep movsb", "rep stosq",
    "lodsd", "scasb", "repne scasb", "cmpsq", "clflush [rbx]",
    "prefetchnta [rax+64]", "prefetcht0 [rax]", "hlt",
]


def assemble(tool, source, out, args=()):
    with open(out + ".asm", "w") as f:
        f.write(source)
    r = subprocess.run([tool, *args, out + ".asm", "-o", out] if tool == "nasm"
                       else [tool, "-felf64", out + ".asm", "-o", out],
                       capture_output=True, text=True)
    return r


def main():
    body = "\n".join("    " + c for c in CASES)
    source = f"extern ext_t\nsection .bss\ncell: resq 1\nsection .text\nglobal f\nf:\n{body}\n    ret\n"
    with tempfile.TemporaryDirectory() as tmp:
        npk = os.path.join(tmp, "npk.o")
        nasm = os.path.join(tmp, "nasm.o")
        r1 = assemble(os.path.join(ROOT, "build", "npkasm"), source, npk)
        assert r1.returncode == 0, f"npkasm failed:\n{r1.stdout}{r1.stderr}"[:3000]
        r2 = assemble("nasm", source, nasm, args=("-f", "elf64"))
        assert r2.returncode == 0, f"nasm failed:\n{r2.stdout}{r2.stderr}"[:3000]
        a = ObjectFile(nasm).content()[".text"][3]
        b = ObjectFile(npk).content()[".text"][3]
        if a != b:
            # Re-assemble one by one to name the failing instructions.
            bad = []
            for case in CASES:
                one = f"extern ext_t\nsection .bss\ncell: resq 1\nsection .text\n    {case}\n"
                o1 = os.path.join(tmp, "one_n.o")
                o2 = os.path.join(tmp, "one_a.o")
                assemble(os.path.join(ROOT, "build", "npkasm"), one, o1)
                assemble("nasm", one, o2, args=("-f", "elf64"))
                try:
                    x = ObjectFile(o2).content()[".text"][3]
                    y = ObjectFile(o1).content()[".text"][3]
                except Exception:
                    x, y = b"<err>", b"<err2>"
                if x != y:
                    bad.append(f"  {case}: nasm={x.hex()} npkasm={y.hex()}")
            sys.exit("AT-12 fail:\n" + "\n".join(bad[:40]))
    print(f"AT-12 pass: {len(CASES)} instruction forms encode as the reference's do")


if __name__ == "__main__":
    main()
