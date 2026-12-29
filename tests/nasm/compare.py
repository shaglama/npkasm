#!/usr/bin/env python3
"""Assembles small programs with npkasm and with NASM, and compares what comes out.

    compare.py [-v] [-k WORD] [FILE...]         (without a FILE, all in this folder)

Two results match when both tools refuse the program, or when both take it, the
files are the same, byte for byte, and the warnings stand on the same lines and
are of the same classes. What the messages say isn't compared, and npkasm is
told to leave out the .note.GNU-stack it adds.

A file is of one of two kinds. In the first, every program has a line of its
own, where | is a newline:

    ;lines bin -O0          the format, and options, for the lines below
    mov ax, 5|nop
    ~reach jmp $+0x90000000         meant to differ, and why
    ^incbin 't.asm', 5000           only the warnings are meant to differ

The word after ~ is one from the tables of docs/NASM.md, and each word there
has a program here. A program marked so fails when the tools agree, so that
the tables stay true.

In the second kind a program stands below a line `=== name`. One whose name
ends in ` bin` is assembled with -f bin, any other with -f elf64. In it,
`;file NAME: text` makes a file beside it (\\n in it is a newline), `;options ...`
gives both tools those on their command line, `;differs: reach` is ~reach, and
`;warnings differ` is ^.
"""
import argparse, collections, concurrent.futures, os, pathlib, re, shlex, struct, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NPKASM = os.environ.get("NPKASM", str(ROOT / "build/npkasm"))
NASM = os.environ.get("NASM", "nasm")
TIMEOUT = 5
HANGS = "nasm-hangs"        # NASM isn't run for these: npkasm just has to end properly
WARNING = re.compile(r"^t\.asm:(\d+):(?:\d+:)? warning: .*-w\+([a-z0-9-]+)\]", re.M)
Case = collections.namedtuple("Case", "label source fmt options code warnings")


