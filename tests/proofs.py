#!/usr/bin/env python3
"""AT-20 (WP-32, doc 04 section 2.1): Z3 bit-vector proofs over unoptimized
LLVM IR emitted by npkc before opt, plus mutation counterexamples.

Run with build/venv/bin/python (pinned z3-solver 4.16.0).
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IR_PATH = ROOT / "build" / "npkasm.ll"
TOOLS_TOML = ROOT / "tests" / "tools.toml"

try:
    import z3
except ImportError:
    print("AT-20 NOT RUN: z3 is missing (use build/venv/bin/python)")
    sys.exit(1)


def check_pinned_z3():
    want = None
    in_z3 = False
    for line in TOOLS_TOML.read_text().splitlines():
        s = line.strip()
        if s.startswith("["):
            in_z3 = (s == "[z3]")
        elif in_z3 and s.startswith("version"):
            want = s.split("=", 1)[1].strip().strip('"')
    got = z3.get_version_string()
    if want is None or got != want:
        print(f"AT-20 NOT RUN: z3 is version {got!r}, pinned is {want!r}")
        sys.exit(1)


class UnsupportedIRError(Exception):
    """Raised whenever the IR contains an opcode, type, memory op, or loop
    outside the translator's sound acyclic bit-vector subset."""


def parse_type_bits(ty, structs):
    ty = ty.strip()
    if re.fullmatch(r"i\d+", ty):
        return ("int", int(ty[1:]))
    if ty in structs:
        fields = structs[ty]
        if len(fields) == 1 and fields[0][0] == "int":
            return ("struct1", fields[0][1])
        raise UnsupportedIRError(f"unsupported struct layout: {ty} = {fields}")
    m = re.fullmatch(r"\{\s*(i\d+)\s*,\s*(i\d+)\s*\}", ty)
    if m:
        return ("pair", int(m.group(1)[1:]), int(m.group(2)[1:]))
    raise UnsupportedIRError(f"unsupported LLVM type: {ty}")


def split_top_level(text, sep=","):
    out, cur, depth = [], [], 0
    for ch in text:
        if ch in "{[(":
            depth += 1
        elif ch in "}])":
            depth -= 1
        if ch == sep and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        out.append(tail)
    return out


class IRModule:
    def __init__(self, text):
        self.structs = {}
        self.const_globals = {}
        self.funcs = {}
        self._parse(text)

    def _parse(self, text):
        # Single-field struct type definitions.
        for m in re.finditer(r'(?m)^(%"[^"]+"|%[A-Za-z0-9_.$-]+)\s*=\s*type\s*\{\s*([^}]+)\s*\}', text):
            name = m.group(1)
            fields = []
            ok = True
            for f in split_top_level(m.group(2)):
                if re.fullmatch(r"i\d+", f):
                    fields.append(("int", int(f[1:])))
                else:
                    ok = False
                    break
            if ok:
                self.structs[name] = fields

        # Immutable constant scalar globals (e.g. REG_GPR8HI).
        for m in re.finditer(
            r'(?m)^(@"[^"]+"|@[A-Za-z0-9_.$-]+)\s*=\s*(?:[a-z]+\s+)*constant\s+(i\d+)\s+(-?\d+)',
            text,
        ):
            self.const_globals[m.group(1)] = (int(m.group(2)[1:]), int(m.group(3)))

        # Function definitions.
        for m in re.finditer(
            r'(?m)^define\s+([^@]+?)\s+(@"[^"]+"|@[A-Za-z0-9_.$-]+)\(([^)]*)\)[^{]*\{\n(.*?)\n\}',
            text,
            re.S,
        ):
            ret_ty = m.group(1).strip()
            name = m.group(2)
            raw_params = m.group(3).strip()
            body = m.group(4)
            params = []
            if raw_params:
                for p in split_top_level(raw_params):
                    pm = re.match(r'^(.+?)\s+(%[A-Za-z0-9_.$-]+)$', p)
                    if not pm:
                        continue
                    params.append((pm.group(1).strip(), pm.group(2)))
            self.funcs[name] = (ret_ty, params, body)


def parse_blocks(body):
    blocks = []
    cur_label = None
    cur_insns = []
    for raw in body.splitlines():
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        if re.fullmatch(r"[A-Za-z0-9_.$-]+:", line):
            if cur_label is not None:
                blocks.append((cur_label, cur_insns))
            cur_label = line[:-1]
            cur_insns = []
        else:
            if cur_label is None:
                cur_label = "entry"
            cur_insns.append(line)
    if cur_label is not None:
        blocks.append((cur_label, cur_insns))
    if not blocks:
        raise UnsupportedIRError("function has no basic blocks")
    return blocks


def block_succs(insns):
    if not insns:
        raise UnsupportedIRError("empty basic block")
    term = insns[-1]
    if term.startswith("ret ") or term == "unreachable":
        return []
    m = re.fullmatch(r"br\s+label\s+%([A-Za-z0-9_.$-]+)", term)
    if m:
        return [m.group(1)]
    m = re.fullmatch(
        r"br\s+i1\s+([^,]+),\s*label\s+%([A-Za-z0-9_.$-]+),\s*label\s+%([A-Za-z0-9_.$-]+)",
        term,
    )
    if m:
        return [m.group(2), m.group(3)]
    raise UnsupportedIRError(f"unsupported terminator: {term}")


def topo_order(blocks):
    by_name = {lbl: insns for lbl, insns in blocks}
    order = []
    state = {}  # 1 visiting, 2 done

    def dfs(lbl):
        st = state.get(lbl, 0)
        if st == 1:
            raise UnsupportedIRError(f"loop detected at basic block %{lbl}")
        if st == 2:
            return
        state[lbl] = 1
        for s in block_succs(by_name[lbl]):
            if s not in by_name:
                raise UnsupportedIRError(f"unknown target block %{s}")
            dfs(s)
        state[lbl] = 2
        order.append(lbl)

    dfs(blocks[0][0])
    order.reverse()
    return order, by_name


