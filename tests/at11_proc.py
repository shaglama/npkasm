#!/usr/bin/env python3
"""AT-11: %proc's findings stand where doc 02's recipe 4 says they do,
at each --abi-check level, and silence means silence.
"""

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NPKASM = os.path.join(ROOT, "build", "npkasm")

GOOD = """
extern mix
section .text
%proc hash_buf saves rbx, r12
    push rbp
    mov  rbp, rsp
    push rbx
    push r12
    sub  rsp, 16
    call mix
    add  rsp, 16
    pop  r12
    pop  rbx
    pop  rbp
    ret
%endproc
"""

MISALIGNED = GOOD.replace("sub  rsp, 16", "sub  rsp, 8").replace("add  rsp, 16", "add  rsp, 8")
UNRESTORED = GOOD.replace("    pop  rbx\n", "")
FALL_OFF = GOOD.replace("    ret\n", "    nop\n")
INDIRECT = """
section .text
%proc hop nounwind
    jmp rax
%endproc
"""
LOOPY = """
extern work
section .text
%proc spin saves rbx
    push rbx
    sub rsp, 16
.retry:
    call work
    test eax, eax
    jne .retry
    add rsp, 16
    pop rbx
    ret
%endproc
"""


def run(tmp, source, args=()):
    src = os.path.join(tmp, "t.asm")
    with open(src, "w") as f:
        f.write(source)
    return subprocess.run([NPKASM, "-felf64", src, "-o", os.path.join(tmp, "t.o"), *args],
                          capture_output=True, text=True)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        r = run(tmp, GOOD)
        assert r.returncode == 0 and "ABI-" not in r.stdout + r.stderr, r.stdout + r.stderr

        r = run(tmp, LOOPY)
        assert r.returncode == 0 and "ABI-" not in r.stdout + r.stderr, r.stdout + r.stderr

        r = run(tmp, MISALIGNED)
        out = r.stdout + r.stderr
        assert r.returncode == 0 and "NPKASM-ABI-001" in out and "call mix" in out, out

        r = run(tmp, UNRESTORED)
        out = r.stdout + r.stderr
        assert r.returncode == 0 and "NPKASM-ABI-002" in out and "rbx" in out, out

        r = run(tmp, FALL_OFF)
        out = r.stdout + r.stderr
        assert r.returncode == 0 and "NPKASM-ABI-005" in out, out

        r = run(tmp, INDIRECT)
        out = r.stdout + r.stderr
        assert r.returncode == 0 and "NPKASM-ABI-006" in out, out

        # error makes warnings fatal; off makes none of it.
        r = run(tmp, MISALIGNED, ("--abi-check=error",))
        assert r.returncode == 1, (r.returncode, r.stdout + r.stderr)
        r = run(tmp, MISALIGNED, ("--abi-check=off",))
        assert r.returncode == 0 and "ABI-" not in r.stdout + r.stderr

    print("AT-11 pass: %proc findings stand where the recipe puts them, at warn, error and off")


if __name__ == "__main__":
    main()
