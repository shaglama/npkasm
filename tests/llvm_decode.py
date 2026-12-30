#!/usr/bin/env python3
"""AT-21, second opinion: LLVM's disassembler reads back what npkasm wrote.

    tests/llvm_decode.py [--quick] [--seed N] [--lines N] [-k NAME] [-v]

The differential tests hold npkasm to NASM, and where NASM is wrong they
can't tell. Here random operands for every form in the instruction table go
through npkasm, LLVM decodes the bytes, and the registers, the address, its
size and broadcast, and the immediates must be the ones that were written.
"""
import argparse, collections, concurrent.futures, functools, os, random, re, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diff_nasm import NPKASM, STRIDE, Writer, assemble, load_rows, MEMORY

LLVM = "llvm-mc-20"
WANTED = re.compile(r"^(64bit$|adx|aes|amx|avx|bmi|ccmp|cf$|cldem|clf|clwb|clzero|cmov|cmpccx|crc|cx|egpr|enqcmd|f16c|fma|fs|fx|gfni|hreset|"
                    r"invpcid|kl|lwp|lzcnt|mmx|mov|mwaitx|ndd|nf|pclmul|pconfig|pku|popcnt|ppx|prefetchi|prfchw|ptwrite|push2|raoint|rd|rtm|"
                    r"sahf|serialize|sgx|sha|shstk|sm|sse|tbm|tsx|uintr|usermsr|vaes|vpcl|waitpkg|wbnoinvd|widekl|x87|xop|xsave|zu)")
SIZES = {"byte": 1, "word": 2, "dword": 4, "qword": 8, "tbyte": 10, "tword": 10, "xmmword": 16, "oword": 16, "ymmword": 32, "yword": 32,
         "zmmword": 64, "zword": 64, "fword": 6}
REGISTER = re.compile(r"^(?:[re]?(?:ax|bx|cx|dx|si|di|sp|bp)|[abcd][lh]|(?:si|di|sp|bp)l|r\d+[bwd]?|[xyz]mm\d+|k\d|mm\d|st(?:\(?\d\)?)?|tmm\d|"
                      r"bnd\d|[cdt]r\d+|[cdefgs]s)$")


class PlainWriter(Writer):
    """Lines without symbols, so that everything written is in the bytes, and with the form's own sizes."""

    def operand(self, op, form, memory):
        if op.startswith(("NEAR", "SHORT", "LOOP")):
            op = "IMM8"
        text = super().operand(op, form, memory)
        if op not in MEMORY or not op.startswith("FARMEM"):
            text = text.replace("far ", "")
        size = {1: "byte", 2: "word", 4: "dword", 8: "qword", 10: "tword", 16: "oword", 32: "yword", 64: "zword"}.get(MEMORY.get(op))
        m = re.match(r"^(far )?(?:\w+ )?(\[.*)$", text)
        if m:
            inside = re.sub(r"\b(byte|word|dword|qword) ", "", m[2])
            text = (m[1] or "") + (size + " " if size and "{1to" not in inside else "") + inside
        return text

    def line(self, form):
        return re.sub(r"^(lock|rep|repne|a16|a32|o16|o32|o64|fs|cs|bnd|xacquire|xrelease) ", "", super().line(form))

    def displacement(self):
        return str(self.r.choice([0, 1, 4, 8, 16, 32, 64, 127, 128, 256, 512, 1024, 4096, -1, -2, -4, -8, -16, -64, -128, -129, 0x1234]))

    def number(self):
        return str(self.r.choice([1, 2, 3, 5, 7, 0x11, 0x7f, -1, -2, -128]))


def split(text):
    """The operands of a line, at the commas outside of brackets."""
    out, depth, at = [], 0, 0
    for i, c in enumerate(text):
        depth += c in "[{(" and 1 or c in "]})" and -1 or 0
        if c == "," and depth == 0:
            out.append(text[at:i].strip())
            at = i + 1
    return out + [text[at:].strip()] if text.strip() else []


