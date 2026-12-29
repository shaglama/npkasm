#!/usr/bin/env python3
"""The float converter against two independent witnesses: Python's
struct (IEEE half/single/double, correctly rounded by CPython's own
correctly-rounded parser) and the reference assembler for the 80- and
128-bit forms Python has no opinion about.
"""

import os
import random
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from at25_thin import ObjectFile


def pybits(size, spelling):
    v = float.fromhex(spelling) if spelling.lstrip("-+").lower().startswith("0x") else float(spelling)
    if size == 2:
        return struct.pack("<e", v).hex()
    if size == 4:
        return struct.pack("<f", v).hex()
    return struct.pack("<d", v).hex()


def main():
    subprocess.run([os.path.join(ROOT, "scripts", "build.sh"), "tests/float/fcheck.npk"],
                   check=True, capture_output=True)
    fcheck = os.path.join(ROOT, "build", "fcheck")
    fixed = ["0", "-0.0", "1.5", "-2.75", "0.1", "0.30000000000000004", "3.141592653589793",
             "1e10", "1e-10", "1e308", "2.2250738585072014e-308", "5e-324", "4.9e-324",
             "1.7976931348623157e308", "1e-45", "1e-44", "3.4028235e38", "1.17549435e-38",
             "16777217", "16777215", "0.5", "2.5", "65504", "65519", "6.103515625e-05",
             "5.960464477539063e-08", "123456789.123456789", "1e100", "1e-100",
             "0x1.8p1", "0x1.fffffffffffffp1023", "0x1.2p-149", "0x1p-1074", "1_000.5",
             "9007199254740993", "0.14285714285714285", "2.5e-1", "7.2057594037939585e16"]
    rng = random.Random(20251228)
    for _ in range(300):
        mant = rng.randint(1, 10**rng.randint(1, 19) - 1)
        exp = rng.randint(-320, 308)
        frac = rng.randint(0, 9)
        fixed.append(f"{mant}.{frac}e{exp}" if rng.random() < 0.5 else f"{mant}e{exp}")
    cases = []
    for sp in fixed:
        for size in (2, 4, 8):
            try:
                want = pybits(size, sp)
            except OverflowError:
                continue
            cases.append((size, sp, want))
    with tempfile.TemporaryDirectory() as tmp:
        listing = os.path.join(tmp, "cases.txt")
        with open(listing, "w") as f:
            for size, sp, _ in cases:
                f.write(f"{size} {sp}\n")
        r = subprocess.run([fcheck, listing], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-2000:]
        got = r.stdout.split()
        assert len(got) == len(cases), f"{len(got)} answers for {len(cases)} cases"
        bad = [(sp, size, w, g) for (size, sp, w), g in zip(cases, got) if w != g]
        assert not bad, "mismatches:\n" + "\n".join(str(b) for b in bad[:10])

        # 80-bit and 128-bit against the reference, through data.
        vs = ["1.5", "0.1", "1e4000", "3.3621031431120935062626778173217526e-4932",
              "1.18973149535723176502e4932", "0x1.8p1", "6.7242062862241870125253556346435052e-4932"]
        src = "section .data\n" + "".join(f"a{i}: dt {v}\nb{i}: do {v}\n" for i, v in enumerate(vs))
        asm = os.path.join(tmp, "wide.asm")
        with open(asm, "w") as f:
            f.write(src)
        o1 = os.path.join(tmp, "w1.o")
        o2 = os.path.join(tmp, "w2.o")
        r1 = subprocess.run([os.path.join(ROOT, "build", "npkasm"), "-f", "elf64", asm, "-o", o1], capture_output=True, text=True)
        assert r1.returncode == 0, r1.stdout + r1.stderr
        subprocess.run(["nasm", "-f", "elf64", asm, "-o", o2], check=True, capture_output=True)
        a = ObjectFile(o2).content()[".data"][3]
        b = ObjectFile(o1).content()[".data"][3]
        assert a == b, f"wide floats differ:\n nasm {a.hex()}\n npk  {b.hex()}"
    print(f"floats pass: {len(cases)} half/single/double conversions match IEEE, wide forms match the reference")


if __name__ == "__main__":
    main()
