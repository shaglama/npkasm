#!/usr/bin/env python3
"""Gate AT-03 (plan doc 05 section 3): places survive everything.

Forty generated cases of joined lines, includes and nested macro calls
each put one bad token at a place the generator knows, and the JSON
diagnostic (validated against the contracts schema) must name that
file, line, column and macro trace. Then a generated 100,000-line
file's bytes map back to line and column at 1,000 sampled bytes, joins
included. Needs jsonschema: run with build/venv's python (stage1.sh
makes it); without it the gate has not passed.
"""

import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NPKASM = ROOT / "build" / "npkasm"


def run_npkasm(cwd, main):
    r = subprocess.run([str(NPKASM), "-felf64", "--json-diag", main],
                       capture_output=True, text=True, cwd=cwd)
    return r.returncode, json.loads(r.stderr)


CASES = []


def case(fn):
    CASES.append(fn)
    return fn


# Each builder writes its files under td and returns
# (main file name, expected code, expected place, expected trace names).

def physical_place(text, needle):
    """(line, column) of needle's first byte, counting physical lines
    through backslash joins the way the pool does."""
    starts = [0]
    at = 0
    for line in text.split("\n")[:-1]:
        at += len(line) - 1 if line.endswith("\\") else len(line) + 1
        starts.append(at)
    joined = text.replace("\\\n", "")
    off = joined.index(needle)
    lo = 0
    for i, s in enumerate(starts):
        if s <= off:
            lo = i
    return lo + 1, off - starts[lo] + 1


