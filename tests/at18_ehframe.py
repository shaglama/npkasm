#!/usr/bin/env python3
"""AT-18: .eh_frame unwind records, C _Unwind_Backtrace, per-instruction
GDB stepi backtraces, and C++ exception unwinding across %proc frames.
"""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from at25_thin import ROOT, ObjectFile, tool

NPKASM = ROOT / "build" / "npkasm"
FIXTURES = ROOT / "tests" / "at18"

RECIPE4 = """\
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

# Hand-derived CIE (24 bytes) + FDE (40 bytes) for Recipe 4 (doc 03 s.4.3).
RECIPE4_EH_BYTES = bytes.fromhex(
    # CIE: len=20, id=0, ver=1, "zR\0", code=1, data=-8(0x78), ra=16,
    # auglen=1, enc=0x1b (pcrel|sdata4), def_cfa rsp+8, offset rip -8, nop*2
    "14000000 00000000 01 7a5200 01 78 10 01 1b 0c0708 9001 0000"
    # FDE: len=36, cie_ptr=0x1c, pc_begin=0 (reloc), pc_range=25(0x19), auglen=0
    "24000000 1c000000 00000000 19000000 00"
    # +1: def_cfa_offset 16, offset rbp -16
    "41 0e10 8602"
    # +3 (0x4): def_cfa_register rbp
    "43 0d06"
    # +1 (0x5): offset rbx -24
    "41 8303"
    # +2 (0x7): offset r12 -32
    "42 8c04"
    # +15 (0x16): restore r12
    "4f cc"
    # +1 (0x17): restore rbx
    "41 c3"
    # +1 (0x18): def_cfa rsp+8, restore rbp
    "41 0c0708 c6"
)

RECIPE4_ROWS = [
    "0x0: CFA=RSP+8: RIP=[CFA-8]",
    "0x1: CFA=RSP+16: RBP=[CFA-16], RIP=[CFA-8]",
    "0x4: CFA=RBP+16: RBP=[CFA-16], RIP=[CFA-8]",
    "0x5: CFA=RBP+16: RBX=[CFA-24], RBP=[CFA-16], RIP=[CFA-8]",
    "0x7: CFA=RBP+16: RBX=[CFA-24], RBP=[CFA-16], R12=[CFA-32], RIP=[CFA-8]",
    "0x16: CFA=RBP+16: RBX=[CFA-24], RBP=[CFA-16], RIP=[CFA-8]",
    "0x17: CFA=RBP+16: RBP=[CFA-16], RIP=[CFA-8]",
    "0x18: CFA=RSP+8: RIP=[CFA-8]",
]


def run(*cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=30, **kw)


def sec_by_name(o, name):
    matches = [s for s in o.sections if s["name"] == name]
    return matches


def check_recipe4(tmp, dwarfdump):
    src = tmp / "recipe4.asm"
    obj = tmp / "recipe4.o"
    src.write_text(RECIPE4)
    run(NPKASM, "-felf64", src, "-o", obj)

    o = ObjectFile(obj)
    ehs = sec_by_name(o, ".eh_frame")
    assert len(ehs) == 1, ehs
    eh = ehs[0]
    assert eh["type"] == 0x70000001, hex(eh["type"])
    assert eh["flags"] == 0x2, hex(eh["flags"])
    assert eh["align"] == 8, eh["align"]
    assert eh["data"] == RECIPE4_EH_BYTES, (eh["data"].hex(), RECIPE4_EH_BYTES.hex())
    assert o.relocs[".eh_frame"] == [(0x20, 2, "<.text>", 0)], o.relocs[".eh_frame"]

    sym = next(s for s in o.symbols if s["name"] == "hash_buf")
    assert sym["size"] == 25 and sym["info"] == ((1 << 4) | 2), sym

    dump = run(dwarfdump, "--eh-frame", obj).stdout
    rows = [ln.strip() for ln in dump.splitlines() if re.match(r"^\s*0x[0-9a-f]+:\s+CFA=", ln)]
    assert rows == RECIPE4_ROWS, (rows, RECIPE4_ROWS)

    # --no-eh-frame omits .eh_frame entirely.
    no_eh = tmp / "recipe4_noeh.o"
    run(NPKASM, "-felf64", "--no-eh-frame", src, "-o", no_eh)
    o2 = ObjectFile(no_eh)
    assert not sec_by_name(o2, ".eh_frame") and ".eh_frame" not in o2.relocs


def check_edge_cases(tmp, dwarfdump):
    # Ordinary labels only: no .eh_frame.
    plain = tmp / "plain.asm"
    plain_o = tmp / "plain.o"
    plain.write_text("section .text\nglobal f\nf:\n ret\n")
    run(NPKASM, "-felf64", plain, "-o", plain_o)
    assert not sec_by_name(ObjectFile(plain_o), ".eh_frame")

    # Only nounwind %proc: no .eh_frame.
    nw = tmp / "nw.asm"
    nw_o = tmp / "nw.o"
    nw.write_text("section .text\n%proc f nounwind\n ret\n%endproc\n")
    run(NPKASM, "-felf64", nw, "-o", nw_o)
    assert not sec_by_name(ObjectFile(nw_o), ".eh_frame")

    # Explicit .note.GNU-stack is not duplicated.
    stk = tmp / "stk.asm"
    stk_o = tmp / "stk.o"
    stk.write_text("section .note.GNU-stack noalloc noexec nowrite progbits\nsection .text\n ret\n")
    run(NPKASM, "-felf64", stk, "-o", stk_o)
    assert len(sec_by_name(ObjectFile(stk_o), ".note.GNU-stack")) == 1

    # Large offsets (>63, >255 bytes -> advance_loc1, advance_loc2) and
    # multi-byte ULEB128 CFA offset (>127 bytes).
    big = tmp / "big.asm"
    big_o = tmp / "big.o"
    big.write_text("""\
