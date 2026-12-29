"""The instruction forms NASM's manual documents, as Python objects.

Reads appendix F of the NASM 3.01 manual (HTML) and yields one Form per line
of it: mnemonic, operand classes and flags, in the manual's order, with the
`cc` families written out. The order matters: NASM takes the first form that
fits what's written.
"""
import html, re

CC = {}
for number, names in enumerate("o;no;b c nae;ae nb nc;e z;ne nz;be na;a nbe;s;ns;p pe;np po;l nge;ge nl;le ng;g nle".split(";")):
    for name in names.split():
        CC[name] = number
# The conditional compares of APX have no parity; t and f take their places.
SCC = {k: v for k, v in CC.items() if v not in (10, 11)} | {"t": 10, "f": 11}

SKIP = {"DB", "DW", "DD", "DQ", "DT", "DO", "DY", "DZ", "RESB", "RESW", "RESD", "RESQ", "REST", "RESO", "RESY", "RESZ",
        "INCBIN", "EQU"}


class Form:
    def __init__(self, name, operands, flags, cc=None):
        self.name, self.ops, self.flags, self.cc = name.lower(), operands, flags, cc
        # Another name for a form that leaves the flags alone: shl eax, ebx, ecx is shlx.
        self.nf_needed = "NF_R" in flags

    def __repr__(self):
        return f"{self.name} {','.join(self.ops)} [{','.join(sorted(self.flags))}]"


def read_forms(path):
    text = html.unescape(re.sub(r"<[^>]+>", "", open(path, encoding="utf-8").read()))
    forms, inside = [], False
    for line in text.splitlines():
        if re.match(r"F\.\d+\.\d+\.?\s", line):
            inside = True
            continue
        words = line.split()
        if not inside or not words or not re.fullmatch(r"[A-Z][A-Za-z0-9_]*", words[0]) or words[0] in SKIP:
            continue
        if not line[0].isupper() or len(words) > 3 or len(words) < 2:
            continue
        # Operands are in small letters and flags in capitals; either can be left out.
        operands = words[1].split(",") if len(words) == 3 or re.match(r"[a-z]", words[1]) else []
        flags = set(words[-1].split(",")) if words[-1][0].isupper() or words[-1][0].isdigit() else set()
        name = words[0]
        if "scc" in name:
            family = [(name.replace("scc", c), v) for c, v in SCC.items()]
        elif "cc" in name:
            family = [(name.replace("cc", c), v) for c, v in CC.items()]
        else:
            family = [(name, None)]
        forms += [Form(n, operands, flags, v) for n, v in family]
    return forms


if __name__ == "__main__":
    import collections, sys
    forms = read_forms(sys.argv[1])
    print(len(forms), "forms of", len({f.name for f in forms}), "instructions")
