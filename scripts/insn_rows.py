"""Works out how NASM encodes each documented form, from the bytes it makes.

Every form is assembled twice in each mode, with other registers and other
immediates the second time. The bits that change say where each operand went;
the rest is the instruction itself. Nothing here comes from NASM's source.
"""
import collections, re
from insn_forms import read_forms
from nasm_probe import assemble_all

GPR = {8: "al cl dl bl ah ch dh bh".split(), 16: "ax cx dx bx sp bp si di".split()}
GPR[32] = ["e" + r for r in GPR[16]]
GPR[64] = ["r" + r for r in GPR[16]]
GPR8X = "al cl dl bl spl bpl sil dil".split()
FIXED = {"reg_al": "al", "reg_ax": "ax", "reg_eax": "eax", "reg_rax": "rax", "reg_cl": "cl", "reg_cx": "cx", "reg_ecx": "ecx",
         "reg_rcx": "rcx", "reg_dx": "dx", "reg_edx": "edx", "reg_bx": "bx", "xmm0": "xmm0", "fpu0": "st0",
         "reg_es": "es", "reg_cs": "cs", "reg_ss": "ss", "reg_ds": "ds", "reg_fs": "fs", "reg_gs": "gs"}
SIZE_WORD = {8: "byte", 16: "word", 32: "dword", 64: "qword", 80: "tword", 128: "oword", 256: "yword", 512: "zword"}
BASE = {16: "bx", 32: "ebx", 64: "rbx"}
IMMS = {"imm8": (0x51, 0x52), "imm16": (0x5151, 0x5152), "imm32": (0x51515151, 0x51515152),
        "imm64": (0x5151515151515151, 0x5151515151515152), "sbyteword16": (5, 6), "sbytedword32": (5, 6),
        "sbytedword64": (5, 6), "sdword64": (-0x51515152, -0x51515151), "udword64": (0x51515151, 0x51515152),
        "imm": (0x11, 0x12), "unity": (1, 1), "imm_known8": (0x11, 0x12), "spec4": (1, 2)}
IMM_BYTES = {"imm8": 1, "imm16": 2, "imm32": 4, "imm64": 8}


def base_token(token):
    return token.rstrip("*?").split("|")[0].rstrip("*?")


def decorators(token):
    return token.rstrip("*?").split("|")[1:]


