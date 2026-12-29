#!/usr/bin/env python3
"""AT-16. Compare ELF64 fields and RELA records, then link and use all nine kinds."""

import shutil
import subprocess
import tempfile
from pathlib import Path

from at15_layout import as_nasm, assemble
from at25_thin import ROOT, ObjectFile, tool

FIXTURES = ROOT / "tests/at16"
KINDS = {1, 2, 4, 9, 10, 11, 22, 23, 24}


def check(*cmd):
    subprocess.run(cmd, check=True, timeout=30)


def compare(tmp, source, oracle, translation=None):
    got = assemble(tmp, source)
    src, out = tmp / "ref.s", tmp / "ref.o"
    src.write_text((translation or source) + "\n")
    check(*oracle, src, "-o", out)
    ref = ObjectFile(out)
    content = got.content()
    for name, (_, _, _, data) in ref.content().items():
        if not data:
            continue
        actual = content[name][3]
        if actual != data:
            i = next((i for i, (a, b) in enumerate(zip(actual, data)) if a != b),
                     min(len(actual), len(data)))
            raise AssertionError((name, i, actual[i:i+16].hex(), data[i:i+16].hex()))
    assert got.relocs.keys() == ref.relocs.keys()
    for section, expected in ref.relocs.items():
        actual = got.relocs[section]
        assert len(actual) == len(expected), (section, len(actual), len(expected))
        for a, b in zip(actual, expected):
            assert a == b, (section, a, b)
    return got


def trailing(mem):
    # A displacement can be followed by 0, 1, 2 or 4 immediate bytes.
    return [f"mov eax, [{mem}]", f"mov byte [{mem}], 12",
            f"mov word [{mem}], 1234", f"mov dword [{mem}], 12345678"]


def ordinary(tmp, nasm):
    lines = ["""extern outside, outside_tls
common buffer 16:8
global public_data:data, hidden_data:data hidden, tlsvar:data
global target:function, hidden_target:function hidden
section .data
    dd 0
private_data: dq 1
public_data: dq 2
hidden_data: dq 3
section .tdata
    dd 0
tlsvar: dd 4
section .text
    nop
target: ret
hidden_target: ret
    call target
    jmp hidden_target
    mov rax, [rel target]
    dd target-$, hidden_target-$
    dq target-$, hidden_target-$"""]
    for sym in ("private_data", "public_data", "hidden_data", "outside", "buffer"):
        lines.extend([f"dd {sym}+4", f"dq {sym}-1",
                      f"dd {sym}-$, {sym}-$+4", f"dq {sym}-$, {sym}-$-8",
                      f"mov eax, {sym}", f"mov rax, {sym}", f"mov rax, dword {sym}",
                      f"push {sym}", f"mov eax, [rbx+{sym}]", f"mov eax, [ebx+{sym}]"])
        lines.extend(trailing(f"abs {sym}+8"))
        lines.extend(trailing(f"rel {sym}-2"))
    lines.extend(["mov dword [rel outside+8], dword public_data-4",
                  "mov qword [rel outside], outside", "add rax, outside",
                  "imul rax, rbx, outside"])
    for sym in ("outside", "public_data", "hidden_data"):
        lines.extend(trailing(f"rel {sym} wrt ..got"))
    for sym in ("outside_tls", "tlsvar"):
        lines.extend(trailing(f"rel {sym} wrt ..gottpoff"))
    lines.append("section .other progbits alloc exec")
    for sym in ("target", "hidden_target", "outside"):
        lines.extend([f"call {sym}", f"jmp {sym}", f"jnz {sym}",
                      f"call {sym} wrt ..plt", f"jmp {sym} wrt ..plt"])
    obj = compare(tmp, "\n".join(lines), [nasm, "-f", "elf64"])
    assert {r[1] for rows in obj.relocs.values() for r in rows} == KINDS - {23}
    count = sum(map(len, obj.relocs.values()))
    # Even an empty implicit .text needs a section symbol if referenced.
    for definition in ("anchor:", "anchor equ $"):
        obj = compare(tmp, definition + "\nsection .data\ndq anchor", [nasm, "-f", "elf64"])
        count += len(obj.relocs[".data"])
    return count


def tls(tmp, gas):
    src = ["""extern imported
global exported:data, concealed:data hidden, replaceable:data weak
section .tdata
dd 0
private_var: dd 1
exported: dd 2
concealed: dd 3
replaceable: dd 4
late: dd 5
global late:data
section .text"""]
    ref = [""".intel_syntax noprefix
.global exported, concealed, late
.weak replaceable
.hidden concealed
.section .tdata,"awT",@progbits
.long 0
private_var: .long 1
exported: .long 2
concealed: .long 3
replaceable: .long 4
late: .long 5
.text"""]
    names = ("private_var", "exported", "concealed", "replaceable", "imported")
    for name in names:
        src.extend(trailing(f"fs:{name} wrt ..tpoff"))
        ref.extend([f"mov eax, fs:{name}@TPOFF", f"mov byte ptr fs:{name}@TPOFF, 12",
                    f"mov word ptr fs:{name}@TPOFF, 1234", f"mov dword ptr fs:{name}@TPOFF, 12345678"])
        src.extend([f"mov eax, [fs:{name}+4 wrt ..tpoff]", f"mov rax, [rel {name} wrt ..gottpoff]"])
        ref.extend([f"mov eax, fs:{name}@TPOFF+4", f"mov rax, [rip+{name}@GOTTPOFF]"])
    obj = compare(tmp, "\n".join(src), [gas, "--64"], "\n".join(ref))
    assert {s["name"] for s in obj.symbols if s["info"] & 15 == 6} == {*names, "late"}
    return len(obj.relocs[".text"])


