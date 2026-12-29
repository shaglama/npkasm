#!/usr/bin/env python3
"""AT-23 (WP-34, doc 04 section 2.5): Size and speed benchmark on 200,000 lines.

Generates a fixed-seed 200,000-line file:
  - 70% instructions (140,000 lines)
  - 10% data directives (20,000 lines)
  - 10% macro calls (20,000 lines)
  - 10% labels and branches (20,000 lines)

Measures the -O2 build of build/npkasm three times via /usr/bin/time -v.
Max resident set size must be strictly below 128 MiB (131,072 KiB).
Records machine/CPU info and elapsed/RSS figures.
"""

import argparse
import platform
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NPKASM = ROOT / "build" / "npkasm"
TIME_BIN = Path("/usr/bin/time")
RSS_LIMIT_KIB = 128 * 1024  # 128 MiB


def cpu_label():
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def generate_source(seed: int, total_lines: int) -> str:
    """Emit exactly `total_lines` lines with 70/10/10/10 distribution."""
    rng = random.Random(seed)
    n_insn = int(total_lines * 0.70)
    n_data = int(total_lines * 0.10)
    n_macro = int(total_lines * 0.10)
    n_lbl_br = total_lines - n_insn - n_data - n_macro

    # Header (counted inside data/macro budget so total lines == total_lines).
    header = [
        "%macro add_step 2",
        "    add %1, %2",
        "%endmacro",
        "section .text",
    ]
    n_macro -= 3
    n_data -= 1

    regs = ["rax", "rbx", "rcx", "rdx", "rsi", "rdi", "r8", "r9", "r10", "r11", "r12", "r13"]
    insns = [
        lambda: f"    add {rng.choice(regs)}, {rng.choice(regs)}",
        lambda: f"    sub {rng.choice(regs)}, {rng.randint(1, 120)}",
        lambda: f"    xor {rng.choice(regs)}, {rng.choice(regs)}",
        lambda: f"    mov {rng.choice(regs)}, {rng.choice(regs)}",
        lambda: f"    lea {rng.choice(regs)}, [{rng.choice(regs)}+{rng.randint(8, 256)}]",
        lambda: f"    imul {rng.choice(regs)}, {rng.choice(regs)}, {rng.randint(2, 17)}",
        lambda: f"    shl {rng.choice(regs)}, {rng.randint(1, 7)}",
        lambda: f"    cmp {rng.choice(regs)}, {rng.randint(0, 64)}",
    ]

    lines = list(header)
    # 10% labels & branches = pairs of (label, branch) interleaved with instructions & macros.
    blocks = n_lbl_br // 2
    # Distribute n_insn and n_macro evenly across blocks.
    insns_per_block = n_insn // blocks
    rem_insn = n_insn % blocks
    macros_per_block = n_macro // blocks
    rem_macro = n_macro % blocks

    for b in range(blocks):
        lines.append(f".L{b}:")
        k_in = insns_per_block + (1 if b < rem_insn else 0)
        k_mc = macros_per_block + (1 if b < rem_macro else 0)
        for _ in range(k_in):
            lines.append(insns[rng.randrange(len(insns))]())
        for _ in range(k_mc):
            lines.append(f"    add_step {rng.choice(regs)}, {rng.randint(1, 31)}")
        target = f".L{b + 1}" if b + 1 < blocks else f".L{b}"
        lines.append(f"    jne {target}")

    if n_lbl_br % 2 == 1:
        lines.append(".L_end:")

    # 10% data section (1 section directive + n_data - 1 data lines).
    lines.append("section .rodata")
    for i in range(n_data - 1):
        lines.append(f"    dq {i}, {i * 3 + 7}")

    assert len(lines) == total_lines, f"generated {len(lines)} != {total_lines}"
    return "\n".join(lines) + "\n"


def measure_once(src: Path, out: Path):
    if out.exists():
        out.unlink()
    t0 = time.monotonic()
    r = subprocess.run(
        [str(TIME_BIN), "-v", str(NPKASM), "-felf64", str(src), "-o", str(out)],
        capture_output=True,
        text=True,
        check=True,
    )
    elapsed = time.monotonic() - t0
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", r.stderr)
    assert m, f"could not parse RSS from /usr/bin/time -v:\n{r.stderr}"
    rss_kib = int(m.group(1))
    assert out.exists() and out.stat().st_size > 0, "empty object output"
    return elapsed, rss_kib, out.stat().st_size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261229)
    ap.add_argument("--lines", type=int, default=200000)
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()

    assert TIME_BIN.exists(), f"missing {TIME_BIN}"
    assert NPKASM.exists(), f"missing {NPKASM}; build -O2 first"

    src_text = generate_source(args.seed, args.lines)
    times = []
    rss_vals = []
    obj_size = 0
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "bench_200k.asm"
        out = Path(tmp) / "bench_200k.o"
        src.write_text(src_text)
        for _ in range(args.runs):
            dt, rss, sz = measure_once(src, out)
            times.append(dt)
            rss_vals.append(rss)
            obj_size = sz

    max_rss = max(rss_vals)
    max_mib = max_rss / 1024.0
    t_str = ", ".join(f"{t:.3f}s" for t in times)
    r_str = ", ".join(f"{r / 1024.0:.1f} MiB" for r in rss_vals)
    machine = f"{platform.node()} ({cpu_label()})"
    if max_rss >= RSS_LIMIT_KIB:
        sys.exit(
            f"AT-23 FAIL: max RSS {max_mib:.1f} MiB ({max_rss} KiB) >= 128 MiB "
            f"on {args.lines} lines [{t_str}] [{r_str}] on {machine}"
        )
    print(
        f"AT-23 pass: {args.lines} lines -> {obj_size} B object, "
        f"times=[{t_str}], RSS=[{r_str}] (max {max_mib:.1f} MiB < 128 MiB) on {machine}"
    )


if __name__ == "__main__":
    main()
