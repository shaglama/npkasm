#!/usr/bin/env python3
"""AT-19: DWARF 5 (-g) verification with llvm-dwarfdump --verify, GDB 17.1
line stops across included files, macros (--debug-macros=call and body),
and multiple executable sections, plus --debug-prefix-map reproducibility.
"""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from at25_thin import ROOT, ObjectFile, tool

NPKASM = ROOT / "build" / "npkasm"
FIXTURES = ROOT / "tests" / "at19"

# Hand-derived expected (basename, line) stops when stepping through
# dwarf_entry(5) -> cold_finish() in tests/at19/step_main.asm.
EXPECTED_CALL_STOPS = [
    ("step_main.asm", 12),   # sub rsp, 8
    ("step_main.asm", 13),   # mov rax, rdi
    ("step_main.asm", 14),   # local_mul (call site)
    ("step_main.asm", 15),   # inc_add2 rax (call site)
    ("step_inc.asm", 8),     # add rax, 10
    ("step_inc.asm", 9),     # add rax, 20
    ("step_main.asm", 18),   # call cold_finish
    ("step_main.asm", 26),   # add rax, 100 (in .text.cold)
    ("step_main.asm", 27),   # add rax, 200 (in .text.cold)
    ("step_main.asm", 28),   # ret (in .text.cold)
    ("step_main.asm", 19),   # add rsp, 8 (in .text)
    ("step_main.asm", 20),   # ret (in .text)
]

EXPECTED_BODY_STOPS = [
    ("step_main.asm", 12),   # sub rsp, 8
    ("step_main.asm", 13),   # mov rax, rdi
    ("step_main.asm", 5),    # shl rax, 1 (local_mul body)
    ("step_main.asm", 6),    # add rax, 1 (local_mul body)
    ("step_inc.asm", 3),     # add %1, 3 (inc_add2 body)
    ("step_inc.asm", 4),     # add %1, 4 (inc_add2 body)
    ("step_inc.asm", 8),     # add rax, 10
    ("step_inc.asm", 9),     # add rax, 20
    ("step_main.asm", 18),   # call cold_finish
    ("step_main.asm", 26),   # add rax, 100
    ("step_main.asm", 27),   # add rax, 200
    ("step_main.asm", 28),   # ret
    ("step_main.asm", 19),   # add rsp, 8
    ("step_main.asm", 20),   # ret
]


def run(*cmd, cwd=None):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=30, cwd=cwd)


def verify_dwarf(dwarfdump, path, allow_crt_warnings=False):
    r = run(dwarfdump, "--verify", path)
    assert "No errors." in r.stdout, r.stdout
    if not allow_crt_warnings:
        assert "warning:" not in (r.stdout + r.stderr).lower(), r.stdout + r.stderr


