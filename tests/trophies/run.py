#!/usr/bin/env python3
"""AT-24 (WP-35, doc 04 section 3): Trophies — Rungs 3, 4, 5 and 6.

Each rung is run and reported by itself:
  - Rung 3 (AT-14): 512-byte boot sector matching NASM, ending 55 AA, booting in QEMU.
  - Rung 4: SHA-256 (FIPS 180-4), ChaCha20 (RFC 8439), AVX2 memchr & memcpy
            (10,000 guarded buffers, len 0..4096, align 0..63, PROT_NONE after end),
            assembled with --abi-check=error and linked with clang-20 + ld.lld-20.
  - Rung 5: Freestanding Nitpick runtime assembly floor (_start, npk_sys6,
            npk_switch_stack, npk_fs_switch_call, __morestack, __morestack_non_split,
            npk_clone_raw, npk_sigreturn) assembled by npkasm and tested across
            Nitpick's own backend test programs against the original npkrt.o.
  - Rung 6: noom, a 2.5D game, with the two inner loops of its renderer from
            rung6/columns.asm linked into its C build. The recording that the
            game has in it runs for 720 tics, and the digests of the game's
            state, picture and sound have to be those of the unchanged build,
            tic by tic. The game is pinned by commit in tests/tools.toml; it's
            taken from a checkout beside this one, or else from GitHub.
"""

import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from at25_thin import tool

NPKASM = ROOT / "build" / "npkasm"
RUNG4_DIR = ROOT / "tests" / "trophies" / "rung4"
RUNG5_DIR = ROOT / "tests" / "trophies" / "rung5"
RUNG6_DIR = ROOT / "tests" / "trophies" / "rung6"
NITPICK = ROOT / ".nitpick"


def run_rung3():
    r = subprocess.run([sys.executable, str(ROOT / "tests" / "at14_bin.py")],
                       capture_output=True, text=True, check=False)
    if r.returncode != 0:
        sys.exit(f"Rung 3 FAIL:\n{r.stdout}\n{r.stderr}")
    line = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "ok"
    print(f"Rung 3 PASS: {line}")


def run_rung4(clang, lld):
    asms = ["sha256.asm", "chacha20.asm", "memchr_avx2.asm", "memcpy_avx2.asm"]
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        objs = []
        for name in asms:
            src = RUNG4_DIR / name
            obj = td / (src.stem + ".o")
            r = subprocess.run(
                [str(NPKASM), "-felf64", "--abi-check=error", str(src), "-o", str(obj)],
                capture_output=True, text=True, check=False,
            )
            if r.returncode != 0:
                sys.exit(f"Rung 4 assemble FAIL on {name}:\n{r.stderr}")
            objs.append(str(obj))
        exe = td / "rung4_driver"
        r = subprocess.run(
            [
                clang, f"--ld-path={shutil.which(lld)}", "-O2", "-Wall", "-Wextra", "-Werror",
                str(RUNG4_DIR / "rung4_driver.c"), *objs, "-o", str(exe),
            ],
            capture_output=True, text=True, check=False,
        )
        if r.returncode != 0:
            sys.exit(f"Rung 4 link FAIL:\n{r.stderr}")
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60, check=False)
        if run.returncode != 0:
            sys.exit(f"Rung 4 run FAIL (rc={run.returncode}):\n{run.stdout}\n{run.stderr}")
        print(f"Rung 4 PASS: {run.stdout.strip()}")


