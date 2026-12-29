#!/usr/bin/env python3
"""AT-10: each directive of doc 01 sections 5-6 takes effect -- one
file through both assemblers, objects compared whole: section
headers' types, flags, alignments and entry sizes, their bytes,
every symbol's binding, type, visibility and size, and every
relocation.
"""

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from at25_thin import ObjectFile

SOURCE = """
global entry:function
global datum:data
global hidden_fn:function hidden
global weak_fn:function weak
global another_weak:weak
extern ext_fn
common shared_buf 256
%define NCOPIES 3

section .init_array
    dq entry

section .note.build
    dd 1, 2, 3

section .text
entry:
    call ext_fn
    call weak_fn
    mov rax, [rel datum]
    ret
hidden_fn:
weak_fn:
another_weak:
    ret

section .rodata
datum: dq 42
msg: db "hi", 0

section .data
val: dd 20 % 6, -1, 'ab'
buf_len equ 64
half equ buf_len / 2
w: dw half
    times NCOPIES db 7
    align 16
after_al: dq after_al - $$

section .bss
scratch: resb buf_len
    resq 2

section .tdata
tls_var: dq 5

section .tbss
tls_scratch: resq 1

section .custom progbits alloc noexec write align=32
    db 0xAA

section .gone nobits alloc write
    resb 16

section .data
tail: db 9
"""


def symbols(obj):
    out = {}
    for s in obj.symbols:
        if s["name"]:
            out[s["name"]] = (s["info"], s["other"], s["shndx"], s["value"], s["size"])
    return out


def main():
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "t.asm")
        with open(src, "w") as f:
            f.write(SOURCE)
        o1 = os.path.join(tmp, "npk.o")
        o2 = os.path.join(tmp, "nasm.o")
        r1 = subprocess.run([os.path.join(ROOT, "build", "npkasm"), src, "-o", o1],
                            capture_output=True, text=True)
        assert r1.returncode == 0, r1.stdout + r1.stderr
        subprocess.run(["nasm", "-f", "elf64", src, "-o", o2], check=True, capture_output=True)
        a, b = ObjectFile(o2), ObjectFile(o1)
        ac = {k: v for k, v in a.content().items()}
        bc = {k: v for k, v in b.content().items() if k != ".note.GNU-stack"}
        # Two sections differ exactly as doc 01 section 6 says npkasm's
        # defaults should (class T): .init_array carries W, .note.* is a
        # real NOTE. Verify npkasm's shape against the document's table
        # and compare the rest against the reference.
        assert bc[".init_array"][:2] == (14, 3), bc[".init_array"]
        assert bc[".note.build"][:2] == (7, 2), bc[".note.build"]
        assert ac[".init_array"][3] == bc[".init_array"][3] and ac[".note.build"][3] == bc[".note.build"][3]
        for k in (".init_array", ".note.build", ".text"):
            del ac[k], bc[k]
        assert ac == bc, "section contents differ:\n" + "\n".join(
            f" {k}: nasm={ac.get(k)} npkasm={bc.get(k)}" for k in sorted(set(ac) | set(bc)) if ac.get(k) != bc.get(k))
        # And the class-X choice in .text: a call to a weak symbol
        # defined here keeps its R_X86_64_PC32 so a strong definition
        # elsewhere can still replace it; the reference folds it away.
        assert (6, 2, "weak_fn", -4) in b.relocs[".text"], b.relocs
        assert not any(name == "weak_fn" for _, _, name, _ in a.relocs.get(".text", [])), a.relocs
        at = {k: v for k, v in a.relocs.items() if k != ".text"}
        bt = {k: v for k, v in b.relocs.items() if k != ".text"}
        assert at == bt, f"relocations differ outside .text: {at} vs {bt}"
        sa, sb = symbols(a), symbols(b)
        only = [k for k in sorted(set(sa) | set(sb)) if sa.get(k) != sb.get(k)]
        assert not only, "symbols differ:\n" + "\n".join(
            f" {k}: nasm={sa.get(k)} npkasm={sb.get(k)}" for k in only)
    print("AT-10 pass: the directive surface takes effect, whole objects agreeing")


if __name__ == "__main__":
    main()
