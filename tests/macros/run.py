#!/usr/bin/env python3
"""Macro differential cases: every .asm in cases/ assembles under npkasm
and under the oracle, and the two objects must agree on section
contents and relocations (.note.GNU-stack aside, the one section npkasm
adds on purpose). Grows toward AT-06; the full -E form lands with -E.
"""

import glob
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from at25_thin import ObjectFile


def main():
    cases = sorted(glob.glob(os.path.join(ROOT, "tests", "macros", "cases", "*.asm")))
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            name = os.path.basename(case)
            npk = os.path.join(tmp, "npk.o")
            nasm = os.path.join(tmp, "nasm.o")
            r1 = subprocess.run([os.path.join(ROOT, "build", "npkasm"), "-felf64", case, "-o", npk],
                                capture_output=True, text=True)
            assert r1.returncode == 0, f"{name}: npkasm failed:\n{r1.stdout}{r1.stderr}"
            r2 = subprocess.run(["nasm", "-f", "elf64", case, "-o", nasm],
                                capture_output=True, text=True)
            assert r2.returncode == 0, f"{name}: nasm failed:\n{r2.stdout}{r2.stderr}"
            a, b = ObjectFile(nasm), ObjectFile(npk)
            ac, bc = a.content(), b.content()
            for key in sorted(set(ac) | set(bc)):
                if key == ".note.GNU-stack":
                    continue
                assert ac.get(key) == bc.get(key), f"{name}: section {key} differs\n nasm: {ac.get(key)}\n npkasm: {bc.get(key)}"
            assert a.relocs == b.relocs, f"{name}: relocations differ"
    print(f"macros pass: {len(cases)} cases agree with NASM byte for byte")


if __name__ == "__main__":
    main()
