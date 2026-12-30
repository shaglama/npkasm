#!/usr/bin/env python3
"""Writes src/encode/insn_table.npk, the instruction table.

    gen_table.py MANUAL.html [--check]

MANUAL.html is appendix F of the NASM 3.01 manual, which lists every form of
every instruction: https://www.nasm.us/xdoc/3.01/html/nasmaf.html . Each form
is assembled with NASM 3.01, and its encoding worked out from the bytes
(insn_rows.py). So the table rests on NASM's public documentation and on what
the program does, never on its source.

A row is ROW characters long, one for each field, and a field's value is the
character's code less 35. encoder_spec.npk names the fields and their values.
With --check the table isn't written, only compared.
"""
import collections, copy, pathlib, re, subprocess, sys
from insn_forms import read_forms
from insn_rows import FIXED, Probe, base_token, decorators, forced, observe
from nasm_probe import assemble_all, warned

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "src/encode/insn_table.npk"
BASE = 35
CPUS = ["8086", "186", "286", "386", "486", "586", "686", "katmai", "willamette", "prescott", "ia64", "x64", "nehalem",
        "westmere", "sandybridge", "default"]


def constants(prefix):
    """The OP_, AT_, IMM_ ... numbers encoder_spec.npk gives its names."""
    text = (ROOT / "src/contracts/encoder_spec.npk").read_text()
    return {m[1]: int(m[2]) for m in re.finditer(rf"pub fixed int64:{prefix}_(\w+)\s*=\s*(\d+)i64;", text)}


OP, AT, IK = constants("OP"), constants("AT"), constants("IK")
PLAIN = {"reg8": "REG8", "reg16": "REG16", "reg32": "REG32", "reg64": "REG64", "reg32na": "REG32NA", "rm8": "RM8", "rm16": "RM16",
         "rm32": "RM32", "rm64": "RM64", "rm_sel": "RMSEL", "mem": "MEM", "mem8": "MEM8", "mem16": "MEM16", "mem32": "MEM32",
         "mem64": "MEM64", "mem80": "MEM80", "mem128": "MEM128", "mem256": "MEM256", "mem512": "MEM512", "mem_offs": "MOFFS",
         "mmxreg": "MM", "mmxrm": "MMRM", "mmxrm64": "MMRM64", "xmmreg": "XMM", "ymmreg": "YMM", "zmmreg": "ZMM", "xmmrm": "XMMRM",
         "xmmrm8": "XMMRM8", "xmmrm16": "XMMRM16", "xmmrm32": "XMMRM32", "xmmrm64": "XMMRM64", "xmmrm128": "XMMRM128",
         "ymmrm256": "YMMRM", "zmmrm512": "ZMMRM", "krm8": "KRM8", "krm16": "KRM16", "krm32": "KRM32", "krm64": "KRM64",
         "fpureg": "ST", "bndreg": "BND", "tmmreg": "TMM", "reg_sreg": "SREG", "reg_creg": "CREG", "reg_dreg": "DREG",
         "reg_treg": "TREG", "xmem32": "XMEM", "xmem64": "XMEM", "ymem32": "YMEM", "ymem64": "YMEM", "zmem32": "ZMEM",
         "zmem64": "ZMEM", "unity": "UNITY", "imm": "IMM", "imm8": "IMM8", "imm16": "IMM16", "imm32": "IMM32", "imm64": "IMM64",
         "imm_known8": "IMM8", "sbyteword16": "SBYTE16", "sbytedword32": "SBYTE32", "sbytedword64": "SBYTE64",
         "sdword64": "SDWORD64", "udword64": "UDWORD64", "spec4": "DFV"}


def op_code(token):
    what, marks = base_token(token), decorators(token)
    if re.fullmatch(r"kreg\d*", what):
        return OP["K"]
    if what == "fpureg" and "to" in marks:
        return OP["STTO"]
    if what in FIXED:
        return OP["FIX_" + FIXED[what].upper()]
    if ":" in what:
        return OP["FAR" + what[-2:]]
    if what.startswith("mem") and "far" in marks:
        return OP["FAR" + what.upper()]
    if what.startswith("imm") and "short" in marks:
        return OP["LOOP" if "near" in marks else "SHORT"]
    if what.startswith("imm") and "near" in marks:
        return OP["NEAR" + what[3:]]
    return OP[PLAIN[what]]