class Probe:
    """One rendering of a form: its text and what each operand was."""

    def __init__(self, form, bits, second, memory, size="own", disp="", prefix="", base=None):
        self.absolute = form.name == "jmpabs"      # its target is an address, not a distance
        self.base = base or BASE[bits]
        self.regs, self.imms, self.ok = {}, {}, True
        self.memory_at = None
        parts, used = [], 0
        for i, token in enumerate(form.ops):
            what, marks = base_token(token), decorators(token)
            text = self.operand(what, marks, i, bits, second, memory, size, disp, len(form.ops))
            if text is None:
                self.ok = False
                return
            parts.append(text)
        self.text = f"{prefix}{form.name} {', '.join(parts)}"

    def index(self, i, second, pool):
        return pool[(i + (1 if second else 0)) % len(pool)]

    def operand(self, what, marks, i, bits, second, memory, size, disp, count):
        near = "short " if "short" in marks else "far " if "far" in marks else "near " if "near" in marks else ""
        to = "to " if "to" in marks else ""
        m = re.fullmatch(r"(xmm|ymm|zmm|mmx|k|bnd|tmm|fpu)reg", what) or re.fullmatch(r"(k)reg\d+", what)
        if m:
            index = self.index(i, second, [1, 2, 3] if m[1] == "bnd" else [1, 2, 3, 4, 5, 6])
            if "rs4" in marks:
                index = 8 if second else 4
            if "rs2" in marks:
                index = 4 if second else 2
            self.regs[i] = index
            name = {"mmx": "mm", "fpu": "st"}.get(m[1], m[1]) + str(index)
            return to + name + ("+3" if "rs4" in marks else "+1" if "rs2" in marks else "")
        if what in FIXED:
            return FIXED[what]
        m = re.fullmatch(r"reg(8|16|32|64)(na)?", what)
        if m:
            return self.gpr(i, int(m[1]), bits, second)
        if what == "reg_sreg":
            self.regs[i] = 1 if second else 3
            return {3: "ds", 1: "cs"}[self.regs[i]]
        m = re.fullmatch(r"reg_([cdt])reg", what)
        if m:
            self.regs[i] = {"c": (2, 3), "d": (1, 2), "t": (6, 7)}[m[1]][second]
            return m[1] + "r" + str(self.regs[i])
        m = re.fullmatch(r"(xmm|ymm|zmm|mmx|k)?rm(\d*)", what)
        if m or what == "rm_sel":
            width = 16 if what == "rm_sel" else int(m[2] or 0) or {"mmx": 64, "xmm": 128}.get(m[1], 0)
            if memory:
                return near + self.mem(i, width, bits, size, disp)
            if what == "rm_sel":
                return self.gpr(i, 16, bits, second)
            if m[1]:
                self.regs[i] = self.index(i, second, [1, 2, 3, 4, 5, 6])
                return {"mmx": "mm"}.get(m[1], m[1]) + str(self.regs[i])
            return near + self.gpr(i, width, bits, second)
        m = re.fullmatch(r"mem(\d*)", what)
        if m:
            return near + self.mem(i, int(m[1] or 0), bits, size, disp)
        if what == "mem_offs":
            self.memory_at = i
            wide = {16: "0x5152", 32: "0x51515152", 64: "qword 0x5151515151515152"}[bits]
            return f"[{wide}]"
        m = re.fullmatch(r"([xyz])mem(\d+)", what)
        if m:
            if bits == 16:
                return None
            self.memory_at = i
            self.vsib = 2 if second else 1
            return f"[{self.base}+{m[1]}mm{5 if second else 6}{disp}]"
        if re.fullmatch(r"(imm|sbyte|sdword|udword)\w*(:\w+)?", what) or what in ("unity", "spec4"):
            if ":" in what:
                a, b = what.split(":")
                self.imms[i] = (IMMS[a][second], IMMS[b][second])
                return near + f"{self.imms[i][0]:#x}:{self.imms[i][1]:#x}"
            value = IMMS[what][second]
            self.imms[i] = value
            if what == "spec4":
                return "{dfv=" + ("cf" if second else "zf") + "}"
            if near and "far" not in marks and not self.absolute:
                value = (0x11 if not second else 0x12) if "short" in marks else (0x5111 if not second else 0x5112)
                return near + f"$+{value:#x}"
            return near + (hex(value) if value >= 0 else "-" + hex(-value))
        return None

    def gpr(self, i, width, bits, second):
        if width == 64 and bits != 64:
            self.ok = False
            return "?"
        if width == 8:
            index = self.index(i, second, [3, 2] if bits != 64 else [3, 2, 6, 7])
            self.regs[i] = index
            return (GPR8X if bits == 64 else GPR[8])[index]
        index = self.index(i, second, [3, 6, 7, 5])
        self.regs[i] = index
        return GPR[width][index]

    def mem(self, i, width, bits, size, disp):
        self.memory_at = i
        word = SIZE_WORD.get(width, "") + " " if width and size == "own" else "" if size in ("own", "none") else size + " "
        return f"{word}[{self.base}{disp}]"


