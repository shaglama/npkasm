#!/usr/bin/env python3
"""Runs every gate of every stage, many at once.

    all.py [-j N] [-l] [-x NAME]... [--part K/N] [NAME...]

Builds the programs the gates need first, and build/venv with the two Python
packages that tests/tools.toml pins, then runs the gates side by side.
Those of ALONE run last, one by one: the speed gate so that nothing disturbs
its clock, and NIKOS because it reads what at01_seed has built. With names,
only the gates whose name has one of them in it. Prints each gate's own last
line, and all of its output when it fails. The stage scripts run the same
gates in order, for when that matters.

-x leaves a gate out, by its whole name, for a machine that can't run it. The
last line says so then: a gate that isn't run hasn't passed.

--part 1/3 runs a third of the gates that were asked for, so that three
machines can share them. Each gate is in one part, and the parts take about
the same time.
"""
import argparse, concurrent.futures, os, pathlib, subprocess, sys, time, tomllib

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
    "diff_macros": ["python3", "tests/diff_macros.py", "--seed", "50", "--cases", "2400"],
    "nasm_warnings": ["python3", "tests/nasm/compare.py", "-w"],
    "printed": ["python3", "tests/nasm/printed.py"],
    "other_formats": ["python3", "tests/nasm/compare.py", "--as", "elf32,elfx32,ith,srec,win64,win32,coff,macho64,macho32,obj,obj2,aout,aoutb,as86", "--every", "16"],
    "doc_examples": ["python3", "tests/doc_examples.py"],
    "formats": ["python3", "tests/formats.py"],
    "nasm_included": ["python3", "tests/nasm/compare.py", "--included", "--every", "4"],
    "command_line": ["python3", "tests/command_line.py"],
    "diagnostics": ["python3", "scripts/gen_diagnostics.py", "--check"],
    "clock": ["python3", "tests/clock/run.py"],
    "llvm_decode": ["python3", "tests/llvm_decode.py"],
    "diff_nasm": ["python3", "tests/diff_nasm.py"],
    "malformed": ["python3", "tests/malformed.py"],
    "real": ["python3", "tests/real.py"],
    "trophies": ["python3", "tests/trophies/run.py"],
}
# What the long ones take, in seconds on a small machine; any other counts for 5. Only --part goes by this.
HEAVY = {"malformed": 270, "diff_macros": 150, "diff_nasm": 115, "nasm_warnings": 98, "nasm": 95, "real": 200, "printed": 60, "nasm_included": 40, "llvm_decode": 25, "trophies": 20}
ALONE = {"at02_nikos": ["tests/at02_nikos.sh"], "speed": ["python3", "tests/speed.py"]}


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


def part_of(names, part, parts):
    """The names that part `part` of `parts` has: the heaviest first, each to the part with the least to do."""
    loads, mine = [0] * parts, set()
    for name in sorted(names, key=lambda n: (-HEAVY.get(n, 5), n)):
        lightest = loads.index(min(loads))
        loads[lightest] += HEAVY.get(name, 5)
        if lightest == part - 1:
            mine.add(name)
    return mine


def make_venv():
    """build/venv, for the gates that need packages which Python hasn't got itself."""
    pins = tomllib.loads((ROOT / "tests/tools.toml").read_text())
    wanted = {"jsonschema": pins["jsonschema"]["version"], "z3-solver": pins["z3"]["version"] + ".0"}
    has = "from importlib.metadata import version; import sys; sys.exit(any(version(p.split('==')[0]) != p.split('==')[1] for p in sys.argv[1:]))"
    packages = [f"{name}=={version}" for name, version in wanted.items()]
    if (ROOT / VENV).exists() and run([VENV, "-c", has, *packages])[0] == 0:
        return 0, "", 0.0
    made = run([sys.executable, "-m", "venv", "build/venv"])
    return made if made[0] != 0 else run([VENV, "-m", "pip", "install", "-q", *packages])


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) * 3 // 4))
    a.add_argument("-l", action="store_true", help="list the gates")
    a.add_argument("-x", action="append", default=[], metavar="NAME", help="leave this gate out")
    a.add_argument("--part", metavar="K/N", default="1/1", help="only the Kth of N parts")
    a.add_argument("names", nargs="*")
    args, a = a, a.parse_args()
    if a.j < 1:
        args.error("-j needs a positive number of workers")
    names = [*GATES, *ALONE]
    unknown = [x for x in a.x if x not in names]
    if unknown:
        args.error(f"no gate is called {unknown[0]}")
    for pattern in a.names:
        if not any(pattern in name for name in names):
            args.error(f"no gate matches {pattern!r} (use -l to list the gates)")
    part, _, parts = a.part.partition("/")
    if not (part.isdecimal() and parts.isdecimal() and 1 <= int(part) <= int(parts)):
        args.error("--part wants K/N, such as 1/3")
    asked = [name for name in names if name not in a.x and (not a.names or any(n in name for n in a.names))]
    if not asked:
        args.error("no gates left after exclusions")
    mine = part_of(asked, int(part), int(parts))
    wanted = lambda name: name in mine
    if a.l:
        print("\n".join(name for name in names if wanted(name)))
        return 0
    with concurrent.futures.ThreadPoolExecutor(len(BUILDS)) as pool:
        built = list(pool.map(lambda src: run(["scripts/build.sh", src]), BUILDS))
    for src, result in zip(BUILDS, built):
        if result[0] != 0:
            report(f"build {src}", result)
            return 1
    if any(wanted(name) and command[0] == VENV for name, command in GATES.items()):
        made = make_venv()
        if made[0] != 0:
            report("build/venv", made)
            return 1
    good = True
    with concurrent.futures.ThreadPoolExecutor(a.j) as pool:
        jobs = {pool.submit(run, command): name for name, command in GATES.items() if wanted(name)}
        for job in concurrent.futures.as_completed(jobs):
            good &= report(jobs[job], job.result())
    for name, command in ALONE.items():
        if wanted(name):
            good &= report(name, run(command))
    left = f", but not run: {', '.join(a.x)}" if a.x else ""
    left += f" (part {a.part}, {len(mine)} of {len(asked)} gates)" if int(parts) > 1 else ""
    print(("some gates FAILED" if not good else "every gate asked for passes" if a.names else "every gate passes") + left)
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