IMM_KIND = {"imm8": "IB", "imm_known8": "IB", "sbyteword16": "IBS", "sbytedword32": "IBS", "sbytedword64": "IBS", "imm16": "IW",
            "imm32": "ID", "udword64": "ID", "sdword64": "IDS", "imm64": "IQ"}


class Refused(Exception):
    pass


SIZED = re.compile(r"(?:imm|sbyteword|sbytedword|sdword|rm|mem|imm16:imm|imm32:imm)(16|32|64)$")


def address_size(seen):
    """1 when a form wants 16-bit addresses, 2 for 32-bit ones, 0 when it takes the mode's."""
    has67 = {b: 0x67 in r["legacy"] for b, r in seen.items()}
    if not any(has67.values()):
        return 0
    return 2 if (has67.get(16) or has67.get(64)) and not has67.get(32) else 1


def merge(form, seen):
    """The rows a form's observations {bits: row} come to: usually one for all modes."""
    if form.name in ("movdir64b", "enqcmd", "enqcmds"):
        # The register is an address, and both are as wide as it is. NASM gets
        # some of them wrong, and writes nothing at all for others.
        modes, asize = {"reg16": (3, 1), "reg32": (7, 2), "reg64": (4, 3)}[base_token(form.ops[0]).removesuffix("na")]
        row = seen.get(64) or seen.get(32) or seen.get(16)
        rep = [x for x in row["legacy"] if x in (0xF2, 0xF3)]
        pp = ({0xF3: 2, 0xF2: 3}[rep[0]] if rep else 1) if row["enc"] == "legacy" else row["pp"]
        return [(modes & (7 if row["enc"] == "legacy" else 4), dict(row, pp=pp, opsize=0, asize=asize, wait=False, w=row["w"] if row["enc"] == "evex" else 0))]
    sized = next((m for m in map(SIZED.match, map(base_token, form.ops)) if m), None)
    if "OSIZE" in form.flags and sized and not form.ops[0].startswith("reg"):
        # Unsized, such an operand has its mode's size; look at each where it's at home.
        home = min(int(sized[1]), 32) if 64 not in seen or sized[1] != "64" else 64
        row = dict(seen.get(home) or next(iter(seen.values())), opsize={16: 1, 32: 2, 64: 0}[home], asize=address_size(seen))
        if home == 64 and row["w"] and row["enc"] == "legacy":
            row["opsize"] = 3
        # jmpe has one opcode for both sizes and no prefix to tell them apart.
        if len(seen) > 1 and home != 64 and base_token(form.ops[0]).startswith("rm") and not any(0x66 in r["legacy"] for r in seen.values()):
            row["opsize"] = 0
        row["legacy"] = ()
        # Only far memory can say dword in 64-bit code; push and kin can't.
        far = "far" in decorators(form.ops[0])
        return [({16: 7, 32: 7 if far else 3, 64: 4}[home] & sum({16: 1, 32: 2, 64: 4}[b] for b in seen), row)]
    groups = collections.OrderedDict()
    for bits, row in seen.items():
        key = tuple(repr(row[k]) for k in ("enc", "pp", "map", "opcode", "l", "w", "modrm", "fixed", "tail", "routes", "slots", "last"))
        groups.setdefault(key, {})[bits] = row
    out = []
    for group in groups.values():
        has66 = {b: 0x66 in r["legacy"] for b, r in group.items()}
        row = dict(next(iter(group.values())))
        rep = [x for x in row["legacy"] if x in (0xF2, 0xF3)]
        row["wait"] = 0x9B in row["legacy"]
        if row["enc"] == "legacy":
            row["pp"] = {0xF3: 2, 0xF2: 3}[rep[0]] if rep else 0
        row["opsize"] = 0
        if all(has66.values()):
            if len(group) == 1 and 64 not in group or rep:
                row["opsize"] = 1 if 16 not in group else 0
            elif row["enc"] == "legacy" and not rep:
                row["pp"] = 1
            if len(group) == 1 and 16 in group:
                row["opsize"], row["pp"] = 2, 0
            if len(group) == 1 and 64 in group and (rep or form.name.startswith("movsx")):
                row["pp"] = 0 if not rep else row["pp"]
                row["opsize"] = 1
        elif any(has66.values()):
            row["opsize"] = 2 if has66.get(16) else 1
        if row["w"] and row["enc"] in ("legacy", "rex2"):
            row["opsize"] = 3
        elif not any(has66.values()) and row["enc"] == "legacy" and set(group) < {16, 32, 64} and not row["wait"]:
            # One mode alone can hide a size that happens to be its own.
            row["opsize"] = {frozenset([16]): 1 if word_sized(form) else 0, frozenset([32]): 2 if dword_sized(form) else 0}.get(frozenset(group), 0)
        row["asize"] = address_size(group)
        out.append((sum({16: 1, 32: 2, 64: 4}[b] for b in group), row))
    return out


