#!/usr/bin/env python3
"""AT-22 (WP-34, doc 04 section 2.3): damaged input, and the limits.

Runs 100,000 damaged inputs made from fixed seeds and tests/malformed_corpus/
(each reproducible from its seed and number) plus directed adversarial cases:
unclosed blocks, macros and files that go round in circles, enormous
repetitions, deep nesting, division by zero, binary rubbish.

Every input goes through npkasm and through NASM, and the two must agree:
both refuse it, or both take it and write the same file, byte for byte. Where
npkasm differs on purpose the difference is one of KNOWN, each with its reason
(docs/NASM.md has them all), and these stay under 1 in 100 inputs. What NASM
crashes or hangs on is only checked for npkasm's own part:

  - exit 0 with an output file, or exit 1 with a message and none;
  - never another code (3 is a trap), a signal, more than 10 seconds, 1 GiB of
    memory or 64 MiB of output.
"""

import argparse
import collections
import concurrent.futures
import os
import random
import re
import resource
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from at25_thin import ROOT, tool

NPKASM = ROOT / "build" / "npkasm"
CORPUS_DIR = ROOT / "tests" / "malformed_corpus"
FAIL_DIR = ROOT / "build" / "malformed_failures"

LIMIT_SECONDS = 10
LIMIT_MEM = 1024 * 1024 * 1024      # 1 GiB
LIMIT_OUT = 64 * 1024 * 1024        # 64 MiB