def parse(data, bits, probe):
    """The parts of one encoding: prefixes, opcode and the fields after it."""
    i, legacy = 0, []
    while data[i] in (0x66, 0x67, 0xF2, 0xF3, 0xF0, 0x9B) and i + 1 < len(data):
        legacy.append(data[i])
        i += 1
    f = dict(legacy=legacy, enc="legacy", pp=0, map=0, w=0, l=0, r=0, x=0, b=0, vvvv=None, evex_b=0, aaa=0, z=0, nf=0)
    b = data[i]
    vex_like = b in (0xC4, 0xC5, 0x62) and i + 1 < len(data) and (bits == 64 or data[i + 1] >= 0xC0)
    if vex_like and b == 0xC5:
        p = data[i + 1]
        f.update(enc="vex", r=~p >> 7 & 1, vvvv=~p >> 3 & 15, l=p >> 2 & 1, pp=p & 3, map=1)
        i += 2
    elif (vex_like and b == 0xC4) or (b == 0x8F and i + 2 < len(data) and data[i + 1] & 31 >= 8):
        p, q = data[i + 1], data[i + 2]
        f.update(enc="vex" if b == 0xC4 else "xop", r=~p >> 7 & 1, x=~p >> 6 & 1, b=~p >> 5 & 1, map=p & 31, w=q >> 7,
                 vvvv=~q >> 3 & 15, l=q >> 2 & 1, pp=q & 3)
        i += 3
    elif vex_like and b == 0x62:
        p, q, t = data[i + 1:i + 4]
        f.update(enc="evex", r=(~p >> 7 & 1) | (~p >> 4 & 1) << 1, x=~p >> 6 & 1, b=(~p >> 5 & 1) | (p >> 3 & 1) << 1, map=p & 7,
                 w=q >> 7, vvvv=(~q >> 3 & 15) | (~t >> 3 & 1) << 4, pp=q & 3, u=q >> 2 & 1, z=t >> 7, l=t >> 5 & 3,
                 evex_b=t >> 4 & 1, aaa=t & 7, last=t & (0x1F if p & 7 == 4 else 0) ^ (8 if p & 7 == 4 else 0))
        i += 4
    else:
        if bits == 64 and b & 0xF0 == 0x40:
            f.update(w=b >> 3 & 1, r=b >> 2 & 1, x=b >> 1 & 1, b=b & 1, rex=1)
            i += 1
        elif bits == 64 and b == 0xD5:
            p = data[i + 1]
            f.update(enc="rex2", w=p >> 3 & 1, r=(p >> 2 & 1) | (p >> 6 & 1) << 1, b=(p & 1) | (p >> 4 & 1) << 1, map=p >> 7)
            i += 2
        if data[i] == 0x0F and f["enc"] == "legacy" and i + 1 < len(data):
            f["map"] = 1
            i += 1
            if data[i] in (0x38, 0x3A) and i + 1 < len(data):
                f["map"] = 2 if data[i] == 0x38 else 3
                i += 1
    f["opcode"] = data[i]
    f["at"] = i + 1
    f["rest"] = data[i + 1:]
    return f


class Strange(Exception):
    pass


def fields(f, memory, bits):
    """Where a register can stand in a parsed encoding, by name."""
    out = {}
    if f["modrm"] is not None:
        m = f["modrm"]
        out["reg"] = (m >> 3 & 7) | f["r"] << 3
        if m >> 6 == 3:
            out["rm"] = (m & 7) | f["b"] << 3
    else:
        out["low3"] = (f["opcode"] & 7) | f["b"] << 3
    if f["vvvv"] is not None:
        out["vvvv"] = f["vvvv"]
    if f["tail"]:
        out["is4"] = f["tail"][0] >> 4
    return out


