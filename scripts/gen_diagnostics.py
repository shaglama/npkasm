#!/usr/bin/env python3
"""Makes docs/DIAGNOSTICS.md, or checks it.

    gen_diagnostics.py              write the document
    gen_diagnostics.py --check      say whether every message has a program that
                                    brings it out, and the document is up to date

The messages, their severity and their warning class come from
src/contracts/diag_catalog.npk and src/source/warnings.npk; what they mean, and
the programs, from tests/diagnostics.txt. Each program is run in both cases.
"""
import collections, concurrent.futures, difflib, json, os, pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
NPKASM = os.environ.get("NPKASM", str(ROOT / "build/npkasm"))
DOCUMENT = ROOT / "docs/DIAGNOSTICS.md"
Example = collections.namedtuple("Example", "meaning options source")

PARTS = {
    "GEN": "Defects", "CLI": "Command line", "LIM": "Limits", "SRC": "Source files", "LEX": "Characters, numbers and strings",
    "MAC": "Preprocessor", "SYN": "Statements and symbols", "EXP": "Expressions", "EA": "Addresses", "STR": "Structures",
    "ABI": "`%proc`", "ENC": "Instructions", "LAY": "Layout", "REL": "Relocations", "OUT": "Output",
}

WITH_OTHERS = {"NPKASM-LIM-008", "NPKASM-MAC-007"}      # messages that can't come alone

HEAD = """\
# Diagnostics

Every message npkasm has, what it means, and a program that brings it out.
<!-- Made by scripts/gen_diagnostics.py from tests/diagnostics.txt and the source. Don't edit it here. -->

A message says where, how bad, what, and which one it is:

```
sum.asm:3:1: error: no form of this instruction takes these operands [NPKASM-ENC-001]
     3 | mov [rax], [rbx]
       | ^
```

For a macro expansion, the primary location points to the outer call. [`--json-diag`](MANUAL.md#warnings-and-errors)
includes the expansion trace. `-Xvc` writes places as `sum.asm(3,1)`, `-s` sends messages to standard output and `-Zfile` to a file.

| | |
|---|---|
| **error** | Assembly failed. See [exit codes and file cleanup](MANUAL.md#running-it) |
| **warning** | Assembly can continue. The message ends with its class, as in `-w+number-overflow` |
| **note** | Extra context, `%note` or, in JSON reports, messages from `--info` or `--trace-macro` |

## Warning classes

`-w-CLASS` (or `-Wno-CLASS`) turns a class off, `-w+CLASS` on, `-w+error=CLASS` (or `-Werror=CLASS`) makes
it an error, and `-w+error` all of them. In the source, `[warning -CLASS]`, `[warning +CLASS]`,
`[warning error=CLASS]` and `[warning *CLASS]` (as at the start) do the same from there on, and
`[warning push]` and `[warning pop]` go around a stretch of lines. A name's first words stand for all of its
kind: `pp` for every class that starts with `pp-`. `all` is every class there is. The names are NASM's where
NASM has the class; [NASM.md](NASM.md) lists the few of NASM's that npkasm never gives.

| Class | At the start | Messages |
|---|---|---|
"""


def catalog():
    """{code: (severity, class, text)} in the order of the document, and {class: (its state at the start, codes)}."""
    source = (ROOT / "src/contracts/diag_catalog.npk").read_text()
    table = (ROOT / "src/source/warnings.npk").read_text()
    numbers = {name: (part, int(n)) for name, part, n in re.findall(r"pub fixed int64:(\w+)\s*= ([A-Z]+) \+ (\d+)i64;", source)}
    code = {name: f"NPKASM-{part}-{n:03}" for name, (part, n) in numbers.items()}
    texts = source[source.index("func:diag_text"):source.index("func:code_name")]
    text = {}
    for names, said in re.findall(r'if \(([^)]*)\) \{ pass "((?:[^"\\]|\\.)*)"; \}', texts):
        for name in re.findall(r"code == (\w+)", names):
            text[name] = said.replace('\\"', '"')
    off = int(re.search(r"OFF_AT_FIRST = (\d+)i64", table)[1])
    rows = re.findall(r'WarnRow\{ code: (\w+), name: "([^"]+)" \}', table)
    classes = {}
    for i, (name, which) in enumerate(rows):
        state = "error" if name == "MAC_MIXED" else "on" if i < len(rows) - off else "off"
        classes.setdefault(which, (state, []))[1].append(code[name])
    of = {code[name]: which for name, which in rows}
    severity = {code[name]: "warning" if code[name] in of else "error" for name in numbers}
    for condition in re.findall(r"if \(([^)]*)\) \{ pass DiagSeverity.Note; \}", source):
        for name in re.findall(r"code == (\w+)", condition):
            severity[code[name]] = "note"
    severity.update({c: "error" for state, which in classes.values() if state == "error" for c in which})
    parts = list(PARTS)
    order = sorted(numbers, key=lambda n: (parts.index(numbers[n][0]), numbers[n][1]))
    return {code[n]: (severity[code[n]], of.get(code[n], ""), text.get(n, "")) for n in order}, classes


