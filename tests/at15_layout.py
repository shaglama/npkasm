#!/usr/bin/env python3
"""AT-15. Which lengths layout gives branches, displacements and immediates:
known bytes, each checked against NASM's file as well, then the limits of
every field.
"""

from pathlib import Path
import subprocess
import sys
import tempfile

from at25_thin import ObjectFile, ROOT
sys.path.insert(0, str(ROOT / "tests/nasm"))
from compare import difference


def as_nasm(source, fmt="elf64"):
    """The whole file is what NASM writes."""
    found, _ = difference(source + "\n", fmt)
    assert not found, (source[:200], found)


def assemble(tmp, source, *options, error=None, warning=False):
    src, out = tmp / "case.asm", tmp / "case.o"
    src.write_text(source + "\n")
    out.unlink(missing_ok=True)
    result = subprocess.run([ROOT / "build/npkasm", "-felf64", *options, src, "-o", out],
                            capture_output=True, text=True, timeout=60)
    log = result.stdout + result.stderr
    if error:
        assert result.returncode == 1 and not out.exists(), (source[:200], result.returncode, log)
        assert f"NPKASM-{error}" in log, (source[:200], log)
        return
    assert result.returncode == 0, (source[:200], result.returncode, log)
    if warning == "any":
        pass
    elif warning:
        assert log.count("NPKASM-LAY-005") == 1, log
    else:
        assert not log, log
    return ObjectFile(out)


def chain(n):
    # Each jump starts 100 bytes after its predecessor (while short).
    # Its predecessor lands 27 bytes beyond the end of this jump.
    lines = []
    for i in range(n):
        lines.append(f"j{i}: jmp t{i}")
        if i:
            lines.extend(("times 27 db 0", f"t{i-1}:"))
        remaining = (128 if i == n - 1 else 98) - (27 if i else 0)
        lines.append(f"times {remaining} db 0")
    # The extra jump to itself shows whether the limit forced long forms.
    lines.extend((f"t{n-1}:", "jmp $", "jmp short $", "loop $", "add eax, 1"))
    return "\n".join(lines)


def cascades(tmp):
    """Jumps that only grow because the one behind them did: each pass moves one."""
    as_nasm(chain(34))
    as_nasm(chain(400))
    n = 5000            # which takes NASM too long
    code = assemble(tmp, chain(n)).content()[".text"][3]
    assert code[0] == 0xe9 and len(code) == n * 103 + 30 + 9, len(code)
    # Told to stop after four passes it makes every branch long that may be,
    # and says so. The jumps still land where they should.
    for options, warned in (("-w+relax-limit",), True), ((), False):
        obj = assemble(tmp, chain(34), "--relax-max-passes=4", *options, warning=warned)
        code, labels = obj.content()[".text"][3], {s["name"]: s["value"] for s in obj.symbols}
        for i in range(34):
            at, to = labels[f"j{i}"], labels[f"t{i}"]
            assert code[at] == 0xe9 and at + 5 + int.from_bytes(code[at+1:at+5], "little", signed=True) == to, i
        assert code.endswith(bytes.fromhex("e9 fb ff ff ff eb fe e2 fe 83 c0 01"))
    assemble(tmp, chain(34), "--relax-max-passes=4", "-w+relax-limit", "-Werror", error="LAY-005")