def strip_npkrt_asm(src_ll: str) -> str:
    """Remove the module asm routines and define @npk_sys6 from a temp copy of npkrt.ll,
    leaving only a `declare i64 @npk_sys6(...)` so our npkasm object provides them all.
    Keep the two GNU split-stack section notes on npkrt_noasm.o as well (ld.lld checks
    split-stack notes per object file; npkrt_asm.asm emits them for npkrt_asm.o too)."""
    kept = []
    for ln in src_ll.splitlines(keepends=True):
        if ln.startswith("module asm "):
            if ".note.GNU-" in ln or '".previous"' in ln:
                kept.append(ln)
            continue
        kept.append(ln)
    text = "".join(kept)
    # Replace `define i64 @npk_sys6(...) { ... \n}` with `declare i64 @npk_sys6(...)`.
    pat = re.compile(
        r"^define\s+i64\s+@npk_sys6\([^)]*\)\s*\{.*?^\}",
        re.DOTALL | re.MULTILINE,
    )
    new_text, count = pat.subn(
        "declare i64 @npk_sys6(i64, i64, i64, i64, i64, i64, i64)",
        text,
    )
    assert count == 1, f"expected 1 @npk_sys6 definition in npkrt.ll, found {count}"
    # Expose the three TU-internal symbols referenced by the separated asm floor.
    for old, new in (
        ("define internal void @npk_start(", "define void @npk_start("),
        ("@npk_fs_stack_top = internal global ", "@npk_fs_stack_top = global "),
        ("@npk_fs_stack_limit = internal global ", "@npk_fs_stack_limit = global "),
    ):
        assert old in new_text, f"missing expected symbol decl {old!r}"
        new_text = new_text.replace(old, new, 1)
    return new_text


