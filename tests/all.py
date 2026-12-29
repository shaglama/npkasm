#!/usr/bin/env python3
"""Runs every gate of every stage, many at once.

    all.py [-j N] [-l] [NAME...]

Builds the programs the gates need first, one after another where they share
a file, then runs the gates side by side; the speed gate runs last and alone,
so nothing disturbs its clock. With names, only the gates whose name has one
of them in it. Prints each gate's own last line, and all of its output when it
fails. The stage scripts run the same gates in order, for when that matters.
"""
import argparse, concurrent.futures, os, pathlib, subprocess, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
VENV = "build/venv/bin/python"

BUILDS = ["src/npkasm.npk", "tests/contracts/contracts.npk"]
GATES = {
    "contracts": ["build/contracts"],
    "at01_seed": ["tests/at01_seed.sh"],
    "at25_thin": ["python3", "tests/at25_thin.py"],
    "smoke": ["python3", "tests/thin/smoke.py"],
    "at03_places": [VENV, "tests/at03_places.py"],
    "at04_lex": ["python3", "tests/at04_lex.py"],
    "macros": ["python3", "tests/macros/run.py"],
    "at06_expand": ["python3", "tests/at06_expand.py"],
    "extensions": ["python3", "tests/extensions.py"],
    "at08_cookbook": ["python3", "tests/at08_cookbook.py"],
    "at09_ea": ["python3", "tests/at09_ea.py"],
    "at10_directives": ["python3", "tests/at10_directives.py"],
    "at11_proc": ["python3", "tests/at11_proc.py"],
    "at12_insns": ["python3", "tests/at12_insns.py"],
    "at13_simd": ["python3", "tests/at13_simd.py"],
    "at14_bin": ["python3", "tests/at14_bin.py"],
    "at15_layout": ["python3", "tests/at15_layout.py"],
    "at16_reloc": ["python3", "tests/at16_reloc.py"],
    "at17_list": ["python3", "tests/at17_list.py"],
    "at18_ehframe": ["python3", "tests/at18_ehframe.py"],
    "at19_dwarf": ["python3", "tests/at19_dwarf.py"],
    "floats": ["python3", "tests/float/at_floats.py"],
    "unit_encoder": ["python3", "tests/unit_encoder.py"],
    "proofs": [VENV, "tests/proofs.py"],
    "nasm": ["python3", "tests/nasm/compare.py"],
    "clock": ["python3", "tests/clock/run.py"],
    "llvm_decode": ["python3", "tests/llvm_decode.py"],
    "diff_nasm": ["python3", "tests/diff_nasm.py"],
    "malformed": ["python3", "tests/malformed.py"],
    "trophies": ["python3", "tests/trophies/run.py"],
}
ALONE = {"speed": ["python3", "tests/speed.py"]}


def run(command):
    start = time.monotonic()
    r = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    return r.returncode, r.stdout, time.monotonic() - start


def report(name, result):
    code, output, seconds = result
    lines = output.strip().splitlines() or ["(no output)"]
    print(f"{'ok  ' if code == 0 else 'FAIL'} {name:16} {seconds:5.1f}s  " + (lines[-1] if code == 0 else ""), flush=True)
    if code != 0:
        print("\n".join("     " + line for line in lines[-40:]), flush=True)
    return code == 0


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) * 3 // 4))
    a.add_argument("-l", action="store_true", help="list the gates")
    a.add_argument("names", nargs="*")
    a = a.parse_args()
    wanted = lambda name: not a.names or any(n in name for n in a.names)
    if a.l:
        print("\n".join([*GATES, *ALONE]))
        return 0
    with concurrent.futures.ThreadPoolExecutor(len(BUILDS)) as pool:
        built = list(pool.map(lambda src: run(["scripts/build.sh", src]), BUILDS))
    for src, result in zip(BUILDS, built):
        if result[0] != 0:
            report(f"build {src}", result)
            return 1
    good = True
    with concurrent.futures.ThreadPoolExecutor(a.j) as pool:
        jobs = {pool.submit(run, command): name for name, command in GATES.items() if wanted(name)}
        for job in concurrent.futures.as_completed(jobs):
            good &= report(jobs[job], job.result())
    for name, command in ALONE.items():
        if wanted(name):
            good &= report(name, run(command))
    print("every gate passes" if good else "some gates FAILED")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
