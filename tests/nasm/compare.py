#!/usr/bin/env python3
"""Assembles small programs with npkasm and with NASM, and compares what comes out.

    compare.py [-v] [-k WORD] [-w] [--as FORMAT,... [--every N]] [FILE...]      (without a FILE, all in this folder)

Two results match when both tools refuse the program, or when both take it, the
files and what's printed are the same, byte for byte, and the warnings stand on
the same lines and are of the same classes. What the messages say isn't compared, and npkasm is
told to leave out the .note.GNU-stack it adds.

With -w both tools give every warning they have, also those that are off
unless asked for; what npkasm has beyond NASM's (OWN) aside.

--as takes the programs through other output formats than their own: every
program in every one of them, or with --every N each Nth. Most make no
difference between formats, and so it finds what does.

A file is of one of two kinds. In the first, every program has a line of its
own, where | is a newline:

    ;lines bin -O0          the format, and options, for the lines below; bin,elf64 for both
    mov ax, 5|nop
    ~reach jmp $+0x90000000         meant to differ, and why
    ^incbin 't.asm', 5000           only the warnings are meant to differ
    ~branch-number[elf32,elfx32] jmp 5      meant to differ with --as and one of these, but not as it is here; ^[elf32] likewise,
                                    and there can be several with different formats

The word after ~ is one from the tables of docs/NASM.md, and each word there
has a program here. A program marked so fails when the tools agree, so that
the tables stay true.

In the second kind a program stands below a line `=== name`. One whose name
ends in ` bin` or another format's name is assembled into that, any other with
-f elf64. In it, `;file NAME: text` makes a file beside it (\\n in it is a
newline), `;link NAME: target` makes a symbolic link, `;options ...` gives both tools those on their command line,
`;differs: reach` is ~reach, `;differs[elf32]: reach` is ~reach[elf32], and
`;warnings differ` is ^.
"""
import argparse, collections, concurrent.futures, difflib, itertools, multiprocessing, os, pathlib, re, resource, shlex, struct, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NPKASM = os.environ.get("NPKASM", str(ROOT / "build/npkasm"))
NASM = os.environ.get("NASM", "nasm")
TIMEOUT = 60                # enough for the slowest on a busy machine: it only ends what never would
MEMORY = 3 << 30            # for each: NASM can fill whatever there is
OWN = {"orphan-local", "relax-limit", "pp-context-open", "struc-open"}
EVERY = []                  # the options of -w
OTHERS = []                 # the formats of --as
INCLUDED = []               # whether --included was said
REFUSED = []                # what the tools said when both refused the last program
HANGS = "nasm-hangs"        # NASM isn't run for these: npkasm just has to end properly
BY_CHANCE = {"macho-keep", "borland-untyped"}  # NASM reads memory it never set for these, so now and then it's right
WARNING = re.compile(r"^([^:\n]+:\d+):(?:\d+:)? warning: .*-w\+([a-z0-9-]+)\]", re.M)
Case = collections.namedtuple("Case", "label source fmt options code warnings")
FORMATS = {"bin", "elf32", "elf64", "elfx32", "coff", "win32", "win64", "macho32", "macho64", "aout", "aoutb", "as86", "obj", "obj2"}
COFF = {"coff", "win32", "win64"}
MACHO = {"macho32", "macho64"}
OMF = {"obj", "obj2"}


