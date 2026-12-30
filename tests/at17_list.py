#!/usr/bin/env python3
"""AT-17: assembly listings (-l) with macros, includes, times, long data,
reserved space, incbin and relocations, compared line by line against NASM 3.01,
without and with each of the -L flags.

Left out of the comparison, all set out in docs/NASM.md: what a warning's row
says beyond its place and class, since npkasm words its messages in its own way;
the rows NASM gives for its directives, which are macros to NASM and not to
npkasm; and with -Lf or -Le the align and incbin lines, for the same reason.
"""

import re
import subprocess
import tempfile
from pathlib import Path

from at25_thin import ROOT, tool

NPKASM = ROOT / "build/npkasm"


FLAGS = ("", "-Ld", "-Lf", "-Lm", "-Le", "-Ls", "-Ledfms")
# Rows for what's built into NASM: line 0, the section macro, directives.
BUILT_IN = re.compile(r"^ *0 |;;; %define __\?SECT\?__|;;; \[macro\] "
                      r"(global|extern|section|segment|group|bits|use16|align|alignb|cpu|org|absolute|incbin)\b")
AS_MACRO = re.compile(r"^.{40} ?(;;; )?\s*(times \S+ )?(alignb?|incbin) ")
WARNING = re.compile(r"(\*{18}.*? warning: ).*(\[-w\+[a-z0-9-]+\])$")


def rows(path, args):
    lines = [WARNING.sub(r"\1\2", line) for line in path.read_text().splitlines() if not BUILT_IN.search(line)]
    if any(a.startswith("-L") and set(a) & set("ef") for a in args):
        lines = [line for line in lines if not AS_MACRO.search(line)]
    return lines