def read_object(data):
    """An ELF64 object as ({section: ...}, {section: relocations}, symbols)."""
    shoff, shnum, shstr = struct.unpack_from("<Q", data, 40)[0], *struct.unpack_from("<HH", data, 60)
    heads = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + 64 * i) for i in range(shnum)]
    text = lambda base, at: data[base + at:data.index(b"\0", base + at)].decode("latin1")
    names = [text(heads[shstr][4], h[0]) for h in heads]
    sections, relocs, symbols = {}, {}, []
    for h in heads:
        if h[1] != 2:
            continue
        for k in range(h[5] // 24):
            name, info, other, index, value, size = struct.unpack_from("<IBBHQQ", data, h[4] + 24 * k)
            where = names[index] if 0 < index < shnum else {0: "UND", 0xfff1: "ABS", 0xfff2: "COM"}.get(index, index)
            shown = f"<{where}>" if info & 15 == 3 else text(heads[h[6]][4], name)
            symbols.append((shown, info, other, where, value, size))
    for name, h in zip(names, heads):
        if h[1] == 8:
            sections[name] = (h[5], h[2], h[8], h[1])
        elif h[1] in (1, 7, 14, 15, 16) and not name.startswith(".note.GNU"):
            sections[name] = (data[h[4]:h[4] + h[5]].hex(" "), h[2], h[8], h[1])
        elif h[1] == 4:
            entries = [struct.unpack_from("<QQq", data, h[4] + 24 * k) for k in range(h[5] // 24)]
            relocs[names[h[7]]] = sorted((o, i & 0xffffffff, symbols[i >> 32][0], a) for o, i, a in entries)
    return sections, relocs, sorted(s for s in symbols if s[0] and s[1] & 15 not in (3, 4))


def what_differs(a, b, fmt):
    if a == b:
        return ""
    if fmt == "bin":
        return f"\n   nasm:   {a.hex(' ')[:600]}\n   npkasm: {b.hex(' ')[:600]}"
    found = ""
    for what, x, y in zip(("sections", "relocations", "symbols"), read_object(a), read_object(b)):
        if x != y:
            found += f"{what}\n   nasm:   {str(x)[:700]}\n   npkasm: {str(y)[:700]}\n"
    at = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return found or (f"the files differ from byte {at}\n   nasm:   {len(a)} bytes, {a[at:at + 24].hex(' ')}"
                     f"\n   npkasm: {len(b)} bytes, {b[at:at + 24].hex(' ')}")


def assemble(tool, fmt, folder, out, options):
    try:
        r = subprocess.run([tool, "-f", fmt, *options, "-o", out, "t.asm"], cwd=folder, capture_output=True, timeout=TIMEOUT)
        return r.returncode, (r.stdout + r.stderr).decode("latin1").strip()
    except subprocess.TimeoutExpired:
        return "timeout", ""


def difference(source, fmt, options=(), nasm_too=True):
    """(what's different, how the warnings differ), either of them '' when nothing is."""
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder)
        (root / "t.asm").write_text(source, encoding="latin1")
        for m in re.finditer(r"^;file (\S+): ?(.*)$", source, flags=re.M):
            (root / m[1]).parent.mkdir(parents=True, exist_ok=True)
            (root / m[1]).write_text(m[2].replace("\\n", "\n"), encoding="latin1")
        said = re.search(r"^;options (.*)$", source, flags=re.M)
        options = [*options, *(shlex.split(said[1]) if said else [])]
        ours, we_said = assemble(NPKASM, fmt, folder, "k.o", ["--no-gnu-stack", *options])
        theirs, said = assemble(NASM, fmt, folder, "n.o", options) if nasm_too else ("timeout", "")
        messages = f"\n   nasm:   {said[:600]}\n   npkasm: {we_said[:600]}"
        if ours not in (0, 1):
            return f"npkasm ended with {ours}" + messages, ""
        if (theirs == 0) != (ours == 0):
            return f"nasm ended with {theirs} and npkasm with {ours}" + messages, ""
        if theirs != 0:
            return "" if theirs == 1 else f"nasm ended with {theirs}", ""
        n, k = sorted(WARNING.findall(said)), sorted(WARNING.findall(we_said))
        warned = "" if n == k else f"nasm warns {n}, npkasm {k}"
        return what_differs((root / "n.o").read_bytes(), (root / "k.o").read_bytes(), fmt), warned


def cases_of(path):
    text = pathlib.Path(path).read_text(encoding="latin1")
    name = pathlib.Path(path).name
    if not text.startswith(";lines"):
        parts = re.split(r"^=== ?(.*)\n", text, flags=re.M)[1:]
        for title, source in zip(parts[::2], parts[1::2]):
            code = re.search(r"^;differs: ?(\S+)", source, flags=re.M)
            yield Case(f"{name}: {title}", source, "bin" if title.endswith(" bin") else "elf64", (),
                       code and code[1], bool(re.search(r"^;warnings differ", source, flags=re.M)))
        return
    fmt, options = "bin", ()
    for number, line in enumerate(text.split("\n"), 1):
        if line.startswith(";lines "):
            _, fmt, *options = line.split()
        elif line and not line.startswith(";;"):
            m = re.fullmatch(r"(\^?)(?:~(\S+) )?(.*)", line)
            yield Case(f"{name}:{number}: {m[3]}", m[3].replace("|", "\n") + "\n", fmt, tuple(options), m[2], bool(m[1]))


def check(case):
    """(what's wrong, or '')"""
    found, warned = difference(case.source, case.fmt, case.options, case.code != HANGS)
    if case.code == HANGS or found.startswith("npkasm ended with"):
        return found if found.startswith("npkasm ended with") else ""
    if case.code:
        return "" if found else f"they agree now, so ~{case.code} can go"
    if found:
        return found
    if case.warnings:
        return "" if warned else "the warnings agree now, so ^ can go"
    return warned


def documented():
    """The words in the tables of docs/NASM.md."""
    return set(re.findall(r"^\| `([a-z0-9-]+)` \|", (ROOT / "docs/NASM.md").read_text(), flags=re.M))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("-k", default="", help="only the cases with this in their name")
    ap.add_argument("-v", action="store_true", help="say which cases are meant to differ")
    args = ap.parse_args()
    files = args.files or sorted(HERE.glob("*.txt"))
    work = [c for p in files for c in cases_of(p) if args.k in c.label]
    with concurrent.futures.ProcessPoolExecutor(min(os.cpu_count() or 2, 12)) as pool:
        results = list(pool.map(check, work, chunksize=16))
    failed = 0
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
    if not args.files and not args.k:
        for code in sorted(known - used):
            failed += 1
            print(f"FAIL docs/NASM.md tells of `{code}`, and no program here shows it")
    print(f"{'FAIL' if failed else 'PASS'}: {len(work)} programs, {failed} wrong, {sum(bool(c.code) for c in work)} meant to differ")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
