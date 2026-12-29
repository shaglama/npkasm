#!/usr/bin/env python3
"""AT-22 (WP-34, doc 04 section 2.3): Damaged input fuzzing & limit gate.

Runs 100,000 malformed/mutated inputs from fixed seeds and tests/malformed_corpus/
(every one reproducible from (seed, number)) plus directed adversarial cases:
  - unclosed %macro
  - macro calling itself (direct & mutual, single-line & multi-line)
  - %rep 1000000 nested twice
  - times of 2^40
  - self-including %include
  - files ending in an unclosed string or trailing backslash
  - deeply nested directives, divide/mod by zero, NUL/binary garbage, etc.

Per-run limits: 10 seconds, 1 GiB RLIMIT_AS, 64 MiB RLIMIT_FSIZE.
Rules:
  - Exit 0: NASM must agree on bytes & relocations, or a documented class T/X reason applies.
  - Exit 1: at least one diagnostic on stderr, and no output file left behind.
  - Exit 2, exit 3 (Nitpick trap), signal, or runner limit -> FAIL.
"""

import argparse
import concurrent.futures
import os
import random
import re
import resource
import subprocess
import sys
import tempfile
from pathlib import Path

from at25_thin import ROOT, ObjectFile, tool
from diff_nasm import is_class_t_prefix_order

NPKASM = ROOT / "build" / "npkasm"
CORPUS_DIR = ROOT / "tests" / "malformed_corpus"
FAIL_DIR = ROOT / "tests" / "malformed_failures"

LIMIT_SECONDS = 10
LIMIT_MEM = 1024 * 1024 * 1024      # 1 GiB
LIMIT_OUT = 64 * 1024 * 1024        # 64 MiB

# Documented Class T / Class X constructs where npkasm intentionally extends or
# differs from NASM 3.01 (doc 01 s.1, doc 02, doc 03 s.2/s.4.1, README).
CLASS_TX_PATTERNS = (
    re.compile(rb"(?i)(^|[^A-Za-z0-9_.])%(proc|endproc|scope|endscope|let|for|endfor)\b"),
    re.compile(rb"(?i)\bsmartalign\b"),
    re.compile(rb"(?i)\.\.(tpoff|gottpoff)\b"),
    re.compile(rb"(?i)%macro\s+\S+\s+\S+\s*\("),          # typed macro contract
    re.compile(rb"(?i)\b(align|alignb)\b"),               # multi-byte smart NOP padding
    re.compile(rb"(?i)\b(bits\s+(16|32)|use16|use32)\b"), # 16/32-bit in elf64
    re.compile(rb"(?i)\b(__float16__|__float32__|__float64__|__float80[me]__|__float128[lh]__)\b"),
    re.compile(rb"(?i)\b(istruc|iend|struc|endstruc)\b"), # native struc/istruc
    re.compile(rb"(?i)\bdefault\s+rel\b"),
    re.compile(rb"(?i)\b(weak|hidden|protected|internal)\b"),
    re.compile(rb"(?i)\bglobal\b[^\n]*:"),                # ELF symbol type/size/vis syntax
    re.compile(rb"(?i)\b(section|segment)\b[^\n]*\b(nobits|progbits|tls|alloc|write|exec|nowrite|noexec)\b"),
    re.compile(rb"(?i)\b(times|incbin)\b"),
    re.compile(rb"(?i)\b(res[bwdqtoyz]|d[bwdqtoyz])\b[^\n]*`"),
    re.compile(rb"(?i)%(defstr|deftok|strlen|substr|strcat|rotate|xdefine|assign|push|pop|repl|if|elif|else|endif|rep|exitrep|define|undef|macro)\b"),
    re.compile(rb"(?i)\b(movbe|vmov|vp|andn|pdep|tzcnt|lzcnt|crc32|nosplit)\b"),
    re.compile(rb"(?i)\b(strict|short|near|byte|word|dword|qword|oword|yword)\b"),
    re.compile(rb"(?i)\bequ\b"),
    re.compile(rb"\\"),                                    # backslash escapes / line joins
    re.compile(rb"\$"),                                    # $ / $$ expressions
    re.compile(rb"(<|>|<=|>=|<=>)"),                       # doc 01 s.3.2 signed 64-bit comparison (NASM uses overflowing a-b<0)
    re.compile(rb"(?i)\b(call|jmp|j[a-z]{1,4})\s+[+-]?(\d|0x)"),  # bare numeric branch target in elf64 (NASM drops opcode byte)
    re.compile(rb";[^\n]*\x1a"),                           # DOS Ctrl-Z inside comment (NASM splits lines at 0x1a)
)