def assemble(program, name, case_dir, fmt, args):
    r = subprocess.run([str(program), "-f", fmt, "-I", str(case_dir), *args, "main.asm",
                        "-o", f"{name}.out", "-l", f"{name}.lst"],
                       cwd=case_dir, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, f"{case_dir.name} {args}: {name} failed:\n{r.stdout}{r.stderr}"
    return rows(case_dir / f"{name}.lst", args)


def compare_listing(tmp, nasm, label, source, fmt="elf64", extra_files=None, extra_args=(), flags=FLAGS):
    case_dir = tmp / label
    case_dir.mkdir()
    for name, data in (extra_files or {}).items():
        path = case_dir / name
        path.write_bytes(data) if isinstance(data, bytes) else path.write_text(data)
    (case_dir / "main.asm").write_text(source)
    total = 0
    for flag in flags:
        args = [*extra_args, *([flag] if flag else [])]
        got = assemble(NPKASM, "npk", case_dir, fmt, args)
        want = assemble(nasm, "nasm", case_dir, fmt, args)
        total += len(got)
        if got == want:
            continue
        diffs = []
        for idx in range(max(len(got), len(want))):
            a = got[idx] if idx < len(got) else "<EOF>"
            b = want[idx] if idx < len(want) else "<EOF>"
            if a != b:
                diffs.append(f"  line {idx + 1}:\n    npk : {a!r}\n    nasm: {b!r}")
                if len(diffs) >= 12:
                    break
        raise AssertionError(f"AT-17 {label} {flag} listing mismatch:\n" + "\n".join(diffs))
    return total


BAD = """\
start: nop
%macro m 1
    mov eax, %1
    jmp nowhere
%endmacro
    m 5
    mov ax, 1 2
    m
start: nop
    dd nosuch
    ret
"""
BAD_LISTING = """\
     1                                  start: nop
     2                                  %macro m 1
     3                                      mov eax, %1
     4                                      jmp nowhere
     5                                  %endmacro
     6                                      m 5
     3                              <1>  mov eax, %1
     4                              <1>  jmp nowhere
     4          ******************  <1>  error
     7                                      mov ax, 1 2
     7          ******************       error
     8                                      m
     8          ******************       warning
     8          ******************       warning
     9                                  start: nop
     9          ******************       error
    10                                      dd nosuch
    10          ******************       error
    11                                      ret
"""


def check_extensions_and_errors(tmp):
    # Class T/X listing features: ..tpoff uses [ ], smartalign lists multi-byte NOPs,
    # native struc/istruc lists bytes, and unwritable -l returns EXIT_USAGE (2).
    ext_dir = tmp / "ext"
    ext_dir.mkdir()
    src = """\
%use smartalign
struc pair
    .a: resd 1
    .b: resq 1
endstruc
section .tdata
tvar: dq 1
section .text
    mov rax, [fs:tvar wrt ..tpoff]
    nop
    align 16
section .data
inst:
    istruc pair
        at pair.a, dd 7
        at pair.b, dq 9
    iend
"""
    (ext_dir / "ext.asm").write_text(src)
    r = subprocess.run([str(NPKASM), "-felf64", "ext.asm", "-o", "ext.o", "-l", "ext.lst"],
                       cwd=ext_dir, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
    listing = (ext_dir / "ext.lst").read_text()
    assert "64488B0425-" in listing and "00000005 [00000000]" in listing, listing
    assert "0000000A 666666906690                align 16" in listing, listing
    assert "07000000" in listing and "0900000000000000" in listing, listing

    # Unwritable listing path exits with EXIT_USAGE (2) and NPKASM-OUT-001.
    r2 = subprocess.run([str(NPKASM), "-felf64", "ext.asm", "-o", "ok.o", "-l", "/no_such_dir_npkasm/out.lst"],
                        cwd=ext_dir, capture_output=True, text=True, timeout=30)
    assert r2.returncode == 2 and "NPKASM-OUT-001" in r2.stderr, (r2.returncode, r2.stderr)

    # With errors there's no output, and the listing has each one below its line.
    (ext_dir / "bad.asm").write_text(BAD)
    r3 = subprocess.run([str(NPKASM), "-felf64", "bad.asm", "-o", "bad.o", "-l", "bad.lst"],
                        cwd=ext_dir, capture_output=True, text=True, timeout=30)
    assert r3.returncode == 1 and not (ext_dir / "bad.o").exists()
    listing = [re.sub(r"(error|warning): .*", r"\1", line) for line in (ext_dir / "bad.lst").read_text().splitlines()]
    assert listing == BAD_LISTING.splitlines(), "\n".join(listing)


def main():
    nasm = tool("nasm", ["-v"], "3.01")
    total_lines = 0
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # 1. Macros, times, long data, all NASM-spelled relocations and space.
        total_lines += compare_listing(tmp, nasm, "relocs_and_macros", """\
%macro m 1
    mov eax, %1
%endmacro

extern ext
extern exttls
section .text
start:
    m 5
    times 3 db 7
    db "abcdefghijklmnopqrstu"
    db "012345678"
    db "0123456789"
    call ext
    call ext + 4
    call ext wrt ..plt
    mov rax, ext
    mov rax, start + 8
    mov rax, [rel ext]
    mov rax, [rel ext + 4]
    mov rax, [rel ext wrt ..got]
    mov rax, [rel exttls wrt ..gottpoff]
    mov qword [rel ext], ext
    mov qword [rel ext], 0x12345678
    mov dword [rel ext], 0x12345678
    mov byte [rel ext], 0x12
    mov eax, ext
    mov rax, dword ext
    mov rax, [rbx + ext]
    dd ext, start + 4, 0x12345678
    dq ext, start
    dd ext - $
    dd ext - $ + 4
    dq ext - $
    jmp start
    align 16
    align 16
    align 8, db 0
    resb 4
    resb 0
section .bss
    resb 1
    resb 8
    resb 9
    alignb 8
    resb 1
    alignb 16
buf: resq 2
section .data
val equ 42
d1: db 1, 2
    dd 1.5
    dq -2.25
""")
        # 2. Nested macros, %include, %rep, %if, incbin, backslash joins, -D.
        total_lines += compare_listing(tmp, nasm, "nested_inc_rep_times", """\
%include "outer.inc"
%macro inner 1
mov eax, %1 ; comment stripped in expansion
  add eax, %1
\tsub eax, %1

%endmacro
%macro outer 1
    inner %1
    nop
%endmacro
%define VAL 99
section .text
lbl: outer VAL
    mov eax, \\
        CLI_DEF
    incbin "one.bin"
    incbin "twelve.bin"
    times 2 incbin "twelve.bin"
    %if 0
        nop
    %else
        nop
    %endif
    %rep 2
        nop
    %endrep
    times 0 db 1
    times 1 db 5
    times 16 db 0xaa
    times 2 dd 0x11223344
    times 3 jmp $
    times 70 jmp end
end:
    ret
    times 2 db "abcde"
    times 100 db "abcde"
    times 2 db "abcdefghi"
    times 2 db "abcdefghij"
extern ext
    times 2 mov rax, ext
    times 2 mov eax, ext
    times 3 dd ext
    times 3 resb 2
""", extra_files={
            "outer.inc": '%include "inner.inc"\nouter_lbl:\n    nop\n',
            "inner.inc": "inner_lbl:\n    ret\n",
            "one.bin": b"\x41",
            "twelve.bin": bytes(range(1, 13)),
        }, extra_args=("-DCLI_DEF=7",))
        # 3. Flat binary listings (-f bin -l): 16-bit and multi-section 64-bit.
        total_lines += compare_listing(tmp, nasm, "flat_bin_16",
                                       (ROOT / "tests/at14/boot.asm").read_text(), fmt="bin")
        total_lines += compare_listing(tmp, nasm, "flat_bin_64", """\
bits 64
org 0x1000
section .text
start:
    mov rax, msg
    mov eax, msg
    lea rax, [rel msg]
    jmp target
    nop
target:
    ret
section .data
msg: db "hi", 0
section .bss
scratch: resq 2
""", fmt="bin")
        # 4. Calls, definitions and the like, whose rows the -L flags are about.
        here = ROOT / "tests/at17"
        includes = {name: (here / name).read_text() for name in ("i.inc", "i2.inc")}
        for name in ("calls", "definitions"):
            total_lines += compare_listing(tmp, nasm, name, (here / f"{name}.asm").read_text(), fmt="bin",
                                           extra_files=includes)
        total_lines += compare_listing(tmp, nasm, "come_to_nothing", """\
%macro m 4
%endmacro
%define e
%define f(x)
m 1,2,3,4
e
f(1)
 e e        ; and a comment

%macro x 1
 e
 %1
 nop
%endmacro
x {}
%rep 2
e
%endrep
a: e
""", fmt="bin")
        # 5. Warnings stand below the line they're about; offsets in absolute space count from its start.
        total_lines += compare_listing(tmp, nasm, "segments", """\
segment code
extern far_away
group both code data
%macro load 1
    mov ax, seg %1
    mov ds, ax
%endmacro
start: load x
    jmp code:start
    jmp far far_away
    mov ax, both
    mov ax, seg far_away+0
segment data
x: dw x, seg x, code
    dd x wrt both, seg x
    times 3 dw both
""", fmt="obj")
        total_lines += compare_listing(tmp, nasm, "warnings_and_absolute", """\
%macro big 1
    db %1, 300
%endmacro
    db 256
    big 5
    big 1000
    times 3 db 999
    %warning seen here
    mov al, 777
    absolute 100h
one: resb 4
two: resw 2
    section .text
    dw one, two
""", fmt="bin")
        check_extensions_and_errors(tmp)
    print(f"AT-17 pass: {total_lines} listing lines match NASM 3.01 character for character, "
          f"plus smartalign/struc/tpoff and error handling")


if __name__ == "__main__":
    main()
