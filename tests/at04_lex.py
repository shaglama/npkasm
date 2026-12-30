#!/usr/bin/env python3
"""Gate AT-04 (plan doc 05 section 3): every row of doc 01 section 2's
token table lexes to its stated kind and value, and the wrong tokens
give their stated codes. The expected kinds and numbers below are read
off the spec, not off the lexer; register numbers are (class * 32 +
index) with the classes of contracts/encoder_spec.npk."""

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEXCHECK_SRC = ROOT / "tests" / "at04" / "lexcheck.npk"

# register classes
GPR8, GPR8HI, GPR16, GPR32, GPR64, XMM, YMM, RIP, SEG = range(9)


def reg(cls, i):
    return cls * 32 + i


# (source line, [(kind, num, text), ...]) with the closing NL implied.
GOOD = [
    ("", []),
    ("  ; just a comment", []),
    ("foo", [("Ident", 0, "foo")]),
    (".local", [("Ident", 0, ".local")]),
    ("..@3.lab", [("Ident", 0, "..@3.lab")]),
    ("$eax", [("Ident", 0, "eax")]),
    ("a$b#c~d", [("Ident", 0, "a$b#c~d")]),
    ("?ques", [("Ident", 0, "?ques")]),
    ("@str", [("Ident", 0, "@str")]),
    ("42", [("Number", 42, "42")]),
    ("1_000_000", [("Number", 1000000, "1_000_000")]),
    ("0x1F", [("Number", 31, "0x1F")]),
    ("0h1f", [("Number", 31, "0h1f")]),
    ("1fh", [("Number", 31, "1fh")]),
    ("$01f", [("Number", 31, "$01f")]),
    ("0b101", [("Number", 5, "0b101")]),
    ("101b", [("Number", 5, "101b")]),
    ("0y11", [("Number", 3, "0y11")]),
    ("0o17", [("Number", 15, "0o17")]),
    ("17q", [("Number", 15, "17q")]),
    ("99d", [("Number", 99, "99d")]),
    ("18446744073709551615", [("Number", 18446744073709551615, "18446744073709551615")]),
    ("1.5", [("FloatLit", 0, "1.5")]),
    ("1e5", [("FloatLit", 0, "1e5")]),
    ("2.5e-3", [("FloatLit", 0, "2.5e-3")]),
    ("'abc'", [("Str", 0, b"abc".hex())]),
    ('"a b"', [("Str", 0, b"a b".hex())]),
    ("`a\\nb`", [("Str", 0, b"a\nb".hex())]),
    ("`\\x41\\101`", [("Str", 0, b"AA".hex())]),
    ("`caf\\u00e9`", [("Str", 0, "café".encode().hex())]),
    ("''", [("Str", 0, "")]),
    # A backslash in front of anything it has no meaning for is dropped, and a
    # hexadecimal escape takes what digits there are, as in NASM.
    ("`a\\qb`", [("Str", 0, b"aqb".hex())]),
    ("`a\\x4`", [("Str", 0, b"a\x04".hex())]),
    ("`a\\xzz`", [("Str", 0, b"axzz".hex())]),
    ("`a\\u12`", [("Str", 0, b"a\x12".hex())]),
    ("`a\\U00110000`", [("Str", 0, "61f4908080")]),
    ("0b", [("Number", 0, "0b")]),
    ("rax", [("Reg", reg(GPR64, 0), "rax")]),
    ("R15D", [("Reg", reg(GPR32, 15), "R15D")]),
    ("spl", [("Reg", reg(GPR8, 4), "spl")]),
    ("ah", [("Reg", reg(GPR8HI, 4), "ah")]),
    ("xmm7", [("Reg", reg(XMM, 7), "xmm7")]),
    ("ymm15", [("Reg", reg(YMM, 15), "ymm15")]),
    # NASM has no register of this name: `[rel x]` is how to say it.
    ("rip", [("Ident", 0, "rip")]),
    ("fs", [("Reg", reg(SEG, 4), "fs")]),
    ("%define", [("PpName", 0, "define")]),
    ("%1", [("Param", 1, "%1")]),
    ("%{10}", [("Param", 10, "%{10}")]),
    ("%0", [("Param", 0, "%0")]),
    ("%00", [("ParamLabel", 0, "%00")]),
    ("%{2:-1}", [("ParamRange", (2 + 0xFFFFF) << 32 | (-1 + 0xFFFFF), "%{2:-1}")]),
    ("%+1", [("CondPos", 1, "%+1")]),
    ("%-2", [("CondNeg", 2, "%-2")]),
    ("%%lab", [("MacroLocal", 0, "lab")]),
    ("%$ctx", [("CtxRef", 0, "ctx")]),
    ("%$$ctx", [("CtxParentRef", 1, "ctx")]),
    ("%$$$ctx", [("CtxParentRef", 2, "ctx")]),
    ("%$", [("CtxRef", 0, "")]),
    ("%{a}", [("PpName", 0, "a")]),
    ("a %+ b", [("Ident", 0, "a"), ("Paste", 0, "%+"), ("Ident", 0, "b")]),
    ("%[", [("SpliceOpen", 0, "%[")]),
    ("{x}", [("LBrace", 0, "{"), ("Ident", 0, "x"), ("RBrace", 0, "}")]),
    ("a,b:c", [("Ident", 0, "a"), ("Comma", 0, ","), ("Ident", 0, "b"),
               ("Colon", 0, ":"), ("Ident", 0, "c")]),
    ("[x]", [("LBracket", 0, "["), ("Ident", 0, "x"), ("RBracket", 0, "]")]),
    ("(x)", [("LParen", 0, "("), ("Ident", 0, "x"), ("RParen", 0, ")")]),
    ("a+b-c*d/e", [("Ident", 0, "a"), ("Plus", 0, "+"), ("Ident", 0, "b"),
                   ("Minus", 0, "-"), ("Ident", 0, "c"), ("Star", 0, "*"),
                   ("Ident", 0, "d"), ("Slash", 0, "/"), ("Ident", 0, "e")]),
    ("a//b", [("Ident", 0, "a"), ("DblSlash", 0, "//"), ("Ident", 0, "b")]),
    ("a % b", [("Ident", 0, "a"), ("Mod", 0, "%"), ("Ident", 0, "b")]),
    ("a%b", [("Ident", 0, "a"), ("PpName", 0, "b")]),
    ("a %% b", [("Ident", 0, "a"), ("DblMod", 0, "%%"), ("Ident", 0, "b")]),
    ("a%%b", [("Ident", 0, "a"), ("MacroLocal", 0, "b")]),
    ("$-$$", [("Dollar", 0, "$"), ("Minus", 0, "-"), ("DblDollar", 0, "$$")]),
    ("a=b", [("Ident", 0, "a"), ("Assign", 0, "="), ("Ident", 0, "b")]),
    ("a==b", [("Ident", 0, "a"), ("EqCmp", 0, "=="), ("Ident", 0, "b")]),
    ("a!=b", [("Ident", 0, "a"), ("NeCmp", 0, "!="), ("Ident", 0, "b")]),
    ("a<>b", [("Ident", 0, "a"), ("NeCmp", 0, "<>"), ("Ident", 0, "b")]),
    ("a<b<=c>d>=e", [("Ident", 0, "a"), ("Lt", 0, "<"), ("Ident", 0, "b"),
                     ("Le", 0, "<="), ("Ident", 0, "c"), ("Gt", 0, ">"),
                     ("Ident", 0, "d"), ("Ge", 0, ">="), ("Ident", 0, "e")]),
    ("a<=>b", [("Ident", 0, "a"), ("Cmp3", 0, "<=>"), ("Ident", 0, "b")]),
    ("a&b|c^d", [("Ident", 0, "a"), ("Amp", 0, "&"), ("Ident", 0, "b"),
                 ("Pipe", 0, "|"), ("Ident", 0, "c"), ("Caret", 0, "^"), ("Ident", 0, "d")]),
    ("a&&b||c^^d", [("Ident", 0, "a"), ("DAmp", 0, "&&"), ("Ident", 0, "b"),
                    ("DPipe", 0, "||"), ("Ident", 0, "c"), ("DCaret", 0, "^^"), ("Ident", 0, "d")]),
    ("~a !b", [("Tilde", 0, "~"), ("Ident", 0, "a"), ("Bang", 0, "!"), ("Ident", 0, "b")]),
    ("a<<b>>c<<<d>>>e", [("Ident", 0, "a"), ("Shl", 0, "<<"), ("Ident", 0, "b"),
                         ("ShrL", 0, ">>"), ("Ident", 0, "c"), ("RotL", 0, "<<<"),
                         ("Ident", 0, "d"), ("ShrA", 0, ">>>"), ("Ident", 0, "e")]),
    ("a?b:c", [("Ident", 0, "a?b"), ("Colon", 0, ":"), ("Ident", 0, "c")]),
    ("a ? b : c", [("Ident", 0, "a"), ("Question", 0, "?"), ("Ident", 0, "b"),
                   ("Colon", 0, ":"), ("Ident", 0, "c")]),
    ("mov rax, [rbp+8] ; done",
     [("Ident", 0, "mov"), ("Reg", reg(GPR64, 0), "rax"), ("Comma", 0, ","),
      ("LBracket", 0, "["), ("Reg", reg(GPR64, 5), "rbp"), ("Plus", 0, "+"),
      ("Number", 8, "8"), ("RBracket", 0, "]")]),
]

