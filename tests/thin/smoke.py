#!/usr/bin/env python3
"""A differential smoke test over the thin instruction set: one source
with many forms of the ten instructions, whose object's content-section
bytes and relocations must equal NASM's, section by section. The 400
encoder cases of gate AT-12 will take this over in Stage 3."""

import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from at25_thin import ObjectFile, run, tool  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent


def main():
    nasm = tool("nasm", ["-v"], "3.01")
    npkasm = ROOT / "build" / "npkasm"
    if not npkasm.exists():
        r = run(["scripts/build.sh", "src/npkasm.npk"], cwd=ROOT)
        if r.returncode != 0:
            print("smoke FAIL: npkasm doesn't build")
            return 1
    src = Path(__file__).with_name("smoke.asm")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for who, cmd in (("nasm", [nasm, "-f", "elf64", str(src), "-o", str(td / "a.o")]),
                         ("npkasm", [str(npkasm), "-felf64", str(src), "-o", str(td / "b.o")])):
            r = run(cmd)
            if r.returncode != 0:
                print(f"smoke FAIL: {who} refused smoke.asm\n" + r.stderr)
                return 1
        a, b = ObjectFile(td / "a.o"), ObjectFile(td / "b.o")
        ac, bc = a.content(), b.content()
        bad = [n for n in sorted(set(ac) | set(bc))
               if n != ".note.GNU-stack" and ac.get(n) != bc.get(n)]
        if bad or a.relocs != b.relocs:
            for n in bad:
                print(f"smoke FAIL: section {n}")
                print(f"  nasm:   {ac[n][3].hex()}")
                print(f"  npkasm: {bc[n][3].hex()}")
            if a.relocs != b.relocs:
                print(f"smoke FAIL: relocations\n  nasm:   {a.relocs}\n  npkasm: {b.relocs}")
            return 1
    print("smoke pass: bytes and relocations equal NASM's")
    return 0


if __name__ == "__main__":
    sys.exit(main())