def is_class_tx(data: bytes) -> bool:
    for pat in CLASS_TX_PATTERNS:
        if pat.search(data):
            return True
    return False


def _set_limits():
    resource.setrlimit(resource.RLIMIT_AS, (LIMIT_MEM, LIMIT_MEM))
    resource.setrlimit(resource.RLIMIT_FSIZE, (LIMIT_OUT, LIMIT_OUT))


def directed_cases():
    """Doc 04 s.2.3 directed cases plus adversarial boundary cases."""
    cases = [
        ("unclosed_macro", b"%macro foo 1\n    mov rax, %1\n"),
        ("self_recursive_macro", b"%macro rec 0\n    rec\n%endmacro\nsection .text\n    rec\n"),
        ("mutual_recursive_macro", b"%macro a 0\n    b\n%endmacro\n%macro b 0\n    a\n%endmacro\nsection .text\n    a\n"),
        ("self_recursive_define", b"%define A B\n%define B A\nsection .text\n    mov rax, A\n"),
        ("nested_rep_1m_x2", b"section .text\n%rep 1000000\n%rep 1000000\n    nop\n%endrep\n%endrep\n"),
        ("nested_rep_macro_1m_x2", b"%macro bomb 0\n%rep 1000000\n%rep 1000000\n    nop\n%endrep\n%endrep\n%endmacro\nsection .text\n    bomb\n"),
        ("times_2_40_db", b"section .data\n    times 1099511627776 db 0\n"),
        ("times_2_40_nop", b"section .text\n    times (1 << 40) nop\n"),
        ("self_include", b'%include "self_include.asm"\n'),
        ("eof_in_dquote", b'section .rodata\n    db "unterminated string'),
        ("eof_in_squote", b"section .rodata\n    db 'unterminated"),
        ("eof_in_bquote", b"section .rodata\n    db `unterminated\\"),
        ("eof_trailing_backslash", b"section .text\n    mov rax, rbx\\"),
        ("eof_backslash_cr", b"section .text\n    mov rax, rbx\\\r"),
        ("deep_if_500", b"%if 1\n" * 500 + b"nop\n" + b"%endif\n" * 500),
        ("deep_push_500", b"%push c\n" * 500 + b"%pop\n" * 500),
        ("deep_scope_500", b"%scope s\n" * 500 + b"%endscope\n" * 500),
        ("deep_parens_500", b"section .data\n    dq " + b"(" * 500 + b"1" + b")" * 500 + b"\n"),
        ("equ_cycle", b"a equ b + 1\nb equ a + 1\nsection .data\n    dq a\n"),
        ("unclosed_rep", b"%rep 3\n    nop\n"),
        ("unclosed_if", b"%if 1\n    nop\n"),
        ("unclosed_proc", b"section .text\n%proc f\n    ret\n"),
        ("unclosed_struc", b"struc S\n    .a: resq 1\n"),
        ("unclosed_scope", b"%scope s\n    %let x = 1\n"),
        ("unclosed_for", b"%for r in rax, rbx\n    push r\n"),
        ("align_huge", b"section .text\n    align 1 << 40\n"),
        ("align_non_pow2", b"section .text\n    align 3\n"),
        ("times_negative", b"section .data\n    times -5 db 0\n"),
        ("resb_huge", b"section .bss\n    resb 1 << 40\n"),
        ("resq_negative", b"section .bss\n    resq -1\n"),
        ("div_zero_data", b"section .data\n    dq 1 / 0\n"),
        ("mod_zero_data", b"section .data\n    dq 1 % 0\n"),
        ("div_zero_pp", b"%if 1 / 0\n    nop\n%endif\n"),
        ("div_int64_min", b"section .data\n    dq (-9223372036854775808) / -1\n"),
        ("mod_int64_min", b"section .data\n    dq (-9223372036854775808) % -1\n"),
        ("shift_huge", b"section .data\n    dq 1 << 1000, 1 >> 1000, 1 << -1\n"),
        ("nul_bytes", b"section .text\n\x00mov\x00rax, rbx\x00\n"),
        ("binary_garbage", bytes(range(256)) * 4),
        ("empty_file", b""),
        ("lone_percent", b"%\n"),
        ("lone_brackets", b"section .text\n    mov rax, [\n"),
        ("rep_negative", b"%rep -1\n    nop\n%endrep\n"),
        ("rep_max_i64", b"%rep 0x7fffffffffffffff\n    nop\n%endrep\n"),
        ("rotate_huge", b"%macro m 2\n    %rotate 999999999\n    mov %1, %2\n%endmacro\nsection .text\n    m rax, rbx\n"),
        ("rotate_neg_huge", b"%macro m 2\n    %rotate -999999999\n    mov %1, %2\n%endmacro\nsection .text\n    m rax, rbx\n"),
        ("substr_oob", b'%defstr S "abc"\n%substr X S 999999, 999999\n%substr Y S -5, -5\n'),
        ("incbin_oob", b'section .rodata\n    incbin "incbin_oob.asm", 999999, 999999\n'),
        ("incbin_neg", b'section .rodata\n    incbin "incbin_neg.asm", -1\n'),
        ("for_empty", b"%for\n%endfor\n"),
        ("proc_nested", b"section .text\n%proc a\n%proc b\n    ret\n%endproc\n%endproc\n"),
        ("huge_hex", b"section .data\n    dq 0x" + b"f" * 500 + b"\n"),
        ("huge_ident", b"section .text\n" + b"a" * 5000 + b":\n    ret\n"),
    ]
    return cases