def check_shapes(tmp, dwarfdump):
    # 0 code sections (data-only file with -g).
    zero = tmp / "zero.asm"
    zero_o = tmp / "zero.o"
    zero.write_text("section .data\nval: dq 7\n")
    run(NPKASM, "-felf64", "-g", zero, "-o", zero_o)
    verify_dwarf(dwarfdump, zero_o)
    oz = ObjectFile(zero_o)
    names_z = [s["name"] for s in oz.sections]
    assert ".debug_rnglists" not in names_z

    # 1 code section: low_pc/high_pc, no .debug_rnglists.
    one = tmp / "one.asm"
    one_o = tmp / "one.o"
    one.write_text("section .text\nglobal f\nf:\n mov eax, 1\n ret\n")
    run(NPKASM, "-felf64", "-g", one, "-o", one_o)
    verify_dwarf(dwarfdump, one_o)
    o1 = ObjectFile(one_o)
    names_1 = [s["name"] for s in o1.sections]
    assert ".debug_rnglists" not in names_1
    info1 = run(dwarfdump, "--debug-info", one_o).stdout
    assert "DW_AT_low_pc" in info1 and "DW_AT_high_pc" in info1
    assert "DW_LANG_Mips_Assembler" in info1

    # 2 code sections + %proc: .eh_frame, .debug_rnglists, exact ELF section order (doc 03 s.4.2).
    two_o = tmp / "two.o"
    run(NPKASM, "-felf64", "-g", FIXTURES / "step_main.asm", "-o", two_o)
    verify_dwarf(dwarfdump, two_o)
    o2 = ObjectFile(two_o)
    names_2 = [s["name"] for s in o2.sections]
    assert ".eh_frame" in names_2 and ".debug_rnglists" in names_2
    assert names_2.index(".text") < names_2.index(".text.cold") < names_2.index(".eh_frame")
    assert names_2.index(".eh_frame") < names_2.index(".debug_abbrev") < names_2.index(".note.GNU-stack")
    # What the file itself needs comes in NASM's order.
    at = names_2.index(".note.GNU-stack") + 1
    assert names_2[at:at + 3] == [".shstrtab", ".symtab", ".strtab"], names_2
    assert names_2[at + 3:] == [".rela" + n for n in names_2[:at] if ".rela" + n in names_2], names_2

    by_name = {s["name"]: s for s in o2.sections}
    assert by_name[".debug_str"]["flags"] == 0x30 and by_name[".debug_str"]["entsize"] == 1
    assert by_name[".debug_line_str"]["flags"] == 0x30 and by_name[".debug_line_str"]["entsize"] == 1
    assert by_name[".debug_aranges"]["align"] == 16

    info2 = run(dwarfdump, "--debug-info", two_o).stdout
    assert "DW_AT_ranges" in info2 and "DW_AT_low_pc" not in info2


def check_gdb_stops(tmp, clang, lld, gdb, dwarfdump, mode, expected):
    asm_o = tmp / f"step_{mode}.o"
    exe = tmp / f"step_{mode}"
    extra = () if mode == "call" else ("--debug-macros=body",)
    run(NPKASM, "-felf64", "-g", *extra, FIXTURES / "step_main.asm", "-o", asm_o)
    verify_dwarf(dwarfdump, asm_o)

    run(clang, f"--ld-path={shutil.which(lld)}", "-O0", "-g", "-no-pie",
        FIXTURES / "driver.c", asm_o, "-o", exe)
    verify_dwarf(dwarfdump, exe, allow_crt_warnings=True)
    run(exe)

    gdb_py = tmp / f"stops_{mode}.py"
    gdb_py.write_text(r'''
import os
import gdb

gdb.execute("set pagination off")
gdb.execute("set confirm off")
gdb.execute("break dwarf_entry")
gdb.execute("run")

stops = []
for _ in range(40):
    frame = gdb.newest_frame()
    name = frame.name()
    if name not in ("dwarf_entry", "cold_finish"):
        break
    sal = frame.find_sal()
    assert sal.symtab is not None, f"missing symtab in {name} at {hex(int(gdb.parse_and_eval('$pc')))}"
    stops.append((os.path.basename(sal.symtab.filename), sal.line))
    gdb.execute("step")

print("STOPS:", repr(stops))
''')
    res = run(gdb, "-nx", "-batch", "-ex", f"source {gdb_py}", str(exe))
    m = re.search(r"STOPS: (\[.*\])", res.stdout)
    assert m, f"GDB failed in mode={mode}:\n{res.stdout}\n{res.stderr}"
    got = eval(m.group(1))
    assert got == expected, f"mode={mode}:\n  got : {got}\n  want: {expected}"

    # Also verify setting a breakpoint directly by included file:line works.
    bp_res = run(gdb, "-nx", "-batch",
                 "-ex", "set pagination off",
                 "-ex", "break step_inc.asm:8",
                 "-ex", "run",
                 "-ex", "frame",
                 str(exe))
    assert "step_inc.asm:8" in bp_res.stdout, bp_res.stdout


BYTES = """\
section .text
f:  db 0xf3, 0x0f, 0x1e, 0xfa       ; endbr64
    ret
    align 16
    dd 5
    ret
section .data
    db 1
section .more exec
    db 0x90
"""


