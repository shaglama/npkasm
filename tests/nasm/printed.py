#!/usr/bin/env python3
"""Whether what `npkasm -E` prints is still the same program.

    printed.py [-k WORD] [--every N] [FILE...]      (without a FILE, all of this folder)

Each program goes through -E, and what comes out is assembled as the source
was. It has to give the same bytes. The numbers in the names of %%labels and
of smartalign's own don't count: an `align` is only expanded the second time.

Left out are the programs that -E refuses, because a macro asks for a label's
address or for a name in a context of struc's own; those that read their own
source; and debug information, which has the source's digest in it.
"""
import argparse, collections, multiprocessing, os, pathlib, re, resource, shlex, subprocess, sys, tempfile

import compare

# What can't be read back, for it was never a token by itself: %3 outside of a macro, a pragma's stray quote.
NO_TEXT = re.compile(r"%pragma (\w+ )?['#\]]|%pragma preproc|%unimacro (iend|bits)|%\{,\}|f\(%\)|%%%1|%realpath|incbin [\"'`]t(\.|\\x2e)asm")
REFUSED = re.compile(r"NPKASM-(EXP-012|MAC-009|MAC-004)")
TIMEOUT = 60


def run(case, folder, options, *words):
    r = subprocess.run([compare.NPKASM, "-f", case.fmt, "--no-gnu-stack", *options, *words], cwd=folder, capture_output=True, timeout=TIMEOUT)
    return r.returncode, r.stdout, r.stderr.decode("latin1")


def check(case):
    """'' when it's the same, None when it's left out, or else what's wrong."""
    said = re.search(r"^;options (.*)$", case.source, flags=re.M)
    options = [*case.options, *(shlex.split(said[1]) if said else [])]
    if NO_TEXT.search(case.source) or any(o.startswith(("-g", "-F", "-E", "-M", "-l", "-@", "-o", "-s", "-Z", "-a")) for o in options):
        return None
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder)
        (root / "t.asm").write_text(case.source, encoding="latin1")
        for m in re.finditer(r"^;file (\S+): ?(.*)$", case.source, flags=re.M):
            (root / m[1]).parent.mkdir(parents=True, exist_ok=True)
            (root / m[1]).write_text(m[2].replace("\\n", "\n"), encoding="latin1")
        code, _, _ = run(case, root, options, "t.asm", "-o", "first")
        if code != 0:
            return None
        code, text, messages = run(case, root, options, "-E", "t.asm")
        if code != 0:
            return None if REFUSED.search(messages) else "-E refuses it: " + messages[:300]
        (root / "t.asm").rename(root / "source.asm")
        (root / "t.asm").write_bytes(text)
        # What the command line put in front of the source is in the text by now.
        front = ("-D", "-U", "-P", "-d", "-u", "-p", "--before")
        rest = [o for i, o in enumerate(options) if not o.startswith(front) and (i == 0 or options[i - 1] not in front)]
        code, _, messages = run(case, root, rest, "t.asm", "-o", "second")
        if code != 0:
            return "what it prints isn't assembled: %s\n%s" % (messages[:300], text.decode("latin1")[:400])
        a, b = (re.sub(rb"\.\.@\d+\.", b"", (root / name).read_bytes()) for name in ("first", "second"))
        return "" if a == b else "what it prints is another program:\n" + text.decode("latin1")[:500]


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("files", nargs="*")
    p.add_argument("-k", default="", help="only the programs with this in their name")
    p.add_argument("--every", type=int, default=1, metavar="N", help="only each Nth program")
    o = p.parse_args()
    cases = [c for f in o.files or sorted(compare.HERE.glob("*.txt")) for c in compare.cases_of(f) if o.k in c.label][::o.every]
    resource.setrlimit(resource.RLIMIT_AS, (compare.MEMORY, resource.getrlimit(resource.RLIMIT_AS)[1]))
    count = collections.Counter()
    with multiprocessing.get_context("fork").Pool(min(os.cpu_count() or 2, 12)) as pool:
        for case, wrong in zip(cases, pool.imap(check, cases, 16)):
            count["left out" if wrong is None else "wrong" if wrong else "same"] += 1
            if wrong and count["wrong"] <= 20:
                print("FAIL %s\n   %s" % (case.label, wrong.replace("\n", "\n   ")))
    print("%s: %d programs are the same after -E, %d wrong, %d left out" % (
        "FAIL" if count["wrong"] or not count["same"] else "PASS", count["same"], count["wrong"], count["left out"]))
    sys.exit(1 if count["wrong"] or not count["same"] else 0)


if __name__ == "__main__":
    main()