# (source bytes, the code that must appear on the error stream)
BAD = [
    # numbers too big, in each base: a warning (LEX-006)
    (b"18446744073709551616", "NPKASM-LEX-006"),
    (b"99999999999999999999999999", "NPKASM-LEX-006"),
    (b"0x10000000000000000", "NPKASM-LEX-006"),
    (b"0h10000000000000000", "NPKASM-LEX-006"),
    (b"10000000000000000h", "NPKASM-LEX-006"),
    (b"$10000000000000000", "NPKASM-LEX-006"),
    (b"0b1" + b"0" * 64, "NPKASM-LEX-006"),
    (b"0o2" + b"0" * 21, "NPKASM-LEX-006"),
    # numbers that aren't (LEX-003)
    (b"0b2", "NPKASM-LEX-003"),
    (b"0b102", "NPKASM-LEX-003"),
    (b"0o8", "NPKASM-LEX-003"),
    (b"0o189", "NPKASM-LEX-003"),
    (b"12z", "NPKASM-LEX-003"),
    (b"1hh", "NPKASM-LEX-003"),
    (b"12bb", "NPKASM-LEX-003"),
    (b"0xg", "NPKASM-LEX-003"),
    (b"0x1g", "NPKASM-LEX-003"),
    # strings that don't end (LEX-002)
    (b"'unterminated", "NPKASM-LEX-002"),
    (b'"unterminated', "NPKASM-LEX-002"),
    (b"`unterminated", "NPKASM-LEX-002"),
    (b"'a", "NPKASM-LEX-002"),
    (b"`a\\", "NPKASM-LEX-002"),
    # a NUL ends its line, whatever it stands in (LEX-004)
    (b"a\x00b", "NPKASM-LEX-004"),
    (b"\x00", "NPKASM-LEX-004"),
    (b"mov rax, \x00", "NPKASM-LEX-004"),
    (b"a \x00 b", "NPKASM-LEX-004"),
    (b"; a \x00 b", "NPKASM-LEX-004"),
    # characters that start no token (LEX-001)
    (b"a \\ b", "NPKASM-LEX-001"),
    (b"#", "NPKASM-LEX-001"),
    (b"a # b", "NPKASM-LEX-001"),
    (b"\x01", "NPKASM-LEX-001"),
    (b"\x02abc", "NPKASM-LEX-001"),
    (b"\x1f", "NPKASM-LEX-001"),
    (b"%-", "NPKASM-LEX-001"),
    (b"%-x", "NPKASM-LEX-001"),
    # one that the line's end closes, and an empty one
    (b"%{", "NPKASM-MAC-027"),
    (b"%{1", "NPKASM-MAC-027"),
    (b"%{1:2", "NPKASM-MAC-027"),
    (b"%[a", "NPKASM-MAC-028"),
    (b"%{}", "NPKASM-MAC-029"),
    (b"%{1:}", "NPKASM-LEX-001"),
    (b"%{:2}", "NPKASM-LEX-001"),
    (b"\x7f", "NPKASM-LEX-001"),
]