def cases(tmp):
    def check(source, expected, *options, same=True):
        obj = assemble(tmp, source, *options)
        got = obj.content()[".text"][3]
        want = bytes.fromhex(expected)
        assert got == want and not obj.relocs, (source, got.hex(), want.hex(), obj.relocs)
        if same:
            as_nasm(source)

    for gap, first in [(127, "eb 7f"), (128, "e9 80 00 00 00")]:
        check(f"jmp end\ntimes {gap} db 0\nend: ret", first + "00"*gap + "c3")
    for gap, last in [(126, "eb 80"), (127, "e9 7c ff ff ff")]:
        check(f"start: times {gap} db 0\njmp start", "00"*gap + last)
    conditions = "o no b ae e ne be a s ns p np l ge le g".split()
    for cc, name in enumerate(conditions):
        check(f"j{name} $\nj{name} strict near $", f"{0x70+cc:02x} fe 0f {0x80+cc:02x} fa ff ff ff")
    check("jmp short $+129\njnz short $-126\njmp strict near $", "eb 7f 75 80 e9 fb ff ff ff")
    check("jmp near $", "eb fe")
    check("jmp near rax\njmp near [rax]\ncall near $", "ff e0 ff 20 e8 fb ff ff ff")
    check("loope $\nloopne $\nloop $\njrcxz $", "e1 fe e0 fe e2 fe e3 fe")
    check("times 3 jmp end\nend: ret", "eb 04 eb 02 eb 00 c3")
    forward = "".join("e9" + d.to_bytes(4, "little").hex() for d in range(153, 127, -5))
    forward += "".join(f"eb{d:02x}" for d in range(126, -1, -2))
    check("times 70 jmp end\nend: ret", forward + "c3")
    backward = "".join(f"eb{256-d:02x}" for d in range(2, 129, 2))
    backward += "".join("e9" + (-d).to_bytes(4, "little", signed=True).hex() for d in range(133, 159, 5))
    check("times 70 jmp $$", backward)
    check("jmp $+130\ntimes $-$$ jmp end\nend: ret", "e9 7d 00 00 00 eb 08 eb 06 eb 04 eb 02 eb 00 c3")
    check("times 0 jmp end\nend: ret", "c3")
    check("times 3 add dword [rbx+$-$$], $-$$", "83 03 00 83 03 00 83 03 00")
    check("%rep 3\nadd dword [rbx+$-$$], $-$$\n%endrep", "83 03 00 83 43 03 03 83 43 07 07")
    check("jmp end\nalign 16\ntimes 113 db 0\nend: ret", "eb 7f" + "90"*14 + "00"*113 + "c3")
    check("jmp end\nalign 16\ntimes 114 db 0\nend: ret", "e9 7d 00 00 00" + "90"*11 + "00"*114 + "c3")
    check("jmp end\ntimes 130-($-$$) db 0\nend: ret", "e9 7d 00 00 00" + "00"*125 + "c3")
    check("jmp $\nspan equ $-$$\nnop\ntimes span db 1", "eb fe 90 01 01")
    obj = assemble(tmp, "n equ 2\nsection .data\ndd n\nsection .text\nret")
    assert list(obj.content())[:2] == [".data", ".text"]
    check("enter 16, end-$$-256\ntimes 260 db 0\nend: ret", "c8 10 00 08" + "00"*260 + "c3")
    check("jmp $+130\ntimes $-$$ db 7", "e9 7d 00 00 00" + "07"*5)
    (tmp / "data.bin").write_bytes(bytes(range(16)))
    binary = 'jmp $+130\nincbin "data.bin", $-$$, 3'
    source_bytes = len(binary) + 1 + 16
    check(binary, "e9 7d 00 00 00 05 06 07", f"--limit-source-bytes={source_bytes}")
    assemble(tmp, binary, f"--limit-source-bytes={source_bytes-1}", error="LIM-006")
    check("jmp end\nsection .data\ndb 1\nsection .text\nend: ret", "eb 00 c3")
    # One short field can survive while the other widens, in either direction.
    check("a: add dword [rbx+b-a], end-a\nb: times 128 db 0\nend:",
          "81 43 07 87 00 00 00" + "00"*128)
    check("a: add dword [rbx+end-a], b-a\nb: times 128 db 0\nend:",
          "83 83 87 00 00 00 07" + "00"*128)
    check("a: add eax, n\ntimes 124 db 0\nb:\nn equ b-a", "83 c0 7f" + "00"*124)
    check("a: add eax, b-a\ntimes 125 db 0\nb:", "05 82 00 00 00" + "00"*125)
    check("a: add eax, a-b\ntimes 126 db 0\nb:", "05 7d ff ff ff" + "00"*126)
    check("a: mov eax, [rbx+b-a]\ntimes 125 db 0\nb:", "8b 83 83 00 00 00" + "00"*125)
    # A byte would do here, but a label not seen yet starts out as far in an address.
    check("a: mov eax, [rbx+b-a]\ntimes 124 db 0\nb:", "8b 83 82 00 00 00" + "00"*124)
    check("a: mov eax, [rbx+b-a]\ntimes 121 db 0\nb:", "8b 43 7c" + "00"*121)
    check("a: mov eax, [rbx+b-b]\nb: ret", "8b 03 c3")
    check("a: mov rax, a-b\nb: ret", "48 c7 c0 f9 ff ff ff c3")
    check("a: shl eax, b-a\nb: ret", "c1 e0 03 c3")
    check("jmp $+130\na: add eax,b-a\nmov edx,[rbx+b-a]\nb: add eax,1\nmov eax,[rbx+1]",
          "e9 7d 00 00 00 05 0b 00 00 00 8b 93 0b 00 00 00 83 c0 01 8b 43 01",
          "--relax-max-passes=1")
    obj = assemble(tmp, """extern ext
global weak_fn:function weak
weak_fn: jmp weak_fn
    jmp ext
    jne datum
    call ext
    jmp ext wrt ..plt
section .data
datum: db 1""")
    assert obj.relocs[".text"] == [(1, 2, "weak_fn", -4), (6, 2, "ext", -4),
                                   (12, 2, "<.data>", -4), (17, 2, "ext", -4), (22, 4, "ext", -4)]
    for op in ("jmp short", "je short", "loop", "loope", "loopne", "jrcxz"):
        for target in ("$+130", "$-127"):
            assemble(tmp, f"{op} {target}", error="LAY-004")
    # A forced short jump may run out of room only after another jump grows.
    assemble(tmp, "jmp short end\njmp $+130\ntimes 125 db 0\nend:", error="LAY-004")
    assemble(tmp, "jmp short end\njmp $\njmp $+130\ntimes 123 db 0\nend:",
             "--relax-max-passes=1", error="LAY-004")
    for source in ("loop near $", "add eax, short 1", "extern ext\njmp short ext", "extern ext\nloop ext"):
        as_nasm(source)
    for source in ("call short $", "jmp short [rax]"):
        assemble(tmp, source, error="ENC-001")
    for source in ("times 16-(end-$$) db 0\nend:", "times n db 0\nn equ 3", "align n\nn equ 4",
                   'incbin "x", 0, n\nn equ 1'):
        assemble(tmp, source, error="EXP-011")
    # An equ above it will do, whatever that goes by, and so will a size.
    for source in ("n equ m\nm equ end-$$\ntimes n&3 nop\nend:", "n equ m\nm equ 4\ntimes n db 1", "resb n\nn equ 1",
                   "times end-start db 7\nstart: db 1, 2, 3\nend:"):
        as_nasm(source)
    for source in ("jmp $+0x80000005", "call $-0x7ffffffc"):
        assemble(tmp, source, error="LAY-001")
    assemble(tmp, "mov eax, [rel $+0x80000007]", error="LAY-002")
    for addr in ("byte rax+128", "rbx+0x80000000"):
        as_nasm(f"mov eax, [{addr}]")
        assemble(tmp, f"mov eax, [{addr}]", "-Werror=number-overflow", error="EA-005")
    for source in ("times 1<<30 dq 0", "section .bss\nresq 1<<62", "times 1<<30 jmp $",
                   "times 2147483647 db 0",
                   "times 1<<30 db 0\nsection .data\ntimes 1<<30 db 1"):
        assemble(tmp, source, error="LAY-003")
    as_nasm("section .text align=2147483648\nret")
    obj = assemble(tmp, "section .bss\nresb 2147483647")
    assert obj.content()[".bss"][2:] == (2147483647, b"")
    assemble(tmp, "jmp $+130", "--limit-output-bytes=4", error="LIM-007")
    # Neither growing by one on every pass nor alternating between two
    # sizes can settle, even with every instruction forced long.
    for source in ("resb later-$\nnop\nlater:", "n equ 1-(end-$$)\ntimes n db 0\nend:"):
        for opt in ("--relax-max-passes=1", "--limit-passes=2"):
            assemble(tmp, source, opt, error="LAY-006")


def main():
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        cases(tmp)
        cascades(tmp)
    print("AT-15 pass: lengths as NASM's, field limits, forced long forms and 5,000 chained jumps")


if __name__ == "__main__":
    main()