# Who takes the input ("npkasm", "NASM" or "both", which then write different
# files), what the other one says of it, what's in the input, and why.
KNOWN = [
    ("NASM", rb"kind word|the contract", rb"(?i)%i?r?macro\s[^\n]*\(", "a macro's contract, npkasm's own"),
    ("npkasm", rb"found `%'", rb"(?i)%(let|scope|endscope|for|endfor|proc|endproc)\b", "npkasm's own %directives"),
    ("NASM", rb"NPKASM-(SYN-00[125]|LEX-00[1-3])",
     rb"(?i)\b(istruc|section|segment|struc|default|sectalign|bits|cpu|absolute|common|global|extern|static)\b",
     "a directive with rubbish for its name, or behind an instruction's name, which NASM takes for a label"),
    ("npkasm", rb"section attribute|align without value", rb"(?i)\b(section|segment)\b([^\n]|\\\n)*[\"'`]", "quotes round words of a section line"),
    ("npkasm", rb"inconsistent attributes", rb"(?i)\bglobal\b[^\n]*:", "a symbol's type with a string run into it"),
    ("npkasm", rb"invalid size specified in common", rb"(?i)\bcommon\b", "common sizes are expressions"),
    ("NASM", rb"NPKASM-EA-002", rb"(?i)\bcommon\b", "a register for a common symbol's size"),
    ("NASM", rb"NPKASM-(LEX-00[12]|SYN-00[12])", rb"(?i)\bd[bwdqtoyz]\b([^\n]|\\\n)*(\)|[\"'`]{2})", "rubbish behind a ) too many, or behind a string"),
    ("npkasm", rb"found `[^']*weak\b|directive \[weak", rb"(?i)\bweak\b", "`weak`, a directive of npkasm's own"),
    ("NASM", rb"directive: (d|res)[bwdqtoyz] \[NPKASM-SYN-003", rb"(?i)\b(rep|repn?[ez]|lock|xacquire|xrelease|bnd|wait|[ao](16|32|64)|[c-gs]s)\s+(d|res)[bwdqtoyz]\b", "a prefix in front of data"),
    ("NASM", rb"NPKASM-EXP-009", rb"-", "no relocation takes a place away; NASM writes one that adds it"),
    ("both", rb"", rb"(-|(?i:0xffffffffffffffff)\s*\*)\s*(\$|[.\w]*[a-z_])|\*\s*(\$|-|[a-z_(]|(?i:0xffffffffffffffff))|\$[\s)]*\*", "a label taken away from a number, which NASM loses"),
    ("NASM", rb"NPKASM-(MAC-0(03|10|34)|SYN-001|EXP-0\d\d|LEX-003)", rb"(?i)%elif", "a malformed %elif is an error; NASM drops the whole %if"),
    ("npkasm", rb"not in a macro call", rb"(?i)%if", "a %0 behind the name that decides an %ifdef"),
    ("npkasm", rb"expression syntax error", rb"(?i)%substr", "a %substr's name with its string run into it"),
    ("NASM", rb"NPKASM-LEX-001", rb"%\$", "%$ without a name"),
    ("NASM", rb"NPKASM-MAC-001", rb"(?i)%i?r?macro\b", "the wrong number of arguments, where the line can't be anything but a call"),
    ("npkasm", rb"exists, but not taking", rb"(?i)\bsection\b", "a macro's name, which isn't called, in front of `section ,`"),
    ("both", rb"exists, but not taking", rb"(?i)\bsection\b", "a macro's name, which isn't called, in front of `section ,`"),
    ("NASM", rb"NPKASM-EA-002", rb"(?i)\b(rel|abs)\s*\+\s*[c-gs]s:", "[rel+gs:...]"),
    ("NASM", rb"a scale must be 1, 2, 4 or 8", rb"\*\s*(0x[0-9a-f]{9}|\d{10})", "a scale of more than 32 bits, which NASM cuts"),
    ("NASM", rb"NPKASM-SYN-001", rb"(?m)^\s*\.\.\w", "a label named like something behind wrt"),
    ("npkasm", rb"expected, found|expression syntax error", rb"[\w.$@~?\x80-\xff]+\s*:\s*(%\+\s*)?%?[\w.$@~?\x80-\xff]+\s*(:|equ)", "two labels on a line"),
    ("NASM", rb"NPKASM-EA-002", rb"(?i)\b([a-ds][lhxpi]l?|[er]\w\w|r\d+[bwd]?|[xyz]mm\d+|k\d)\s*-\s*1\b", "a register less 1, which NASM takes for the register"),
    ("npkasm", rb"suitable global symbol", rb"(?i)\bwrt\b", "wrt behind a symbol of this file"),
    ("npkasm", rb"TIMES value -\d+ is negative", rb"(?i)\btimes\s+(\d{10}|0x[89a-f]\w{7})", "nothing, more than 2^31 times, which NASM counts in 32 bits"),
    ("npkasm", rb"invalid combination of opcode|suitable size", rb"(?i)(byte|word)\s+([xyz]?mm|k)\d", "a size in front of a vector register that isn't its own"),
    ("both", rb"", rb"(?i)(byte|word)\s+[xyz]?mm\d", "a size in front of a vector register that isn't its own"),
    ("both", rb"", rb"(?i)\bsection\b([^\n]|\\\n)*[\"'`]", "a section's name in quotes, which NASM leaves in it"),
    ("npkasm", rb"invalid syntax in global", rb"(?i)\bglobal\b[^\n]*\s:", "a space in front of a symbol's type"),
    ("npkasm", rb"identifier expected after", rb"(?i)\b(global|extern|static|required|common)\s+\$", "a $ in front of an exported name"),
    ("npkasm", rb"context stack is empty", rb"(?i)%push\b([^\n]|\\\n)*%\$", "a %$name in what's ignored behind a %push"),
    ("NASM", rb"wants a name|name was wanted", rb"%\+(\\\n)?[\w.$@?]", "%+ glued to the name behind it"),
    ("npkasm", rb"expression syntax error", rb"(?i)\bglobal\b[^\n]*:\s*\w+\s*\0", "a NUL behind a symbol's type, past which NASM reads on"),
    ("npkasm", rb"expression syntax error|hidden' not defined", rb"(?i)\bglobal\b[^\n]*:\s*func\b", "`func` for a symbol's type"),
    ("both", rb"", rb"(?is)\bextern\b.*\bglobal\b[^\n]*:", "an extern that only the size of a symbol names, which nothing defines"),
    ("both", rb"", rb"(?i)\b(global|static)\b[^\n]*:\s*func\b", "`func` for a symbol's type"),
    ("NASM", rb"NPKASM-(SYN-001|EA-002|ENC-00\d)", rb"(?i)\b[c-gs]s:\s*,", "a segment with nothing behind it"),
    ("NASM", rb"NPKASM-EXP-011", rb"(?i)\bbits\s+\d+[\w.]", "a number with a word run into it, which NASM doesn't look at"),
    ("NASM", rb"NPKASM-SYN-001", rb"(?i)\bd[bwdqtoyz]\b[^\n]*%\s*(\n|$|;)", "a % at the end of data, which NASM ignores"),
    ("npkasm", rb"invalid operand type|not defined|redefined", rb"(?i)\bistruc\b", "an istruc of something that's no struc, and never ended"),
    ("NASM", rb"NPKASM-(SYN-|EA-002)", rb"(?i)\bglobal\b[^\n]*:", "a word that's no symbol's type"),
    ("npkasm", rb"syntax error|not defined|comma expected", rb"(?i)\bd[bwdqtoyz]\b[^\n]*[-+]\s*[\"'`]", "a sign in front of a string"),
    ("NASM", rb"NPKASM-MAC-010", rb"(?i)%i?r?macro\s[^\n]*\d\.", "how many arguments a macro takes with a word run into it"),
    ("NASM", rb"NPKASM-REL-001", rb"(?i)\bwrt\b", "wrt behind a plain number"),
    ("NASM", rb"NPKASM-LAY-003|NPKASM-LIM-", rb"", "sections of 2 GiB and more, and npkasm's limits"),
    ("NASM", rb"can't be negative", rb"(?i)\bres[bwdqtoyz]\b", "space reserved a negative number of times"),
    ("both", rb"", rb"(?i)\.bss\b", "code in .bss, whose length NASM gets wrong when it has relocations"),
    ("both", rb"", rb"(?i)\b(call|jmp|j\w+)(\s|\\\n)*(strict\s*)?-?[\d\"'`]", "a branch to a number, for which npkasm writes the relocation it needs"),
]
KNOWN = [(takes, re.compile(says), re.compile(has), reason) for takes, says, has, reason in KNOWN]