def address(text):
    """(segment, {register: times}, displacement) of what's between the brackets."""
    seg = ""
    m = re.match(r"^(?:rel |abs |byte |word |dword |qword |nosplit )*([c-gs]s):", text)
    if m:
        seg, text = m[1], text.replace(m[1] + ":", "")
    text = re.sub(r"\b(rel|abs|byte|word|dword|qword|nosplit) ", "", text).replace(" ", "")
    regs, disp = collections.Counter(), 0
    for sign, term in re.findall(r"([+-]?)([^+-]+)", text):
        factors = term.split("*")
        names = [f for f in factors if not re.match(r"^(0x)?[0-9a-f]+$", f) or re.match(r"^[a-f]+$", f)]
        number = 1
        for f in factors:
            if f not in names:
                number *= int(f, 0)
        if names:
            regs[names[0]] += number
        else:
            disp += -number if sign == "-" else number
    return seg, {k: v for k, v in regs.items() if v and k not in ("rip", "eiz", "riz")}, disp


NUMBER = re.compile(r"^-?(0x[0-9a-f]+|\d+)$")
HINTS = re.compile(r"\{(evex|vex|vex2|vex3|rex2|rex|nf|zu|load|store|disp8|disp32)\}")
PREFIXES = re.compile(r"^\s*((lock|rep|repe|repne|data16|data32|addr32|addr16|a16|a32|o16|o32|o64|[c-gs]s|bnd|xacquire|xrelease|"
                      r"notrack|rex64)\s+)+")


# Where LLVM has another name for the same thing, or there's nothing to compare.
UNLIKE = re.compile(r"^(t2rpntlvw\w+|v4fn?madds[sd]|v4fn?maddps|hreset|jmp|call|vmclear|hint_nop\d*|nop|ud[012]?[ab]?|udb|int01|jmpe|xbts|ibts|umov|bndcn|bndcl|bndcu|bndmov|psubsiw|paddsiw|pmachriw|pmagw|pmulhriw|pmulhrwc|"
                    r"pmv\w+|pmvgezb|paveb|pdistib|rsdc|svdc|rsldt|svldt|rsts|svts|cmpxchg486|loadall\w*|pfrcpv|pfrsqrtv|rdshr|wrshr|smint\w*|"
                    r"monitorx?|mwaitx?|umwait|tpause|clzero|invlpga|skinit|vmrun|vmload|vmsave|xchg|movsx[bwd]?|movzx[bwd]?|cmpsd|movsd)$")
# What LLVM calls the destination of a conversion to half the width.
HALVED = re.compile(r"^vcvt(?:t?ph2\w+|\w+2ph\w*|\w+2bf8s?|\w+2hf8s?|pd2\w+|qq2\w+|uqq2\w+)$")


def read_line(text_in):
    """What a line says: its name, registers, address with its size, {decorations} and numbers."""
    text = HINTS.sub(" ", text_in.lower().split("#")[0].replace("\t", " ")).strip()
    name, _, rest = PREFIXES.sub("", text).strip().partition(" ")
    line = dict(name=name, text=text, regs=set(), mem=None, size=0, marks=set(), numbers=[])
    if re.search(r"\{zu\}", text_in, re.I) and re.match(r"set|imul", name) or re.match(r"(?:set|imul)zu", name):
        line["marks"].add("zu")
    flags = re.search(r"\{dfv=([a-z,]*)\}", rest)
    if flags:
        line["marks"].add("dfv=" + ",".join(sorted(filter(None, flags[1].split(",")))))
        rest = rest.replace(flags[0], "").strip().strip(",")
    for op in split(rest):
        line["marks"] |= set(re.findall(r"\{(k\d|z|sae|r[nduz]-sae|1to\d+)\}", op))
        op = re.sub(r"\{[^}]*\}", "", op).strip()
        op = re.sub(r"\b(short|near|far|strict|to)\b\s*", "", op).strip()
        m = re.match(r"^(?:(\w+) )?(?:ptr )?(?:([c-gs]s):)?\s*\[(.*)\]$", op)
        if m:
            seg, regs, disp = address(m[3])
            line["mem"], line["size"] = (m[2] or seg, tuple(sorted(regs.items())), disp), SIZES.get(m[1] or "", 0)
            continue
        op = re.sub(r"^(byte|word|dword|qword|tword|[xyz]mmword) (ptr )?", "", op)
        if REGISTER.match(op):
            line["regs"].add("st0" if op == "st" else re.sub(r"[()]", "", op))
        elif NUMBER.match(op):
            line["numbers"].append(int(op, 0))
        elif op:
            line["regs"].add(op)
    if name.startswith("imul") and not line["numbers"]:
        line["marks"].discard("zu")         # these clear the register by themselves
    return line


MARK = "mov eax, 1588444911"      # stands between the pieces of code


