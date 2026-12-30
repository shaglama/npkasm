#!/usr/bin/env python3
"""AT-21 (doc 04 section 2.2): npkasm against NASM on generated source.

    diff_nasm.py [--quick] [--seed N] [--lines N] [--programs N] [-k WORD] [-v]

Lines: every row of the instruction table, in each mode it exists in, with
random operands of the kinds the row takes: registers from every corner of
their files, addresses of every shape, immediates at every limit, size words
right, wrong and missing, `strict`, prefixes and {decorations}. One line in
six gets an operand that doesn't belong there. Many lines go into one source
at fixed distances, so each is judged alone: both tools take it and make the
same bytes and relocations, or both refuse it.

Programs: whole sources of labels, branches, data, alignment, `times`,
sections and macros, where one length depends on the next.

What's meant to differ is in EXCUSED, with the reason, and counted.
"""
import argparse, collections, concurrent.futures, os, random, re, struct, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests/nasm"))
from compare import read_object, difference

NPKASM = os.environ.get("NPKASM", str(ROOT / "build/npkasm"))
NASM = os.environ.get("NASM", "nasm")
SPEC = (ROOT / "src/contracts/encoder_spec.npk").read_text()
STRIDE = 48     # bytes from one line's start to the next
PER_FILE = 400
CPU, LEVEL = "default", "-Ox"     # --cpu and -O change them


def constants(prefix):
    return {m[1]: int(m[2]) for m in re.finditer(rf"pub fixed int64:{prefix}_(\w+)\s*=\s*(\d+)i64;", SPEC)}


ROW, OP, MARK, FORM, FORM2 = map(constants, ("ROW", "OP", "MARK", "FORM", "FORM2"))
OP_NAME = {v: k for k, v in OP.items()}
Form = collections.namedtuple("Form", "name modes ops marks bcst flags star more")


def load_rows():
    forms = []
    for m in re.finditer(r'^    "(\S+) (.*)",?$', (ROOT / "src/encode/insn_table.npk").read_text(), re.M):
        cells = [ord(c) - ROW["BASE"] for c in m[2].replace("\\\\", "\\")]
        for at in range(0, len(cells), ROW["LEN"]):
            r = cells[at:at + ROW["LEN"]]
            ops = [OP_NAME[x] for x in r[ROW["OPS"]:ROW["OPS"] + r[ROW["NOPS"]]]]
            forms.append(Form(m[1], r[ROW["MODES"]], ops, r[ROW["MARKS"]], r[ROW["BCST"]], r[ROW["FLAGS"]], r[ROW["STAR"]], r[ROW["MORE"]]))
    return forms


LOW = "ax cx dx bx sp bp si di".split()
WORD = {1: "byte", 2: "word", 4: "dword", 8: "qword", 10: "tword", 16: "oword", 32: "yword", 64: "zword"}
FIXED = {"FIX_" + n.upper(): n for n in "al ax eax rax cl cx ecx rcx dx edx bx xmm0 st0 es cs ss ds fs gs".split()}
MEMORY = {"MEM": 0, "MEM8": 1, "MEM16": 2, "MEM32": 4, "MEM64": 8, "MEM80": 10, "MEM128": 16, "MEM256": 32, "MEM512": 64,
          "RM8": 1, "RM16": 2, "RM32": 4, "RM64": 8, "RMSEL": 2, "MMRM": 8, "MMRM64": 8, "XMMRM": 0, "XMMRM8": 1, "XMMRM16": 2, "XMMRM32": 4,
          "XMMRM64": 8, "XMMRM128": 16, "YMMRM": 32, "ZMMRM": 64, "KRM8": 1, "KRM16": 2, "KRM32": 4, "KRM64": 8,
          "FARMEM16": 2, "FARMEM32": 4, "FARMEM64": 8}
IMMEDIATE = {"IMM8": 1, "IMM16": 2, "IMM32": 4, "IMM64": 8, "SBYTE16": 2, "SBYTE32": 4, "SBYTE64": 8, "SDWORD64": 8, "UDWORD64": 8,
             "IMM": 0, "NEAR16": 2, "NEAR32": 4, "NEAR64": 8}