def word_sized(form):
    return any(base_token(t) in ("reg16", "rm16", "mem16", "imm16", "reg_ax") for t in form.ops)


def dword_sized(form):
    return any(base_token(t) in ("reg32", "rm32", "mem32", "imm32", "reg_eax") for t in form.ops)


def encode(form, modes, row, shift, bare):
    """One row's ROW characters."""
    ops = [op_code(t) for t in form.ops] + [0] * (5 - len(form.ops))
    routes, kinds, order = [], [0, 0], 0
    sizes = {}
    for i, part, size in row["slots"]:
        sizes.setdefault(i, []).append(size)
    plain_bytes = 0
    for i, name in enumerate(row["routes"]):
        what, marks = base_token(form.ops[i]), decorators(form.ops[i])
        if name != "imm":
            routes.append(AT[name.upper()])
            continue
        routes.append(AT["IMM0"] + order)
        size = sizes[i][0]
        byte_kind = None
        if what in ("imm8", "imm_known8", "imm") and not {"near", "short"} & set(marks or ()):
            byte_kind = row["byte_kinds"][plain_bytes]
            plain_bytes += 1
        if ":" in what:
            kinds = [IK["IW" if what.endswith("16") else "ID"], IK["IW"]]
            order += 2
            continue
        if marks and ("near" in marks or "short" in marks):
            kinds[order] = IK[{1: "REL8", 2: "REL16", 4: "REL32", 8: "IQ"}[size]]
        elif form.name in ("rol", "rolx") and row["map"] == 3:
            kinds[order] = IK["ROL"]
        elif what == "imm8":
            # push has no operand that says how far its byte is extended.
            kinds[order] = IK["IBS" if form.name == "push" else byte_kind or "IB"]
        elif what in IMM_KIND:
            kinds[order] = IK[byte_kind or IMM_KIND[what]]
        else:
            kinds[order] = IK[byte_kind if byte_kind and size == 1 else {1: "IB", 2: "IW", 4: "ID"}[size]]
        order += 1
    routes += [0] * (5 - len(routes))
    marks = {m for t in form.ops for m in decorators(t)}
    assert not any({"mask", "z"} & set(decorators(t)) for t in form.ops[1:]), form
    modrm = 0 if row["modrm"] == "none" else 1 if row["modrm"] == "r" else row["modrm"] + 2
    spare = 0
    if row["fixed"] is not None:
        modrm, spare = 10, row["fixed"]
    if row["tail"] is not None:
        if row["fixed"] is not None:
            raise Refused("both a fixed second byte and a fixed last one")
        spare = row["tail"]
    stars = [i for i, t in enumerate(form.ops) if t.endswith("*") or t.endswith("?") or "*" in t.split("|")[0]]
    # push's byte form is only for a value that says `byte`; the others take any.
    own_size = "OSIZE" in form.flags or (form.name == "push" and form.ops == ["imm8"])
    flags_a = ("LOCK" in form.flags or "LOCK1" in form.flags) | own_size << 1 | ("NOAPX" in form.flags) << 2 \
        | ("LATEVEX" in form.flags and not bare) << 3 | form.nf_needed << 4 | ("BND" in form.flags) << 5 \
        | row.get("np", False) << 6
    flags_b = ("NF" in form.flags) | ("JCC_HINT" in form.flags) << 1 | ("NOREX" in form.flags) << 2 | ("APX" in form.flags) << 3 \
        | (form.name in ("movsx", "movzx")) << 4 | ("SIB" in form.flags) << 5 | ("FL" in form.flags) << 6
    # Which forms take {zu}: those that clear the rest of the register by themselves, and APX's that have a bit for it.
    clears = "ZU" in form.flags or form.ops[:1] and form.ops[0].endswith("?") or \
        "APX" in form.flags and row["enc"] == "evex" and (form.name.startswith("set") or form.name in ("imul", "mul") and len(form.ops) == 3)
    values = [modes, row["cpu"], len(form.ops), *ops, *routes,
              {"legacy": 0, "vex": 1, "evex": 2, "xop": 3, "rex2": 4}[row["enc"]], row["pp"] | bool(row.get("wait")) << 2,
              row["map"], row["opcode"] >> 4, row["opcode"] & 15, modrm, spare >> 4, spare & 15, (row["tail"] is not None) | row.get("obsolete", 0) << 1 | row.get("own", 0) << 3,
              *kinds, row["opsize"], row["asize"] | row.get("np64", False) << 2 | ("OPT" in form.flags) << 3 | row.get("sized", False) << 4, row["w"] | row["l"] << 1 | bool(clears) << 3, shift, stars[0] + 1 if stars else 0,
              ("mask" in marks) | ("z" in marks) << 1 | ("er" in marks) << 2 | ("sae" in marks) << 3 | ("rs4" in marks) << 4
              | ("rs2" in marks) << 5 | row.get("norep", False) << 6,
              next((k for m, k in (("b16", 1), ("b32", 2), ("b64", 3)) if m in marks), 0), flags_a, row["last"], flags_b]
    values = [int(v) for v in values]
    assert all(0 <= v < 92 for v in values), values
    return values