def examples():
    out = {}
    body = (ROOT / "tests/diagnostics.txt").read_text()
    for block in re.split(r"^=== ", body, flags=re.M)[1:]:
        head, rest = block.split("\n", 1)
        meaning, _, program = rest.partition("\n--- ")
        options, _, source = program.partition("\n")
        assert "NPKASM-" + head not in out, f"{head} is there twice"
        out["NPKASM-" + head] = Example(meaning.strip(), options.strip(), source.strip("\n") + "\n")
    return out


def raised(example):
    """What npkasm says of an example, as [(severity, code)]."""
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder)
        name = re.search(r"^;input (\S+)$", example.source, flags=re.M)
        if not name or name[1] == "plain":
            (root / (name[1] if name else "t.asm")).write_text(example.source.replace("\\0", "\0"))
        for m in re.finditer(r"^;file (\S+): ?(.*)$", example.source, flags=re.M):
            (root / m[1]).write_text(m[2].replace("\\n", "\n"))
        environment = {k: v for k, v in os.environ.items() if k != "NASMENV"}
        r = subprocess.run([NPKASM, *example.options.split(), name[1] if name else "t.asm"], cwd=root,
                           capture_output=True, text=True, errors="replace", timeout=60, env=environment)
        if "--json-diag" in example.options.split():
            return [(d["severity"].lower(), d["code"]) for d in json.loads(r.stderr)["diagnostics"]], r.stderr
        return re.findall(r"^(?:.*?: )??(error|warning|note): .*\[(NPKASM-\w+-\d+)", r.stderr, flags=re.M), r.stderr


def document(codes, classes, all_examples):
    out = [HEAD]
    link = lambda c: f"[{c[7:]}](#{c.lower()})"
    for name in sorted(classes):
        state, which = classes[name]
        out.append(f"| `{name}` | {state} | {' '.join(link(c) for c in which)} |\n")
    part = ""
    for code, (severity, name, text) in codes.items():
        if code.split("-")[1] != part:
            part = code.split("-")[1]
            out.append(f"\n## {PARTS[part]}\n")
        e = all_examples[code]
        kind = severity + (f" `{name}`" + {"on": "", "off": ", off at the start", "error": ""}[classes[name][0]] if name else "")
        out.append(f"\n### {code}\n\n**{text}** ({kind})\n\n{e.meaning}\n")
        if e.options != "!":
            source = re.sub(r"^;(input|file) .*\n", "", e.source, flags=re.M)
            shown = re.sub(r"^-f bin ?", "", e.options)
            before = f"\nWith `{shown}`:\n" if shown else ""
            if source.strip():
                out.append(f"{before}\n```nasm\n{source}```\n")
    return "".join(out)


def main():
    check = sys.argv[1:] == ["--check"]
    codes, classes = catalog()
    found = examples()
    wrong = [f"{c}: no program in tests/diagnostics.txt" for c in codes if c not in found]
    wrong += [f"{c}: npkasm has no such message" for c in found if c not in codes]
    wrong += [f"{c}: no text in the catalog" for c, row in codes.items() if not row[2]]
    run = {c: e for c, e in found.items() if e.options != "!"}
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        for (code, e), (said, output) in zip(run.items(), pool.map(raised, run.values())):
            if (codes.get(code, [""])[0], code) not in said:
                wrong.append(f"{code}: its program gives {said}\n{output[:600]}")
            elif len({c for _, c in said}) > 1 and code not in WITH_OTHERS:
                wrong.append(f"{code}: its program gives other messages too: {sorted({c for _, c in said} - {code})}")
    if not wrong:
        text = document(codes, classes, found)
        if check and text != DOCUMENT.read_text():
            wrong.append("docs/DIAGNOSTICS.md is out of date: run scripts/gen_diagnostics.py\n" + "".join(
                list(difflib.unified_diff(DOCUMENT.read_text().splitlines(1), text.splitlines(1), "the file", "as it should be"))[:20]))
        elif not check:
            DOCUMENT.write_text(text)
    print("\n".join(wrong))
    print(f"{'FAIL' if wrong else 'PASS'}: {len(codes)} messages, {len(run)} of them with a program that gives them, {len(wrong)} wrong")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