EDGES = [0, 1, 2, 5, 0x7f, 0x80, 0x81, 0xff, 0x100, 0x7fff, 0x8000, 0xff7f, 0xff80, 0xffff, 0x10000, 0x7fffffff, 0x80000000,
         0xffffff7f, 0xffffff80, 0xffffffff, 0x100000000, 0x7fffffffffffffff, 0xffffffff80000000, 0xffffffffffffff80,
         -1, -128, -129, -0x8000, -0x8001, -0x80000000, -0x80000001]


class Writer:
    """Makes up one line at a time for a mode."""

    def __init__(self, seed, bits):
        self.r, self.bits = random.Random(seed), bits

    def one_in(self, n):
        return self.r.randrange(n) == 0

    def gpr(self, size, plain=False):
        """A register of `size` bytes; now and then one only APX has."""
        high = self.bits == 64 and not plain
        n = self.r.randrange(8) if not high or self.one_in(2) else self.r.randrange(8, 16) if not self.one_in(8) else self.r.randrange(16, 32)
        if size == 1:
            if n < 8:
                return self.r.choice(["al", "cl", "dl", "bl"] + (["ah", "ch", "dh", "bh"] if not high or self.one_in(3) else ["spl", "bpl", "sil", "dil"]))
            return f"r{n}b"
        if n < 8:
            return {2: "", 4: "e", 8: "r"}[size] + LOW[n]
        return f"r{n}" + {2: "w", 4: "d", 8: ""}[size]

    def vector(self, kind):
        return f"{kind}{self.r.choice([self.r.randrange(8), self.r.randrange(32 if self.bits == 64 else 8)])}"

    def register(self, op):
        r = self.r
        if op in FIXED:
            return FIXED[op]
        m = re.fullmatch(r"(?:REG|RM)(8|16|32|64)(NA)?", op)
        if m:
            return self.gpr(int(m[1]) // 8, plain=self.bits != 64 and m[1] == "64")
        if op == "RMSEL":
            return self.gpr(r.choice([2, 4, 8] if self.bits == 64 else [2, 4]))
        for kind, names in (("XMM", "xmm"), ("YMM", "ymm"), ("ZMM", "zmm")):
            if op.startswith(kind) and "MEM" not in op:
                return self.vector(names)
        if op in ("MM", "MMRM", "MMRM64"):
            return f"mm{r.randrange(8)}"
        if op == "K" or op.startswith("KRM"):
            return f"k{r.randrange(8)}"
        if op in ("ST", "STTO"):
            return ("to " if op == "STTO" else "") + f"st{r.randrange(8)}"
        return {"BND": f"bnd{r.randrange(4)}", "TMM": f"tmm{r.randrange(8)}", "SREG": r.choice("es cs ss ds fs gs".split()),
                "CREG": f"cr{r.choice([0, 2, 3, 4, 8])}", "DREG": f"dr{r.choice([0, 1, 2, 3, 6, 7])}", "TREG": f"tr{r.choice([3, 6, 7])}"}.get(op)

    def displacement(self):
        r = self.r
        if self.one_in(6):
            return r.choice(["cell", "ext", "here", "$", "cell+4", "ext-1", "end-start", "$-here"])
        return str(r.choice([0, 1, 4, 8, 16, 32, 64, 127, 128, 512, 4096, -1, -8, -128, -129, 0x1234, 0x7ffffff0]))

    def address(self, vector=""):
        r, bits = self.r, self.bits
        size = {16: 2, 32: 4, 64: 8}[bits]
        if self.one_in(8):
            size = {16: 4, 32: 2, 64: 4}[bits]
        parts, shape = [], r.randrange(10)
        if size == 2 and not vector:
            parts = r.choice([["bx"], ["bp"], ["si"], ["di"], ["bx", "si"], ["bx", "di"], ["bp", "si"], ["bp", "di"], []])
        else:
            size = max(size, 4)
            if shape:
                parts.append(self.gpr(size))
            if vector or shape in (4, 5, 6, 0):
                index = self.vector(vector) if vector else self.gpr(size)
                parts.append(index + r.choice(["", "*1", "*2", "*4", "*8"]))
        text = "+".join(parts)
        if not parts or not self.one_in(3):
            disp = self.displacement()
            text += disp if not text or disp[0] == "-" else "+" + disp
        words = ""
        if self.one_in(12):
            words = r.choice(["byte ", "word ", "dword ", "qword "]) if parts else r.choice(["dword ", "qword ", "word ", "byte "])
        elif not parts and self.one_in(2):
            words = r.choice(["rel ", "abs "])
        seg = r.choice(["fs:", "gs:", "es:", "ds:", "ss:", "cs:"]) if self.one_in(16) else ""
        return f"[{seg}{words}{text}]" if self.one_in(2) or not words else f"[{words}{seg}{text}]"

    def number(self):
        r = self.r
        if self.one_in(10):
            return r.choice(["cell", "ext", "here", "ext+4", "end-start", "$", "$-here", "ext-$"])
        n = r.choice(EDGES) if self.one_in(2) else r.randrange(-140, 300)
        return hex(n) if self.one_in(3) and n >= 0 else str(n)

    def operand(self, op, form, memory):
        r = self.r
        if op in MEMORY and (memory or self.register(op) is None) or op in ("XMEM", "YMEM", "ZMEM", "MOFFS"):
            if op == "MOFFS":
                return f"[{r.choice(['', '', 'qword ', 'dword ', 'abs '])}{self.displacement()}]"
            size = MEMORY.get(op, 0)
            if op[1:] == "MEM":
                return self.address({"X": "xmm", "Y": "ymm", "Z": "zmm"}[op[0]])
            text = self.address()
            if op.startswith("FARMEM"):
                return r.choice(["far ", "far " + WORD[size] + " "]) + text
            if form.bcst and self.one_in(3):
                return text + "{1to" + str(r.choice([2, 4, 8, 16, 32])) + "}"
            said = r.randrange(8)
            word = WORD.get(size, "") if said < 5 else "" if said < 7 else r.choice(list(WORD.values()))
            return (word + " " if word else "") + text
        if op in IMMEDIATE or op in ("UNITY", "SHORT", "LOOP"):
            text = r.choice(["here", "there", "$", "$+5", "ext"]) if op in ("SHORT", "LOOP", "NEAR16", "NEAR32", "NEAR64") else self.number()
            if op == "UNITY":
                text = "1"
            if self.one_in(6):
                text = r.choice(["byte", "word", "dword", "qword"]) + " " + text
            if self.one_in(10):
                text = "strict " + text
            if op in ("SHORT", "LOOP", "NEAR16", "NEAR32", "NEAR64") and self.one_in(6):
                text = r.choice(["short ", "near ", "strict near "]) + text
            return text
        if op in ("FAR16", "FAR32"):
            return r.choice(["", "word ", "dword "] if self.one_in(3) else [""]) + f"{r.randrange(65536)}:{r.randrange(65536)}"
        if op == "DFV":
            return "{dfv=" + ",".join(r.sample(["of", "sf", "zf", "cf"], r.randrange(5))) + "}"
        return self.register(op)

    def line(self, form):
        r = self.r
        memory = bool(r.randrange(2))
        ops = [self.operand(op, form, memory) for op in form.ops]
        if form.star and self.one_in(3):
            del ops[form.star - 1]
        if ops and self.one_in(6):
            k, other = r.randrange(len(ops)), r.choice([op for op in OP if op not in ("NONE",)])
            ops[k] = self.operand(other, form, bool(r.randrange(2)))
        if ops and form.marks & MARK["MASK"] and self.one_in(3):
            ops[0] += "{k%d}" % r.randrange(8) + ("{z}" if self.one_in(3) else "")
        elif ops and self.one_in(60):
            ops[0] += r.choice(["{k1}", "{z}", "{k2}{z}"])
        if not memory and form.marks & (MARK["ROUND"] | MARK["SAE"]) and self.one_in(3):
            ops.append(r.choice(["{sae}", "{rn-sae}", "{rd-sae}", "{ru-sae}", "{rz-sae}"]))
        prefix = ""
        if self.one_in(16):
            prefix = r.choice(["lock ", "rep ", "repne ", "a16 ", "a32 ", "o16 ", "o32 ", "o64 ", "fs ", "cs ", "bnd ", "{vex} ", "{evex} ", "{nf} ", "{zu} ",
                               "xacquire ", "xrelease "])
        elif form.flags & FORM["NF"] and not self.one_in(8) or form.more & FORM2["CAN_NF"] and self.one_in(6):
            prefix = "{nf} "
        if form.name.startswith("set") and self.one_in(3) or form.name == "imul" and self.one_in(6):
            prefix += "{zu} "
        return f"{prefix}{form.name} {', '.join(ops)}".rstrip()


# --- what's meant to differ --------------------------------------------------

# Each pattern is looked for in "BITS KIND LINE", and in what the two said, on
# a line each. Every one of these is in docs/NASM.md, which says more.
BRANCH = r"(?:j\w+|call|loop\w*|xbegin|jmpe)"
HALF = r"v\w*sh(?:2\w+)?|vmovw|vmovddup|vcomisbf16|vcvtt?ph2u?(?:qq|dq)|vcvtts[ds]2u?sis|vsm4\w+|" + \
    "|".join(sorted({f.name for f in load_rows() if f.bcst == 1}))
EXCUSED = [
    (r"bytes .*\brolx? ", "NASM rotates one place too far when it turns a rotation left into rorx"),
    (r"^(?:16|32) refuses .*\b(?:r[a-ds][xip]|r[bs]p)\b", "NASM forgets that 64-bit registers need 64-bit code"),
    (r"^(?:16|32) refuses .*\bv(?:cvtu?si2s\w|pinsrq|pextrq) ", "elsewhere than in 64-bit code the processor would use half the quadword"),
    (rf"(?:bytes|refuses) .*\b{BRANCH} (?:\w+ )*(?:-?(?:0x)?[0-9a-f]+|end-start)(?:, \w+)?\n", "NASM writes no relocation for a branch to a number"),
    (rf"bytes .*\b(?:{HALF}) .*\[", "NASM counts a one-byte displacement in the wrong steps"),
    (r"bytes .*\[[^]]*\bbyte [^]]*(?:cell|ext|here|\$)", "NASM drops the relocation of a one-byte displacement"),
    (r"refuses .*\bbyte (?:.*\n)+.*a one-byte displacement here counts in steps", "NASM cuts a one-byte displacement it can't write"),
    (r"refuses .*\b[abcd]h\b(?:.*\n)+.*NPKASM-ENC-00[46]", "NASM writes another register for ah, ch, dh or bh with a REX, VEX or EVEX prefix"),
    (rf"^(?:16|32) (?:refuses|bytes) .*\bt2rpntlvw", "AMX needs a SIB byte, which 16-bit addresses don't have"),
    (rf"refuses .*\bj\w+ .*\b[dq]?word (?:.*\n)+.*NPKASM-ENC-00[26]", "NASM jumps around a jmp of a size that the mode doesn't have"),
    (r"refuses .*\b(?:o32 .*j\w+|j\w+ .*\bdword) (?:.*\n)+.*NPKASM-ENC-007", "NASM jumps around a 32-bit jmp for processors that have neither"),
    (rf"bytes .*\bo(?:16|32) .*{BRANCH} ", "NASM writes a branch's size prefix without the distance that goes with it"),
    (r"accepts .*sae\}\n.*(?:not possible for 128-bit vectors|unsupported mode decorator|no instruction for this cpu level)", "NASM refuses rounding where Intel has it"),
    (r"(?:accepts|refuses) .*\bvcvtph2udq ", "NASM has a source of halves or quadwords wrong"),
    (r"(?:repne|64 refuses o16) j\w+ ", "NASM jumps around a jmp for a branch with repne, or with o16 in 64-bit code"),
    (r"\bvrcpph ", "NASM gives vrcpph a source that it doesn't have, which the processor refuses"),
    (r"bytes .*\bvcvtusi2ss .*sae\}", "NASM writes vcvtusi2sh for a rounded vcvtusi2ss"),
    (r"(?:bytes|breaks|refuses) .*\b(?:hint_)?nop (?:\w+ )*(?:cell|ext|here|\$)", "NASM leaves an instruction's opcode to the linker"),
    (r"refuses .*\bc(?:cmp|test)\w+ (?:\w+ )?-", "NASM writes another condition for negative flags"),
    (r"bytes .*\n.*\b90 90 \n", "NASM writes nothing at all for some registers of another size"),
    (r"\w+ f?wait\n", "NASM takes fwait for a prefix, and writes the others behind it"),
    (r"refuses .*(?:\{nf\} |\b)rolx? .*(?:.*\n)+.*a count to the left", "NASM can't turn a count around that it doesn't know, and writes the wrong one"),
    (r"refuses .*\bvcmp[ps]h \w+(?:\{k\d\})?, [^,]*, [^,]*\n", "NASM takes the mask's number for a source that was left out"),
    (r"refuses .*\bvcvtuqq2ph .*\{1to", "NASM has a source of halves or quadwords wrong"),
    (r"accepts .*\{1to\d+\}\n.*mismatch in the number of broadcasting", "NASM has a source of halves or quadwords wrong"),
    (r"accepts .*\bbnd(?:mk|ldx|stx) .*\*[48][+-](?:end-start|cell[+-]|ext[+-])", "NASM refuses a sum with a label in it behind a scaled register alone"),
    (r"\b(?:movdir64b|enqcmds?) ", "NASM has the address sizes of movdir64b and enqcmd wrong"),
    (r"accepts ptwrite (?:.*\n)+.*no instruction for this cpu level", "NASM looks no further than ptwrite's 32-bit form"),
    (r"bytes o32 crc32 r\w+, (?:byte|r\d+b|\w[lh]\b|\w+l\b)", "NASM drops the W of an o32 crc32 of a byte, but not of the others"),
    (r"bytes o16 rdpid r", "with -O0, NASM leaves the o16 out that it writes with -Ox"),
    (r"^(?:16|32) bytes .*\bvmovq .*\n[^\n]*62 f1 fd 08 6e", "NASM writes a vmovq that needs 64-bit code"),
    (r"\{nf\} mul \w+, ", "NASM makes a mulx of {nf} mul"),
    (r"warns .*\[[^]]*\bbyte [^]]*\].*\n.*\n.*\bnumber-overflow", "NASM doesn't say when a one-byte displacement is cut"),
    (r"^64 warns .*\[[^]]*[+-](?:0x[0-9a-f]{8,}|\d{10,})\].*\n.*\n.*\bnumber-overflow", "NASM doesn't say when a one-byte displacement is cut"),
]
# What only npkasm warns of: that NASM picks a size for memory by itself, and an odd opcode for nop.
OWN_WARNINGS = {"size-guessed", "hint-nop"}


def excuse(line, bits, kind, theirs="", ours=""):
    text = f"{bits} {kind} {line}\n{theirs}\n{ours}"
    return next((reason for pattern, reason in EXCUSED if re.search(pattern, text)), None)


# --- comparing lines -----------------------------------------------------------


def source_of(lines, bits, default):
    body = "".join(f"{line}\n times {STRIDE * (k + 1)}-($-start) db 0x90\n" for k, line in enumerate(lines))
    return (f"cpu {CPU}\nbits {bits}\ndefault {default}\nextern ext\nsection .data\ncell: dq 0\nsection .text\nstart:\n{body}end:\n")


HEAD_LINES = 8


def assemble(tool, lines, bits, default, folder, warnings=False):
    """({line: message}, object, {line: classes of its warnings}) with the lines a tool refuses taken out."""
    live, refused = list(lines), {}
    extra = ["--limit-errors=1000000"] if tool == NPKASM else []
    if not warnings:
        extra.append("-w-all")
    out = Path(folder) / ("n.o" if tool == NASM else "p.o")
    for _ in range(20):
        (Path(folder) / "t.asm").write_text(source_of(live, bits, default))
        r = subprocess.run([tool, "-f", "elf64", LEVEL, *extra, "-o", str(out), "t.asm"], cwd=folder, capture_output=True, text=True, errors="replace", timeout=60)
        if r.returncode == 0:
            said = collections.defaultdict(list)
            for m in re.finditer(r"^t\.asm:(\d+)(?::\d+)?: warning: .*-w\+([\w-]+)\]", r.stderr, re.M):
                if m[2] not in OWN_WARNINGS:
                    said[(int(m[1]) - HEAD_LINES - 1) // 2].append(m[2])
            return refused, read_object(out.read_bytes()), {k: sorted(v) for k, v in said.items()}
        bad = {}
        for m in re.finditer(r"^t\.asm:(\d+)(?::\d+)?: (?:error|panic|fatal): (.*)", r.stderr, re.M):
            k = int(m[1]) - HEAD_LINES - 1
            if k % 2 == 0:
                bad.setdefault(k // 2, m[2])
        bad = {k: v for k, v in bad.items() if live[k] != "nop"}
        if r.returncode != 1 or not bad:
            raise RuntimeError(f"{tool} ended with {r.returncode}:\n{r.stderr[:1500]}")
        for k, message in bad.items():
            refused[k] = message
            live[k] = "nop"
    raise RuntimeError(f"{tool} keeps finding new errors")


def judge(job):
    """What's different, as (line, bits, kind, NASM's, npkasm's)."""
    lines, bits, default = job
    found = []
    with tempfile.TemporaryDirectory() as folder:
        try:
            no_nasm, *_ = assemble(NASM, lines, bits, default, folder)
            no_ours, *_ = assemble(NPKASM, lines, bits, default, folder)
            for k in sorted(set(no_nasm) ^ set(no_ours)):
                found.append((lines[k], bits, "accepts" if k in no_nasm else "refuses", no_nasm.get(k, "(fine)"), no_ours.get(k, "(fine)")))
            both = ["nop" if k in no_nasm or k in no_ours else line for k, line in enumerate(lines)]
            more, (a, ra, _), said = assemble(NASM, both, bits, default, folder, True)
            more2, (b, rb, _), said2 = assemble(NPKASM, both, bits, default, folder, True)
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            if len(lines) > 1:
                half = len(lines) // 2
                return judge((lines[:half], bits, default)) + judge((lines[half:], bits, default))
            return [(lines[0], bits, "breaks", str(e), "")]
    assert not more and not more2, (more, more2)
    a, b = bytes.fromhex(a[".text"][0]), bytes.fromhex(b[".text"][0])
    ra, rb = ra.get(".text", []), rb.get(".text", [])

    def parts(data, relocs):
        by_line = collections.defaultdict(list)
        for r in relocs:
            by_line[r[0] // STRIDE].append((r[0] % STRIDE, *r[1:]))
        return lambda k: (data[k * STRIDE:(k + 1) * STRIDE], by_line[k])

    def shown(part):
        text = part[0].hex(" ")
        while text.endswith(" 90 90"):
            text = text[:-3]
        return f"{text} {part[1] or ''}"

    pa, pb = parts(a, ra), parts(b, rb)
    for k, line in enumerate(both):
        if pa(k) != pb(k):
            found.append((line, bits, "bytes", shown(pa(k)), shown(pb(k))))
        elif said.get(k) != said2.get(k):
            found.append((line, bits, "warns", " ".join(said.get(k, ["nothing"])), " ".join(said2.get(k, ["nothing"]))))
    return found


# --- programs ------------------------------------------------------------------


def program(seed):
    r = random.Random(seed)
    bits = r.choice([64, 64, 32, 16])
    fmt = r.choice(["elf64", "elf64", "bin"])
    reg = {64: "rax", 32: "eax", 16: "ax"}[bits]
    base = {64: "r12", 32: "ebp", 16: "bx"}[bits]
    count = r.randrange(6, 30)
    # NASM writes garbage for a loop to a section that's too far away.
    loops = r.randrange(2)
    lines = [f"bits {bits}"]
    if fmt == "bin" and r.randrange(2):
        lines.append(f"org {r.choice([0x7c00, 0x100, 0])}")
    if fmt == "elf64":
        lines.append("extern ext")
    if r.randrange(4) == 0:
        lines.append("%use smartalign")
    if r.randrange(3) == 0:
        lines.append(f"%macro pad 1\n%%a: times %1 nop\n jmp %%a\n%endmacro")
        pads = True
    else:
        pads = False
    label = lambda: f"l{r.randrange(count)}"
    # What an equ comes to depends on whether its names, and it, stand above or below.
    equs = {}
    # NASM makes strange things of a distance between two sections that's an equ.
    if loops:
        for k in range(r.randrange(1, 6)):
            old = f"e{r.randrange(k)}" if k else "3"
            equs.setdefault(r.randrange(count), []).append(f"e{k} equ " + r.choice([
                f"{label()}-{label()}", f"{label()}-{label()}", f"{label()}-{label()}+{r.randrange(-140, 140)}", f"{r.randrange(-140, 140)}+{label()}-{label()}",
                f"{r.randrange(-140, 400)}", f"$-{label()}", f"{old}+{r.randrange(9)}", f"({label()}-{label()})*2", f"{label()}-{label()}+{old}"]))
    known = sum(map(len, equs.values()))
    labels = label
    label = lambda: f"e{r.randrange(known)}+l0" if known and r.randrange(12) == 0 else labels()
    jumps = ["jmp", "call", "jz", "jnz", "ja", "jl"]
    for i in range(count):
        lines.append(f"l{i}:")
        lines += equs.get(i, [])
        if known and r.randrange(3) == 0:
            e = f"e{r.randrange(known)}"
            above = any(x.startswith(e + " ") for x in lines)
            lines.append(" " + r.choice([
                f"add {reg}, {e}", f"mov {reg}, [{base}+{e}]", f"mov {reg}, [{base}+{e}+{r.randrange(-9, 9)}]", f"push {e}", f"imul {reg}, {reg}, {e}",
                f"mov {reg}, {e}", f"dd {e}", f"add word [{base}+{e}], {e}", f"times {e}-{e}+3 nop", f"jmp $+{e}"] + above * [
                f"%if {e} > 5\n nop\n%endif", f"shl {reg}, {e} & 31", f"times {e} & 7 nop", f"%assign n {e}\n db n & 127"]))
        for _ in range(r.randrange(1, 4)):
            k = r.randrange(23)
            lines.append(" " + (
                f"{r.choice(jumps)} {label()}" if k < 5 else
                f"times {r.choice([1, 3, 60, 100, 126, 127, 128, 129])} nop" if k == 5 else
                f"times {r.randrange(1, 60)} {r.choice(jumps)} {label()}" if k == 6 else
                f"db {r.randrange(256)}, 'text', {r.randrange(256)}" if k == 7 else
                f"dd {label()}-{label()}" if k == 8 else
                f"align {r.choice([2, 4, 8, 16, 32])}" if k == 9 else
                f"add {reg}, {label()}-{label()}" if k == 10 else
                f"mov {reg}, {label()}" if k == 11 else
                f"mov {reg}, [{'rel ' if bits == 64 else ''}{label()}]" if k == 12 else
                f"times ({label()}-l0) & 15 db 0x55" if k == 13 and i > 0 else
                f"section {r.choice(['.text', '.data', '.other'])}" if k == 14 and not loops else
                f"pad {r.randrange(140)}" if k == 15 and pads else
                f"%if ($-$$) & {r.choice([1, 2, 4])}\n nop\n%endif" if k == 16 else
                f"mov {reg}, [{base}+{label()}-{label()}]" if k == 17 else
                f"add word [{base}+{label()}-{label()}], {label()}-{label()}" if k == 18 else
                f"{r.choice(['push', f'imul {reg}, {reg},'])} {label()}-{label()}" if k == 19 else
                f"mov {reg}, [{base}+{label()}-{label()}+{r.randrange(-140, 140)}]" if k == 20 else
                f"{r.choice(['push', f'cmp {reg},', f'imul {reg}, {reg},', f'and dword [{base}],' if bits > 16 else 'push'])} {label()}" if k == 21 else
                f"j{r.choice(['mp', 'z'])} $+{label()}-{label()}" if k == 22 and r.randrange(4) == 0 else
                f"loop {label()}" if i % 5 == 0 and loops else "ret"))
    return "\n".join(lines) + "\n", fmt


def judge_program(seed):
    source, fmt = program(seed)
    try:
        found, warned = difference(source, fmt, [LEVEL])
        found = found or warned
        # Some have no layout that agrees with itself. NASM gives up on them; npkasm keeps a branch long.
        return seed, None if found and found.startswith("nasm ended with 1") and "unable to find valid values" in found else found
    except Exception as e:  # a tool's own crash is a finding, not the end of the run
        return seed, f"{type(e).__name__}: {e}"


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--quick", action="store_true", help="a tenth of everything")
    a.add_argument("--seed", type=int, default=20261229)
    a.add_argument("--lines", type=int, default=120000, help="how many lines at least; each row of each mode comes first")
    a.add_argument("--programs", type=int, default=3000)
    a.add_argument("-k", default="", help="only instructions with this in their name")
    a.add_argument("-O", default="x", choices=("0", "1", "x"), help="with both tools' -O0, -O1 or -Ox")
    a.add_argument("--cpu", default="default", help="under this `cpu`; programs stay without")
    a.add_argument("-v", action="store_true", help="every difference, and the excused ones too")
    a.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) * 3 // 4))
    a = a.parse_args()
    global CPU, LEVEL
    CPU, LEVEL = a.cpu, f"-O{a.O}"
    if a.quick:
        a.lines, a.programs = a.lines // 10, a.programs // 10
    forms = [f for f in load_rows() if a.k in f.name]
    jobs = []
    total = 0
    for bits in (16,) if CPU in ("8086", "186", "286") else (32, 16) if CPU not in ("default", "x64") else (64, 32, 16):
        writer = Writer(f"{a.seed} {bits}", bits)
        here = [f for f in forms if f.modes & {16: 1, 32: 2, 64: 4}[bits]]
        want = max(len(here), a.lines // (2 if bits == 64 else 4)) if not a.quick else a.lines // (2 if bits == 64 else 4)
        lines = []
        while len(lines) < want and here:
            writer.r.shuffle(here)
            lines += [writer.line(f) for f in here[:want - len(lines)]]
        total += len(lines)
        jobs += [(lines[k:k + PER_FILE], bits, ("abs", "rel")[k // PER_FILE % 2]) for k in range(0, len(lines), PER_FILE)]
    excused, wrong = collections.Counter(), []
    with concurrent.futures.ThreadPoolExecutor(a.j) as pool:
        for found in pool.map(judge, jobs):
            for line, bits, kind, theirs, ours in found:
                reason = excuse(line, bits, kind, theirs, ours)
                if reason:
                    excused[reason] += 1
                if not reason or a.v:
                    wrong.append((reason, line, bits, kind, theirs, ours))
        seeds = range(a.seed, a.seed + (a.programs if not a.k else 0))
        bad_programs = [(s, d) for s, d in pool.map(judge_program, seeds) if d]
    shown = wrong if a.v else wrong[:40]
    for reason, line, bits, kind, theirs, ours in shown:
        print(f"{'excused' if reason else 'FAIL'}: {bits}-bit `{line}`: npkasm " + {"accepts": "accepts what NASM refuses", "refuses": "refuses what NASM accepts",
              "bytes": "makes other bytes", "warns": "gives other warnings", "breaks": "or NASM breaks"}[kind] + f"\n    nasm:   {theirs}\n    npkasm: {ours}")
    for seed, text in bad_programs[:5]:
        print(f"FAIL: program {seed}: {text}\n--- its source\n{program(seed)[0]}---")
    failed = sum(1 for w in wrong if not w[0])
    print(f"{'FAIL' if failed or bad_programs else 'AT-21 pass'}: {total} lines from {len(forms)} rows, {failed} wrong, {sum(excused.values())} excused; "
          f"{len(seeds)} programs, {len(bad_programs)} wrong (seed {a.seed})")
    return 1 if failed or bad_programs else 0


if __name__ == "__main__":
    sys.exit(main())