def parse_val(tok, bits, env):
    tok = tok.strip()
    if tok.startswith("%"):
        if tok not in env:
            raise UnsupportedIRError(f"undefined SSA value {tok}")
        v = env[tok]
        if not z3.is_bv(v) or v.size() != bits:
            raise UnsupportedIRError(f"type mismatch on {tok}: expected i{bits}, got {v.sort()}")
        return v
    if tok == "true" and bits == 1:
        return z3.BitVecVal(1, 1)
    if tok == "false" and bits == 1:
        return z3.BitVecVal(0, 1)
    if re.fullmatch(r"-?\d+", tok):
        return z3.BitVecVal(int(tok) & ((1 << bits) - 1), bits)
    raise UnsupportedIRError(f"unsupported operand token {tok!r} for i{bits}")


def signed_overflow_add(a, b):
    w = a.size()
    ext = z3.SignExt(1, a) + z3.SignExt(1, b)
    return z3.Extract(w, w, ext) != z3.Extract(w - 1, w - 1, ext)


def unsigned_overflow_add(a, b):
    w = a.size()
    ext = z3.ZeroExt(1, a) + z3.ZeroExt(1, b)
    return z3.Extract(w, w, ext) != z3.BitVecVal(0, 1)


def signed_overflow_sub(a, b):
    w = a.size()
    ext = z3.SignExt(1, a) - z3.SignExt(1, b)
    return z3.Extract(w, w, ext) != z3.Extract(w - 1, w - 1, ext)


def unsigned_overflow_sub(a, b):
    return z3.ULT(a, b)


def signed_overflow_mul(a, b):
    w = a.size()
    ext = z3.SignExt(w, a) * z3.SignExt(w, b)
    return z3.SignExt(w, z3.Extract(w - 1, 0, ext)) != ext


def unsigned_overflow_mul(a, b):
    w = a.size()
    ext = z3.ZeroExt(w, a) * z3.ZeroExt(w, b)
    return z3.Extract(2 * w - 1, w, ext) != z3.BitVecVal(0, w)