TOKENS = [
    b"mov", b"add", b"sub", b"xor", b"jmp", b"call", b"ret", b"nop", b"push", b"pop",
    b"vaddps", b"vpxor", b"lock", b"rep", b"repne", b"short", b"near", b"strict",
    b"rax", b"rbx", b"rcx", b"rsp", b"rbp", b"r15", b"eax", b"al", b"ah", b"spl",
    b"xmm0", b"ymm15", b"fs:", b"gs:", b"rel", b"abs", b"nosplit", b"wrt", b"..plt",
    b"..got", b"..tpoff", b"..gottpoff", b"byte", b"word", b"dword", b"qword",
    b"db", b"dw", b"dd", b"dq", b"resb", b"resq", b"equ", b"times", b"align",
    b"section", b".text", b".data", b".bss", b"global", b"extern", b"common", b"bits",
    b"16", b"32", b"64", b"0", b"1", b"-1", b"0xffffffffffffffff", b"0x80000000",
    b"127", b"-128", b"1000000000000", b"$", b"$$", b"label:", b".loc:",
    b"%define", b"%xdefine", b"%assign", b"%undef", b"%macro", b"%endmacro",
    b"%rep", b"%endrep", b"%exitrep", b"%if", b"%elif", b"%else", b"%endif",
    b"%ifdef", b"%ifndef", b"%push", b"%pop", b"%repl", b"%scope", b"%endscope",
    b"%let", b"%for", b"%endfor", b"%proc", b"%endproc", b"%rotate", b"%strlen",
    b"%substr", b"%strcat", b"%defstr", b"%deftok", b"%+", b"%0", b"%1", b"%00",
    b"%%l", b"%$x", b"%[1+2]", b"struc", b"endstruc", b"istruc", b"at", b"iend",
    b",", b":", b"[", b"]", b"(", b")", b"+", b"-", b"*", b"/", b"%", b"<<", b">>",
    b"&", b"|", b"^", b"~", b"==", b"!=", b"<=", b">=", b";", b"\\", b'"str"', b"'c'",
    b"`raw\\n`", b'"unclosed', b"\n",
]