def run_rung5(lld):
    npkc = NITPICK / "build" / "npkc"
    orig_rt = NITPICK / "build" / "npkrt.o"
    rt_ll = NITPICK / "runtime" / "npkrt.ll"
    opt = tool("opt-20", ["--version"], "20.1.8")
    llc = tool("llc-20", ["--version"], "20.1.8")
    assert npkc.exists() and orig_rt.exists() and rt_ll.exists(), "pinned Nitpick build missing"

    # Real Nitpick programs from .nitpick/tests/ exercising every replaced symbol:
    #   - argv_after_release.npk : _start (argv/environ capture), npk_switch_stack, npk_sys6
    #   - sys_calls.npk          : npk_sys6 (valid & invalid syscall numbers)
    #   - atomic_threads.npk     : npk_clone_raw (OS threads + stack + exit)
    #   - channel_threads.npk    : npk_clone_raw + futex/eventfd syscalls
    #   - stack_exhausted.npk    : __morestack -> npk_stack_exhausted -> failsafe (exit 60)
    #   - stack_failsafe_room.npk: __morestack + npk_fs_switch_call (10k deep failsafe stack)
    #   - stack_exhausted_thread.npk: __morestack inside a cloned thread
    #   - echo_tool.npk          : stdout I/O + argv (from backend/fixtures)
    programs = [
        (NITPICK / "tests/backend/programs/argv_after_release.npk", ["arg1", "arg2"]),
        (NITPICK / "tests/backend/programs/sys_calls.npk", []),
        (NITPICK / "tests/backend/programs/atomic_threads.npk", []),
        (NITPICK / "tests/backend/programs/channel_threads.npk", []),
        (NITPICK / "tests/backend/programs/stack_exhausted.npk", []),
        (NITPICK / "tests/backend/programs/stack_failsafe_room.npk", []),
        (NITPICK / "tests/backend/programs/stack_exhausted_thread.npk", []),
        (NITPICK / "tests/backend/fixtures/echo_tool.npk", ["seven"]),
    ]

    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        # 1. Assemble our npkasm runtime floor.
        rt_asm_o = td / "npkrt_asm.o"
        r = subprocess.run(
            [str(NPKASM), "-felf64", str(RUNG5_DIR / "npkrt_asm.asm"), "-o", str(rt_asm_o)],
            capture_output=True, text=True, check=False,
        )
        if r.returncode != 0:
            sys.exit(f"Rung 5 assemble FAIL:\n{r.stderr}")

        # 2. Build stripped npkrt_noasm.o from a temporary copy of npkrt.ll (leaving .nitpick clean).
        stripped_ll = td / "npkrt_noasm.ll"
        stripped_ll.write_text(strip_npkrt_asm(rt_ll.read_text()))
        rt_noasm_o = td / "npkrt_noasm.o"
        subprocess.run(
            [llc, "-O2", "-filetype=obj", "-relocation-model=static",
             str(stripped_ll), "-o", str(rt_noasm_o)],
            check=True, capture_output=True,
        )

        # 3. Compile each Nitpick program once, link with original npkrt.o AND with
        #    (rt_noasm_o + rt_asm_o), run both, and compare exact stdout, stderr, exit code.
        checked = []
        for prog_path, run_args in programs:
            assert prog_path.exists(), f"missing Nitpick test {prog_path}"
            stem = prog_path.stem
            raw_ll = td / f"{stem}.ll"
            opt_ll = td / f"{stem}.opt.ll"
            prog_o = td / f"{stem}.o"
            subprocess.run([str(npkc), str(prog_path), "-o", str(raw_ll)],
                           check=True, capture_output=True)
            subprocess.run([opt, "-O2", "-S", str(raw_ll), "-o", str(opt_ll)],
                           check=True, capture_output=True)
            subprocess.run(
                [llc, "-O2", "-filetype=obj", "-relocation-model=static",
                 str(opt_ll), "-o", str(prog_o)],
                check=True, capture_output=True,
            )

            exe_orig = td / f"{stem}_orig"
            exe_npk = td / f"{stem}_npkasm"
            subprocess.run(
                [lld, "-static", "-o", str(exe_orig), str(prog_o), str(orig_rt)],
                check=True, capture_output=True,
            )
            r_link = subprocess.run(
                [lld, "-static", "-o", str(exe_npk), str(prog_o), str(rt_noasm_o), str(rt_asm_o)],
                capture_output=True, text=True, check=False,
            )
            if r_link.returncode != 0:
                sys.exit(f"Rung 5 link FAIL on {stem}:\n{r_link.stderr}")

            env = dict(os.environ, NPK_PROBE="1")
            ro = subprocess.run([str(exe_orig), *run_args], env=env, capture_output=True, timeout=30)
            rn = subprocess.run([str(exe_npk), *run_args], env=env, capture_output=True, timeout=30)
            if (ro.returncode, ro.stdout, ro.stderr) != (rn.returncode, rn.stdout, rn.stderr):
                sys.exit(
                    f"Rung 5 FAIL on {stem}:\n"
                    f"  orig: rc={ro.returncode} out={ro.stdout!r} err={ro.stderr!r}\n"
                    f"  npk:  rc={rn.returncode} out={rn.stdout!r} err={rn.stderr!r}"
                )
            checked.append(f"{stem}(rc={rn.returncode})")

    print(
        f"Rung 5 PASS: {len(checked)} Nitpick freestanding programs match original npkrt.o "
        f"(stdout, stderr, exit code): {', '.join(checked)}"
    )


def noom_source(pin, td):
    """The pinned commit of the game in td/noom. A commit's name is a hash of what's in it, so where it comes from
    makes no difference."""
    have = [Path(os.environ["NOOM_SRC"])] if "NOOM_SRC" in os.environ else []
    have += [ROOT.parent / "noom", ROOT / "build" / "noom.git"]
    archive = ["archive", "--format=tar", pin["commit"], "-o", str(td / "noom.tar")]
    for repo in have:
        if repo.exists() and subprocess.run(["git", "-C", str(repo), *archive], capture_output=True, check=False).returncode == 0:
            break
    else:
        repo = ROOT / "build" / "noom.git"
        subprocess.run(["git", "init", "-q", "--bare", str(repo)], check=True)
        r = subprocess.run(["git", "-C", str(repo), "fetch", "-q", "--depth", "1", pin["repo"], pin["commit"]],
                           capture_output=True, text=True, check=False)
        if r.returncode != 0:
            sys.exit(f"Rung 6 FAIL: no copy of noom at {pin['commit']} here, and it can't be fetched:\n{r.stderr}")
        subprocess.run(["git", "-C", str(repo), *archive], check=True)
    with tarfile.open(td / "noom.tar") as tar:
        tar.extractall(td / "noom", filter="data")
    return td / "noom"