def derive(form, bits, memory, first, second, a, b):
    """One row from two probes of a form and the bytes NASM made of them."""
    p, q = parse(a, bits, first), parse(b, bits, second)
    if any(p[k] != q[k] for k in ("legacy", "enc", "pp", "map", "w", "l", "evex_b", "nf")) or len(p["rest"]) != len(q["rest"]):
        raise Strange("the two probes took different forms")
    # nop 0x1F, eax, [rbx] names its own opcode.
    code_at = 0 if form.ops[:1] == ["imm"] and len(form.ops) == 3 and p["opcode"] == first.imms[0] else None
    if code_at == 0:
        p["opcode"] = q["opcode"] = 0
    # The immediates: from the first byte that changed with each.
    width_of = {}
    tail_a, tail_b = p["rest"], q["rest"]
    slots, rest = [], []
    end = len(tail_a)
    for i in reversed(range(len(form.ops))):
        if i not in first.imms or base_token(form.ops[i]) in ("unity", "spec4") or i == code_at:
            continue
        pair = isinstance(first.imms[i], tuple)
        for part in ((0, 1) if pair else (0,)):
            at = end
            while at > 0 and tail_a[at - 1] == tail_b[at - 1]:
                at -= 1
            if at == 0:
                raise Strange("no byte carries the immediate")
            at -= 1
            if pair:
                want = first.imms[i][part]
                size = 2 if tail_a[at:at + 2] == want.to_bytes(4, "little")[:2] and end - at <= 2 else 4
            # enter's second immediate is a 0 when it isn't written.
            width = IMM_BYTES.get(base_token(form.ops[i])) if form.name.startswith("enter") else 0
            if width and end - at > width:
                rest.append(tail_a[at + width:end])
                end = at + width
            slots.append((i, part, at, end - at))
            end = at
    slots.reverse()
    body_a, body_b = tail_a[:end], tail_b[:end]
    has_reg = bool(first.regs) or first.memory_at is not None
    p["modrm"] = q["modrm"] = None
    p["sib"] = None
    p["fixed"] = None
    offs = first.memory_at is not None and base_token(form.ops[first.memory_at]) == "mem_offs"
    if offs:
        if len(body_a) not in (2, 4, 8):
            raise Strange("a direct offset of an odd size")
        body_a = body_b = b""
    if body_a and has_reg and not (len(first.regs) == 0 and first.memory_at is None):
        p["modrm"], q["modrm"] = body_a[0], body_b[0]
        body_a, body_b = body_a[1:], body_b[1:]
        if first.memory_at is not None and p["modrm"] & 7 == 4 and bits != 16:
            p["sib"] = body_a[0]
            body_a, body_b = body_a[1:], body_b[1:]
        elif first.memory_at is not None and p["modrm"] >> 6 == 3:
            raise Strange("memory went nowhere")
    elif body_a:
        p["fixed"] = body_a[0]
        body_a, body_b = body_a[1:], body_b[1:]
    if len(body_a) > 1:
        raise Strange("bytes left over: " + body_a.hex())
    p["tail"], q["tail"] = body_a, body_b
    fa, fb = fields(p, memory, bits), fields(q, memory, bits)
    routes, taken = [], set()
    for i, token in enumerate(form.ops):
        if i in first.regs:
            fits = [k for k in fa if k not in taken and fa[k] == first.regs[i] and fb.get(k) == second.regs[i]]
            if not fits:
                raise Strange(f"operand {i} ({token}) went nowhere")
            taken.add(fits[0])
            routes.append(fits[0])
        elif i == first.memory_at:
            routes.append("moffs" if offs else "rm")
        elif base_token(token) == "spec4":
            routes.append("dfv")
        elif i in first.imms:
            routes.append("code" if i == code_at else "imm" if base_token(token) != "unity" else "fixed")
        else:
            routes.append("fixed")
    # A star'd second source that shares the first's field, and tails.
    digit = None
    if p["modrm"] is not None and "reg" not in taken:
        digit = p["modrm"] >> 3 & 7
    if p["modrm"] is not None and first.memory_at is None and "rm" not in taken and p["modrm"] & 0xC7 != 0xC0:
        raise Strange("a register form with no r/m operand")
    tail = None
    if rest:
        if p["tail"] or len(rest) > 1 or len(rest[0]) > 1:
            raise Strange("bytes behind the immediates")
        tail = rest[0][0]
    if p["tail"] and "is4" not in taken:
        tail = p["tail"][0]
        if q["tail"][0] != tail:
            raise Strange("an unexplained last byte")
    low3 = "low3" in taken
    spare_vvvv = p["vvvv"] not in (None, 0) and "vvvv" not in taken and "dfv" not in routes
    if spare_vvvv:
        raise Strange("vvvv holds something nobody gave it")
    return dict(enc=p["enc"], pp=p["pp"], legacy=tuple(p["legacy"]), map=p["map"], opcode=p["opcode"] & (0xF8 if low3 else 0xFF),
                w=p["w"], l=p["l"], modrm="none" if p["modrm"] is None else "r" if digit is None else digit, fixed=p["fixed"],
                tail=tail, routes=tuple(routes), slots=tuple((i, part, size) for i, part, _, size in slots), vsib=p["sib"] is not None,
                last=p.get("last", 0), at=p["at"])