@functools.cache
def features(bits):
    listed = subprocess.run([LLVM, "-triple=x86_64", "-mattr=help"], input="", capture_output=True, text=True).stderr
    names = [m[1] for m in re.finditer(r"^  (\S+) +- ", listed, re.M) if WANTED.match(m[1])]
    return ",".join("+" + n for n in dict.fromkeys(names) if n != "64bit" or bits == 64)


def disassemble(chunks, bits):
    """LLVM's text for each piece of code, or None where it knows no such instruction."""
    triple = {64: "x86_64", 32: "i386", 16: "i386-unknown-linux-code16"}[bits]
    mark = "[" + ("0x66 " if bits == 16 else "") + "0xb8 0xef 0xbe 0xad 0x5e]\n"
    source = "".join("[" + " ".join(f"0x{b:02x}" for b in c) + "]\n" + mark for c in chunks)
    r = subprocess.run([LLVM, f"-triple={triple}", "--disassemble", "--output-asm-variant=1", f"-mattr={features(bits)}"],
                       input=source, capture_output=True, text=True, timeout=100)
    bad = {(int(m[1]) - 1) // 2 for m in re.finditer(r"^<stdin>:(\d+):", r.stderr, re.M)}
    answers = [[]]
    for line in r.stdout.splitlines():
        line = line.strip().replace("\t", " ")
        if line == MARK:
            answers.append([])
        elif line and line != "wait" and not line.startswith("."):
            answers[-1].append(line)
    assert len(answers) == len(chunks) + 1, (len(answers), len(chunks))
    return [None if k in bad or not a else " ; ".join(a) for k, a in enumerate(answers[:-1])]


def judge(job):
    """(line, bytes, what LLVM says, what differs) for each line LLVM reads otherwise."""
    lines, bits = job
    found, unknown = [], []
    with tempfile.TemporaryDirectory() as folder:
        refused, *_ = assemble(NPKASM, lines, bits, "abs", folder)
        kept = [l for k, l in enumerate(lines) if k not in refused]
        if not kept:
            return found, unknown, 0
        _, (sections, _, _), _ = assemble(NPKASM, kept, bits, "abs", folder)
    code = bytes.fromhex(sections[".text"][0])
    chunks = []
    for k in range(len(kept)):
        piece = code[k * STRIDE:(k + 1) * STRIDE]
        end = STRIDE
        while end and piece[end - 1] == 0x90:
            end -= 1
        # nops mark the end; one more than one instruction would show below
        chunks.append(piece[:end] or b"\x90")
    answers = disassemble(chunks, bits)
    for k, line in enumerate(kept):
        said = answers[k]
        if said is None:
            unknown.append((line, bits, chunks[k].hex(" ")))
            continue
        why = differs(read_line(line), read_line(said), bits)
        if why:
            found.append((line, bits, chunks[k].hex(" "), said.strip().replace("\t", " "), why))
    return found, unknown, len(kept)


LOW = "ax cx dx bx sp bp si di".split()
HIGH = {"ah": "high 4", "ch": "high 5", "dh": "high 6", "bh": "high 7"}


def number(reg):
    """A general register by its number alone: LLVM writes cl where the source may say cx."""
    if reg in HIGH:
        return HIGH[reg]
    m = re.fullmatch(r"r(\d+)[bwd]?", reg)
    if m:
        return "general " + m[1]
    core = reg[:-1] + "x" if re.fullmatch(r"[a-d]l", reg) else reg[:-1] if re.fullmatch(r"(si|di|sp|bp)l", reg) else reg.lstrip("re") if len(reg) == 3 else reg
    return f"general {LOW.index(core)}" if core in LOW else reg


# The names whose forms read memory of more than one size. Only there does a
# size word choose; elsewhere NASM lets it say anything, and in vcmpss,
# whose size its manual has wrong, `qword` as well.
FORM_SIZES = collections.defaultdict(set)
CHOOSES = set()


def llvm_errs(ours, theirs, bits):
    """What LLVM 20's disassembler gets wrong, by Intel's manual."""
    # The W of these is ignored nowhere, yet outside 64-bit code it reads them as if it weren't there.
    if bits == 32 and re.match(r"v(shuf[fi]|perm|expand|compress|p?broadcast)", ours["name"]) and "dword" in theirs["text"]:
        return True
    # AMD's way to cr8 outside 64-bit code is `mov cr0` with a lock prefix.
    if bits != 64 and "cr8" in ours["regs"] and "lock" in theirs["text"]:
        return True
    return ours["name"] == "movq" and any(re.fullmatch(r"r(1[6-9]|2\d|3[01])", r) for r in ours["regs"])     # 66 REX2 0F 7E


def differs(ours, theirs, bits):
    if UNLIKE.match(ours["name"]) or llvm_errs(ours, theirs, bits):
        return None
    a, b = ours["mem"], theirs["mem"]
    if a and not b:
        return "no address"
    if a:
        mask = (1 << (bits if bits != 64 else 64)) - 1
        if a[1] != b[1]:
            return "the address's registers"
        if (a[2] - b[2]) & mask & 0xffff:
            return "the displacement"
        if a[0] and b[0] and a[0] != b[0]:
            return "the segment"
        # movd's xmm forms take any size word, and are always for four bytes.
        free = ours["name"] == "movd" and any(r.startswith("xmm") for r in ours["regs"])
        if ours["name"] in CHOOSES and not free and ours["size"] and theirs["size"] and ours["size"] != theirs["size"]:
            return "the address's size"
    name = (lambda r: re.sub(r"^[xyz]mm", "mm", number(r))) if HALVED.match(ours["name"]) else number
    if ours["name"].startswith("vp2intersect"):
        name = lambda r: f"k{int(r[1]) & ~1}" if REGISTER.match(r) and r[0] == "k" else r      # a pair, named by either
    missing = set(map(name, ours["regs"])) - set(map(name, theirs["regs"])) - {"st0"}
    if missing:
        return "registers " + " ".join(sorted(missing))
    if not ours["marks"] <= theirs["marks"]:
        return "decorations " + " ".join(sorted(ours["marks"] - theirs["marks"]))
    if ours["name"] in ("rol", "rolx") and theirs["name"] == "rorx":
        return None if (ours["numbers"][0] + theirs["numbers"][0]) % 32 == 0 else "the count"
    if any(m.startswith("dfv=") for m in theirs["marks"]) and not any(m.startswith("dfv=") for m in ours["marks"]):
        ours["numbers"] = ours["numbers"][1:]       # the flags, written as a number
    for n in ours["numbers"]:
        if theirs["numbers"] and not any((n - m) & 0xff == 0 for m in theirs["numbers"]):
            return f"the number {n}"
    return None


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--quick", action="store_true", help="a tenth of the lines")
    a.add_argument("--seed", type=int, default=20261229)
    a.add_argument("--lines", type=int, default=60000)
    a.add_argument("-k", default="", help="only instructions with this in their name")
    a.add_argument("-v", action="store_true", help="the lines LLVM can't read, too")
    a.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) * 3 // 4))
    a = a.parse_args()
    if a.quick:
        a.lines //= 10
    for f in load_rows():
        FORM_SIZES[f.name] |= {m[0] for m in (re.search(r"\d+$", op) for op in f.ops if "M" in op and op[:3] != "IMM") if m}
    CHOOSES.update(name for name, sizes in FORM_SIZES.items() if len(sizes) > 1 and not re.match(r"vcmp\w*ss$", name))
    branch = {"SHORT", "LOOP", "NEAR16", "NEAR32", "NEAR64"}
    forms = [f for f in load_rows() if a.k in f.name and not branch & set(f.ops)]
    jobs = []
    for bits, share in ((64, 1.5), (32, 3)):
        writer = PlainWriter(f"{a.seed} {bits} llvm", bits)
        here = [f for f in forms if f.modes & {16: 1, 32: 2, 64: 4}[bits]]
        lines = []
        want = int(a.lines / share)
        while len(lines) < want and here:
            writer.r.shuffle(here)
            lines += [writer.line(f) for f in here[:want - len(lines)]]
        jobs += [(lines[k:k + 400], bits) for k in range(0, len(lines), 400)]
    wrong, unknown, total = [], [], 0
    with concurrent.futures.ThreadPoolExecutor(a.j) as pool:
        for found, strange, count in pool.map(judge, jobs):
            wrong += found
            unknown += strange
            total += count
    for line, bits, data, said, why in wrong if a.v else wrong[:40]:
        print(f"FAIL: {bits}-bit `{line}`: LLVM sees other things: {why}\n    {data}\n    {said}")
    if a.v:
        for line, bits, data in unknown:
            print(f"unknown: {bits}-bit `{line}`  {data}")
    print(f"{'FAIL' if wrong else 'pass'}: LLVM read {total - len(unknown)} of {total} lines, {len(wrong)} wrong (seed {a.seed})")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