def translate_function(mod, func_name, arg_vals, call_stack=()):
    """Translate an acyclic LLVM IR function into (ret_val, poison_cond).

    `ret_val` is either a Z3 BitVec or a pair `(val_bv, err_bv)` for `{T, i32}`.
    `poison_cond` is a Z3 Bool that is True whenever any reachable instruction
    triggers LLVM poison (overshift, nsw/nuw/exact violation, div-by-zero,
    INT_MIN / -1) or a Nitpick trap (@npk_trap / unreachable).
    """
    if func_name in call_stack:
        raise UnsupportedIRError(f"recursive call cycle involving {func_name}")
    if func_name not in mod.funcs:
        raise UnsupportedIRError(f"function {func_name} not found in IR")

    ret_ty_s, params, body = mod.funcs[func_name]
    ret_kind = parse_type_bits(ret_ty_s, mod.structs)
    if len(params) != len(arg_vals):
        raise UnsupportedIRError(f"{func_name}: expected {len(params)} args, got {len(arg_vals)}")

    blocks = parse_blocks(body)
    order, by_name = topo_order(blocks)

    init_env = {}
    for (pty, pname), aval in zip(params, arg_vals):
        pk = parse_type_bits(pty, mod.structs)
        if pk[0] == "int":
            assert z3.is_bv(aval) and aval.size() == pk[1]
            init_env[pname] = aval
        elif pk[0] == "struct1":
            assert z3.is_bv(aval) and aval.size() == pk[1]
            init_env[pname] = ("struct1", aval)
        else:
            raise UnsupportedIRError(f"unsupported parameter type {pty}")

    # Forward DAG dataflow: each block merges incoming edges' path conditions,
    # poison conditions, and local alloca slot states.
    incoming = {lbl: [] for lbl in order}
    incoming[order[0]].append((None, z3.BoolVal(True), z3.BoolVal(False), {}))

    env = dict(init_env)
    allocas = {}  # %ptr -> ("int", bits) or ("struct1", bits)
    returns = []
    any_poison = []

    for lbl in order:
        edges = incoming[lbl]
        if not edges:
            continue
        path_cond = z3.Or(*[e[1] for e in edges]) if len(edges) > 1 else edges[0][1]
        cur_poison = z3.Or(*[z3.And(e[1], e[2]) for e in edges])

        # Merge local alloca slots across incoming edges.
        all_slots = set()
        for e in edges:
            all_slots.update(e[3].keys())
        slots = {}
        for slot in all_slots:
            val = None
            for _, ec, _, es in edges:
                if slot not in es:
                    continue
                val = es[slot] if val is None else z3.If(ec, es[slot], val)
            if val is not None:
                slots[slot] = val

        insns = by_name[lbl]
        for insn in insns:
            # --- phi ---
            m = re.fullmatch(r"(%[A-Za-z0-9_.$-]+)\s*=\s*phi\s+(i\d+)\s+(.+)", insn)
            if m:
                dst, ty_s, rest = m.group(1), m.group(2), m.group(3)
                bits = int(ty_s[1:])
                pairs = re.findall(r"\[\s*([^,\]]+)\s*,\s*%([A-Za-z0-9_.$-]+)\s*\]", rest)
                if not pairs:
                    raise UnsupportedIRError(f"malformed phi: {insn}")
                edge_cond = {pred: ec for pred, ec, _, _ in edges}
                val = None
                for vtok, pred in pairs:
                    if pred not in edge_cond:
                        continue
                    v = parse_val(vtok, bits, env)
                    val = v if val is None else z3.If(edge_cond[pred], v, val)
                if val is None:
                    raise UnsupportedIRError(f"phi has no live predecessor: {insn}")
                env[dst] = val
                continue

            # --- local scalar/struct1 alloca ---
            m = re.fullmatch(r"(%[A-Za-z0-9_.$-]+)\s*=\s*alloca\s+(.+?)(?:,\s*align\s+\d+)?", insn)
            if m:
                dst, ty_s = m.group(1), m.group(2).strip()
                pk = parse_type_bits(ty_s, mod.structs)
                if pk[0] not in ("int", "struct1"):
                    raise UnsupportedIRError(f"unsupported alloca type: {insn}")
                allocas[dst] = pk
                continue

            # --- store to local alloca slot ---
            m = re.fullmatch(r"store\s+(.+?)\s+([^,]+),\s*ptr\s+(%[A-Za-z0-9_.$-]+)(?:,\s*align\s+\d+)?", insn)
            if m:
                ty_s, vtok, ptr = m.group(1).strip(), m.group(2).strip(), m.group(3)
                if ptr not in allocas:
                    raise UnsupportedIRError(f"store to non-alloca pointer: {insn}")
                pk = parse_type_bits(ty_s, mod.structs)
                if pk != allocas[ptr]:
                    raise UnsupportedIRError(f"store type mismatch: {insn}")
                if pk[0] == "int":
                    slots[ptr] = parse_val(vtok, pk[1], env)
                else:
                    sv = env.get(vtok)
                    if not (isinstance(sv, tuple) and sv[0] == "struct1" and sv[1].size() == pk[1]):
                        raise UnsupportedIRError(f"bad struct1 store operand: {insn}")
                    slots[ptr] = sv[1]
                continue

            # --- load from local alloca slot or immutable constant global ---
            m = re.fullmatch(r"(%[A-Za-z0-9_.$-]+)\s*=\s*load\s+(.+?),\s*ptr\s+(@\"[^\"]+\"|@[A-Za-z0-9_.$-]+|%[A-Za-z0-9_.$-]+)(?:,\s*align\s+\d+)?", insn)
            if m:
                dst, ty_s, ptr = m.group(1), m.group(2).strip(), m.group(3)
                pk = parse_type_bits(ty_s, mod.structs)
                if ptr.startswith("@"):
                    if ptr not in mod.const_globals:
                        raise UnsupportedIRError(f"load from non-constant or unknown global: {insn}")
                    gbits, gval = mod.const_globals[ptr]
                    if pk != ("int", gbits):
                        raise UnsupportedIRError(f"global constant type mismatch: {insn}")
                    env[dst] = z3.BitVecVal(gval & ((1 << gbits) - 1), gbits)
                else:
                    if ptr not in allocas or ptr not in slots:
                        raise UnsupportedIRError(f"load from unknown/uninitialized slot: {insn}")
                    if pk != allocas[ptr]:
                        raise UnsupportedIRError(f"load type mismatch: {insn}")
                    env[dst] = slots[ptr] if pk[0] == "int" else ("struct1", slots[ptr])
                continue

            # --- extractvalue ---
            m = re.fullmatch(r"(%[A-Za-z0-9_.$-]+)\s*=\s*extractvalue\s+(.+?)\s+(%[A-Za-z0-9_.$-]+),\s*(\d+)", insn)
            if m:
                dst, ty_s, src, idx = m.group(1), m.group(2).strip(), m.group(3), int(m.group(4))
                pk = parse_type_bits(ty_s, mod.structs)
                sv = env.get(src)
                if pk[0] == "struct1" and idx == 0 and isinstance(sv, tuple) and sv[0] == "struct1":
                    env[dst] = sv[1]
                elif pk[0] == "pair" and idx in (0, 1) and isinstance(sv, tuple) and sv[0] == "pair":
                    env[dst] = sv[1 + idx]
                else:
                    raise UnsupportedIRError(f"unsupported extractvalue: {insn}")
                continue

            # --- insertvalue ---
            m = re.fullmatch(r"(%[A-Za-z0-9_.$-]+)\s*=\s*insertvalue\s+(.+?)\s+(zeroinitializer|%[A-Za-z0-9_.$-]+),\s*(i\d+)\s+([^,]+),\s*(\d+)", insn)
            if m:
                dst, ty_s, base_s, vty, vtok, idx = (
                    m.group(1), m.group(2).strip(), m.group(3), m.group(4), m.group(5).strip(), int(m.group(6))
                )
                pk = parse_type_bits(ty_s, mod.structs)
                if pk[0] != "pair" or idx not in (0, 1):
                    raise UnsupportedIRError(f"unsupported insertvalue: {insn}")
                if base_s == "zeroinitializer":
                    b0, b1 = z3.BitVecVal(0, pk[1]), z3.BitVecVal(0, pk[2])
                else:
                    bv = env.get(base_s)
                    if not (isinstance(bv, tuple) and bv[0] == "pair"):
                        raise UnsupportedIRError(f"bad insertvalue base: {insn}")
                    b0, b1 = bv[1], bv[2]
                vbits = int(vty[1:])
                val = parse_val(vtok, vbits, env)
                env[dst] = ("pair", val, b1) if idx == 0 else ("pair", b0, val)
                continue

            # --- integer binary operations (with poison flags) ---
            m = re.fullmatch(
                r"(%[A-Za-z0-9_.$-]+)\s*=\s*(add|sub|mul|udiv|sdiv|urem|srem|shl|lshr|ashr|and|or|xor)((?:\s+(?:nsw|nuw|exact))*)\s+(i\d+)\s+([^,]+),\s*(.+)",
                insn,
            )
            if m:
                dst, op, flag_s, ty_s, a_s, b_s = m.groups()
                flags = set(flag_s.split())
                bits = int(ty_s[1:])
                a = parse_val(a_s, bits, env)
                b = parse_val(b_s, bits, env)
                p = z3.BoolVal(False)
                if op == "add":
                    res = a + b
                    if "nsw" in flags:
                        p = z3.Or(p, signed_overflow_add(a, b))
                    if "nuw" in flags:
                        p = z3.Or(p, unsigned_overflow_add(a, b))
                elif op == "sub":
                    res = a - b
                    if "nsw" in flags:
                        p = z3.Or(p, signed_overflow_sub(a, b))
                    if "nuw" in flags:
                        p = z3.Or(p, unsigned_overflow_sub(a, b))
                elif op == "mul":
                    res = a * b
                    if "nsw" in flags:
                        p = z3.Or(p, signed_overflow_mul(a, b))
                    if "nuw" in flags:
                        p = z3.Or(p, unsigned_overflow_mul(a, b))
                elif op == "udiv":
                    p = z3.Or(p, b == z3.BitVecVal(0, bits))
                    res = z3.UDiv(a, b)
                    if "exact" in flags:
                        p = z3.Or(p, z3.URem(a, b) != z3.BitVecVal(0, bits))
                elif op == "sdiv":
                    int_min = z3.BitVecVal(1 << (bits - 1), bits)
                    neg_one = z3.BitVecVal((1 << bits) - 1, bits)
                    p = z3.Or(p, b == z3.BitVecVal(0, bits), z3.And(a == int_min, b == neg_one))
                    res = a / b
                    if "exact" in flags:
                        p = z3.Or(p, z3.SRem(a, b) != z3.BitVecVal(0, bits))
                elif op == "urem":
                    p = z3.Or(p, b == z3.BitVecVal(0, bits))
                    res = z3.URem(a, b)
                elif op == "srem":
                    int_min = z3.BitVecVal(1 << (bits - 1), bits)
                    neg_one = z3.BitVecVal((1 << bits) - 1, bits)
                    p = z3.Or(p, b == z3.BitVecVal(0, bits), z3.And(a == int_min, b == neg_one))
                    res = z3.SRem(a, b)
                elif op == "shl":
                    p = z3.Or(p, z3.UGE(b, z3.BitVecVal(bits, bits)))
                    res = a << b
                    if "nuw" in flags:
                        p = z3.Or(p, z3.LShR(res, b) != a)
                    if "nsw" in flags:
                        p = z3.Or(p, (res >> b) != a)
                elif op == "lshr":
                    p = z3.Or(p, z3.UGE(b, z3.BitVecVal(bits, bits)))
                    res = z3.LShR(a, b)
                    if "exact" in flags:
                        p = z3.Or(p, (res << b) != a)
                elif op == "ashr":
                    p = z3.Or(p, z3.UGE(b, z3.BitVecVal(bits, bits)))
                    res = a >> b
                    if "exact" in flags:
                        p = z3.Or(p, (res << b) != a)
                elif op == "and":
                    res = a & b
                elif op == "or":
                    res = a | b
                elif op == "xor":
                    res = a ^ b
                else:
                    raise UnsupportedIRError(f"unexpected op: {insn}")
                cur_poison = z3.Or(cur_poison, p)
                env[dst] = res
                continue

            # --- icmp ---
            m = re.fullmatch(
                r"(%[A-Za-z0-9_.$-]+)\s*=\s*icmp\s+(eq|ne|ugt|uge|ult|ule|sgt|sge|slt|sle)\s+(i\d+)\s+([^,]+),\s*(.+)",
                insn,
            )
            if m:
                dst, pred, ty_s, a_s, b_s = m.groups()
                bits = int(ty_s[1:])
                a = parse_val(a_s, bits, env)
                b = parse_val(b_s, bits, env)
                cmp_b = {
                    "eq": a == b,
                    "ne": a != b,
                    "ugt": z3.UGT(a, b),
                    "uge": z3.UGE(a, b),
                    "ult": z3.ULT(a, b),
                    "ule": z3.ULE(a, b),
                    "sgt": a > b,
                    "sge": a >= b,
                    "slt": a < b,
                    "sle": a <= b,
                }[pred]
                env[dst] = z3.If(cmp_b, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1))
                continue

            # --- select ---
            m = re.fullmatch(
                r"(%[A-Za-z0-9_.$-]+)\s*=\s*select\s+i1\s+([^,]+),\s*(i\d+)\s+([^,]+),\s*(i\d+)\s+(.+)",
                insn,
            )
            if m:
                dst, c_s, t1, a_s, t2, b_s = m.groups()
                if t1 != t2:
                    raise UnsupportedIRError(f"select type mismatch: {insn}")
                bits = int(t1[1:])
                c = parse_val(c_s, 1, env)
                a = parse_val(a_s, bits, env)
                b = parse_val(b_s, bits, env)
                env[dst] = z3.If(c == z3.BitVecVal(1, 1), a, b)
                continue

            # --- casts: zext, sext, trunc ---
            m = re.fullmatch(
                r"(%[A-Za-z0-9_.$-]+)\s*=\s*(zext|sext|trunc)(?:\s+nneg)?\s+(i\d+)\s+(\S+)\s+to\s+(i\d+)",
                insn,
            )
            if m:
                dst, op, src_ty, tok, dst_ty = m.groups()
                sb, db = int(src_ty[1:]), int(dst_ty[1:])
                v = parse_val(tok, sb, env)
                if op == "zext":
                    if db <= sb:
                        raise UnsupportedIRError(f"bad zext width: {insn}")
                    env[dst] = z3.ZeroExt(db - sb, v)
                elif op == "sext":
                    if db <= sb:
                        raise UnsupportedIRError(f"bad sext width: {insn}")
                    env[dst] = z3.SignExt(db - sb, v)
                else:
                    if db >= sb:
                        raise UnsupportedIRError(f"bad trunc width: {insn}")
                    env[dst] = z3.Extract(db - 1, 0, v)
                continue

            # --- Nitpick trap / chain reset ---
            if re.fullmatch(r"call\s+void\s+@npk_chain_reset\([^)]*\)", insn):
                continue
            if re.fullmatch(r"call\s+void\s+@npk_trap\([^)]*\)", insn) or insn == "unreachable":
                cur_poison = z3.BoolVal(True)
                any_poison.append(z3.And(path_cond, cur_poison))
                continue

            # --- arithmetic that says whether it overflowed ---
            m = re.fullmatch(
                r"(%[A-Za-z0-9_.$-]+)\s*=\s*call\s+\{ i\d+, i1 \}\s+@llvm\.([su])(add|sub|mul)\.with\.overflow\.i(\d+)"
                r"\(i\d+ ([^,]+), i\d+ ([^)]+)\)", insn)
            if m:
                dst, sign, op, bits = m[1], m[2], m[3], int(m[4])
                a, b = parse_val(m[5], bits, env), parse_val(m[6], bits, env)
                over = {"sadd": signed_overflow_add, "uadd": unsigned_overflow_add,
                        "ssub": signed_overflow_sub, "usub": unsigned_overflow_sub,
                        "smul": signed_overflow_mul, "umul": unsigned_overflow_mul}[sign + op](a, b)
                env[dst] = ("pair", {"add": a + b, "sub": a - b, "mul": a * b}[op],
                            z3.If(over, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1)))
                continue

            # --- pure acyclic call to another function in the same IR ---
            m = re.fullmatch(r"(%[A-Za-z0-9_.$-]+)\s*=\s*call\s+(.+?)\s+(@\"[^\"]+\"|@[A-Za-z0-9_.$-]+)\(([^)]*)\)", insn)
            if m:
                dst, c_ret, callee, c_args_s = m.group(1), m.group(2).strip(), m.group(3), m.group(4).strip()
                if callee not in mod.funcs:
                    raise UnsupportedIRError(f"unsupported external call: {insn}")
                c_args = []
                if c_args_s:
                    for a in split_top_level(c_args_s):
                        am = re.match(r'^(.+?)\s+([^ ]+)$', a)
                        if not am:
                            raise UnsupportedIRError(f"bad call arg: {insn}")
                        ak = parse_type_bits(am.group(1).strip(), mod.structs)
                        atok = am.group(2).strip()
                        if ak[0] == "int":
                            c_args.append(parse_val(atok, ak[1], env))
                        elif ak[0] == "struct1":
                            sv = env.get(atok)
                            if not (isinstance(sv, tuple) and sv[0] == "struct1"):
                                raise UnsupportedIRError(f"bad struct1 call arg: {insn}")
                            c_args.append(sv[1])
                        else:
                            raise UnsupportedIRError(f"unsupported call arg type: {insn}")
                c_res, c_pois = translate_function(mod, callee, c_args, call_stack + (func_name,))
                cur_poison = z3.Or(cur_poison, c_pois)
                env[dst] = c_res
                continue

            # --- branches ---
            m = re.fullmatch(r"br\s+label\s+%([A-Za-z0-9_.$-]+)", insn)
            if m:
                incoming[m.group(1)].append((lbl, path_cond, cur_poison, dict(slots)))
                continue

            m = re.fullmatch(
                r"br\s+i1\s+([^,]+),\s*label\s+%([A-Za-z0-9_.$-]+),\s*label\s+%([A-Za-z0-9_.$-]+)",
                insn,
            )
            if m:
                cond_bv = parse_val(m.group(1), 1, env)
                is_true = cond_bv == z3.BitVecVal(1, 1)
                incoming[m.group(2)].append((lbl, z3.And(path_cond, is_true), cur_poison, dict(slots)))
                incoming[m.group(3)].append((lbl, z3.And(path_cond, z3.Not(is_true)), cur_poison, dict(slots)))
                continue

            # --- ret ---
            m = re.fullmatch(r"ret\s+(.+?)\s+([^ ]+)", insn)
            if m:
                rty, rtok = m.group(1).strip(), m.group(2).strip()
                rk = parse_type_bits(rty, mod.structs)
                if rk != ret_kind:
                    raise UnsupportedIRError(f"ret type mismatch: {insn}")
                if rk[0] == "int":
                    rval = parse_val(rtok, rk[1], env)
                elif rk[0] == "pair":
                    rv = env.get(rtok)
                    if not (isinstance(rv, tuple) and rv[0] == "pair"):
                        raise UnsupportedIRError(f"bad pair ret: {insn}")
                    rval = rv
                else:
                    raise UnsupportedIRError(f"unsupported ret type: {insn}")
                returns.append((path_cond, rval))
                any_poison.append(z3.And(path_cond, cur_poison))
                continue

            raise UnsupportedIRError(f"unsupported LLVM IR instruction in {func_name}: {insn}")

    if not returns:
        raise UnsupportedIRError(f"function {func_name} has no return")

    if ret_kind[0] == "pair":
        v0 = returns[0][1][1]
        v1 = returns[0][1][2]
        for pc, rv in returns[1:]:
            v0 = z3.If(pc, rv[1], v0)
            v1 = z3.If(pc, rv[2], v1)
        final_ret = ("pair", v0, v1)
    else:
        v0 = returns[0][1]
        for pc, rv in returns[1:]:
            v0 = z3.If(pc, rv, v0)
        final_ret = v0

    final_poison = z3.Or(*any_poison) if any_poison else z3.BoolVal(False)
    return final_ret, final_poison


