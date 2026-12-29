#!/usr/bin/env python3
"""The npkasm-only extensions (doc 02 section 4): typed parameter
contracts, %scope/%let, %for, and --trace-macro. The oracle has none of
these, so the expected answers here are the ones the documents state.
"""

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from at25_thin import ObjectFile

NPKASM = os.path.join(ROOT, "build", "npkasm")


def asm(tmp, source, extra=()):
    src = os.path.join(tmp, "t.asm")
    out = os.path.join(tmp, "t.o")
    with open(src, "w") as f:
        f.write(source)
    r = subprocess.run([NPKASM, "-felf64", src, "-o", out, *extra], capture_output=True, text=True)
    return r, out


def text_bytes(out):
    return ObjectFile(out).content()[".text"][3]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        # Cookbook recipe 1, with the bytes doc 02 promises.
        r, out = asm(tmp, """
%macro save_regs 1-*
  %for r in (%{1:-1})
    push r
  %endfor
%endmacro
%macro restore_regs 1-*
  %rep %0
    %rotate -1
    pop %1
  %endrep
%endmacro
section .text
global f
f:
    save_regs rbx, r12, r13
    restore_regs rbx, r12, r13
    ret
""")
        assert r.returncode == 0, r.stdout + r.stderr
        assert text_bytes(out) == bytes.fromhex("5341544155415d415c5bc3"), text_bytes(out).hex()

        # A typed contract: the good call assembles; the bad one is
        # refused at the argument, with MAC-021.
        r, out = asm(tmp, """
%macro load2 2 (dst: Reg64, src: Reg64|Imm)
    mov %1, %2
%endmacro
section .text
global f
f:
    load2 rax, 7
    ret
""")
        assert r.returncode == 0, r.stdout + r.stderr
        r, _ = asm(tmp, """
%macro load2 2 (dst: Reg64, src: Reg64|Imm)
    mov %1, %2
%endmacro
section .text
    load2 eax, rbx
""")
        assert r.returncode == 1
        assert "NPKASM-MAC-021" in r.stdout + r.stderr, r.stdout + r.stderr
        assert "expects Reg64, but got 32-bit register" in r.stdout + r.stderr

        # %scope + %let: the inner binding ends at %endscope.
        r, out = asm(tmp, """
%define WIDTH 4
%scope
  %let WIDTH = 8
  section .data
  a: dd WIDTH
%endscope
section .data
b: dd WIDTH
""")
        assert r.returncode == 0, r.stdout + r.stderr
        data = ObjectFile(out).content()[".data"][3]
        assert data == (8).to_bytes(4, "little") + (4).to_bytes(4, "little"), data.hex()

        # --trace-macro shows the call and what it emitted.
        r, out = asm(tmp, """
%macro push_all 1-*
  %rep %0
    push %1
    %rotate 1
  %endrep
%endmacro
section .text
    push_all rbx, r12
    ret
""", extra=("--trace-macro", "push_all"))
        assert r.returncode == 0, r.stdout + r.stderr
        err = r.stdout + r.stderr
        assert "[trace push_all @" in err and "emits `push rbx`" in err and "emits `push r12`" in err, err
        assert text_bytes(out) == bytes.fromhex("534154c3")

    print("extensions pass: contracts, %scope/%let, %for and --trace-macro behave as doc 02 states")


if __name__ == "__main__":
    main()