def check_bytes(tmp, dwarfdump):
    """What a db or an align puts into a section with code has a line as well: a function can begin with it."""
    (tmp / "bytes.asm").write_text(BYTES)
    run(NPKASM, "-felf64", "-g", tmp / "bytes.asm", "-o", tmp / "bytes.o")
    verify_dwarf(dwarfdump, tmp / "bytes.o")
    dump = run(dwarfdump, "--debug-line", tmp / "bytes.o").stdout
    rows = [(int(m[1], 16), int(m[2])) for m in re.finditer(r"^0x([0-9a-f]+) +(\d+) (?!.*end_sequence)", dump, re.M)]
    assert rows == [(0, 2), (4, 3), (5, 4), (16, 5), (20, 6), (0, 10)], rows


def check_prefix_map(tmp, dwarfdump):
    dir_a = tmp / "build_alpha_111"
    dir_b = tmp / "build_beta_22222"
    for d in (dir_a, dir_b):
        (d / "inc").mkdir(parents=True)
        shutil.copy(FIXTURES / "step_inc.asm", d / "inc" / "step_inc.asm")
        shutil.copy(FIXTURES / "step_main.asm", d / "step_main.asm")

    # 1. Relative input assembled from two different working directories.
    oa_rel = tmp / "a_rel.o"
    ob_rel = tmp / "b_rel.o"
    run(NPKASM, "-felf64", "-g", "-I", "inc", f"--debug-prefix-map={dir_a}=/repro",
        "step_main.asm", "-o", oa_rel, cwd=dir_a)
    run(NPKASM, "-felf64", "-g", "-I", "inc", f"--debug-prefix-map={dir_b}=/repro",
        "step_main.asm", "-o", ob_rel, cwd=dir_b)
    assert oa_rel.read_bytes() == ob_rel.read_bytes(), "relative --debug-prefix-map objects differ"
    verify_dwarf(dwarfdump, oa_rel)
    dump = run(dwarfdump, "--debug-info", "--debug-line", oa_rel).stdout
    assert '"/repro"' in dump and "build_alpha" not in dump and "build_beta" not in dump, dump

    # 2. Absolute input and absolute -I path from two different directories.
    oa_abs = tmp / "a_abs.o"
    ob_abs = tmp / "b_abs.o"
    run(NPKASM, "-felf64", "-g", "-I", str(dir_a / "inc"), f"--debug-prefix-map={dir_a}=/repro",
        str(dir_a / "step_main.asm"), "-o", oa_abs, cwd=dir_a)
    run(NPKASM, "-felf64", "-g", "-I", str(dir_b / "inc"), f"--debug-prefix-map={dir_b}=/repro",
        str(dir_b / "step_main.asm"), "-o", ob_abs, cwd=dir_b)
    assert oa_abs.read_bytes() == ob_abs.read_bytes(), "absolute --debug-prefix-map objects differ"
    verify_dwarf(dwarfdump, oa_abs)
    assert b"build_alpha" not in oa_abs.read_bytes() and b"build_beta" not in ob_abs.read_bytes()


def main():
    dwarfdump = tool("llvm-dwarfdump-20", ["--version"], "20.1.8")
    clang = tool("clang-20", ["--version"], "20.1.8")
    lld = tool("ld.lld-20", ["--version"], "20.1.8")
    gdb = tool("gdb", ["--version"], "17.1")

    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        check_shapes(tmp, dwarfdump)
        check_gdb_stops(tmp, clang, lld, gdb, dwarfdump, "call", EXPECTED_CALL_STOPS)
        check_gdb_stops(tmp, clang, lld, gdb, dwarfdump, "body", EXPECTED_BODY_STOPS)
        check_bytes(tmp, dwarfdump)
        check_prefix_map(tmp, dwarfdump)

    print("AT-19 pass: DWARF 5 passes llvm-dwarfdump --verify with 0 warnings, "
          f"GDB 17.1 matches {len(EXPECTED_CALL_STOPS)} call stops and {len(EXPECTED_BODY_STOPS)} body stops, "
          "--debug-prefix-map builds match byte for byte")


if __name__ == "__main__":
    main()