def prove_claim(mod, label, func_name, args, preconds, spec_fn, mutant_fn):
    """Prove IR == spec_fn (and err_tag == 0, no poison) for all inputs satisfying
    preconds, and prove mutant_fn yields a concrete counterexample."""
    ret, poison = translate_function(mod, func_name, args)
    assert isinstance(ret, tuple) and ret[0] == "pair", (func_name, ret)
    val_bv, err_bv = ret[1], ret[2]

    # 1. Soundness proof: forall args. preconds => (!poison && err == 0 && val == spec)
    s = z3.Solver()
    for p in preconds:
        s.add(p)
    spec_bv = spec_fn(*args)
    s.add(z3.Or(poison, err_bv != z3.BitVecVal(0, err_bv.size()), val_bv != spec_bv))
    res = s.check()
    if res != z3.unsat:
        raise AssertionError(f"PROOF FAILED for {label}: counterexample {s.model()}")

    # 2. Mutation check: changing the formula MUST produce a counterexample (sat).
    sm = z3.Solver()
    for p in preconds:
        sm.add(p)
    mut_bv = mutant_fn(*args)
    sm.add(z3.Or(poison, err_bv != z3.BitVecVal(0, err_bv.size()), val_bv != mut_bv))
    mres = sm.check()
    if mres != z3.sat:
        raise AssertionError(f"MUTATION CHECK FAILED for {label}: mutant was not refuted ({mres})")


