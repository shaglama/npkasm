#!/usr/bin/env python3
"""Gate AT-25 (plan doc 05 section 3): the thin path.

One source with a macro call, data, a call to an external function and a
load from another section becomes an object. ld.lld links it with a C
object; the program prints one line and exits 7. The object's bytes and
relocations equal NASM's.

"Bytes" means each content section's bytes; npkasm adds .note.GNU-stack,
which NASM doesn't (doc 03 section 4.2, a class T difference), and no
other extra section is allowed. A missing tool means the gate has not
passed (doc 04 section 1).
"""

import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THIN = ROOT / "tests" / "thin"


def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)


def tool(name, version_args, want):
    r = run([name, *version_args])
    out = r.stdout + r.stderr
    if want not in out:
        print(f"AT-25 NOT RUN: {name} is not the pinned one (want {want!r} in its version, got {out.strip()!r})")
        sys.exit(1)
    return name


class ObjectFile:
    """Just enough ELF64 to compare two objects byte for byte."""

    def __init__(self, path):
        data = Path(path).read_bytes()
        assert data[:4] == b"\x7fELF" and data[4] == 2 and data[5] == 1, path
        (self.shoff,) = struct.unpack_from("<Q", data, 40)
        (shentsize, shnum, shstrndx) = struct.unpack_from("<HHH", data, 58)
        self.sections = []
        for i in range(shnum):
            at = self.shoff + i * shentsize
            name, typ, flags, addr, off, size, link, info, align, entsize = struct.unpack_from(
                "<IIQQQQIIQQ", data, at)
            self.sections.append(dict(name_off=name, type=typ, flags=flags, off=off,
                                      size=size, link=link, info=info, align=align,
                                      entsize=entsize, data=data[off:off + size] if typ != 8 else b""))
        shstr = self.sections[shstrndx]["data"]
        for s in self.sections:
            s["name"] = self._str(shstr, s["name_off"])
        self.symbols = []
        for s in self.sections:
            if s["type"] != 2:
                continue
            strtab = self.sections[s["link"]]["data"]
            for at in range(0, s["size"], 24):
                name, info, other, shndx, value, size = struct.unpack_from("<IBBHQQ", s["data"], at)
                self.symbols.append(dict(name=self._str(strtab, name), info=info, other=other, size=size,
                                         shndx=shndx, value=value))
        self.relocs = {}   # target section name -> sorted tuples
        for s in self.sections:
            if s["type"] != 4:
                continue
            target = self.sections[s["info"]]["name"]
            rows = []
            for at in range(0, s["size"], 24):
                off, info, addend = struct.unpack_from("<QQq", s["data"], at)
                sym = self.symbols[info >> 32]
                if sym["info"] & 0x0F == 3:      # a section symbol names its section
                    sym_name = "<" + self.sections[sym["shndx"]]["name"] + ">"
                else:
                    sym_name = sym["name"]
                rows.append((off, info & 0xFFFFFFFF, sym_name, addend))
            self.relocs[target] = sorted(rows)

    @staticmethod
    def _str(tab, off):
        end = tab.find(b"\0", off)
        return tab[off:end].decode("utf-8", "surrogateescape")

    def content(self):
        skip_types = {2, 3, 4}   # symtab, strtab, rela are compared by meaning
        out = {}
        for s in self.sections:
            if s["type"] in skip_types or s["type"] == 0:
                continue
            out[s["name"]] = (s["type"], s["flags"], s["size"], s["data"])
        return out


def main():
    nasm = tool("nasm", ["-v"], "3.01")
    clang = tool("clang-20", ["--version"], "20.1.8")
    lld = tool("ld.lld-20", ["--version"], "20.1.8")
    npkasm = ROOT / "build" / "npkasm"
    if not npkasm.exists():
        r = run(["scripts/build.sh", "src/npkasm.npk"], cwd=ROOT)
        if r.returncode != 0:
            print("AT-25 FAIL: npkasm doesn't build\n" + r.stdout + r.stderr)
            return 1
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for who, cmd in (("nasm", [nasm, "-f", "elf64", str(THIN / "thin.asm"), "-o", str(td / "nasm.o")]),
                         ("npkasm", [str(npkasm), "-felf64", str(THIN / "thin.asm"), "-o", str(td / "npkasm.o")])):
            r = run(cmd)
            if r.returncode != 0:
                print(f"AT-25 FAIL: {who} refused the thin source\n" + r.stdout + r.stderr)
                return 1
        want = ObjectFile(td / "nasm.o")
        got = ObjectFile(td / "npkasm.o")
        want_c, got_c = want.content(), got.content()
        for extra in sorted(set(got_c) - set(want_c) - {".note.GNU-stack"}):
            print(f"AT-25 FAIL: npkasm writes a section NASM doesn't: {extra}")
            return 1
        for name in sorted(want_c):
            if name not in got_c:
                print(f"AT-25 FAIL: npkasm has no section {name}")
                return 1
            if want_c[name] != got_c[name]:
                print(f"AT-25 FAIL: section {name} differs")
                print(f"  nasm:   type={want_c[name][0]} flags={want_c[name][1]:#x} "
                      f"size={want_c[name][2]} bytes={want_c[name][3].hex()}")
                print(f"  npkasm: type={got_c[name][0]} flags={got_c[name][1]:#x} "
                      f"size={got_c[name][2]} bytes={got_c[name][3].hex()}")
                return 1
        if want.relocs != got.relocs:
            print("AT-25 FAIL: relocations differ")
            for sec in sorted(set(want.relocs) | set(got.relocs)):
                print(f"  {sec}:")
                print(f"    nasm:   {want.relocs.get(sec)}")
                print(f"    npkasm: {got.relocs.get(sec)}")
            return 1
        # Link npkasm's object with the C object and run it.
        r = run([clang, "-ffreestanding", "-nostdlib", "-fno-stack-protector",
                 "-c", str(THIN / "main.c"), "-o", str(td / "main.o")])
        if r.returncode != 0:
            print("AT-25 FAIL: the C side doesn't compile\n" + r.stdout + r.stderr)
            return 1
        r = run([lld, "-static", str(td / "npkasm.o"), str(td / "main.o"),
                 "-o", str(td / "thin_prog")])
        if r.returncode != 0:
            print("AT-25 FAIL: ld.lld won't link npkasm's object\n" + r.stdout + r.stderr)
            return 1
        r = run([str(td / "thin_prog")])
        if r.stdout != "thin path ok\n" or r.returncode != 7:
            print(f"AT-25 FAIL: the program printed {r.stdout!r} and exited {r.returncode}, "
                  f"want 'thin path ok\\n' and 7")
            return 1
    print("AT-25 pass: bytes and relocations equal NASM's; the program prints its line and exits 7")
    return 0


if __name__ == "__main__":
    sys.exit(main())
