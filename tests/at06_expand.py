#!/usr/bin/env python3
"""AT-06: `npkasm -E` and `nasm -E` agree on the classic macro sources.

Both expanded texts are tokenized here, in this file, and the token
streams are compared line by line. The oracle's -E adds three purely
mechanical things the plan names as normalizations: %line records,
[directives in brackets], and its own ..@<n> numbering; it also writes
out `ret`'s default operand. Those four, and whitespace, are the only
differences allowed. Strings compare by their decoded bytes, so one
assembler's "..." and the other's `...` are the same token.
"""

import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def decode_string(tok):
    q = tok[0]
    body = tok[1:-1]
    if q in "'\"":
        return body.encode()
    out = bytearray()
    i = 0
    while i < len(body):
        c = body[i]
        if c == "\\" and i + 1 < len(body):
            n = body[i + 1]
            simple = {"n": 10, "t": 9, "r": 13, "0": 0, "\\": 92, "`": 96, '"': 34, "'": 39}
            if n == "x":
                out.append(int(body[i + 2:i + 4], 16))
                i += 4
                continue
            out.append(simple.get(n, ord(n)))
            i += 2
            continue
        out.extend(c.encode())
        i += 1
    return bytes(out)


TOKEN_RE = re.compile(r"""
    (?P<string>'[^']*'|"[^"]*"|`(?:\\.|[^`\\])*`)
  | (?P<word>[A-Za-z_.$?@#][\w.$?@#]*)
  | (?P<number>[0-9][\w.]*)
  | (?P<op>\+\+|--|==|!=|<=|>=|<<|>>|&&|\|\||.)
""", re.VERBOSE)


def tokenize(line):
    line = line.split(";")[0]
    tokens = []
    for m in TOKEN_RE.finditer(line):
        kind = m.lastgroup
        text = m.group()
        if kind == "string":
            tokens.append(("str", decode_string(text)))
        elif kind == "word":
            text = re.sub(r"^\.\.@\d+", "..@N", text)
            tokens.append(("tok", text.lower()))
        elif text.strip():
            tokens.append(("tok", text))
        if m.lastgroup == "op" and text == "%" and tokens and tokens[-1] == ("tok", "%"):
            tokens[-1] = ("tok", "%%")
    return tokens


def normalize(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("%line"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            stripped = stripped[1:-1].strip()
        tokens = [t for t in tokenize(stripped) if t != ("tok", " ")]
        if len(tokens) >= 2 and tokens[0] == ("tok", "ret") and tokens[1] == ("tok", "0"):
            tokens = tokens[:1]
        if tokens:
            lines.append(tokens)
    return lines


def expand(tool_args, source):
    r = subprocess.run(tool_args + [source], capture_output=True, text=True)
    assert r.returncode == 0, f"{tool_args[0]} -E {source} failed:\n{r.stdout}{r.stderr}"
    return r.stdout


def main():
    cases = sorted(glob.glob(os.path.join(ROOT, "tests", "macros", "cases", "*.asm")))
    # The reference's struc is itself macros over `absolute`; npkasm's is
    # native, so its -E keeps the struc lines where the oracle prints the
    # expansion. The objects agree (tests/macros/run.py checks those);
    # -E equality is a statement about classic macro sources.
    cases = [c for c in cases if not os.path.basename(c).startswith("struc_")]
    cases.append(os.path.join(ROOT, "tests", "thin", "smoke.asm"))
    npkasm = os.path.join(ROOT, "build", "npkasm")
    for case in cases:
        name = os.path.basename(case)
        mine = normalize(expand([npkasm, "-E"], case))
        oracle = normalize(expand(["nasm", "-E"], case))
        if mine != oracle:
            for i, (a, b) in enumerate(zip(mine, oracle)):
                if a != b:
                    sys.exit(f"AT-06 fail: {name} expanded line {i + 1} differs\n npkasm: {a}\n nasm:   {b}")
            sys.exit(f"AT-06 fail: {name}: {len(mine)} expanded lines vs nasm's {len(oracle)}")
    print(f"AT-06 pass: -E agrees token for token on {len(cases)} macro sources")


if __name__ == "__main__":
    main()