def self_test_translator():
    """Verify the translator rejects unsupported IR and detects poison."""
    bad_gep = IRModule("""
define i8 @bad_gep(ptr %p) {
entry:
  %q = getelementptr i8, ptr %p, i64 1
  ret i8 0
}
""")
    try:
        translate_function(bad_gep, "@bad_gep", [z3.BitVec("p", 64)])
        raise AssertionError("translator failed to reject getelementptr")
    except UnsupportedIRError:
        pass

    bad_loop = IRModule("""
define i8 @bad_loop(i8 %x) {
entry:
  br label %loop
loop:
  %c = icmp eq i8 %x, 0
  br i1 %c, label %exit, label %loop
exit:
  ret i8 %x
}
""")
    try:
        translate_function(bad_loop, "@bad_loop", [z3.BitVec("x", 8)])
        raise AssertionError("translator failed to reject loop")
    except UnsupportedIRError:
        pass

    # Poison checks: overshift, nsw overflow, inexact shift.
    poison_cases = [
        ("overshift", "define i8 @f(i8 %x) {\nentry:\n  %r = shl i8 %x, 8\n  ret i8 %r\n}"),
        ("add_nsw", "define i8 @f(i8 %x) {\nentry:\n  %r = add nsw i8 %x, 1\n  ret i8 %r\n}"),
        ("lshr_exact", "define i8 @f(i8 %x) {\nentry:\n  %r = lshr exact i8 %x, 1\n  ret i8 %r\n}"),
    ]
    for name, ir in poison_cases:
        m = IRModule(ir)
        x = z3.BitVec("x", 8)
        _, pois = translate_function(m, "@f", [x])
        s = z3.Solver()
        s.add(pois)
        assert s.check() == z3.sat, f"poison check {name} did not trigger"


