#!/usr/bin/env python3
"""AT-14 (Rung 3) and WP-25/WP-28 flat binary gate.

Checks the 512-byte boot sector against NASM 3.01 byte for byte and boots it
in QEMU to verify the printed line on screen. Then compares 16-bit, 32-bit and
64-bit flat binaries, multi-section org layout, relaxation, default naming and
all flat-binary and legacy-mode refusals.
"""

import select
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from at25_thin import ROOT, tool

BOOT_ASM = ROOT / "tests/at14/boot.asm"
EXPECTED_BANNER = b"npkasm boot sector ok"
NPKASM = ROOT / "build/npkasm"


def run_npk(cwd, src_text, *args, name="case.asm", out_name="case.bin", list_name=None):
    src = cwd / name
    src.write_text(src_text)
    cmd = [str(NPKASM), "-felf64", *args, str(src)]
    out = None
    if out_name is not None:
        out = cwd / out_name
        out.unlink(missing_ok=True)
        cmd.extend(["-o", str(out)])
    lst = None
    if list_name is not None:
        lst = cwd / list_name
        lst.unlink(missing_ok=True)
        cmd.extend(["-l", str(lst)])
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=30)
    return r, out, lst


def check_boot_sector(tmp, nasm, qemu):
    npk_bin = tmp / "boot_npk.bin"
    nasm_bin = tmp / "boot_nasm.bin"
    npk_lst = tmp / "boot_npk.lst"
    nasm_lst = tmp / "boot_nasm.lst"
    r1 = subprocess.run([str(NPKASM), "-f", "bin", str(BOOT_ASM), "-o", str(npk_bin), "-l", str(npk_lst)],
                        capture_output=True, text=True, timeout=30)
    assert r1.returncode == 0, r1.stdout + r1.stderr
    subprocess.run([nasm, "-f", "bin", str(BOOT_ASM), "-o", str(nasm_bin), "-l", str(nasm_lst)],
                   check=True, capture_output=True, text=True, timeout=30)
    mine = npk_bin.read_bytes()
    theirs = nasm_bin.read_bytes()
    assert len(mine) == 512, f"boot sector length {len(mine)} != 512"
    assert mine[-2:] == b"\x55\xaa", f"boot signature {mine[-2:].hex()} != 55aa"
    assert mine == theirs, "boot sector differs from NASM"
    assert npk_lst.read_text() == nasm_lst.read_text(), "boot sector listing differs from NASM"

    # Boot the npkasm image in QEMU and wait for the printed line.
    proc = subprocess.Popen(
        [qemu, "-nographic", "-nic", "none", "-no-reboot",
         "-drive", f"format=raw,file={npk_bin}"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    buf = bytearray()
    deadline = time.monotonic() + 10.0
    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([proc.stdout], [], [], 0.1)
            if ready:
                chunk = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(1)
                if not chunk:
                    break
                buf.extend(chunk)
                if EXPECTED_BANNER in buf:
                    break
            elif proc.poll() is not None:
                break
    finally:
        proc.kill()
        proc.wait(timeout=5)
    assert EXPECTED_BANNER in buf, f"QEMU did not print expected banner; saw: {bytes(buf)!r}"


def compare_bin(tmp, nasm, label, source):
    r1, out1, _ = run_npk(tmp, source, "-f", "bin", out_name=f"{label}.npk")
    assert r1.returncode == 0, f"{label}: npkasm failed:\n{r1.stdout}{r1.stderr}"
    src = tmp / f"{label}.asm"
    src.write_text(source)
    out2 = tmp / f"{label}.nasm"
    r2 = subprocess.run([nasm, "-f", "bin", str(src), "-o", str(out2)],
                        capture_output=True, text=True, timeout=30)
    assert r2.returncode == 0, f"{label}: nasm failed:\n{r2.stdout}{r2.stderr}"
    b1, b2 = out1.read_bytes(), out2.read_bytes()
    assert b1 == b2, (f"{label}: len npk={len(b1)} nasm={len(b2)}\n"
                      f"  npk ={b1.hex()}\n  nasm={b2.hex()}")
    return len(b1)


def check_encodings_and_sections(tmp, nasm):
    # Doc 03 section 2 known answers for bits 16 (the prefixes in NASM's order).
    r, out, _ = run_npk(tmp, "bits 16\njmp near $+300\nmov eax, [ebx+esi]\n", "-f", "bin")
    assert r.returncode == 0, r.stdout + r.stderr
    assert out.read_bytes() == bytes.fromhex("e9290167668b0433"), out.read_bytes().hex()

    # Default -f bin mode is bits 16, matching NASM.
    compare_bin(tmp, nasm, "default_bits16", "org 0x100\nmov ax, 0x1234\ninc ax\njmp $\n")

    # Broad 16-bit and 32-bit legacy instruction and addressing coverage.
    legacy = """\
bits 16
org 0x7c00
start:
    mov ax, bx
    mov eax, ebx
    mov ax, [bx]
    mov ax, [bp]
    mov ax, [bx+si]
    mov ax, [si+bx]
    mov ax, [bx+di+4]
    mov ax, [bp+si-4]
    mov ax, [bp+di+0x1234]
    mov ax, [di+bp+0x1234]
    mov ax, [si]
    mov ax, [di]
    mov ax, [0x1234]
    mov ax, [msg]
    mov al, [msg]
    mov bx, [msg]
    mov bl, [msg]
    mov [msg], ax
    mov [msg], al
    mov [msg], bx
    mov [msg], bl
    mov ax, [ebx+esi]
    mov eax, [bx+si]
    mov [bx], word 0x1234
    mov [bx], dword 0x12345678
    mov [bp+127], ax
    mov [bp-128], ax
    mov [bp+128], ax
    mov [bp-129], ax
    mov ds, ax
    mov ax, ds
    mov es, ax
    mov ss, ax
    mov fs, ax
    mov gs, ax
    mov ax, cs
    push ax
    pop ax
    push eax
    pop eax
    push word [bx]
    pop word [bx]
    push dword [bx]
    pop dword [bx]
    push word 0x1234
    push 1
    push 0x1234
    push msg
    push es
    pop es
    push cs
    push ss
    pop ss
    push ds
    pop ds
    push fs
    pop fs
    push gs
    pop gs
    inc ax
    dec ax
    inc eax
    dec eax
    jmp near $+300
    call $+300
    je near $+300
    jmp $+2
    je $+2
    jmp ax
    call ax
    jmp word [bx]
    call word [bx]
    jcxz $
    loop $
    ret
    ret 4
    retf
    cbw
    cwde
    cwd
    cdq
    pushf
    popf
    leave
    enter 16, 0
    movsw
    movsd
    stosw
    stosd
    lodsw
    lodsd
    scasw
    scasd
    cmpsw
    cmpsd
    add ax, 1
    add ax, 0x1234
    add ax, msg
    add eax, 1
    add eax, 0x1234
    lea ax, [bx+si+4]
    movzx eax, bl
    movzx ax, bl
    movzx eax, bx
    in al, 0x60
    in ax, dx
    in eax, dx
    out 0x60, al
    out dx, al
    out dx, eax
    mov ax, [bx+end16-start]
    mov ax, [bp+mid16-start]
    mov ax, [bp+si+mid16-mid16]
    jmp 0x7d00
mid16:
    jmp near16
    jmp end16
    je end16
near16:
    times 130 db 0
end16:
msg: db "ok", 0
bits 32
    mov ax, bx
    mov eax, ebx
    mov eax, [ebx+esi*4+8]
    mov eax, [esp+ebx]
    mov eax, [ebx+esp]
    mov eax, [ebp]
    mov eax, [0x12345678]
    mov ebx, [0x12345678]
    mov eax, [bx+si]
    push eax
    pop eax
    push ax
    pop ax
    push 1
    push 0x12345678
    inc eax
    dec eax
    inc ax
    dec ax
    jmp near $+300
    call $+300
    je near $+300
    jecxz $
    loop $
    ret
    cbw
    cwde
    cwd
    cdq
    pushf
    popf
    leave
    enter 16, 0
    mov ds, ax
    mov ax, ds
    addps xmm0, xmm1
    vpxor ymm1, ymm2, ymm3
    andn eax, ebx, ecx
    vmovd xmm0, eax
"""
    compare_bin(tmp, nasm, "legacy_16_32", legacy)

    # Multi-section flat binary: .text first, then PROGBITS in source order,
    # default align 4 and explicit align=8, gaps zeroed, NOBITS at end.
    multi = """\
bits 64
BASE equ 0x1000
org BASE
section .data
d1: db 0x11
section .text
t1:
    mov rax, t1
    mov rbx, d1
    mov rcx, b1
    mov rdx, $$
    mov rsi, $
    lea rdi, [rel r1]
    jmp code2
    dd d1 - $
    dq b2 - $
section .rodata align=8
r1: db 0x22
section .custom
c1: db 0x33
section .code2 align=1
code2:
    ret
section .bss
b1: resq 2
b2: resb 1
section .text
    dq b2, c1, r1, t1, d1
"""
    compare_bin(tmp, nasm, "multi_section_64", multi)

    # Empty .text followed by .data starts at org + 0.
    compare_bin(tmp, nasm, "empty_text", "bits 64\norg 0x2000\nsection .data\nd1: dq d1, $$\n")

    # Cross-section short jump in -f bin.
    compare_bin(tmp, nasm, "cross_sec_short",
                "bits 16\norg 0x7c00\nsection .text\n    jmp t\n    jmp short t\nsection .c2 align=1\nt: nop\n")

    # 64-bit higher-half origin: dq and signed 32-bit fit; unsigned dd overflows.
    r, out, _ = run_npk(tmp, "bits 64\norg 0xffffffff80000000\ns: dq s\nmov rax, dword s\n", "-f", "bin")
    assert r.returncode == 0 and out.read_bytes() == bytes.fromhex("00000080ffffffff48c7c000000080"), r.stderr

    # Default output filenames when -o is omitted.
    sub = tmp / "defout"
    sub.mkdir()
    r, _, _ = run_npk(sub, "nop\n", "-f", "bin", name="img.asm", out_name=None)
    assert r.returncode == 0 and (sub / "img").read_bytes() == b"\x90", r.stderr
    r, _, _ = run_npk(sub, "nop\n", "-f", "bin", name="bare", out_name=None)
    # A name that would be the source's own is no name for the output, says NASM.
    assert r.returncode == 0 and (sub / "nasm.out").read_bytes() == b"\x90" and (sub / "bare").read_text() == "nop\n", r.stderr


def check_like_nasm(tmp, nasm):
    """What once was refused, and NASM takes: the bytes are its bytes, and what looks wrong is warned of."""
    cases = [
        # Said to a linker that there won't be.
        ("extern foo\nnop\n", None),
        ("global foo\nfoo: nop\n", None),
        # An address that's cut to fit. Whoever wants its low half writes it so.
        ("bits 16\norg 0x100\nf: db f\n", "OUT-003"),
        ("bits 64\norg 0x10000\nf: dw f\n", "OUT-003"),
        ("bits 16\norg 0x10000\nf: mov si, f\n", "OUT-003"),
        ("bits 16\norg 0x10000\nf: mov ax, [f]\n", "OUT-003"),
        ("bits 64\norg 0x100000000\nf: dd f\n", "OUT-003"),
        ("bits 64\norg 0xffffffff7fffffff\nf: mov rax, dword f\n", "OUT-003"),
        # One below zero is no less an address.
        ("bits 64\norg 0xffffffff80000000\nf: dd f\n", None),
        ("bits 32\nf: mov eax, [ebx+f-127]\npush f-1\ndw f-32768\n", None),
        ("nop\norg 0x100\nf: dw f\n", None),
        ("start:\norg 0x100\nnop\ndw start\n", None),
        ("bits 16\nmov cs, ax\nsyscall\n", None),
        ("bits 16\nf: mov ax, [rel f]\nbits 32\nmov eax, [rel f]\n", None),
        ("bits 16\nmov ax, [bx+0x10000]\n", None),
        # In 16- and 32-bit code a branch can go round the end of the address space.
        ("bits 16\njmp $+32771\n", None),
        ("bits 16\nl: times 40000 db 0\njmp l\ncall l\njz near l\n", None),
        ("bits 16\ncall l\ntimes 40000 db 0\nl:\n", None),
        ("bits 16\njmp 0x9000\n", None),
        ("bits 16\njmp near $+70000\n", "OUT-003"),
        ("bits 32\njmp near $+0x90000000\njmp near $-0x90000000\n", None),
        ("bits 32\nsection .text\nl:\nsection .data align=16 vstart=0xf2345678\njmp l\n", None),
        ("bits 16\nsection .bss\nnop\n", "SYN-013"),
    ]
    for n, (src, code) in enumerate(cases):
        compare_bin(tmp, nasm, f"like{n}", src)
        r, _, _ = run_npk(tmp, src, "-f", "bin")
        assert (f"NPKASM-{code}" in r.stderr) if code else "NPKASM" not in r.stderr, (src, code, r.stderr)
    # The debug information of a flat binary is none.
    r, out, _ = run_npk(tmp, "nop\n", "-f", "bin", "-g")
    assert r.returncode == 0 and out.read_bytes() == b"\x90", r.stderr
    return len(cases)


def check_refusals(tmp):
    cases = [
        # Forbidden in -f bin (NPKASM-OUT-002)
        ("common foo 16\n", ("-f", "bin"), "OUT-002"),
        ("bits 64\nf: call f wrt ..plt\n", ("-f", "bin"), "OUT-002"),
        ("bits 64\nf: mov rax, [rel f wrt ..got]\n", ("-f", "bin"), "OUT-002"),
        ("bits 64\nf: dd f wrt ..got\n", ("-f", "bin"), "OUT-002"),
        # org errors
        ("org 0x100\norg 0x200\nnop\n", ("-f", "bin"), "SYN-001"),
        ("times 2 org 0x100\nnop\n", ("-f", "bin"), "SYN-001"),
        ("org later\nlater: nop\n", ("-f", "bin"), "EXP-011"),
        ("org 0x7c00\nnop\n", ("-f", "elf64"), "SYN-003"),
        # What 16- and 32-bit code can't have
        ("bits 16\nmov rax, rbx\n", ("-f", "bin"), "ENC-006"),
        ("bits 16\nmov al, spl\n", ("-f", "bin"), "ENC-006"),
        ("bits 32\nmov eax, r8d\n", ("-f", "bin"), "ENC-006"),
        ("bits 32\nmov al, dil\n", ("-f", "bin"), "ENC-006"),
        ("bits 32\nandn rax, rbx, rcx\n", ("-f", "bin"), "ENC-006"),
        ("bits 32\nvpxor ymm9, ymm2, ymm3\n", ("-f", "bin"), "ENC-006"),
        ("bits 32\nvmovq xmm0, rax\n", ("-f", "bin"), "ENC-006"),
        ("bits 32\njrcxz $\n", ("-f", "bin"), "ENC-005"),
        ("bits 16\nmov ax, [ax]\n", ("-f", "bin"), "EA-002"),
        ("bits 16\nmov ax, [bx+bp]\n", ("-f", "bin"), "EA-002"),
        ("bits 16\nmov ax, [si+di]\n", ("-f", "bin"), "EA-002"),
        ("bits 16\nmov ax, [bx*2]\n", ("-f", "bin"), "EA-002"),
        ("bits 16\nmov ax, [bx+eax]\n", ("-f", "bin"), "EA-003"),
        ("bits 16\nmov ax, [rax]\n", ("-f", "bin"), "EA-003"),
        ("bits 64\nmov ax, [bx+si]\n", ("-f", "bin"), "EA-003"),
        ("bits 32\nmov eax, [esp*2]\n", ("-f", "bin"), "EA-002"),
        # A distance that's cut leads nowhere good, and NASM doesn't say so.
        ("bits 16\njcxz $+130\n", ("-f", "bin"), "LAY-004"),
        ("bits 16\nsection .text\njmp short t\ntimes 130 db 0\nsection .c2 align=1\nt: nop\n", ("-f", "bin"), "LAY-004"),
        ("bits 64\nl:\nsection .data align=16 vstart=0x123456780\njmp l\n", ("-f", "bin"), "LAY-001"),
        ("bits 64\nl:\nsection .data align=16 vstart=0x123456780\nmov eax, [rel l]\n", ("-f", "bin"), "LAY-002"),
        ("bits 16\nsection .text\ndb 1\nsection .data align=2147483648\ndb 2\n", ("-f", "bin"), "LAY-003"),
    ]
    for src, flags, code in cases:
        r, out, lst = run_npk(tmp, src, *flags, list_name="case.lst")
        log = r.stdout + r.stderr
        assert r.returncode == 1 and not out.exists() and " error: " in lst.read_text(), (src, flags, r.returncode, log)
        assert f"NPKASM-{code}" in log, (src, flags, code, log)
    return len(cases)


def main():
    nasm = tool("nasm", ["-v"], "3.01")
    qemu = shutil.which("qemu-system-x86_64")
    assert qemu, "AT-14 NOT RUN: qemu-system-x86_64 is missing"
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        check_boot_sector(tmp, nasm, qemu)
        check_encodings_and_sections(tmp, nasm)
        n_like = check_like_nasm(tmp, nasm)
        n_err = check_refusals(tmp)
    print(f"AT-14 pass: 512-byte boot sector matches NASM and boots in QEMU; "
          f"16/32/64-bit flat binaries match, {n_like} odd ones too; {n_err} errors checked")


if __name__ == "__main__":
    main()