def symbols(tmp):
    # NASM folds same-section weak references. These must remain replaceable.
    obj = assemble(tmp, """global w:function weak
nop
w: ret
call w
jmp w
lea rax, [rel w]
mov dword [rel w+4], 12345678
dd w-$
dq w-$+3
dd w-w
section .data
dq w+1
dd w-1
mov rax, dword w
call w wrt ..plt
mov rax, [rel w wrt ..got]""")
    assert obj.relocs == {
        ".text": [(3, 2, "w", -4), (8, 2, "w", -4), (15, 2, "w", -4),
                  (21, 2, "w", -4), (29, 2, "w", 0), (33, 24, "w", 3)],
        ".data": [(0, 1, "w", 1), (8, 10, "w", -1), (15, 11, "w", 0),
                  (20, 4, "w", -4), (27, 9, "w", -4)]}, obj.relocs
    assert obj.content()[".text"][3][29:] == bytes(16)
    assert next(s["info"] for s in obj.symbols if s["name"] == "w") == 0x22

    # Explicit PLT and GOT references retain even a same-section symbol.
    obj = assemble(tmp, """default rel
nop
here: ret
call here wrt ..plt
mov rax, [here wrt ..got]
mov word [rel here wrt ..got], 3""")
    assert obj.relocs[".text"] == [(3, 4, "here", -4), (10, 9, "here", -4),
                                   (17, 9, "here", -6)], obj.relocs


def boundaries(tmp):
    # `$` is where the statement starts for every repetition, but each field
    # has its own P.
    source = "extern e\ntimes 2 dd e-$, e-$+4, 1+(e-$)"
    obj = assemble(tmp, source)
    assert obj.relocs[".text"] == [
        (0, 2, "e", 0), (4, 2, "e", 8), (8, 2, "e", 9),
        (12, 2, "e", 12), (16, 2, "e", 20), (20, 2, "e", 21)]
    as_nasm(source)

    # Check the addend after accounting for field width and trailing bytes.
    obj = assemble(tmp, """extern e
dd e-1, e+0xffffffff
dq e+0x8000000000000000
call e+0x80000003
mov dword [rel e-0x7ffffff8], 0
mov rax, dword e-0x80000000""")
    assert obj.relocs[".text"] == [
        (0, 10, "e", -1), (4, 10, "e", 2**32-1), (8, 1, "e", -2**63),
        (17, 2, "e", 2**31-1), (23, 2, "e", -2**31), (34, 11, "e", -2**31)]
    # What NASM writes, npkasm writes: narrow fields, slots, and addends that
    # only the linker can judge (a kernel high up counts from 0xFFFF800000000000).
    for line in ("db e", "dw e", "mov al, e", "mov ax, e", "push byte e", "mov word [rel e], e", "jmp short e",
                 "mov rax, [abs e wrt ..got]", "mov rax, [rbx+e wrt ..got]", "mov rax, [rel e wrt ..plt]", "call e wrt ..got",
                 "dq e wrt ..got", "dd e+0x100000000", "dd e-0x80000001", "mov rax, dword e+0x80000000", "call e+0x80000004",
                 "mov dword [rel e-0x7ffffff9], 0", "mov rax, [abs e-0x80000001]", "dd e-$+0x80000000", "mov eax, e-$",
                 "t: dq 0\ndd t-0xFFFF800000000000\nmov eax, t-0xFFFF800000000000"):
        as_nasm("extern e\n" + line)
    rejected = {
        "REL-001": ["mov rax, [rel e wrt ..tlsgd]", "mov rax, [rel e wrt ..tlsld]",
                    "mov rax, [fs:e wrt ..gottpoff]", "mov rax, [rel e wrt ..tpoff]", "mov rax, [rel 1 wrt ..got]",
                    "call 0 wrt ..plt", "mov eax, e wrt ..plt", "x: dd 0\nmov eax, [fs:x wrt ..tpoff]",
                    "default rel\nx: ret\nmov word [rel x+2 wrt ..got], 3"],
        "SYN-001": ["dy e", "mov rax, [rel e wrt ..got+4]"],
        "EXP-009": ["call e-$", "global w:data weak\nw: dd $-w", "delta equ e-$\nsection .data\ndd delta"],
    }
    for code, cases in rejected.items():
        for line in cases:
            assemble(tmp, "extern e\n" + line, error=code)
    return sum(map(len, rejected.values()))


def link_and_run(tmp, clang, lld):
    obj, exe = tmp / "relocations.o", tmp / "run"
    check(ROOT / "build/npkasm", "-felf64", FIXTURES / "relocations.asm", "-o", obj)
    assert {r[1] for rows in ObjectFile(obj).relocs.values() for r in rows} == KINDS
    # Exercise the original GOT/TLS sequences and the linker's optimizations.
    for options in (["-Wl,--no-relax"], []):
        check(clang, f"--ld-path={shutil.which(lld)}", "-O2", "-pthread", "-no-pie",
              *options, FIXTURES / "main.c", obj, "-o", exe)
        check(exe)


def main():
    nasm = tool("nasm", ["-v"], "3.01")
    gas = tool("as", ["--version"], "2.46")
    clang = tool("clang-20", ["--version"], "20.1.8")
    lld = tool("ld.lld-20", ["--version"], "20.1.8")
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        ordinary_count = ordinary(tmp, nasm)
        tls_count = tls(tmp, gas)
        symbols(tmp)
        errors = boundaries(tmp)
        link_and_run(tmp, clang, lld)
    print(f"AT-16 pass: {ordinary_count} NASM and {tls_count} GNU as relocations match, "
          f"{errors} errors checked, all nine kinds linked and run with a weak override and two threads")


if __name__ == "__main__":
    main()