WARNINGS = {"NPKASM-LEX-004", "NPKASM-LEX-006", "NPKASM-MAC-027", "NPKASM-MAC-028", "NPKASM-MAC-029"}


def main():
    exe = ROOT / "build" / "lexcheck"
    r = subprocess.run(["scripts/build.sh", str(LEXCHECK_SRC.relative_to(ROOT))],
                       capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        print("AT-04 FAIL: lexcheck doesn't build\n" + r.stdout + r.stderr)
        return 1
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for n, (src, want) in enumerate(GOOD):
            f = td / f"g{n}.asm"
            f.write_text(src + "\n", encoding="utf-8")
            r = subprocess.run([str(exe), str(f)], capture_output=True, text=True)
            got = []
            for line in r.stdout.splitlines():
                parts = line.split(" ", 2)
                got.append((parts[0], int(parts[1]), parts[2] if len(parts) > 2 else ""))
            want_full = list(want) + [("NL", 0, "")]
            if got != want_full or r.returncode != 0:
                print(f"AT-04 FAIL: {src!r}\n  want {want_full}\n  got  {got}\n  stderr: {r.stderr.strip()}")
                return 1
        for n, (src, code) in enumerate(BAD):
            f = td / f"b{n}.asm"
            f.write_bytes(src + b"\n")
            r = subprocess.run([str(exe), str(f)], capture_output=True, text=True)
            if code not in r.stderr or (r.returncode == 0) != (code in WARNINGS):
                print(f"AT-04 FAIL: {src!r} should give {code}, stderr was {r.stderr.strip()!r}")
                return 1
    print(f"AT-04 pass: {len(GOOD)} token-table rows lex as stated; {len(BAD)} wrong tokens give their codes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
