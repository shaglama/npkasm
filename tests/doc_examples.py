#!/usr/bin/env python3
"""The examples in README.md and docs: each ```nasm block has to assemble without a warning.

The words behind ```nasm say how: a format (elf64 unless there's one), and
`npkasm` when the block has something in it that NASM hasn't got. Any other
has to come out of NASM the same. `error` marks one that's meant to fail.
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "nasm"))
import compare

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGES = ["README.md", "docs/MANUAL.md", "docs/MACROS.md"]


def main():
    count = failed = 0
    for page in PAGES:
        text = (ROOT / page).read_text()
        for m in re.finditer(r"^```nasm ?([^\n]*)\n(.*?)^```$", text, flags=re.M | re.S):
            count += 1
            words, source = m[1].split(), m[2]
            fmt = next((w for w in words if w in compare.FORMATS), "elf64")
            found, warned = compare.difference(source, fmt, (), "npkasm" not in words)
            with compare.tempfile.TemporaryDirectory() as folder:
                root = pathlib.Path(folder)
                (root / "t.asm").write_text(source)
                ours = compare.assemble(compare.NPKASM, fmt, root, ["--no-gnu-stack"])
            wrong = "it should be refused" if "error" in words and ours.code == 0 else ""
            if "error" not in words:
                wrong = ours.messages if ours.code or ours.messages else "" if "npkasm" in words else found or warned
            if wrong:
                failed += 1
                print(f"FAIL {page}:{text.count(chr(10), 0, m.start()) + 1}: {wrong[:700]}")
    print(f"{'FAIL' if failed else 'PASS'}: {count} examples, {failed} wrong")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
