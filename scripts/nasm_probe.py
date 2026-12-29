"""Asks NASM what bytes it makes of many single lines at once.

NASM is used as a black box: lines go in, a listing comes out. A line it
refuses is taken out and the rest assembled again, so one run answers for
thousands of lines.
"""
import concurrent.futures, os, pathlib, re, subprocess, tempfile

LIST_LINE = re.compile(r"^ *(\d+) ([0-9A-F]{8}) (\S+)")


def assemble(lines, bits, options=(), cpu="default"):
    """{index: bytes} for the lines NASM accepts, and {index: message} for the others."""
    live = dict(enumerate(lines))
    errors = {}
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        for _ in range(12):
            body = "\n".join(live.get(i, "") for i in range(len(lines)))
            (folder / "p.asm").write_text(f"\n{body}\n")
            r = subprocess.run(["nasm", "-f", "bin", "-w-all", "-o", "p.bin", "-l", "p.lst", "--limit-errors", "0",
                                "--before", f"bits {bits}", "--before", f"cpu {cpu}", *options, "p.asm"], cwd=folder, capture_output=True, text=True, errors="replace")
            bad = {}
            for m in re.finditer(r"^p\.asm:(\d+): (?:error|panic|fatal): (.*)", r.stderr, re.M):
                bad.setdefault(int(m[1]) - 2, m[2])
            if r.returncode == 0:
                break
            if not bad:
                raise RuntimeError(r.stderr[:2000])
            for i, message in bad.items():
                errors[i] = message
                live.pop(i, None)
        else:
            raise RuntimeError("NASM keeps finding new errors")
        out, last = {}, None
        for line in (folder / "p.lst").read_text(errors="replace").splitlines():
            m = LIST_LINE.match(line)
            if m:
                out[int(m[1]) - 2] = out.get(int(m[1]) - 2, "") + re.sub(r"[^0-9A-F]", "", m[3])
        return {i: bytes.fromhex(h) for i, h in out.items() if i in live}, errors


def assemble_all(lines, bits, options=(), chunk=1500, cpu="default"):
    """The same for any number of lines, in pieces side by side."""
    pieces = [(k, lines[k:k + chunk]) for k in range(0, len(lines), chunk)]
    good, bad = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max(1, (os.cpu_count() or 2) * 3 // 4)) as pool:
        for (start, _), (g, b) in zip(pieces, pool.map(lambda p: assemble(p[1], bits, options, cpu), pieces)):
            good.update({start + i: v for i, v in g.items()})
            bad.update({start + i: v for i, v in b.items()})
    return good, bad


def warned(lines, bits, name):
    """The indexes of the lines that NASM gives warning `name` for."""
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        (folder / "p.asm").write_text("\n" + "\n".join(lines) + "\n")
        r = subprocess.run(["nasm", "-f", "bin", "-w-all", f"-w+{name}", "-o", "p.bin", "--limit-errors", "0", "--before", f"bits {bits}",
                            "--before", "cpu default", "p.asm"], cwd=folder, capture_output=True, text=True, errors="replace")
        return {int(m[1]) - 2 for m in re.finditer(rf"^p\.asm:(\d+): warning: .*\[-w\+{re.escape(name)}\]", r.stderr, re.M)}