def read_object(data):
    """An ELF object as ({section: ...}, {section: relocations}, symbols)."""
    wide = data[4] == 2
    shoff, shnum, shstr = struct.unpack_from("<Q" if wide else "<I", data, 40 if wide else 32)[0], *struct.unpack_from("<HH", data, 60 if wide else 48)
    heads = [struct.unpack_from("<IIQQQQIIQQ" if wide else "<10I", data, shoff + (64 if wide else 40) * i) for i in range(shnum)]
    text = lambda base, at: data[base + at:data.index(b"\0", base + at)].decode("latin1")
    names = [text(heads[shstr][4], h[0]) for h in heads]
    sections, relocs, symbols = {}, {}, []
    for h in heads:
        if h[1] != 2:
            continue
        for k in range(h[5] // h[9]):
            if wide:
                name, info, other, index, value, size = struct.unpack_from("<IBBHQQ", data, h[4] + 24 * k)
            else:
                name, value, size, info, other, index = struct.unpack_from("<IIIBBH", data, h[4] + 16 * k)
            where = names[index] if 0 < index < shnum else {0: "UND", 0xfff1: "ABS", 0xfff2: "COM"}.get(index, index)
            shown = f"<{where}>" if info & 15 == 3 else text(heads[h[6]][4], name)
            symbols.append((shown, info, other, where, value, size))
    for name, h in zip(names, heads):
        if h[1] == 8:
            sections[name] = (h[5], h[2], h[8], h[1])
        elif h[1] in (1, 7, 14, 15, 16) and not name.startswith(".note.GNU"):
            sections[name] = (data[h[4]:h[4] + h[5]].hex(" "), h[2], h[8], h[1])
        elif h[1] in (4, 9):
            layout, shift = {24: ("<QQq", 32), 12: ("<IIi", 8), 8: ("<II", 8)}[h[9]]
            entries = [(*struct.unpack_from(layout, data, h[4] + h[9] * k), 0)[:3] for k in range(h[5] // h[9])]
            relocs[names[h[7]]] = sorted((o, i & (1 << shift) - 1, symbols[i >> shift][0], a) for o, i, a in entries)
    return sections, relocs, sorted(s for s in symbols if s[0] and s[1] & 15 not in (3, 4))


def read_codeview(data):
    """The parts of a .debug$S section, without the assembler's name, which is each one's own."""
    parts, at = [data[:4]], 4
    while at < len(data):
        kind, size = struct.unpack_from("<II", data, at)
        body, at = data[at + 8:at + 8 + size], at + 8 + (size + 3 & ~3)
        if kind != 0xf1:
            parts.append((hex(kind), body.hex(" ") if kind != 0xf3 else body))
            continue
        p = 0
        while p < size:
            length, record = struct.unpack_from("<HH", body, p)
            rest = body[p + 4:p + 2 + length]
            parts.append((hex(record), rest[:12] if record == 0x1116 else rest))
            p += 2 + length
    return parts


def read_coff(data):
    """A COFF object as ({section: ...}, {section: relocations}, symbols)."""
    count, table, total = struct.unpack_from("<H", data, 2)[0], *struct.unpack_from("<II", data, 8)
    strings = data[table + 18 * total:]
    text = lambda base, at: base[at:base.index(b"\0", at)].decode("latin1")
    short = lambda b: text(strings, struct.unpack("<I", b[4:])[0]) if b[:4] == bytes(4) else b.rstrip(b"\0").decode("latin1")
    names, symbols, i = {}, [], 0
    while i < total:
        name, value, section, kind, storage, more = struct.unpack_from("<8sIhHBB", data, table + 18 * i)
        aux = data[table + 18 * (i + 1):table + 18 * (i + 1 + more)]
        names[i] = short(name)
        symbols.append((names[i], value, section, kind, storage, b"" if names[i] == ".debug$S" else aux))
        i += 1 + more
    sections, relocs = {}, {}
    for k in range(count):
        name, _, _, size, raw, rel, _, n, _, flags = struct.unpack_from("<8sIIIIIIHHI", data, 20 + 40 * k)
        name = f"{k + 1} {name.rstrip(bytes(1)).decode('latin1')}"
        content = data[raw:raw + size] if raw else size
        debug = name.endswith(".debug$S")
        sections[name] = (read_codeview(content) if debug else content.hex(" ") if raw else size, hex(flags))
        entries = [struct.unpack_from("<IIH", data, rel + 10 * r) for r in range(n)]
        relocs[name] = [(0 if debug else at, names.get(sym, sym), kind) for at, sym, kind in entries]
    return sections, relocs, symbols


def read_macho(data):
    """A Mach-O object as ({section: ...}, {section: relocations}, symbols), and its header's commands."""
    wide = data[0] == 0xcf
    at, commands = (32 if wide else 28), [struct.unpack_from("<7I", data)]
    sections, relocs, symbols, found = {}, {}, [], []
    for _ in range(commands[0][4]):
        kind, size = struct.unpack_from("<II", data, at)
        head, one = (72, 80) if wide else (56, 68)
        commands.append((kind, data[at + 8:at + (head if kind in (1, 25) else size)].hex(" ")))
        if kind in (1, 25):
            for k in range(struct.unpack_from("<I", data, at + head - 8)[0]):
                found.append(struct.unpack_from("<16s16sQQ8I" if wide else "<16s16s9I", data, at + head + one * k))
        elif kind == 2:
            table, count, text, length = struct.unpack_from("<4I", data, at + 8)
            strings = data[text:text + length]
            for i in range(count):
                name, *rest = struct.unpack_from("<IBBHQ" if wide else "<IBBHI", data, table + (16 if wide else 12) * i)
                symbols.append((strings[name:strings.index(b"\0", name)].decode("latin1"), *rest))
        at += size
    for k, (name, segment, address, size, offset, align, start, count, *flags) in enumerate(found, 1):
        name = f"{k} {segment.rstrip(bytes(1)).decode('latin1')},{name.rstrip(bytes(1)).decode('latin1')}"
        sections[name] = data[offset:offset + size].hex(" ") if offset else size, hex(address), align, *map(hex, flags)
        entries = [struct.unpack_from("<iI", data, start + 8 * r) for r in range(count)]
        relocs[name] = [(hex(a), symbols[b & 0xffffff][0] if b >> 27 & 1 else b & 0xffffff, b >> 24 & 7, b >> 28) for a, b in entries]
    return sections, relocs, symbols, commands


def read_aout(data):
    """An a.out object as its header, its bytes, its relocations and its symbols."""
    head = struct.unpack_from("<8I", data)
    at, parts = 32, []
    for size in (head[1], head[2]):
        parts.append(data[at:at + size].hex(" "))
        at += size
    relocs = [struct.unpack_from("<II", data, at + 8 * i) for i in range((head[6] + head[7]) // 8)]
    at += head[6] + head[7]
    strings, symbols = data[at + head[4]:], []
    for i in range(head[4] // 12):
        name, *rest = struct.unpack_from("<IBBHI", data, at + 12 * i)
        symbols.append((strings[name:strings.index(b"\0", name)].decode("latin1"), *rest))
    return [hex(x) for x in head], parts, [(hex(a), hex(b)) for a, b in relocs], symbols, strings


def read_omf(data):
    """An OMF object's records, each on a line."""
    at, lines = 0, []
    while at < len(data):
        kind, size = struct.unpack_from("<BH", data, at)
        body = data[at + 3:at + 2 + size]
        lines.append(f"{kind:#x}{'' if sum(data[at:at + 3 + size]) % 256 == 0 else ' (its checksum is wrong)'}: "
                     + (repr(body) if kind in (0x80, 0x88, 0x8C, 0x90, 0x96, 0xB0) else body.hex(" ")))
        at += 3 + size
    return lines


def what_differs(a, b, fmt):
    if a == b:
        return ""
    if fmt in ("obj", "obj2") and a and b:
        return "\n".join(f"record\n   nasm:   {x[:500]}\n   npkasm: {y[:500]}" for x, y in itertools.zip_longest(read_omf(a), read_omf(b), fillvalue="none") if x != y)
    if fmt in ("aout", "aoutb") and a and b:
        parts = list(zip(("header", "sections", "relocations", "symbols", "strings"), read_aout(a), read_aout(b)))
        return "".join(f"{what}\n   nasm:   {str(x)[:700]}\n   npkasm: {str(y)[:700]}\n" for what, x, y in parts if x != y)
    if fmt in MACHO and a and b:
        parts = list(zip(("sections", "relocations", "symbols", "commands"), read_macho(a), read_macho(b)))
        found = "".join(f"{what}\n   nasm:   {str(x)[:900]}\n   npkasm: {str(y)[:900]}\n" for what, x, y in parts if x != y)
        if found:
            return found
    if fmt in COFF and a and b:
        parts = list(zip(("sections", "relocations", "symbols"), read_coff(a), read_coff(b)))
        found = "".join(f"{what}\n   nasm:   {str(x)[:900]}\n   npkasm: {str(y)[:900]}\n" for what, x, y in parts if x != y)
        if found or b".debug$S" in a:
            return found
    if fmt == "bin":
        return f"\n   nasm:   {a.hex(' ')[:600]}\n   npkasm: {b.hex(' ')[:600]}"
    found = ""
    elf = a[:4] == b[:4] == b"\x7fELF"
    for what, x, y in zip(("sections", "relocations", "symbols"), read_object(a), read_object(b)) if elf else ():
        if x != y:
            found += f"{what}\n   nasm:   {str(x)[:700]}\n   npkasm: {str(y)[:700]}\n"
    at = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return found or (f"the files differ from byte {at}\n   nasm:   {len(a)} bytes, {a[at:at + 24].hex(' ')}"
                     f"\n   npkasm: {len(b)} bytes, {b[at:at + 24].hex(' ')}")


Run = collections.namedtuple("Run", "code messages output printed files")


def assemble(tool, fmt, root, options):
    """What comes of t.asm in the folder `root`, which is left as it was."""
    before = {p.name for p in root.iterdir()}
    try:
        r = subprocess.run([tool, "-f", fmt, *options, "-o", "t.o", "t.asm"], cwd=root, capture_output=True, timeout=TIMEOUT)
        result = r.returncode, r.stderr.decode("latin1").strip(), r.stdout
    except subprocess.TimeoutExpired:
        result = "timeout", "", b""
    made = {}
    for p in root.iterdir():
        if p.name not in before and p.is_file():
            made[p.name] = p.read_bytes()
            p.unlink()
    output = made.pop("t.o", b"")
    if fmt in COFF and tool == NASM:
        output = output[:4] + bytes(4) + output[8:]     # the time, which npkasm leaves 0
    if fmt in ("obj", "obj2") and output:                # who made it stands in the second record
        first = 3 + struct.unpack_from("<H", output, 1)[0]
        output = output[:first] + output[first + 3 + struct.unpack_from("<H", output, first + 1)[0]:]
    return Run(result[0], result[1], output, result[2], made)


def noise(source, line, name):
    """What only -w brings out of NASM: its struc and alignb use a warning's old name, and the rest say nothing useful."""
    text = source.split("\n")[int(line[6:]) - 1] if line.startswith("t.asm:") else ""
    return (name == "unknown-warning" and re.search(r"endstruc|alignb", source) or name == "pragma-empty" or
            name.startswith("reloc-") and "section .bss" in source or name == "label-redef" and re.match(r"\.$|extern", text))


def difference(source, fmt, options=(), nasm_too=True):
    """(what's different, how the warnings differ), either of them '' when nothing is."""
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder)
        (root / "t.asm").write_text(source, encoding="latin1")
        if INCLUDED:
            (root / "t.asm").rename(root / "t.inc")
            (root / "t.asm").write_text('%include "t.inc"\n')
        for m in re.finditer(r"^;file (\S+): ?(.*)$", source, flags=re.M):
            (root / m[1]).parent.mkdir(parents=True, exist_ok=True)
            (root / m[1]).write_text(m[2].replace("\\n", "\n"), encoding="latin1")
        for m in re.finditer(r"^;link (\S+): ?(.*)$", source, flags=re.M):
            (root / m[1]).parent.mkdir(parents=True, exist_ok=True)
            (root / m[1]).symlink_to(m[2])
        said = re.search(r"^;options (.*)$", source, flags=re.M)
        options = [*EVERY, *options, *(shlex.split(said[1]) if said else [])]
        if OTHERS and fmt in COFF | {"obj2"}:       # NASM would take labels for undefined without, or crash
            options = ["--before", "section TEXT32" if fmt == "obj2" else "section .text", *options]
        ours = assemble(NPKASM, fmt, root, ["--no-gnu-stack", *options])
        theirs = assemble(NASM, fmt, root, options) if nasm_too else Run("timeout", "", b"", b"", {})
    messages = f"\n   nasm:   {theirs.messages[:600]}\n   npkasm: {ours.messages[:600]}"
    if OTHERS and fmt not in COFF and "-g" in options:
        return "", ""           # DWARF, which isn't NASM's
    if OTHERS and ours.code == 2 and theirs.code == 1:
        return "", ""           # options that this format hasn't got
    if ours.code not in (0, 1):
        return f"npkasm ended with {ours.code}" + messages, ""
    if (theirs.code == 0) != (ours.code == 0):
        return f"nasm ended with {theirs.code} and npkasm with {ours.code}" + messages, ""
    if theirs.code != 0:
        REFUSED[:] = [messages]
        return "" if theirs.code == 1 else f"nasm ended with {theirs.code}", ""
    n, k = sorted(WARNING.findall(theirs.messages)), sorted(WARNING.findall(ours.messages))
    if fmt in MACHO | {"aout", "aoutb", "as86"}:         # NASM says of each item, and for Mach-O twice, that .bss can't hold it
        n, k = [w for i, w in enumerate(n) if w not in n[:i]], [w for i, w in enumerate(k) if w not in k[:i]]
    if EVERY:
        n, k = [w for w in n if not noise(source, *w)], [w for w in k if w[1] not in OWN and not noise(source, *w)]
    if OTHERS and fmt in COFF | {"obj", "obj2"}:         # npkasm warns of a section's words that the format doesn't know, and NASM doesn't
        of_section = lambda w: w[1] == "other" and re.search(r"\b(section|segment)\b", source.split("\n")[int(w[0][6:]) - 1])
        n, k = [w for w in n if not of_section(w)], [w for w in k if not of_section(w)]
    warned = "" if n == k else f"nasm warns {n}, npkasm {k}"
    found = what_differs(theirs.output, ours.output, fmt)
    for what, a, b in [("standard output", theirs.printed, ours.printed),
                       *((name, theirs.files.get(name), ours.files.get(name)) for name in sorted({*theirs.files, *ours.files}))]:
        if a != b:
            lines = [(x or b"").decode("latin1").split("\n") for x in (a, b)]
            found += f"\n   {what}\n" + "\n".join(list(difflib.unified_diff(*lines, "nasm", "npkasm", lineterm="", n=0))[:20])
    return found, warned


def cases_of(path, others=()):
    """The programs of a file, each in its own formats or in `others`."""
    text = pathlib.Path(path).read_text(encoding="latin1")
    name = pathlib.Path(path).name

    def mark(said, where, fmt):
        """What a mark comes to in a format: one without [formats] is meant for the program's own, and excuses it in any other."""
        return said if (fmt in where.split(",") if where else said) else None

    if not text.startswith(";lines"):
        parts = re.split(r"^=== ?(.*)\n", text, flags=re.M)[1:]
        for title, source in zip(parts[::2], parts[1::2]):
            code = re.search(r"^;differs(?:\[([\w,]+)\])?: ?(\S+)", source, flags=re.M)
            own = title.split()[-1] if title.split()[-1] in FORMATS else "elf64"
            quiet = bool(re.search(r"^;warnings differ", source, flags=re.M))
            for fmt in others or [own]:
                yield Case(f"{name}: {title}{f' [{fmt}]' if others else ''}", source, fmt, (), code and mark(code[2], code[1], fmt), quiet)
        return
    formats, options = ["bin"], ()
    for number, line in enumerate(text.split("\n"), 1):
        if line.startswith(";lines "):
            formats, *options = line.split()[1:]
            own = formats.split(",")
            formats = others or own
            if "-g" in options:         # what debug information there is goes by the format
                formats = [f for f in formats if any(f in kin and own[0] in kin for kin in (COFF, OMF, FORMATS - COFF - OMF))]
        elif line and not line.startswith(";;"):
            m = re.fullmatch(r"(?:(\^)(?:\[([\w,]+)\] )?)?((?:~[\w-]+(?:\[[\w,]+\])? )*)(.*)", line)
            words = re.findall(r"~([\w-]+)(?:\[([\w,]+)\])?", m[3])
            for fmt in formats:
                label = f"{name}:{number}{f'[{fmt}]' if others or len(formats) > 1 else ''}: {m[4]}"
                code = next((c for w, where in words if (c := mark(w, where, fmt))), None)
                yield Case(label, m[4].replace("|", "\n") + "\n", fmt, tuple(options), code, bool(mark(m[1], m[2], fmt)))


def check(case):
    """(what's wrong, or '')"""
    REFUSED.clear()
    found, warned = difference(case.source, case.fmt, case.options, case.code != HANGS)
    if case.code == HANGS or found.startswith("npkasm ended with"):
        return found if found.startswith("npkasm ended with") else ""
    if case.code:
        return "" if found or OTHERS or case.code in BY_CHANCE and not REFUSED else f"they agree now, so ~{case.code} can go" + "".join(REFUSED)
    if found:
        return found
    if case.warnings:
        return "" if warned or OTHERS else "the warnings agree now, so ^ can go"
    return warned


def documented():
    """The words in the tables of docs/NASM.md."""
    return set(re.findall(r"^\| `([a-z0-9-]+)` \|", (ROOT / "docs/NASM.md").read_text(), flags=re.M))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("-k", default="", help="only the cases with this in their name")
    ap.add_argument("-v", action="store_true", help="say which cases are meant to differ")
    ap.add_argument("-w", action="store_true", help="with -w+all")
    ap.add_argument("--as", dest="others", default="", metavar="FORMAT,...", help="in these formats, whatever a program's own is")
    ap.add_argument("--every", type=int, default=1, metavar="N", help="only each Nth program")
    ap.add_argument("--included", action="store_true", help="each program in a file that another includes")
    args = ap.parse_args()
    INCLUDED.extend([True] if args.included else [])
    OTHERS.extend(args.others.split(",") if args.others else [])
    EVERY.extend(["-w+all"] if args.w else [])
    files = args.files or sorted(HERE.glob("*.txt"))
    work = [c for p in files for c in cases_of(p, OTHERS) if args.k in c.label]
    if args.every > 1:
        work = [c for i, c in enumerate(work) if i // max(1, len(OTHERS)) % args.every == 0]
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, resource.getrlimit(resource.RLIMIT_AS)[1]))
    with concurrent.futures.ProcessPoolExecutor(min(os.cpu_count() or 2, 12), multiprocessing.get_context("fork")) as pool:
        results = list(pool.map(check, work, chunksize=16))
    failed = 0
    for p in files:
        if not any(True for _ in cases_of(p)):
            failed += 1
            print(f"FAIL {p}: no programs in it")
    for case, wrong in zip(work, results):
        if wrong:
            failed += 1
            print(f"FAIL {case.label.rstrip()}: {wrong}")
        elif args.v and case.code:
            print(f"differs ({case.code}) {case.label.rstrip()}")
    known, used = documented(), {c.code for c in work if c.code}
    for code in sorted(used - known):
        failed += 1
        print(f"FAIL docs/NASM.md says nothing of `{code}`")
    if not args.files and not args.k and not OTHERS and args.every == 1:
        for code in sorted(known - used):
            failed += 1
            print(f"FAIL docs/NASM.md tells of `{code}`, and no program here shows it")
    print(f"{'FAIL' if failed else 'PASS'}: {len(work)} programs, {failed} wrong, {sum(bool(c.code) for c in work)} meant to differ")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