section .text
%proc big_frame saves rbx
    push rbx
    sub  rsp, 136
    times 80 nop
    add  rsp, 136
    pop  rbx
    ret
%endproc

%proc huge_frame saves r12
    push r12
    times 300 nop
    pop  r12
    ret
%endproc

%proc skip_me nounwind
    ret
%endproc
""")
    run(NPKASM, "-felf64", big, "-o", big_o)
    o = ObjectFile(big_o)
    assert len(o.relocs[".eh_frame"]) == 2, o.relocs[".eh_frame"]
    dump = run(dwarfdump, "--eh-frame", big_o).stdout
    assert "DW_CFA_advance_loc1: 87" in dump, dump
    assert "DW_CFA_advance_loc2: 302" in dump, dump
    assert "CFA=RSP+152: RBX=[CFA-16], RIP=[CFA-8]" in dump, dump
    assert dump.count("FDE cie=00000000") == 2, dump


def check_c_and_gdb(tmp, clang, lld, gdb):
    asm_o = tmp / "unwind_asm.o"
    run(NPKASM, "-felf64", FIXTURES / "unwind_asm.asm", "-o", asm_o)

    # Link with -fomit-frame-pointer so unwinding relies on .eh_frame.
    exe = tmp / "c_walk"
    run(clang, f"--ld-path={shutil.which(lld)}", "-O2", "-g",
        "-fomit-frame-pointer", "-rdynamic", "-no-pie",
        FIXTURES / "c_driver.c", asm_o, "-o", exe)

    # 1. Runtime _Unwind_Backtrace check.
    run(exe)

    # 2. GDB 17.1 stepi check: verify bt at EVERY instruction of all three
    # assembly %procs (rsp-only with early return & normal path, rbp frame,
    # and over-aligned leave frame in .text.cold).
    gdb_py = tmp / "walk_gdb.py"
    gdb_py.write_text(r'''
import gdb

PROCS = {
    "asm_rsp_bridge": ["asm_rsp_bridge", "c_outer", "main"],
    "asm_rbp_bridge": ["asm_rbp_bridge", "asm_rsp_bridge", "c_outer", "main"],
    "asm_leave_bridge": ["asm_leave_bridge", "asm_rbp_bridge", "asm_rsp_bridge", "c_outer", "main"],
}

def proc_bounds(name):
    out = gdb.execute(f"disassemble {name}", to_string=True)
    addrs = []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("=>"):
            line = line[2:].strip()
        if line.startswith("0x"):
            tok = line.split()[0]
            addrs.append(int(tok, 16))
    assert addrs, f"no instructions found for {name}: {out}"
    return set(addrs)

expected_pcs = {name: proc_bounds(name) for name in PROCS}
visited = {name: set() for name in PROCS}

def frame_names():
    out = []
    f = gdb.newest_frame()
    while f is not None and len(out) < 16:
        out.append(f.name() or "<anon>")
        f = f.older()
    return out

gdb.execute("set pagination off")
gdb.execute("set confirm off")
gdb.execute("break asm_rsp_bridge")
gdb.execute("run")

def step_proc_tree():
    steps = 0
    while steps < 2000:
        steps += 1
        pc = int(gdb.parse_and_eval("$pc"))
        cur = None
        for name, pcs in expected_pcs.items():
            if pc in pcs:
                cur = name
                break
        if cur is None:
            break
        visited[cur].add(pc)
        bt = frame_names()
        want = PROCS[cur]
        if bt[:len(want)] != want:
            raise RuntimeError(f"bad backtrace in {cur} at {hex(pc)}: got {bt}, want prefix {want}")
        dis = gdb.execute("x/i $pc", to_string=True)
        if "\tcall" in dis and "target_leaf" in dis:
            gdb.execute("nexti")
        else:
            gdb.execute("stepi")

# First call: c_outer(0) takes early-return path in asm_rsp_bridge.
step_proc_tree()
gdb.execute("continue")
# Second call: c_outer(5) enters asm_rsp_bridge -> asm_rbp_bridge -> asm_leave_bridge.
step_proc_tree()
gdb.execute("continue")

for name, pcs in expected_pcs.items():
    missing = sorted(hex(a) for a in (pcs - visited[name]))
    if missing:
        raise RuntimeError(f"{name}: missed instructions {missing}")

total = sum(len(v) for v in visited.values())
print(f"GDB_STEPI_OK {total}")
''')

    res = run(gdb, "-nx", "-batch", "-ex", f"source {gdb_py}", str(exe))
    m = re.search(r"GDB_STEPI_OK (\d+)", res.stdout)
    assert m, f"GDB walk failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    return int(m.group(1))


def check_cpp_throw(tmp, clangxx, lld):
    asm_o = tmp / "unwind_asm.o"
    run(NPKASM, "-felf64", FIXTURES / "unwind_asm.asm", "-o", asm_o)
    exe = tmp / "cpp_throw"
    run(clangxx, f"--ld-path={shutil.which(lld)}", "-O2", "-fomit-frame-pointer",
        "-no-pie", FIXTURES / "cpp_driver.cpp", asm_o, "-o", exe)
    run(exe)


def main():
    dwarfdump = tool("llvm-dwarfdump-20", ["--version"], "20.1.8")
    clang = tool("clang-20", ["--version"], "20.1.8")
    clangxx = tool("clang++-20", ["--version"], "20.1.8")
    lld = tool("ld.lld-20", ["--version"], "20.1.8")
    gdb = tool("gdb", ["--version"], "17.1")

    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        check_recipe4(tmp, dwarfdump)
        check_edge_cases(tmp, dwarfdump)
        checked_pcs = check_c_and_gdb(tmp, clang, lld, gdb)
        check_cpp_throw(tmp, clangxx, lld)

    print(f"AT-18 pass: Recipe 4 .eh_frame bytes and rows match, "
          f"_Unwind_Backtrace and GDB stepi verified at all {checked_pcs} instructions, "
          f"C++ throw/catch preserved all callee-saved registers")


if __name__ == "__main__":
    main()