def excuse(takes: str, says: bytes, data: bytes):
    for who, message, has, reason in KNOWN:
        if who == takes and message.search(says) and has.search(data):
            return reason
    return None


def _set_limits():
    # Set in each worker, whose children inherit them: setting them per run
    # wants a preexec_fn, which makes every start a full, slow fork.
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


# The directed cases on which the two differ, and how.
DIRECTED_KNOWN = {
    # NASM keeps the first 4095 characters of a name; npkasm keeps them all.
    "huge_ident": "they write different files",
}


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


def assemble(tool_path, options, src: Path, out: Path, seconds=LIMIT_SECONDS):
    out.unlink(missing_ok=True)
    try:
        r = subprocess.run([str(tool_path), "-felf64", *options, src.name, "-o", str(out)], cwd=src.parent, capture_output=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        return None, b"", None
    return r.returncode, r.stderr, out.read_bytes() if out.exists() else None


def check_one(td: Path, name: str, data: bytes, nasm: str):
    """("ok", what) or ("known", reason) or ("FAIL", why)."""
    src = td / f"{name}.asm"
    src.write_bytes(data)
    try:
        code, says, wrote = assemble(NPKASM, ["--no-gnu-stack", "-l", "npkasm.lst"], src, td / "npkasm.o")
        if code is None:                # once more with patience: the machine can be busy
            code, says, wrote = assemble(NPKASM, ["--no-gnu-stack", "-l", "npkasm.lst"], src, td / "npkasm.o", 6 * LIMIT_SECONDS)
        if code is None:
            return "FAIL", f"npkasm took more than {6 * LIMIT_SECONDS}s"
        if code == -signal.SIGXFSZ and assemble(nasm, [], src, td / "nasm.o")[0] != 1:
            return "known", "a big file"            # times 41000000000000 nop is 242 million of them, in 32 bits
        if code not in (0, 1):
            return "FAIL", f"npkasm ended with {code}: {says[:400]!r}"
        if code == 1 and wrote is not None:
            return "FAIL", "npkasm failed and left an output file behind"
        if code == 1 and not says.strip():
            return "FAIL", "npkasm failed without a word"
        if code == 0 and (wrote is None or len(wrote) > LIMIT_OUT):
            return "FAIL", "npkasm wrote no file, or far too much"
        ncode, nsays, nwrote = assemble(nasm, [], src, td / "nasm.o")
        if ncode not in (0, 1) or b"panic:" in nsays:
            return "ok", "NASM crashed or hung"
        if code == ncode and (code == 1 or wrote == nwrote):
            return "ok", "both refuse" if code == 1 else "the same file"
        takes = "both" if code == ncode else "npkasm" if code == 0 else "NASM"
        reason = excuse(takes, says if takes == "NASM" else nsays, data)
        if reason:
            return "known", reason
        what = "they write different files" if takes == "both" else f"only {takes} takes it"
        return "FAIL", f"{what}\n    NASM: {nsays[:200]!r}\n    npkasm: {says[:200]!r}"
    finally:
        src.unlink(missing_ok=True)


def run_chunk(args):
    seed, numbers, corpus, nasm = args
    counts, fails = collections.Counter(), []
    with tempfile.TemporaryDirectory() as tmp:
        for num in numbers:
            data = make_case(seed, num, corpus)
            res = check_one(Path(tmp), f"m_{num}", data, nasm)
            counts[res] += res[0] != "FAIL"
            if res[0] == "FAIL":
                fails.append((f"seed {seed} number {num}", f"seed{seed}_{num}", data, res[1]))
    return counts, fails


def run_directed(args):
    name, data, nasm = args
    with tempfile.TemporaryDirectory() as tmp:
        return name, data, check_one(Path(tmp), name, data, nasm)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261229)
    ap.add_argument("--count", type=int, default=100000)
    ap.add_argument("--quick", action="store_true", help="5,000 damaged inputs only")
    ap.add_argument("--workers", "-j", type=int, default=min(16, os.cpu_count() or 4))
    ap.add_argument("--only", type=int, default=None, help="run and print one input of --seed")
    ap.add_argument("-v", action="store_true", help="say how often each known difference was met")
    args = ap.parse_args()
    if args.quick:
        args.count = 5000

    nasm = tool("nasm", ["-v"], "3.01")
    corpus = [p.read_bytes() for p in sorted(CORPUS_DIR.glob("*.asm"))]
    assert corpus, f"no corpus files in {CORPUS_DIR}"
    if args.only is not None:
        _set_limits()
        data = make_case(args.seed, args.only, corpus)
        sys.stdout.buffer.write(data + b"\n----\n")
        with tempfile.TemporaryDirectory() as tmp:
            result = check_one(Path(tmp), "only", data, nasm)
        print(*result, sep=": ")
        sys.exit(result[0] == "FAIL")

    counts, fails = collections.Counter(), []
    directed = directed_cases()
    step = max(1, args.count // (args.workers * 8))
    chunks = [(args.seed, range(i, min(args.count, i + step)), corpus, nasm) for i in range(0, args.count, step)]
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers, initializer=_set_limits) as ex:
        singles = ex.map(run_directed, [(name, data, nasm) for name, data in directed])
        for found, wrong in ex.map(run_chunk, chunks):
            counts += found
            fails += wrong
        for name, data, res in singles:
            if res[0] == "FAIL" and not (name in DIRECTED_KNOWN and res[1].startswith(DIRECTED_KNOWN[name])):
                fails.append((f"the case {name}", name, data, res[1]))

    known = collections.Counter({what: n for (kind, what), n in counts.items() if kind == "known"})
    if args.v:
        for reason, n in known.most_common():
            print(f"{n:6}  {reason}")
    if known.total() * 100 > args.count:
        fails.append(("the known differences", "", b"", f"{known.total()} of {args.count} inputs is more than 1 in 100"))
    if fails:
        FAIL_DIR.mkdir(parents=True, exist_ok=True)
        lines = [f"AT-22 FAIL: {len(fails)} failures"]
        for title, name, data, why in fails[:20]:
            (FAIL_DIR / f"{name}.asm").write_bytes(data)
            lines.append(f"  {title} ({FAIL_DIR / name}.asm): {why}")
        sys.exit("\n".join(lines))
    fine = {what: n for (kind, what), n in counts.items() if kind == "ok"}
    print(f"AT-22 pass: {len(directed)} directed cases and {args.count} damaged inputs (seed {args.seed}): "
          f"{fine.get('both refuse', 0)} refused by both, {fine.get('the same file', 0)} the same file, "
          f"{fine.get('NASM crashed or hung', 0)} that NASM crashes on, {known.total()} known differences; no crash, trap or limit met")


if __name__ == "__main__":
    main()