def main():
    check_pinned_z3()
    if not IR_PATH.exists():
        print(f"AT-20 NOT RUN: {IR_PATH} missing (run scripts/build.sh src/npkasm.npk)")
        sys.exit(1)

    self_test_translator()

    ir_text = IR_PATH.read_text()
    # Sanity-check we are reading unoptimized IR emitted by npkc before opt.
    assert "alloca" in ir_text and "@npk_trap" in ir_text, "expected unoptimized npkc IR"
    mod = IRModule(ir_text)

    b01 = lambda v: z3.Or(v == z3.BitVecVal(0, 8), v == z3.BitVecVal(1, 8))
    b1 = lambda v: z3.Extract(0, 0, v)

    # 1. pack_rex (Intel SDM Vol 2A s.2.2.1: 0100 W R X B)
    w, r, x, b = [z3.BitVec(n, 8) for n in ("w", "r", "x", "b")]
    prove_claim(
        mod, "pack_rex", '@"npk.encoder_spec.pack_rex"',
        [w, r, x, b], [b01(w), b01(r), b01(x), b01(b)],
        lambda w, r, x, b: z3.Concat(z3.BitVecVal(0b0100, 4), b1(w), b1(r), b1(x), b1(b)),
        lambda w, r, x, b: z3.Concat(z3.BitVecVal(0b0100, 4), b1(w), b1(x), b1(r), b1(b)),
    )

    # 2. pack_modrm (Intel SDM Vol 2A s.2.1.3: mod[7:6] | reg[5:3] | rm[2:0])
    m_b, rg_b, rm_b = [z3.BitVec(n, 8) for n in ("mod", "reg", "rm")]
    prove_claim(
        mod, "pack_modrm", '@"npk.encoder_spec.pack_modrm"',
        [m_b, rg_b, rm_b], [],
        lambda m, g, rm: z3.Concat(z3.Extract(1, 0, m), z3.Extract(2, 0, g), z3.Extract(2, 0, rm)),
        lambda m, g, rm: z3.Concat(z3.Extract(1, 0, m), z3.Extract(2, 0, rm), z3.Extract(2, 0, g)),
    )

    # 3. pack_sib (Intel SDM Vol 2A s.2.1.3: scale[7:6] | index[5:3] | base[2:0])
    sc_b, ix_b, bs_b = [z3.BitVec(n, 8) for n in ("scale", "index", "base")]
    prove_claim(
        mod, "pack_sib", '@"npk.encoder_spec.pack_sib"',
        [sc_b, ix_b, bs_b], [],
        lambda sc, ix, bs: z3.Concat(z3.Extract(1, 0, sc), z3.Extract(2, 0, ix), z3.Extract(2, 0, bs)),
        lambda sc, ix, bs: z3.Concat(z3.Extract(1, 0, sc), z3.Extract(2, 0, bs), z3.Extract(2, 0, ix)),
    )

    # 4. pack_vex2 (Intel SDM Vol 2A s.2.3.5: C5 | ~R ~vvvv[3:0] L pp[1:0])
    vr, vvvv, vl, vpp = [z3.BitVec(n, 8) for n in ("vr", "vvvv", "vl", "vpp")]
    prove_claim(
        mod, "pack_vex2", '@"npk.encoder_spec.pack_vex2"',
        [vr, vvvv, vl, vpp], [b01(vr), b01(vl)],
        lambda vr, vvvv, vl, vpp: z3.Concat(
            z3.BitVecVal(0xC5, 8), ~b1(vr), ~z3.Extract(3, 0, vvvv), b1(vl), z3.Extract(1, 0, vpp)),
        lambda vr, vvvv, vl, vpp: z3.Concat(
            z3.BitVecVal(0xC5, 8), ~b1(vr), z3.Extract(3, 0, vvvv), b1(vl), z3.Extract(1, 0, vpp)),
    )

    # 5. pack_vex3 (Intel SDM Vol 2A s.2.3.5: C4 | ~R ~X ~B m[4:0] | W ~vvvv[3:0] L pp[1:0])
    vx, vb, vmap, vw = [z3.BitVec(n, 8) for n in ("vx", "vb", "vmap", "vw")]
    prove_claim(
        mod, "pack_vex3", '@"npk.encoder_spec.pack_vex3"',
        [vr, vx, vb, vmap, vw, vvvv, vl, vpp], [b01(vr), b01(vx), b01(vb), b01(vw), b01(vl)],
        lambda vr, vx, vb, vmap, vw, vvvv, vl, vpp: z3.Concat(
            z3.BitVecVal(0x00C4, 16),
            ~b1(vr), ~b1(vx), ~b1(vb), z3.Extract(4, 0, vmap),
            b1(vw), ~z3.Extract(3, 0, vvvv), b1(vl), z3.Extract(1, 0, vpp),
        ),
        lambda vr, vx, vb, vmap, vw, vvvv, vl, vpp: z3.Concat(
            z3.BitVecVal(0x00C4, 16),
            ~b1(vr), ~b1(vx), b1(vb), z3.Extract(4, 0, vmap),
            b1(vw), ~z3.Extract(3, 0, vvvv), b1(vl), z3.Extract(1, 0, vpp),
        ),
    )

    # 6. rex_reg_conflict (Intel SDM Vol 2A s.2.2.1.2: REX forbids AH/CH/DH/BH)
    has_rex = z3.BitVec("has_rex", 8)
    reg_v = z3.BitVec("reg_v", 64)
    # Valid Reg values: NO_REG (-1) or class*32 + index (0 <= class <= 8, 0 <= index <= 15).
    valid_reg = z3.Or(
        reg_v == z3.BitVecVal(-1 & ((1 << 64) - 1), 64),
        z3.And(reg_v >= 0, reg_v < 9 * 32, (reg_v & 31) < 16),
    )
    is_hi_spec = z3.And(reg_v >= 32, reg_v < 64)
    prove_claim(
        mod, "rex_reg_conflict", '@"npk.encoder_spec.rex_reg_conflict"',
        [has_rex, reg_v], [b01(has_rex), valid_reg],
        lambda hr, rv: z3.If(z3.And(hr == 1, is_hi_spec), z3.BitVecVal(1, 8), z3.BitVecVal(0, 8)),
        lambda hr, rv: z3.If(z3.And(hr == 1, rv >= 32, rv <= 64), z3.BitVecVal(1, 8), z3.BitVecVal(0, 8)),
    )

    # 7. reg_is_hi
    prove_claim(
        mod, "reg_is_hi", '@"npk.encoder_spec.reg_is_hi"',
        [reg_v], [valid_reg],
        lambda rv: z3.If(is_hi_spec, z3.BitVecVal(1, 8), z3.BitVecVal(0, 8)),
        lambda rv: z3.If(z3.And(rv >= 0, rv < 32), z3.BitVecVal(1, 8), z3.BitVecVal(0, 8)),
    )

    # 8-13. All 64-bit range tests (for all 2^64 bit patterns).
    v = z3.BitVec("v", 64)
    sz = z3.BitVec("sz", 64)
    bool8 = lambda c: z3.If(c, z3.BitVecVal(1, 8), z3.BitVecVal(0, 8))

    prove_claim(
        mod, "fits_i8", '@"npk.encoder_spec.fits_i8"',
        [v], [],
        lambda v: bool8(z3.SignExt(56, z3.Extract(7, 0, v)) == v),
        lambda v: bool8(z3.Or(z3.ULE(v, 128), z3.UGE(v, z3.BitVecVal(-128 & ((1 << 64) - 1), 64)))),
    )

    prove_claim(
        mod, "fits_i32s", '@"npk.encoder_spec.fits_i32s"',
        [v], [],
        lambda v: bool8(z3.SignExt(32, z3.Extract(31, 0, v)) == v),
        lambda v: bool8(z3.Or(z3.ULE(v, 0x80000000), z3.UGE(v, z3.BitVecVal(-0x80000000 & ((1 << 64) - 1), 64)))),
    )

    prove_claim(
        mod, "fits_u32", '@"npk.encoder_spec.fits_u32"',
        [v], [],
        lambda v: bool8(z3.Extract(63, 32, v) == z3.BitVecVal(0, 32)),
        lambda v: bool8(z3.ULE(v, 0xFFFFFFFE)),
    )

    prove_claim(
        mod, "fits_ib_signed", '@"npk.encoder_spec.fits_ib_signed"',
        [v, sz], [z3.Or(sz == 1, sz == 2, sz == 4, sz == 8)],
        lambda v, s: bool8(z3.If(
            s == 1,
            z3.Or(z3.Extract(63, 8, v) == z3.BitVecVal(0, 56), z3.SignExt(56, z3.Extract(7, 0, v)) == v),
            z3.SignExt(56, z3.Extract(7, 0, v)) == v,
        )),
        lambda v, s: bool8(z3.SignExt(56, z3.Extract(7, 0, v)) == v),
    )

    prove_claim(
        mod, "fits_u16", '@"npk.legacy_16_32.fits_u16"',
        [v], [],
        lambda v: bool8(z3.Extract(63, 16, v) == z3.BitVecVal(0, 48)),
        lambda v: bool8(z3.ULE(v, 0xFFFE)),
    )

    prove_claim(
        mod, "fits_i16", '@"npk.legacy_16_32.fits_i16"',
        [v], [],
        lambda v: bool8(z3.SignExt(48, z3.Extract(15, 0, v)) == v),
        lambda v: bool8(z3.Or(z3.ULE(v, 32768), z3.UGE(v, z3.BitVecVal(-32768 & ((1 << 64) - 1), 64)))),
    )

    prove_claim(
        mod, "fits_disp16", '@"npk.legacy_16_32.fits_disp16"',
        [v], [],
        lambda v: bool8(z3.Or(z3.Extract(63, 16, v) == z3.BitVecVal(0, 48),
                              z3.SignExt(48, z3.Extract(15, 0, v)) == v)),
        lambda v: bool8(z3.SignExt(48, z3.Extract(15, 0, v)) == v),
    )

    # 14. pack_rex2 (Intel APX s.3.1.1: M0 R4 X4 B4 W R3 X3 B3)
    m0, r5, x5, b5 = [z3.BitVec(n, 8) for n in ("m0", "r5", "x5", "b5")]
    bit = lambda v, n: z3.Extract(n, n, v)
    prove_claim(
        mod, "pack_rex2", '@"npk.encoder_spec.pack_rex2"',
        [m0, w, r5, x5, b5], [b01(m0), b01(w)],
        lambda m, w, r, x, b: z3.Concat(b1(m), bit(r, 4), bit(x, 4), bit(b, 4), b1(w), bit(r, 3), bit(x, 3), bit(b, 3)),
        lambda m, w, r, x, b: z3.Concat(b1(m), bit(r, 4), bit(b, 4), bit(x, 4), b1(w), bit(r, 3), bit(x, 3), bit(b, 3)),
    )

    # 15. pack_evex (Intel SDM Vol 2A s.2.7.1, APX s.3.1.2: 62 | ~R3 ~X3 ~B3 ~R4 B4 m[2:0] |
    # W ~v[3:0] ~X4 pp[1:0] | z L'L b ~V4 a[2:0]; `last` holds all of the third byte but V4)
    x4, b4, vreg, last = [z3.BitVec(n, 8) for n in ("x4", "b4", "vreg", "last")]
    evex = lambda v4: lambda r, x, b, x4, b4, m, w, v, pp, last: z3.Concat(
        z3.BitVecVal(0, 8),
        ~bit(r, 3), ~bit(x, 3), ~bit(b, 3), ~bit(r, 4), b1(b4), z3.Extract(2, 0, m),
        b1(w), ~z3.Extract(3, 0, v), ~b1(x4), z3.Extract(1, 0, pp),
        z3.Extract(7, 4, last), v4(v), z3.Extract(2, 0, last))
    prove_claim(
        mod, "pack_evex", '@"npk.encoder_spec.pack_evex"',
        [r5, x5, b5, x4, b4, vmap, w, vreg, vpp, last], [b01(x4), b01(b4), b01(w), bit(last, 3) == 0],
        evex(lambda v: ~bit(v, 4)), evex(lambda v: bit(v, 4)),
    )

    # 16-17. What an operand of 2, 4 or 8 bytes makes of a value.
    operand = lambda v, s: z3.If(s == 2, z3.SignExt(48, z3.Extract(15, 0, v)), z3.SignExt(32, z3.Extract(31, 0, v)))
    prove_claim(
        mod, "fits_signed_byte", '@"npk.x86_64.fits_signed_byte"',
        [v, sz], [z3.Or(sz == 2, sz == 4)],
        lambda v, s: bool8(z3.SignExt(56, z3.Extract(7, 0, v)) == operand(v, s)),
        lambda v, s: bool8(z3.SignExt(56, z3.Extract(7, 0, v)) == v),
    )
    prove_claim(
        mod, "wrapped", '@"npk.x86_64.wrapped"',
        [v, sz], [z3.Or(sz == 2, sz == 4)],
        operand, lambda v, s: z3.SignExt(32, z3.Extract(31, 0, v)),
    )

    # 18. address_fits: signed 32 bits in 64-bit addressing, signed or unsigned below it.
    prove_claim(
        mod, "address_fits", '@"npk.x86_64.address_fits"',
        [v, sz], [z3.Or(sz == 2, sz == 4, sz == 8)],
        lambda v, s: bool8(z3.If(
            s == 8, z3.SignExt(32, z3.Extract(31, 0, v)) == v,
            z3.If(s == 4, z3.And(v >= -0xFFFFFFFF, v <= 0xFFFFFFFF), z3.And(v >= -0xFFFF, v <= 0xFFFF)))),
        lambda v, s: bool8(z3.SignExt(32, z3.Extract(31, 0, v)) == v),
    )

    # 19. distance_trouble says nothing exactly when a field holds the distance: signed in
    # 64-bit code and in data, and up to once around for a branch in 16- and 32-bit code.
    branch, is_long = z3.BitVec("branch", 8), z3.BitVec("is_long", 8)
    signed = lambda v, s: z3.If(s == 1, z3.SignExt(56, z3.Extract(7, 0, v)), operand(v, s)) == v
    around = lambda v, s: z3.If(s == 2, z3.And(v >= -0xFFFF, v <= 0xFFFF), z3.And(v >= -0xFFFFFFFF, v <= 0xFFFFFFFF))
    ret, poison = translate_function(mod, '@"npk.x86_64.distance_trouble"', [v, sz, branch, is_long])
    for wide, answer in ((lambda s: z3.And(branch == 1, s != 1, z3.Or(is_long == 0, s == 2)), z3.unsat),
                         (lambda s: z3.And(branch == 1, z3.Or(is_long == 0, s == 2)), z3.sat)):
        s = z3.Solver()
        s.add(z3.Or(sz == 1, sz == 2, sz == 4), b01(branch), b01(is_long))
        s.add(z3.Or(poison, ret[2] != 0, (ret[1] == 0) != z3.If(wide(sz), around(v, sz), signed(v, sz))))
        assert s.check() == answer, "distance_trouble"

    print("AT-20 pass: 20 functions of the unoptimized LLVM IR do what Intel's manuals and the ranges say, "
          "for every input (Z3 4.16.0); 20 of 20 altered versions are refuted")


if __name__ == "__main__":
    main()