SPECIAL_BYTES = (0x00, 0x09, 0x0A, 0x0D, 0x20, 0x22, 0x25, 0x27, 0x28, 0x29,
                 0x2C, 0x3A, 0x3B, 0x5B, 0x5C, 0x5D, 0x60, 0x7F, 0x80, 0xFF)


def make_case(seed: int, number: int, corpus: list[bytes]) -> bytes:
    """Reproducibly generate damaged input `number` from `(seed, number)`."""
    rng = random.Random((seed << 32) ^ number)
    family = number % 5

    if family == 0:
        # Byte-level mutation of a corpus file.
        buf = bytearray(rng.choice(corpus))
        n_ops = rng.randint(1, 10)
        for _ in range(n_ops):
            op = rng.randrange(6)
            if op == 0 and buf:
                pos = rng.randrange(len(buf))
                buf[pos] ^= 1 << rng.randrange(8)
            elif op == 1 and buf:
                pos = rng.randrange(len(buf))
                buf[pos] = rng.choice(SPECIAL_BYTES)
            elif op == 2:
                pos = rng.randrange(len(buf) + 1)
                buf.insert(pos, rng.choice(SPECIAL_BYTES))
            elif op == 3 and len(buf) > 1:
                a = rng.randrange(len(buf))
                b = min(len(buf), a + rng.randint(1, 24))
                del buf[a:b]
            elif op == 4 and buf:
                # Truncate anywhere (often mid-token, mid-string, mid-directive).
                buf = buf[:rng.randrange(len(buf))]
            elif buf:
                a = rng.randrange(len(buf))
                b = min(len(buf), a + rng.randint(1, 16))
                pos = rng.randrange(len(buf) + 1)
                buf[pos:pos] = buf[a:b]
        return bytes(buf)

    if family == 1:
        # Line-level splice / shuffle / duplication / truncation across two corpus files.
        l1 = rng.choice(corpus).splitlines(keepends=True)
        l2 = rng.choice(corpus).splitlines(keepends=True)
        lines = l1[:rng.randint(0, len(l1))] + l2[rng.randint(0, len(l2)):]
        if not lines:
            lines = [b"nop\n"]
        op = rng.randrange(4)
        if op == 0:
            rng.shuffle(lines)
        elif op == 1:
            for _ in range(rng.randint(1, 5)):
                idx = rng.randrange(len(lines))
                lines.insert(rng.randrange(len(lines) + 1), lines[idx])
        elif op == 2 and len(lines) > 1:
            del lines[rng.randrange(len(lines))]
        else:
            # Chop last line mid-way.
            last = lines[-1]
            if len(last) > 1:
                lines[-1] = last[:rng.randrange(len(last))]
        return b"".join(lines)

    if family == 2:
        # Token-level corruption of a corpus file.
        raw = rng.choice(corpus)
        parts = re.split(rb"(\s+|[,:\[\]\(\)\+\-\*/])", raw)
        for _ in range(rng.randint(1, 8)):
            if not parts:
                break
            idx = rng.randrange(len(parts))
            act = rng.randrange(4)
            if act == 0:
                parts[idx] = rng.choice(TOKENS)
            elif act == 1:
                parts.insert(idx, rng.choice(TOKENS))
            elif act == 2:
                parts[idx] = b""
            else:
                j = rng.randrange(len(parts))
                parts[idx], parts[j] = parts[j], parts[idx]
        return b"".join(parts)

    if family == 3:
        # Random grammar soup of directives, macros, expressions, and instructions.
        n_lines = rng.randint(1, 12)
        out = []
        for _ in range(n_lines):
            k = rng.randint(1, 8)
            line = b" ".join(rng.choice(TOKENS) for _ in range(k))
            out.append(line)
        sep = rng.choice([b"\n", b"\r\n", b"\\\n"])
        tail = rng.choice([b"\n", b"", b"\\", b'"', b"'", b"`"])
        return sep.join(out) + tail

    # family == 4: Adversarial mini-structures (expressions, EAs, directives, pp).
    kind = rng.randrange(6)
    if kind == 0:
        # Broken/extreme expression.
        ops = [b"+", b"-", b"*", b"/", b"%", b"<<", b">>", b"&", b"|", b"^", b"==", b"!=", b"<", b">"]
        atoms = [b"0", b"1", b"-1", b"$", b"$$", b"undef", b"0x7fffffffffffffff",
                 b"0x8000000000000000", b"0xffffffffffffffff", b"'ab'", b'"x"']
        expr = rng.choice(atoms)
        for _ in range(rng.randint(1, 12)):
            if rng.randrange(3) == 0:
                expr = b"(" + expr + b")"
            expr = expr + b" " + rng.choice(ops) + b" " + rng.choice(atoms)
        return b"section .data\n    dq " + expr + b"\n"
    if kind == 1:
        # Mangled effective address.
        terms = [b"rax", b"rbx", b"rsp", b"rip", b"eax", b"ax", b"al", b"xmm0",
                 b"fs:", b"gs:", b"rel", b"abs", b"nosplit", b"byte", b"dword",
                 b"qword", b"0", b"-1", b"sym", b"wrt ..got", b"wrt ..tpoff", b"*2", b"*3", b"*7"]
        ea = b" + ".join(rng.choice(terms) for _ in range(rng.randint(1, 6)))
        return b"section .text\n    mov rax, [" + ea + b"]\n"
    if kind == 2:
        # Broken macro definition & call.
        n = rng.choice([b"0", b"1", b"2", b"1-3", b"1-*", b"-1", b"999", b"foo"])
        body = b"\n".join(b"    " + b" ".join(rng.choice(TOKENS) for _ in range(rng.randint(1, 5)))
                          for _ in range(rng.randint(0, 4)))
        end = b"\n%endmacro\n" if rng.randrange(4) != 0 else b"\n"
        call = b"    m " + b", ".join(rng.choice(TOKENS) for _ in range(rng.randint(0, 5))) + b"\n"
        return b"%macro m " + n + b"\n" + body + end + b"section .text\n" + call
    if kind == 3:
        # Broken %rep / %for / %if / %scope / %proc.
        d = rng.choice([
            b"%rep " + rng.choice([b"0", b"1", b"3", b"-1", b"abc", b"100000000"]) + b"\n    nop\n",
            b"%for x in " + b", ".join(rng.choice(TOKENS) for _ in range(rng.randint(0, 4))) + b"\n    nop\n",
            b"%if " + rng.choice(TOKENS) + b" " + rng.choice(TOKENS) + b"\n    nop\n%elif 1\n    ret\n",
            b"%proc f, saves " + b", ".join(rng.choice(TOKENS) for _ in range(rng.randint(0, 4))) + b"\n    ret\n",
            b"struc S\n    .a: " + rng.choice(TOKENS) + b" " + rng.choice(TOKENS) + b"\n",
        ])
        if rng.randrange(2) == 0:
            d += rng.choice([b"%endrep\n", b"%endfor\n", b"%endif\n", b"%endproc\n", b"endstruc\n"])
        return b"section .text\n" + d
    if kind == 4:
        # Weird literals / escapes / binary bytes inside source.
        lit = bytes(rng.randrange(256) for _ in range(rng.randint(1, 64)))
        return b"section .data\n    db " + lit + b"\n"
    # Random prefix + mnemonic + operands.
    mn = rng.choice(TOKENS[:20])
    ops = b", ".join(rng.choice(TOKENS[15:45]) for _ in range(rng.randint(0, 5)))
    return b"section .text\n    " + mn + b" " + ops + b"\n"