EVEX_ONLY = re.compile(r"AVX512|AVX10|^EVEX$|^APX$")


def forced(form):
    """The prefixes to try, best first, that make NASM take this very form."""
    marks = {m for token in form.ops for m in decorators(token)}
    if form.nf_needed:
        return ["{nf} "]
    if "LATEVEX" in form.flags:
        return ["{vex} ", ""]
    if marks & {"mask", "z", "b16", "b32", "b64", "er", "sae"} or form.flags & {"EVEX", "APX"} or \
            any(EVEX_ONLY.search(f) for f in form.flags) and re.search(r"[xyz]mm", ",".join(form.ops)):
        return ["{evex} ", ""]
    return [""]


def observe(forms, probe=Probe, shapes=(0, 1), prefixes=forced, **options):
    """{(form number, bits, memory): row}, the plain bytes, and the odd ones out.

    `prefixes` says what to write in front of a form, best first; none leaves it out."""
    rows, odd = {}, []
    for bits in (16, 32, 64):
        jobs = []
        for n, form in enumerate(forms):
            if "NOLONG" in form.flags and bits == 64 or "LONG" in form.flags and bits != 64:
                continue
            for memory in shapes:
                bases = [None] + ([{16: "ebx", 32: "bx", 64: "ebx"}[bits]] if form.name in ("movdir64b", "enqcmd", "enqcmds") else [])
                for prefix in prefixes(form):
                    for base in bases:
                        a, b = (probe(form, bits, second, memory, base=base, prefix=prefix, **options) for second in (0, 1))
                        if a.ok and b.ok and not (memory and a.memory_at is None):
                            jobs.append((n, memory, prefix, a, b))
        good, bad = assemble_all([x.text for job in jobs for x in job[3:]], bits)
        for k, (n, memory, prefix, a, b) in enumerate(jobs):
            if 2 * k not in good or 2 * k + 1 not in good or (n, bits, memory) in rows:
                continue
            try:
                row = derive(forms[n], bits, memory, a, b, good[2 * k], good[2 * k + 1])
                row["prefix"] = prefix.strip()
                row["bytes"] = good[2 * k]
                row["text"] = a.text
                rows[n, bits, memory] = row
            except Strange as e:
                odd.append((n, bits, memory, str(e), a.text, good[2 * k].hex(" "), good[2 * k + 1].hex(" ")))
    return rows, odd


if __name__ == "__main__":
    import sys
    forms = read_forms(sys.argv[1])
    rows, odd = observe(forms)
    print(len(rows), "rows,", len(odd), "odd;", len({n for n, _, _ in rows}), "of", len(forms), "forms")
    why = collections.Counter(re.sub(r"\d+ \(.*|:.*", "", o[3]) for o in odd)
    print(why)
    seen = collections.Counter()
    for o in odd:
        form = forms[o[0]]
        key = (form.name, o[3])
        seen[o[3]] += 1
        if seen[o[3]] <= 12:
            print(o[1], o[4], "|", ",".join(form.ops), "|", o[3], "|", o[5], "|", o[6])
