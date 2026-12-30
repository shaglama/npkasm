#!/usr/bin/env python3
"""AT-11: %proc's findings stand where doc 02's recipe 4 says they do,
at each --abi-check level, and silence means silence. Then every kind of
instruction there is stands in a %proc, which must follow it without a trap
and leave its bytes alone.
"""

import concurrent.futures
import os
import random
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import diff_nasm

NPKASM = os.environ.get("NPKASM", os.path.join(ROOT, "build", "npkasm"))

GOOD = """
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

MISALIGNED = GOOD.replace("sub  rsp, 16", "sub  rsp, 8").replace("add  rsp, 16", "add  rsp, 8")
UNRESTORED = GOOD.replace("    pop  rbx\n", "")
FALL_OFF = GOOD.replace("    ret\n", "    nop\n")
INDIRECT = """
section .text
%proc hop nounwind
    jmp rax
%endproc
"""
LOOPY = """
extern work
section .text
%proc spin saves rbx
    push rbx
    sub rsp, 16
.retry:
    call work
    test eax, eax
    jne .retry
    add rsp, 16
    pop rbx
    ret
%endproc
"""


def run(tmp, source, args=()):
    src = os.path.join(tmp, "t.asm")
    with open(src, "w") as f:
        f.write(source)
    return subprocess.run([NPKASM, "-felf64", src, "-o", os.path.join(tmp, "t.o"), *args],
                          capture_output=True, text=True)


HEAD = "bits 64\ndefault rel\nextern ext\nsection .data\ncell: dq 0\nsection .text\nstart:\n"
TAIL = "end:\n"


def in_procs(lines, r):
    """The lines, each in a %proc with some of its neighbours, and jumps among them."""
    out, at = [], 0
    while at < len(lines):
        some = lines[at:at + r.randrange(1, 12)]
        at += len(some)
        # When one of them sets the stack pointer no unwind record can be right.
        lost = any(re.search(r"\b[er]?spl?\b|\bleave", line) for line in some)
        out += [f"%proc p{at}" + (" nounwind" if lost else r.choice(["", " saves rbx", " saves rbx, rbp, r12, r15", " nounwind"])), *some, "%endproc"]
    return "\n".join(out) + "\n"


def follow(job):
    """What's wrong when these lines stand in %procs, or ''."""
    lines, seed = job
    r = random.Random(seed)
    with tempfile.TemporaryDirectory() as tmp:
        refused = diff_nasm.assemble(diff_nasm.NPKASM, lines, 64, "rel", tmp)[0]
        good = [line for k, line in enumerate(lines) if k not in refused]
        bad = [line for k, line in enumerate(lines) if k in refused]
        plain, texts = "\n".join(good) + "\n", []
        for body in (plain, in_procs(good, r)):
            done = run(tmp, HEAD + body + TAIL, ("-w-all", *r.choice([(), ("-g",)])))
            if done.returncode != 0:
                return f"ended with {done.returncode}: {(done.stdout + done.stderr)[-600:]}"
            with open(os.path.join(tmp, "t.o"), "rb") as f:
                sections, relocs, _ = diff_nasm.read_object(f.read())
            texts.append((sections[".text"], relocs.get(".text")))
        if texts[0] != texts[1]:
            return "a %proc changes the bytes in it"
        done = run(tmp, HEAD + in_procs(bad, r) + TAIL, ("--limit-errors=1000000",))
        if bad and done.returncode != 1:
            return f"lines with errors ended with {done.returncode}: {(done.stdout + done.stderr)[-600:]}"
    return ""


# What a procedure that has moved rsp by 8 may end with, and what's said of it.
ENDS = [
    ("jmp $", ""),                                  # it goes nowhere
    (".x: jmp .x", ""),
    ("jmp $+2|add rsp, 8|ret", ""),
    ("jz $+6|add rsp, 8|ret", "ABI-004 ABI-003"),   # to the ret, past the add
    ("jz .a+4|.a: add rsp, 8|ret", "ABI-004 ABI-003"),
    ("jz .a|.a: add rsp, 8|ret", ""),
    ("times 3 jmp $|add rsp, 8|ret", ""),
    ("ret", "ABI-002"),
    ("jmp other", "ABI-002"),
    ("add rsp, 8|jmp other", ""),
    ("add rsp, 8|je f|ret", ""),                    # f calls itself last
    ("jmp f", "ABI-004"),
    ("ud2", ""),
    ("hlt", "ABI-005"),
]