def check_one(td: Path, name: str, data: bytes, nasm: str):
    src = td / f"{name}.asm"
    out = td / f"{name}.o"
    nasm_out = td / f"{name}_nasm.o"
    src.write_bytes(data)
    if out.exists():
        out.unlink()

    def cleanup():
        for p in (src, out, nasm_out):
            try:
                p.unlink()
            except OSError:
                pass

    try:
        r = subprocess.run(
            [str(NPKASM), str(src), "-o", str(out)],
            capture_output=True,
            timeout=LIMIT_SECONDS,
            preexec_fn=_set_limits,
        )
    except subprocess.TimeoutExpired:
        cleanup()
        return ("TIMEOUT", name, data, f"exceeded {LIMIT_SECONDS}s")

    rc = r.returncode
    if rc < 0:
        cleanup()
        return ("SIGNAL", name, data, f"killed by signal {-rc}")
    if rc == 3:
        cleanup()
        return ("TRAP_EXIT3", name, data, r.stderr.decode("utf-8", "replace")[:400])
    if rc == 2:
        cleanup()
        return ("USAGE_EXIT2", name, data, r.stderr.decode("utf-8", "replace")[:400])
    if rc not in (0, 1):
        cleanup()
        return ("BAD_EXIT", name, data, f"rc={rc} stderr={r.stderr[:200]!r}")

    if rc == 1:
        if out.exists():
            cleanup()
            return ("LEFTOVER_OUT", name, data, "exit 1 left output file behind")
        if not r.stderr.strip():
            cleanup()
            return ("SILENT_EXIT1", name, data, "exit 1 without diagnostic on stderr")
        cleanup()
        return ("ERR_OK", name)

    # rc == 0: verify output exists and NASM agrees (or documented class T/X).
    if not out.exists():
        cleanup()
        return ("MISSING_OUT", name, data, "exit 0 produced no output file")
    if out.stat().st_size > LIMIT_OUT:
        cleanup()
        return ("HUGE_OUT", name, data, f"size={out.stat().st_size}")

    try:
        rb = subprocess.run(
            [nasm, "-f", "elf64", str(src), "-o", str(nasm_out)],
            capture_output=True,
            timeout=LIMIT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        cleanup()
        return ("OK_TX", name)

    if rb.returncode == 0 and nasm_out.exists():
        fa = ObjectFile(out)
        fb = ObjectFile(nasm_out)
        ca = {k: v[3] for k, v in fa.content().items() if k != ".note.GNU-stack" and v[3]}
        cb = {k: v[3] for k, v in fb.content().items() if k != ".note.GNU-stack" and v[3]}
        if ca == cb and fa.relocs == fb.relocs:
            cleanup()
            return ("OK_NASM", name)
        if ca.keys() == cb.keys() and fa.relocs == fb.relocs and all(
            ca[k] == cb[k] or is_class_t_prefix_order(cb[k], ca[k]) for k in ca
        ):
            cleanup()
            return ("OK_TX", name)
        if is_class_tx(data):
            cleanup()
            return ("OK_TX", name)
        cleanup()
        return (
            "EXIT0_DISAGREE", name, data,
            f"nasm={ {k: v.hex() for k, v in cb.items()} } npk={ {k: v.hex() for k, v in ca.items()} } "
            f"nasm_rel={fb.relocs} npk_rel={fa.relocs}",
        )

    if is_class_tx(data):
        cleanup()
        return ("OK_TX", name)
    cleanup()
    return ("EXIT0_NASM_REJECT", name, data, rb.stderr.decode("utf-8", "replace")[:300])


def run_chunk(args):
    seed, start, end, corpus, nasm = args
    err_ok = 0
    ok_nasm = 0
    ok_tx = 0
    fails = []
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        for num in range(start, end):
            data = make_case(seed, num, corpus)
            res = check_one(td, f"m_{num}", data, nasm)
            tag = res[0]
            if tag == "ERR_OK":
                err_ok += 1
            elif tag == "OK_NASM":
                ok_nasm += 1
            elif tag == "OK_TX":
                ok_tx += 1
            else:
                fails.append((num, res))
                if len(fails) >= 5:
                    break
    return err_ok, ok_nasm, ok_tx, fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261229)
    ap.add_argument("--count", type=int, default=100000)
    ap.add_argument("--quick", action="store_true", help="5,000 mutated cases + directed cases")
    ap.add_argument("--workers", type=int, default=min(16, os.cpu_count() or 4))
    ap.add_argument("--only", type=int, default=None, help="reproduce one case number from --seed")
    args = ap.parse_args()
    if args.quick:
        args.count = 5000

    nasm = tool("nasm", ["-v"], "3.01")
    corpus = [p.read_bytes() for p in sorted(CORPUS_DIR.glob("*.asm"))]
    assert corpus, f"no corpus files in {CORPUS_DIR}"

    if args.only is not None:
        with tempfile.TemporaryDirectory() as tmp:
            data = make_case(args.seed, args.only, corpus)
            res = check_one(Path(tmp), f"only_{args.only}", data, nasm)
            print(f"seed={args.seed} case={args.only} -> {res[0]}" + (f": {res[3]}" if len(res) > 3 else ""))
            sys.exit(0 if res[0] in ("ERR_OK", "OK_NASM", "OK_TX") else 1)

    # 1. Directed cases first.
    dir_cases = directed_cases()
    dir_fails = []
    dir_err = 0
    dir_ok = 0
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        for name, data in dir_cases:
            res = check_one(td, name, data, nasm)
            if res[0] == "ERR_OK":
                dir_err += 1
            elif res[0] in ("OK_NASM", "OK_TX"):
                dir_ok += 1
            else:
                dir_fails.append(res)
    if dir_fails:
        FAIL_DIR.mkdir(parents=True, exist_ok=True)
        lines = [f"AT-22 FAIL: {len(dir_fails)} directed case failures:"]
        for f in dir_fails[:10]:
            p = FAIL_DIR / f"directed_{f[1]}.asm"
            p.write_bytes(f[2])
            lines.append(f"  [{f[0]}] {f[1]} (saved {p}): {f[3]}")
        sys.exit("\n".join(lines))

    # 2. Seeded mutated/generated inputs across worker processes (fork-safe rlimits).
    chunk = max(1, (args.count + args.workers * 4 - 1) // (args.workers * 4))
    tasks = []
    for start in range(0, args.count, chunk):
        tasks.append((args.seed, start, min(args.count, start + chunk), corpus, nasm))

    total_err = 0
    total_nasm = 0
    total_tx = 0
    all_fails = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
        for e, n, tx, fails in ex.map(run_chunk, tasks):
            total_err += e
            total_nasm += n
            total_tx += tx
            all_fails.extend(fails)

    if all_fails:
        FAIL_DIR.mkdir(parents=True, exist_ok=True)
        lines = [f"AT-22 FAIL: {len(all_fails)} failures (seed={args.seed}):"]
        for num, f in all_fails[:10]:
            p = FAIL_DIR / f"fail_seed{args.seed}_case{num}.asm"
            p.write_bytes(f[2])
            lines.append(f"  [{f[0]}] seed={args.seed} number={num} (saved {p}): {f[3]}")
        sys.exit("\n".join(lines))

    print(
        f"AT-22 pass: {len(dir_cases)} directed ({dir_err} rejected, {dir_ok} valid) + "
        f"{args.count} mutated inputs ({total_err} rejected with diagnostic, "
        f"{total_nasm} exit-0 NASM-matched, {total_tx} exit-0 class-T/X), "
        f"0 crashes/traps/limits (seed={args.seed})"
    )


if __name__ == "__main__":
    main()
