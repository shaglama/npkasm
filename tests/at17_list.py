#!/usr/bin/env python3
"""AT-17: assembly listings (-l) with macros, includes, times, long data,
reserved space, incbin and relocations, compared line by line against NASM 3.01.
"""

import subprocess
import tempfile
from pathlib import Path

from at25_thin import ROOT, tool

NPKASM = ROOT / "build/npkasm"


def compare_listing(tmp, nasm, label, source, fmt="elf64", extra_files=None, extra_args=()):
    case_dir = tmp / label
    case_dir.mkdir()
    if extra_files:
        for name, data in extra_files.items():
            path = case_dir / name
            path.write_bytes(data) if isinstance(data, bytes) else path.write_text(data)
    (case_dir / "main.asm").write_text(source)
    r1 = subprocess.run(
        [str(NPKASM), "-f", fmt, "-I", str(case_dir), *extra_args,
         "main.asm", "-o", "npk.out", "-l", "npk.lst"],
        cwd=case_dir, capture_output=True, text=True, timeout=30,
    )
    assert r1.returncode == 0, f"{label}: npkasm failed:\n{r1.stdout}{r1.stderr}"
    r2 = subprocess.run(
        [nasm, "-f", fmt, "-I", str(case_dir), *extra_args,
         "main.asm", "-o", "nasm.out", "-l", "nasm.lst"],
        cwd=case_dir, capture_output=True, text=True, timeout=30,
    )
    assert r2.returncode == 0, f"{label}: nasm failed:\n{r2.stdout}{r2.stderr}"
    got = (case_dir / "npk.lst").read_text().splitlines()
    # Strip NASM's inline warning banner lines; npkasm prints warnings on stderr.
    want = [line for line in (case_dir / "nasm.lst").read_text().splitlines()
            if "******************" not in line]
    if got != want:
        diffs = []
        for idx in range(max(len(got), len(want))):
            a = got[idx] if idx < len(got) else "<EOF>"
            b = want[idx] if idx < len(want) else "<EOF>"
            if a != b:
                diffs.append(f"  line {idx + 1}:\n    npk : {a!r}\n    nasm: {b!r}")
                if len(diffs) >= 12:
                    break
        raise AssertionError(f"AT-17 {label} listing mismatch:\n" + "\n".join(diffs))
    return len(got)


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
    r = subprocess.run([str(NPKASM), "ext.asm", "-o", "ext.o", "-l", "ext.lst"],
                       cwd=ext_dir, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
    listing = (ext_dir / "ext.lst").read_text()
    assert "64488B0425-" in listing and "00000005 [00000000]" in listing, listing
    assert "660F1F440000" in listing, listing
    assert "07000000" in listing and "0900000000000000" in listing, listing

    # Unwritable listing path exits with EXIT_USAGE (2) and NPKASM-OUT-001.
    r2 = subprocess.run([str(NPKASM), "ext.asm", "-o", "ok.o", "-l", "/no_such_dir_npkasm/out.lst"],
                        cwd=ext_dir, capture_output=True, text=True, timeout=30)
    assert r2.returncode == 2 and "NPKASM-OUT-001" in r2.stderr, (r2.returncode, r2.stderr)

    # Source error produces neither output nor listing.
    bad = ext_dir / "bad.asm"
    bad.write_text("section .text\n    jmp missing_label\n")
    r3 = subprocess.run([str(NPKASM), "bad.asm", "-o", "bad.o", "-l", "bad.lst"],
                        cwd=ext_dir, capture_output=True, text=True, timeout=30)
    assert r3.returncode == 1 and not (ext_dir / "bad.o").exists() and not (ext_dir / "bad.lst").exists()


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
        check_extensions_and_errors(tmp)
    print(f"AT-17 pass: {total_lines} listing lines match NASM 3.01 character for character, "
          f"plus smartalign/struc/tpoff and error handling")


if __name__ == "__main__":
    main()