def every_end(tmp):
    for body, wanted in ENDS:
        r = run(tmp, "extern other\n%proc f\nsub rsp, 8\n" + body.replace("|", "\n") + "\n%endproc\n")
        said = " ".join(re.findall(r"NPKASM-(ABI-\d+)", r.stdout + r.stderr))
        assert said == wanted, f"{body}: {said or 'nothing'} instead of {wanted or 'nothing'}"


def annotations(tmp):
    def check(body, wanted="", code=0, options=()):
        r = run(tmp, "extern other\n%proc f\n" + body.replace("|", "\n") + "\n%endproc\n", options)
        said = " ".join(re.findall(r"NPKASM-([A-Z]+-\d+)", r.stdout + r.stderr))
        assert (r.returncode, said) == (code, wanted), (body, r.returncode, r.stdout, r.stderr)
        return r.stderr

    # The targets are read before their labels, in the scope of f. A bad
    # return down either path must be visible, even if the first path is fine.
    prefix = "sub rsp, 8|%jumps_to .left, .right|jmp rax|.left: add rsp, 8|ret|.right: "
    check(prefix + "add rsp, 8|ret")
    check(prefix + "ret", "ABI-002")
    check(prefix + "ret", "ABI-002", 1, ("--abi-check=error",))
    check(prefix + "ret", options=("--abi-check=off",))
    check("sub rsp, 8|%jumps_to other|jmp rax", "ABI-002")
    assert "f.missing" in check("%jumps_to .missing|jmp rax", "ABI-006")
    for args in ("", " 0", " nonnumber", " -1", " 16, 32", " 0xffffffffffffffff"):
        check("sub rsp, 8|%callalign" + args + "|call other|add rsp, 8|ret", "MAC-010", 1)
    for args in ("", " .a,", " .a .b", " rax"):
        check("%jumps_to" + args + "|jmp rax", "MAC-010 ABI-006", 1)
    assert "multiple of 32" in check("sub rsp, 8|%callalign 32|call other|add rsp, 8|ret", "ABI-001")
    check("sub rsp, 24|%callalign 32|call other|add rsp, 24|ret")
    for option in ("saves", "saves rax", "saves rbx,", "locals"):
        r = run(tmp, f"%proc f {option}\nret\n%endproc\n")
        assert r.returncode == 1 and "NPKASM-MAC-010" in r.stderr, (option, r.stderr)


def every_instruction():
    writer = diff_nasm.Writer("at11", 64)
    lines = [writer.line(f) for f in diff_nasm.load_rows() if f.modes & 4 for _ in range(3)]
    # Whether a distance fits one byte depends on where the lines stand, and that's another place in here.
    lines = [line for line in lines if not re.search(r"\bbyte .*end-start", line)]
    writer.r.shuffle(lines)
    jobs = [(lines[k:k + 300], k) for k in range(0, len(lines), 300)]
    with concurrent.futures.ThreadPoolExecutor(min(os.cpu_count() or 2, 8)) as pool:
        for wrong in pool.map(follow, jobs):
            assert not wrong, wrong
    return len(lines)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        r = run(tmp, GOOD)
        assert r.returncode == 0 and "ABI-" not in r.stdout + r.stderr, r.stdout + r.stderr

        r = run(tmp, LOOPY)
        assert r.returncode == 0 and "ABI-" not in r.stdout + r.stderr, r.stdout + r.stderr

        r = run(tmp, MISALIGNED)
        out = r.stdout + r.stderr
        assert r.returncode == 0 and "NPKASM-ABI-001" in out and "call mix" in out, out

        r = run(tmp, UNRESTORED)
        out = r.stdout + r.stderr
        assert r.returncode == 0 and "NPKASM-ABI-002" in out and "rbx" in out, out

        r = run(tmp, FALL_OFF)
        out = r.stdout + r.stderr
        assert r.returncode == 0 and "NPKASM-ABI-005" in out, out

        r = run(tmp, INDIRECT)
        out = r.stdout + r.stderr
        assert r.returncode == 0 and "NPKASM-ABI-006" in out, out

        # error makes warnings fatal; off makes none of it.
        r = run(tmp, MISALIGNED, ("--abi-check=error",))
        assert r.returncode == 1, (r.returncode, r.stdout + r.stderr)
        r = run(tmp, MISALIGNED, ("--abi-check=off",))
        assert r.returncode == 0 and "ABI-" not in r.stdout + r.stderr
        every_end(tmp)
        annotations(tmp)

    count = every_instruction()
    print(f"AT-11 pass: %proc findings stand where the recipe puts them, at warn, error and off; {count} instructions followed")


if __name__ == "__main__":
    main()
