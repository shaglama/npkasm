#!/usr/bin/env python3
"""AT-09: every effective-address shape byte-equal to the reference's,
and the ones doc 01 section 4 refuses, refused.
"""

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from at25_thin import ObjectFile

GOOD = [
    "mov rax, [rbx]", "mov rax, [rsp]", "mov rax, [rbp]", "mov rax, [rbp+0]",
    "mov rax, [r12]", "mov rax, [r13]", "mov rax, [rbx+rcx]", "mov rax, [rbx+rcx*2]",
    "mov rax, [rbx+rcx*4-8]", "mov rax, [rbx+rcx*8+4096]", "mov rax, [rcx*4]",
    "mov rax, [rcx*8+cell]", "mov rax, [cell]", "mov rax, [rel cell]",
    "mov rax, [abs cell]", "mov rax, [rbx+cell]", "mov rax, [rbx*2+cell-16]",
    "mov eax, [ebx+ecx*4]", "mov rax, [rbx+r12*2-1]", "mov rax, [r12+r13*8]",
    "mov rax, [rsp+rax]", "mov rax, [rsp+8]", "mov rax, [rbp+rax-32]",
    "mov rax, [cell+rbx]", "mov rax, [rbx*3]", "mov rax, [rbp*5+8]", "mov rax, [rax*9]", "mov rax, [cell+rbx*4]", "mov rax, [gs:0x28]",
    "mov rax, [fs:rbx+8]", "lea rdx, [rbx+rcx*2+cell]", "mov rax, [nosplit rcx*2]",
    "mov rax, [byte rbx]", "mov rax, [rbx-0x8000]", "mov rax, [rbx+0x7fffffff]",
    "mov rax, [rel cell+rbx]", "mov rax, [rel rbx]", "mov word [rbx], 5",
    "inc qword [rbx+rcx*4]", "mov rax, [rbx+rcx*1]", "mov rax, [rcx+rbx*2]",
]

BAD = [
    "mov rax, [rbx+rcx+rdx]", "mov rax, [rsp*2]", "mov rax, [rsp+rsp]",
    "mov rax, [cell+cell]", "mov rax, [rbx+cell+cell2]", "mov rax, [rbx*rdx]",
]


def one(tmp, tool_args, case):
    src = os.path.join(tmp, "one.asm")
    out = os.path.join(tmp, "one.o")
    with open(src, "w") as f:
        f.write(f"section .bss\ncell: resq 1\ncell2: resq 1\nsection .text\n    {case}\n")
    r = subprocess.run([*tool_args, src, "-o", out], capture_output=True, text=True)
    if r.returncode != 0:
        return None
    o = ObjectFile(out)
    content = {k: v for k, v in o.content().items() if k != ".note.GNU-stack"}
    return content, o.relocs


def main():
    npkasm = os.path.join(ROOT, "build", "npkasm")
    bad = []
    with tempfile.TemporaryDirectory() as tmp:
        for case in GOOD:
            mine = one(tmp, [npkasm, "-felf64"], case)
            theirs = one(tmp, ["nasm", "-f", "elf64"], case)
            if mine is None or theirs is None or mine != theirs:
                bad.append(f"{case}: nasm={theirs} npkasm={mine}")
        for case in BAD:
            mine = one(tmp, [npkasm, "-felf64"], case)
            if mine is not None:
                bad.append(f"{case}: npkasm accepted what doc 01 refuses")
    assert not bad, "AT-09 fail:\n" + "\n".join(str(b) for b in bad[:20])
    print(f"AT-09 pass: {len(GOOD)} address forms agree; {len(BAD)} refused as specified")


if __name__ == "__main__":
    main()