for pieces in (2, 3, 4, 5, 6, 7):
    @case
    def joined(td, pieces=pieces):
        body = "jmp missing_sym"
        cuts = [len(body) * i // pieces for i in range(pieces + 1)]
        lines = ["section .text", "start:"]
        for i in range(pieces):
            seg = body[cuts[i]:cuts[i + 1]]
            head = "    " if i == 0 else ""
            lines.append(head + seg + ("\\" if i + 1 < pieces else ""))
        text = "\n".join(lines) + "\n"
        (td / "main.asm").write_text(text)
        line, col = physical_place(text, "missing_sym")
        return "main.asm", "NPKASM-SYN-005", ("main.asm", line, col), []


for swallow_at in (1, 2, 4):
    @case
    def comment_swallow(td, swallow_at=swallow_at):
        lines = ["section .text"] + ["; filler"] * (swallow_at - 1)
        lines.append("; this comment takes the next line with it\\")
        lines.append("eaten: nop")
        use_line = len(lines) + 1
        lines.append("    jmp eaten")
        (td / "main.asm").write_text("\n".join(lines) + "\n")
        # eaten was never defined: the use, at its physical line, says so.
        return "main.asm", "NPKASM-SYN-005", ("main.asm", use_line, 9), []


for depth, bad_line in ((1, 3), (1, 7), (2, 2), (2, 9), (3, 4), (3, 12)):
    @case
    def include_chain(td, depth=depth, bad_line=bad_line):
        name = "main.asm"
        for level in range(depth):
            nxt = f"inc{level}.inc"
            (td / name).write_text(f'%include "{nxt}"\n' if level == 0 or True else "")
            name = nxt
        lines = ["; pad"] * (bad_line - 1) + ["section .text", "    jmp deep_missing"]
        (td / name).write_text("\n".join(lines) + "\n")
        return "main.asm", "NPKASM-SYN-005", (name, bad_line + 1, 9), []


for depth in (1, 2, 3, 4):
    for pad in (0, 5):
        @case
        def macro_nest(td, depth=depth, pad=pad):
            lines = []
            for i in range(depth):
                lines.append(f"%macro m{i} 0")
                lines.append(f"    m{i + 1}" if i + 1 < depth else "    jmp nest_missing")
                lines.append("%endmacro")
            lines += ["; pad"] * pad
            lines.append("section .text")
            call_line = len(lines) + 1
            lines.append("m0")
            (td / "main.asm").write_text("\n".join(lines) + "\n")
            trace = [f"m{i}" for i in reversed(range(depth))]
            return "main.asm", "NPKASM-SYN-005", ("main.asm", call_line, 1), trace


for pad in (0, 2, 6, 11):
    @case
    def macro_from_include(td, pad=pad):
        (td / "defs.inc").write_text("%macro shoot 0\n    jmp inc_missing\n%endmacro\n")
        lines = ['%include "defs.inc"'] + ["; pad"] * pad + ["section .text"]
        call_line = len(lines) + 1
        lines.append("shoot")
        (td / "main.asm").write_text("\n".join(lines) + "\n")
        return "main.asm", "NPKASM-SYN-005", ("main.asm", call_line, 1), ["shoot"]


for use_at in (2, 5, 9):
    @case
    def define_chain(td, use_at=use_at):
        lines = ["%define GO jmp define_missing", "section .text"]
        lines += ["; pad"] * max(0, use_at - 3)
        use_line = len(lines) + 1
        lines.append("GO")
        (td / "main.asm").write_text("\n".join(lines) + "\n")
        return "main.asm", "NPKASM-SYN-005", ("main.asm", use_line, 1), ["GO"]


for with_arg in (0, 1):
    for pad in (1, 8):
        @case
        def unknown_insn(td, with_arg=with_arg, pad=pad):
            lines = ["section .text"] + ["; pad"] * pad
            bad = len(lines) + 1
            lines.append("    frobnicate rax" if with_arg else "    frobnicate")
            (td / "main.asm").write_text("\n".join(lines) + "\n")
            # Alone on its line an unknown word is a label, which gets a warning.
            return "main.asm", "NPKASM-SYN-003" if with_arg else "NPKASM-SYN-008", ("main.asm", bad, 5), []


for label_pad in (0, 4):
    @case
    def macro_local(td, label_pad=label_pad):
        lines = ["%macro spin 0", "    %%top: nop", "    jmp %%missing_local",
                 "%endmacro", "section .text"] + ["; pad"] * label_pad
        call_line = len(lines) + 1
        lines.append("spin")
        (td / "main.asm").write_text("\n".join(lines) + "\n")
        return "main.asm", "NPKASM-SYN-005", ("main.asm", call_line, 1), ["spin"]


for pad in (0, 3):
    @case
    def include_missing(td, pad=pad):
        lines = ["; pad"] * pad + ['%include "no_such_file.inc"', "section .text", "nop"]
        (td / "main.asm").write_text("\n".join(lines) + "\n")
        return "main.asm", "NPKASM-SRC-002", ("main.asm", pad + 1, 1), []


for pad in (1, 6):
    @case
    def define_from_include(td, pad=pad):
        (td / "defs.inc").write_text("%define HOP jmp definc_missing\n")
        lines = ['%include "defs.inc"', "section .text"] + ["; pad"] * pad
        use_line = len(lines) + 1
        lines.append("HOP")
        (td / "main.asm").write_text("\n".join(lines) + "\n")
        return "main.asm", "NPKASM-SYN-005", ("main.asm", use_line, 1), ["HOP"]


for depth in (2, 3):
    @case
    def include_in_macro_file(td, depth=depth):
        # main includes a file defining a macro that calls a macro from
        # a file the first one includes.
        (td / "inner.inc").write_text("%macro deep 0\n    jmp chain_missing\n%endmacro\n")
        mid = '%include "inner.inc"\n%macro middle 0\n    deep\n%endmacro\n'
        if depth == 3:
            (td / "mid.inc").write_text(mid)
            (td / "main.asm").write_text('%include "mid.inc"\nsection .text\nmiddle\n')
            return "main.asm", "NPKASM-SYN-005", ("main.asm", 3, 1), ["deep", "middle"]
        (td / "main.asm").write_text(mid + "section .text\nmiddle\n")
        return "main.asm", "NPKASM-SYN-005", ("main.asm", 6, 1), ["deep", "middle"]


def big_file_places(placecheck, td):
    rng = random.Random(20261228)
    physical = []
    for i in range(100000):
        n = rng.randrange(0, 60)
        line = ("; line %d " % i) + "x" * n
        if rng.randrange(0, 7) == 0 and i + 1 < 100000:
            line += "\\"          # joined into the next physical line
        physical.append(line)
    text = "\n".join(physical) + "\n"
    (td / "big.asm").write_text(text)
    # The joined text and each physical line's start in it, by the same
    # rule the pool applies (doc 01 section 2): a backslash directly
    # before the newline is taken out with it.
    joined_parts = []
    starts = [0]
    at = 0
    for line in physical:
        if line.endswith("\\"):
            joined_parts.append(line[:-1])
            at += len(line) - 1
        else:
            joined_parts.append(line)
            at += len(line) + 1
        starts.append(at)
    joined_len = at
    samples = sorted({0, joined_len - 1} |
                     {rng.randrange(0, joined_len) for _ in range(998)})
    (td / "offs.txt").write_text("\n".join(str(o) for o in samples) + "\n")

    def expected(off):
        lo, hi = 0, len(starts)
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if starts[mid] <= off:
                lo = mid
            else:
                hi = mid
        return lo + 1, off - starts[lo] + 1

    r = subprocess.run([str(placecheck), str(td / "big.asm"), str(td / "offs.txt")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("AT-03 FAIL: placecheck failed\n" + r.stderr)
        return False
    got = [tuple(int(x) for x in line.split()) for line in r.stdout.splitlines()]
    want = [expected(o) for o in samples]
    if got != want:
        for o, g, w in zip(samples, got, want):
            if g != w:
                print(f"AT-03 FAIL: offset {o}: place is {g}, generator says {w}")
                break
        return False
    return True


def check_json(td, schema, validate):
    """The diagnostic stream must be one UTF-8 report, including optional messages."""
    source = td / "report.asm"
    source.write_text("%macro m 0\nnop\n%endmacro\nm\n")
    for dest in ([], ["-Z", "result.json"], ["-s"]):
        r = subprocess.run([NPKASM, "-Wunknown-warning", "-Wmissing-class", "--json-diag",
                            "--trace-macro=m", "--info", *dest, source.name], cwd=td, capture_output=True)
        data = (td / "result.json").read_bytes() if "-Z" in dest else r.stdout if "-s" in dest else r.stderr
        report = json.loads(data.decode())
        validate(report, schema)
        assert r.returncode == report["exitCode"] == 0 and (not dest or not r.stderr), r
        records = report["diagnostics"]
        assert [d["severity"] for d in records] == ["Warning", "Note", "Note", "Note", "Note"], records
        assert "emits " in records[2]["message"] and "passes" in records[-1]["message"], records

    # A %line can use zero or an empty name. Neither is a place in the schema.
    bad = b"bad \\ and \xff\xc0\x80\xed\xa0\x80\xf4\x90\x80\x80 end\xe2"
    source.write_bytes(b'%line 0+0 ""\n%error "' + bad + b'"\n' + '%warning "valid ¢ € 🐧"\n'.encode())
    rc, report = run_npkasm(td, source.name)
    validate(report, schema)
    assert rc == report["exitCode"] == 1
    first, second = report["diagnostics"]
    assert first["place"] == {"file": source.name, "line": 2, "column": 1}, first
    assert first["message"].endswith(bad.decode("latin1")), first
    assert second["message"].endswith("valid ¢ € 🐧"), second


def main():
    try:
        import jsonschema
    except ImportError:
        print("AT-03 NOT RUN: jsonschema is missing (use build/venv's python)")
        return 1
    if not NPKASM.exists():
        r = subprocess.run(["scripts/build.sh", "src/npkasm.npk"],
                           capture_output=True, text=True, cwd=ROOT)
        if r.returncode != 0:
            print("AT-03 FAIL: npkasm doesn't build")
            return 1
    schema = json.loads((ROOT / "roadmap/plan/npkasm-contracts.schema.json").read_text())
    report_schema = {"$defs": schema["$defs"], "$ref": "#/$defs/DiagnosticReportV1"}
    assert len(CASES) >= 40, f"only {len(CASES)} cases"
    with tempfile.TemporaryDirectory() as base:
        base = Path(base)
        check_json(base, report_schema, jsonschema.validate)
        for n, build in enumerate(CASES):
            td = base / f"case{n}"
            td.mkdir()
            main_name, code, place, trace = build(td)
            rc, report = run_npkasm(td, main_name)
            jsonschema.validate(report, report_schema)
            if rc != (code != "NPKASM-SYN-008") or not report["diagnostics"]:
                print(f"AT-03 FAIL: case {n} ({build.__name__}): rc={rc}, report={report}")
                return 1
            d = report["diagnostics"][0]
            got_place = (d.get("place", {}).get("file"),
                         d.get("place", {}).get("line"),
                         d.get("place", {}).get("column"))
            got_trace = [t["macroName"] for t in d.get("macroTrace", [])]
            if d["code"] != code or got_place != place or got_trace != trace:
                print(f"AT-03 FAIL: case {n} ({build.__name__}):")
                print(f"  want code={code} place={place} trace={trace}")
                print(f"  got  code={d['code']} place={got_place} trace={got_trace}")
                return 1
        r = subprocess.run(["scripts/build.sh", "tests/at03/placecheck.npk"],
                           capture_output=True, text=True, cwd=ROOT)
        if r.returncode != 0:
            print("AT-03 FAIL: placecheck doesn't build\n" + r.stdout + r.stderr)
            return 1
        if not big_file_places(ROOT / "build" / "placecheck", base):
            return 1
    print(f"AT-03 pass: {len(CASES)} cases name the right place and trace; "
          f"1,000 sampled bytes of a 100,000-line file map back exactly")
    return 0


if __name__ == "__main__":
    sys.exit(main())