MEMORY_BITS = re.compile(r"(?:(?:[xyz]mm)?rm|mem|[xyz]mem)(\d+)")


def disp_unit(form, seen):
    """The log2 of the unit a one-byte displacement counts in, where NASM's bytes said `seen`.

    It's the size of what is read, except for the instructions that read as
    many elements as a mask says and count in elements. NASM 3.01 has it
    wrong for most of the half-precision scalars, vsm4 and a few conversions,
    so the size has the last word.
    """
    form = corrected(form)
    if not re.search(r"[xyz]mm", ",".join(form.ops)) or "compress" in form.name or "expand" in form.name:
        return seen
    sizes = [int(m[1]) for m in (MEMORY_BITS.fullmatch(base_token(t)) for t in form.ops) if m]
    return (sizes[0] // 8).bit_length() - 1 if sizes else seen


def disp_shifts(forms, rows):
    """The log2 of the unit an EVEX row counts its one-byte displacements in."""
    jobs = []
    for n in sorted({n for n, _, _ in rows}):
        for bits in (64, 32):
            row = rows.get((n, bits, 1))
            if row and row["enc"] == "evex" and row["map"] != 4:
                jobs.append((n, bits, row, Probe(forms[n], bits, 0, 1, disp="+0x40", prefix=row["prefix"] + " " if row["prefix"] else "")))
                break
    out = {}
    for bits in (32, 64):
        mine = [j for j in jobs if j[1] == bits]
        good, _ = assemble_all([j[3].text for j in mine], bits)
        for k, (n, _, row, _) in enumerate(mine):
            at = row["at"] + 1 + row["vsib"]
            step = good[k][at]
            assert step and 64 % step == 0, (forms[n], good[k].hex(" "))
            out[n] = disp_unit(forms[n], (64 // step).bit_length() - 1)
    return out


# Where NASM 3.01 has a source of halves or quadwords wrong; Intel's manual has these.
CORRECTED = {("vcvtuqq2ph", "|b32"): "|b64", ("vcvtph2udq", "xmmrm32|b16"): "xmmrm64|b16",
             ("vcvtph2udq", "xmmrm64|b16"): "xmmrm128|b16", ("vcvtph2udq", "xmmrm128|b16|er"): "ymmrm256|b16|er"}


def corrected(form):
    """The form with its operands as Intel's manual has them."""
    out = copy.copy(form)
    if form.name == "vrcpph":
        out.ops = [form.ops[0], form.ops[-1]]       # there's no second source
    for (name, wrong), right in CORRECTED.items():
        if name == form.name and any(t.endswith(wrong) for t in form.ops):
            out.ops = [t.replace(wrong, right) for t in form.ops]
            break
    return out


def signature(row):
    return tuple(repr(row[k]) for k in ("enc", "pp", "map", "opcode", "modrm", "fixed", "tail", "w", "l", "routes"))


def own_shape(rows, by_name, forms, n, bits):
    """A form's row in a mode: what it is with a register, or with memory.

    They differ when another form takes one of the two, as movaps's load
    takes `xmm, xmm` from the store. The other one is then the form's own.
    """
    plain, memory = rows.get((n, bits, 0)), rows.get((n, bits, 1))
    if not plain or not memory or signature(plain) == signature(memory):
        return memory or plain

    def foreign(row, shape):
        others = (rows.get((k, bits, shape)) for k in by_name[forms[n].name] if forms[k].ops != forms[n].ops)
        return any(r and signature(r) == signature(row) for r in others)

    either = [i for i, token in enumerate(forms[n].ops) if re.match(r"[a-z]*rm\d", token)]
    if not all(plain["routes"][i] == "rm" for i in either):
        return memory
    return plain if foreign(memory, 1) else memory


def narrowed(code):
    """The same instruction without REX.W, which o16 takes away."""
    if code[0] & 0xF8 != 0x48:
        return code
    return code[1:] if code[0] == 0x48 else bytes([code[0] & 0xF7]) + code[1:]


def ignores_size(forms, rows):
    """The legacy forms on which o16 or o32 leaves no mark: {form number}."""
    out = set()
    for bits, prefix in ((64, "o16 "), (32, "o16 "), (16, "o32 ")):
        mine = [(n, r) for (n, b, _), r in rows.items() if b == bits and r["enc"] == "legacy" and 0x66 not in r["legacy"]]
        good, _ = assemble_all([prefix + r["text"] for _, r in mine], bits)
        out |= {n for k, (n, r) in enumerate(mine) if k in good and good[k] in (r["bytes"], narrowed(r["bytes"]))}
    return out


def ignores_o64(rows):
    """The same for o64, on forms that have a prefix with a W to set and don't set it: {(form number, kind of prefix)}."""
    mine = [(n, r) for (n, b, _), r in rows.items()
            if b == 64 and not r["w"] and (r["enc"] == "legacy" or r["enc"] == "evex" and r["map"] == 4)]
    good, _ = assemble_all(["o64 " + r["text"] for _, r in mine], 64)
    return {(n, r["enc"]) for k, (n, r) in enumerate(mine) if k in good and good[k] in (r["bytes"], r["bytes"].removeprefix(b"\x66"))}


def processors(rows):
    """The first of CPUS that gives each form the bytes it has when every processor's forms may be used: {(form, kind of prefix): {bits: index}}."""
    out = collections.defaultdict(dict)
    for bits in (64, 32, 16):
        left = [(n, r) for (n, b, _), r in rows.items() if b == bits]
        for level, name in enumerate(CPUS):
            good, _ = assemble_all([r["text"] for _, r in left], bits, cpu=name)
            for k, (n, r) in enumerate(left):
                if good.get(k) == r["bytes"]:
                    of = out[n, r["enc"]]
                    of[bits] = min(level, of.get(bits, level))
            left = [job for k, job in enumerate(left) if good.get(k) != job[1]["bytes"]]
    return out


def own_sizes(rows):
    """Which operand size NASM takes a form to have when it warns of o16, o32 or o64 in front.

    1, 2 and 3 are 16, 32 and 64 bits, 4 the size of the mode, and 5 stands for forms in 64-bit code that
    have any size but 32. A form that isn't here goes by its opcode's size.
    """
    seen = collections.defaultdict(dict)
    for bits in (64, 32, 16):
        mine = [(n, r) for (n, b, _), r in rows.items() if b == bits]
        sizes = (16, 32, 64) if bits == 64 else (16, 32)
        for size in sizes:
            good, _ = assemble_all([f'o{size} {r["text"]}' for _, r in mine], bits)
            left = sorted(good)
            got = warned([f'o{size} {mine[k][1]["text"]}' for k in left], bits, "prefix-opsize")
            for j, k in enumerate(left):
                seen[mine[k][0], mine[k][1]["enc"]].setdefault(bits, {})[size] = j in got
    out = {}
    for key, modes in seen.items():
        kinds = {1: lambda bits: 16, 2: lambda bits: 32, 3: lambda bits: 64, 4: lambda bits: bits,
                 5: lambda bits: 64 if bits == 64 else None}
        for kind, own in kinds.items():
            def warns(bits, size):
                return size == 32 if kind == 5 and bits == 64 else own(bits) not in (None, size)
            if all(said == warns(bits, size) for bits, sizes in modes.items() for size, said in sizes.items()):
                out[key] = kind
                break
    return out


def refuses_rep(rows):
    """The forms that NASM warns about with rep or repne in front, one of which may be the form's own prefix."""
    out = set()
    for bits in (64, 32, 16):
        mine = [(n, r) for (n, b, _), r in rows.items() if b == bits and r["enc"] == "legacy"]
        for prefix in "rep", "repne":
            got = warned([f'{prefix} {r["text"]}' for _, r in mine], bits, "prefix-invalid")
            out |= {mine[k][0] for k in got}
    return out


def obsolete(rows):
    """The forms that processors no longer have, as 1, and those they do nothing for, as 2."""
    out = {}
    for bits in (64, 32, 16):
        mine = [(n, r) for (n, b, _), r in rows.items() if b == bits]
        for kind, name in (1, "obsolete-removed"), (2, "obsolete-nop"):
            out.update({(mine[k][0], mine[k][1]["enc"]): kind for k in warned([r["text"] for _, r in mine], bits, name)})
    return out


def byte_kinds(rows):
    """Which values a form's plain byte can have before NASM warns: {(form number, which of its bytes): kind}.

    Most take -255 to 255; the rest are a number from 0 up, or one with a sign.
    """
    out = {}
    byte = re.compile(r"(?<![0-9a-zA-Z+:-])0x(?:51|11)(?![0-9a-fA-F:])")
    for bits in (64, 32, 16):
        asked = []
        for (n, b, _), r in rows.items():
            if b == bits:
                asked += [(n, k, r["text"][:m.start()], r["text"][m.end():]) for k, m in enumerate(byte.finditer(r["text"]))]
        for value, kind in ("-1", "IBU"), ("200", "IBN"):
            got = warned([a + value + z for _, _, a, z in asked], bits, "number-overflow")
            out.update({asked[i][:2]: kind for i in got})
    return out


def needless_sizes(rows):
    """The forms with a size's prefix that changes nothing, which NASM only leaves out when it optimises."""
    out = set()
    for bits in (64, 32, 16):
        mine = [(n, r) for (n, b, _), r in rows.items() if b == bits and (r["enc"] == "legacy" or r["enc"] == "evex" and r["map"] == 4)]
        good, _ = assemble_all([r["text"] for _, r in mine], bits, ("-O1",))
        for k, (n, r) in enumerate(mine):
            theirs, ours = good.get(k, b""), r["bytes"]
            if ours in (theirs.replace(b"\x66", b"", 1), theirs.replace(b"\x48", b"", 1)) and theirs != ours:
                out.add((n, "legacy"))
            elif r["enc"] == "evex" and len(theirs) == len(ours) and theirs[2] == ours[2] | 0x80 != ours[2]:
                out.add((n, "evex"))
    return out


def other_prefix(forms, rows, by_name, enc, prefix):
    """The forms that also exist with another kind of prefix, which the manual doesn't list: {(form, bits, shape): row}.

    `enc` is the kind they were found with, and `prefix` what makes NASM show the other.
    """
    known = {}
    for (n, bits, shape), row in rows.items():
        known.setdefault((forms[n].name, bits), set()).add(signature(row))
    # Where the manual lists a form twice, without APX and with it, the second is the one that has both.
    apx = {(f.name, tuple(f.ops)) for f in forms if "APX" in f.flags}
    wanted = {n for (n, _, _), r in rows.items() if r["enc"] == enc and
              ("APX" in forms[n].flags or enc == "vex" and (forms[n].name, tuple(forms[n].ops)) not in apx)}
    if enc == "vex":
        # movrs is listed twice as well, with nothing to tell the two apart.
        wanted |= {n for n, f in enumerate(forms) if f.name == "movrs"}
    nf = {n for n in wanted if forms[n].nf_needed}
    found, _ = observe(forms, prefixes=lambda f: [("{nf} " if f.number in nf else "") + prefix] if f.number in wanted else [])
    return {k: r for k, r in found.items() if r["enc"] not in (enc, "legacy") and signature(r) not in known[forms[k[0]].name, k[1]]}


def build(manual):
    # NASM turns {nf} mul a, b, c into mulx, which multiplies by rdx and not
    # by b. Without those two forms it's the imul it should be.
    forms = [f for f in read_forms(manual) if not (f.name == "mul" and f.nf_needed)]
    by_name = collections.defaultdict(list)
    for n, form in enumerate(forms):
        form.number = n
        by_name[form.name].append(n)
    rows, odd = observe(forms)
    shifts = disp_shifts(forms, rows)
    np, np64 = ignores_size(forms, rows), ignores_o64(rows)
    sized = needless_sizes(rows)
    norep = refuses_rep(rows)
    byte_kind = byte_kinds(rows)
    # What r16..r31 or {evex} make of VEX forms, and the VEX that some APX forms have as well.
    promoted = other_prefix(forms, rows, by_name, "vex", "{evex} ")
    promoted_shifts = disp_shifts(forms, promoted)
    np64 |= ignores_o64(promoted)
    demoted = other_prefix(forms, rows, by_name, "evex", "{vex} ")
    # Forms NASM would only take with {vex}: does the plain spelling pick them too?
    late = [n for n, f in enumerate(forms) if "LATEVEX" in f.flags and (n, 64, 0) in rows]
    plain, _ = assemble_all([Probe(forms[n], 64, 0, 0).text for n in late], 64)
    bare = {n for k, n in enumerate(late) if plain.get(k) == rows[n, 64, 0]["bytes"]}
    dated = {**obsolete(demoted), **obsolete(promoted), **obsolete(rows)}
    own = {**own_sizes(demoted), **own_sizes(promoted), **own_sizes(rows)}
    levels = {**processors(demoted), **processors(promoted), **processors(rows)}

    def by_level(n, form, enc, modes):
        """[(modes, level)]: the modes parted by the first processor that has the form in them."""
        if form.cc is not None and form.name[0] == "j":
            return [(modes, 0)]     # before the 386, a far jcc is a jump around a jump: the encoder's work
        found = levels.get((n, enc), {})
        if 16 in found and any(base_token(t).endswith("32") for t in form.ops):
            # Without a size word, 16-bit code has shown its other form.
            found[16] = max(found[16], found.get(32, 0))
        parts = collections.defaultdict(int)
        for bit, bits in (4, 64), (2, 32), (1, 16):
            if modes & bit:
                parts[found.get(bits, min(found.values(), default=len(CPUS) - 1))] |= bit
        return [(m, level) for level, m in parts.items()]

    table, left_out = collections.defaultdict(list), []
    for n, form in enumerate(forms):
        if form.name == "jmp" and "APX" in form.flags:
            continue    # what it stands for is jmpabs, and NASM never picks it
        if ":imm" in form.ops[0:1].__str__() and "OSIZE" not in form.flags:
            continue    # the same as the form with `far`
        if form.cc is not None and form.ops == ["imm"]:
            continue    # a jump around a jump, for processors before the 386
        for found, units in (demoted, {}), (rows, shifts), (promoted, promoted_shifts):
            seen = {b: own_shape(found, by_name, forms, n, b) for b in (16, 32, 64)}
            seen = {b: r for b, r in seen.items() if r}
            if not seen:
                if found is rows:
                    left_out.append(form)
                continue
            for modes, row in merge(form, seen):
                if form.name == "vrcpph":
                    row = dict(row, routes=(row["routes"][0], row["routes"][-1]))
                if row["enc"] != "legacy" and any(re.match(r"(?:reg|rm)64", t) for t in form.ops):
                    # Elsewhere the processor doesn't look at W, and would use 32 bits. NASM takes them all the same.
                    modes &= 4
                    if not modes:
                        continue
                if modes & 2 and any(re.match(r"[xyz]mem", t) for t in form.ops):
                    modes |= 1      # NASM was asked with a 16-bit address, which can't have a vector in it
                facts = dict(row, byte_kinds=[byte_kind.get((n, k)) for k in range(2)], norep=n in norep and row["enc"] == "legacy",
                             obsolete=dated.get((n, row["enc"]), 0), own=own.get((n, row["enc"]), 0), np=n in np,
                             np64=(n, row["enc"]) in np64, sized=(n, row["enc"]) in sized)
                for some, level in by_level(n, form, row["enc"], modes):
                    try:
                        values = encode(corrected(form), some, dict(facts, cpu=level), units.get(n, 0), n in bare)
                    except (KeyError, Refused):
                        left_out.append(form)
                        break
                    if values not in table[form.name]:
                        table[form.name].append(values)
    return table, left_out


def write(table):
    names = sorted(table)
    lines = []
    for name in names:
        text = "".join(chr(v + BASE) for row in table[name] for v in row).replace("\\", "\\\\")
        lines.append(f'    "{name} {text}"')
    wanted = sorted(set(re.findall(r"\bMNEM_([A-Z0-9_]+)\b", "".join(
        p.read_text() for folder in ("src", "tests") for p in (ROOT / folder).rglob("*.npk") if p != OUT))) - {"COUNT"})
    ids = [f"pub fixed MnemId:MNEM_{w} = MnemId{{ i: {names.index(w.lower()) + 1}i64 }};" for w in wanted if w.lower() in table]
    missing = [w for w in wanted if w.lower() not in table]
    assert not missing, missing
    count = sum(map(len, table.values()))
    return f"""// Every form of every instruction: {count} rows for {len(names)} names.
//
// Made by scripts/gen_table.py from the forms NASM 3.01's manual lists and
// the bytes NASM makes of them. Don't edit it; change the script and run it
// again. A line is a name, a space, and the name's rows, in the order they
// are tried: the first that fits what's written is the one used.
// contracts/encoder_spec.npk says what the characters of a row mean.

mod:insn_table;

use "../contracts/encoder_spec.npk".*;

{chr(10).join(ids)}

pub fixed int64:INSN_COUNT = {len(names)}i64;

pub fixed string[{len(names)}]:INSN_ROWS = [
{(',' + chr(10)).join(lines)}
];
"""


if __name__ == "__main__":
    version = subprocess.run(["nasm", "-v"], capture_output=True, text=True).stdout
    if "3.01" not in version:
        sys.exit("gen_table wants NASM 3.01, and found " + version)
    table, left_out = build(sys.argv[1])
    text = write(table)
    print(len(table), "names,", sum(map(len, table.values())), "rows; left out:", len(left_out))
    for form in left_out:
        print("  ", form)
    if "--check" in sys.argv:
        sys.exit(0 if OUT.read_text() == text else "insn_table.npk is not what this script writes")
    OUT.write_text(text)