def without_columns(source):
    """render_25d.c with only declarations of the two functions that columns.asm has."""
    for name in ("draw_tex_column", "draw_flat_column"):
        source, count = re.subn(r"^static (void " + name + r"\([^{]*?\)) \{.*?^\}\n", r"\1;\n", source, flags=re.DOTALL | re.MULTILINE)
        assert count == 1, f"expected one {name} in noom's render_25d.c, found {count}"
    return source


def run_rung6(clang, lld):
    with open(ROOT / "tests" / "tools.toml", "rb") as f:
        pin = tomllib.load(f)["noom"]
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        noom = noom_source(pin, td)
        columns = td / "columns.o"
        r = subprocess.run([str(NPKASM), "-felf64", "--abi-check=error", str(RUNG6_DIR / "columns.asm"), "-o", str(columns)],
                           capture_output=True, text=True, check=False)
        if r.returncode != 0:
            sys.exit(f"Rung 6 assemble FAIL:\n{r.stderr}")
        sources = sorted((noom / "c" / "src").glob("*.c"))
        changed = td / "render_25d.c"
        changed.write_text(without_columns((noom / "c" / "src" / "render_25d.c").read_text()))
        traces, digests = [], []
        for name, files in (("unchanged", sources),
                            ("changed", [s for s in sources if s.name != "render_25d.c"] + [changed, columns])):
            exe, trace = td / name, td / f"{name}.tsv"
            r = subprocess.run([clang, f"--ld-path={lld}", "-std=c17", "-O2", "-I", str(noom / "c" / "include"), *map(str, files), "-o", str(exe)],
                               capture_output=True, text=True, check=False)
            if r.returncode != 0:
                sys.exit(f"Rung 6 build FAIL ({name}):\n{r.stderr}")
            r = subprocess.run([str(exe), "--headless", "--demo", "--bench", "--trace-hashes", str(trace)],
                               capture_output=True, text=True, check=False, timeout=120)
            said = re.search(r"\bdigest=([0-9a-f]{16})\b", r.stdout + r.stderr)
            if r.returncode != 0 or not said:
                sys.exit(f"Rung 6 run FAIL ({name}, rc={r.returncode}):\n{r.stdout}{r.stderr}")
            traces.append(trace.read_text().splitlines())
            digests.append(said[1])
        if digests[0] != pin["digest"]:
            sys.exit(f"Rung 6 FAIL: the unchanged game's digest is {digests[0]}, and {pin['digest']} is pinned")
        tics = len(traces[0]) - 1
        if tics != 720 or len(traces[1]) != len(traces[0]):
            sys.exit(f"Rung 6 FAIL: {tics} tics, and {len(traces[1]) - 1} with npkasm's columns; 720 were wanted")
        for a, b in zip(*traces):
            if a != b:
                sys.exit(f"Rung 6 FAIL: the first tic that differs\n  noom:              {a}\n  with columns.asm:  {b}")
        if digests[1] != digests[0]:
            sys.exit(f"Rung 6 FAIL: digest {digests[1]}, not {digests[0]}")
    print(f"Rung 6 PASS: noom paints the same {tics} tics with its wall and floor columns from npkasm, digest {digests[1]}")


def main():
    clang = tool("clang-20", ["--version"], "20.1.8")
    lld = tool("ld.lld-20", ["--version"], "20.1.8")

    run_rung3()
    run_rung4(clang, lld)
    run_rung5(lld)
    run_rung6(clang, lld)
    print("AT-24 summary: Rungs 3, 4, 5 and 6 PASSED")


if __name__ == "__main__":
    main()
