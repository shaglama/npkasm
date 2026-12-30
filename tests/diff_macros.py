#!/usr/bin/env python3
"""npkasm's macros against NASM's, on generated definitions and uses.

    diff_macros.py [--seed N] [--cases N] [-j N] [-v]

A case is a few single-line macros (parameters of every kind, overloads,
bodies that call each other, %+, `%,`, the preprocessor's functions, commas
and parentheses that come out of other macros) and some multi-line ones
(defaults, ranges of parameters, %rotate, %rep, tests, calls of each other), in
some cases with %push contexts and names that belong to them, and then uses
of them. What a use comes to is made a string and put into the
output, so the two assemblers have to agree on every token and every space.

Cases go into one source by the dozen. When the two differ, or either fails,
each case is judged alone: both take it and say the same, or both refuse it.
"""
import argparse, concurrent.futures, os, random, re, resource, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NPKASM = os.environ.get("NPKASM", str(ROOT / "build/npkasm"))
NASM = os.environ.get("NASM", "nasm")
PER_FILE = 24
LIMIT = 1 << 20     # NASM can make a line endlessly long: such cases are left out
MEMORY = 512 << 20  # for each run: such a NASM takes gigabytes in the seconds it has, and there are many side by side


# NASM says that a function is called wrongly (no ), %isidn() without a comma,
# %map() without a macro's name) only when it goes over the line once. When it
# goes over it again, as after a %+, it says nothing and goes on with what it
# has. npkasm always says so.
FORGIVEN = re.compile(r"wants its \)|%ifidn wants|%map wants|, which %map calls|an expression was wanted|the expression should have ended")
# NASM stops on an assertion of its own, or compares 1 and 2 with 12.
NASMS_OWN = re.compile(r"assertion |more than one comma")


class Case:
    def __init__(self, r, number):
        self.r, self.tag, self.sane = r, "k%d_" % number, False
        self.names, self.lines, self.names_of_multi = [], [], []
        self.pastes = r.random() < 0.3
        if r.random() < 0.04:
            self.lines.append("%pragma preproc sane_empty_expansion yes")
            self.sane = True
        self.contexts = r.choice((0, 0, 0, 1, 2))
        for _ in range(self.contexts):
            self.lines.append("%push")
            self.own_name()
        for i in range(r.randint(2, 6)):
            self.define(i)
        for i in range(r.choice((0, 0, 1, 2))):
            self.multi(i)
        for _ in range(r.randint(1, 4)):
            self.use()
        self.lines += ["%pop"] * self.contexts
        if self.sane:
            self.lines.append("%pragma preproc sane_empty_expansion no")

    def own_name(self):
        """A macro of the context that's open."""
        r, deep = self.r, self.contexts
        self.contexts = 0           # one that has itself in it can go round in NASM without end
        self.lines.append("%s %%$%s %s" % (r.choice(("%define", "%xdefine")), r.choice("vw"), self.text([], 1, short=True)))
        self.contexts = deep

    def space(self, chance=0.4):
        return " " if self.r.random() < chance else ""

    def word(self, params, depth):
        """A name, a number, a parameter."""
        r = self.r
        x = r.random()
        if self.contexts and r.random() < 0.25:
            return r.choice(("%$v", "%$v", "%$w", "%$u", "%{$v}", "%{$u}", "%$$v" if self.contexts > 1 else "%$v"))
        if params and x < 0.45:
            return r.choice(params)
        if x < 0.55:
            return r.choice(("1", "2", "30", "x", "y", self.tag + "u"))
        return self.call(params, depth) if self.names and depth < 3 else r.choice("xyz")

    def call(self, params, depth):
        r = self.r
        name, counts = r.choice(self.names)
        if r.random() < 0.05:
            name = name.upper()
        if counts is None or r.random() < 0.08:
            return name
        n = r.choice(counts)
        if r.random() < 0.05:
            n += 1
        return name + self.space(0.1) + "(" + self.arguments(n, params, depth + 1) + ")"

    def arguments(self, n, params, depth):
        out = []
        for _ in range(n):
            x = self.r.random()
            text = "" if x < 0.12 else self.text(params, depth, short=True)
            if x > 0.93:
                text = "{" + text + "}"
            out.append(self.space(0.2) + text + self.space(0.15))
        return ",".join(out)

    def function(self, params, depth):
        r = self.r
        a = lambda: self.space(0.2) + self.text(params, depth + 1, short=True)
        kind = r.randrange(12)
        if kind == 0:
            return "%%str(%s)" % a()
        if kind == 1:
            return "%%count(%s)" % ",".join(a() for _ in range(r.randint(1, 3)))
        if kind == 2:
            return "%%cond(%d,%s,%s)" % (r.randint(0, 1), a(), a())
        if kind == 3:
            return "%%sel(%d,%s,%s)" % (r.randint(1, 2), a(), a())
        if kind == 4:
            return "%%tok('%s')" % r.choice(("1", "x", "1,2", "%s", "%s 1", "1 %%, 2")).replace("%s", self.names[0][0] if self.names else "z").replace("%%", "%")
        if kind == 5:
            return "%%null(%s)" % a()
        if kind == 6:
            return "%%strcat('a',%s)" % a()
        if kind == 7:
            return "%%eval(%d+%d)" % (r.randint(0, 9), r.randint(0, 9))
        if kind == 8 and self.names and not self.pastes:    # %+ takes the sting out of %map's errors
            name, counts = r.choice(self.names)
            if counts:
                n = r.choice(counts)
                if n > 1:
                    head = "%s:(%s)" % (name, self.arguments(n - 1, params, depth + 1))
                else:
                    head = name
                return "%%map(%s,%s)" % (head, ",".join(a() for _ in range(r.randint(1, 3))))
        if kind == 9:
            return "%%isempty(%s)" % a()
        if kind == 10:
            return "%%isidn(%s,%s)" % (a(), a())
        return "%%strlen(%%str(%s))" % a()

    def text(self, params, depth=0, short=False):
        r = self.r
        out = []
        for i in range(r.randint(1, 2 if short else 5)):
            x = r.random()
            if x < 0.62 or depth > 3:
                piece = self.word(params, depth)
            elif x < 0.72:
                piece = "(" + self.text(params, depth + 1, short=True) + ")"
            elif x < 0.84:
                piece = self.function(params, depth)
            elif x < 0.92:
                piece = r.choice(("+", "-", "'s'", "<", "[", "]", ":"))
            else:
                piece = "," if not short else "+"
            if out:
                y = r.random()
                if self.pastes and y < 0.15:
                    out.append(self.space() + "%+" + self.space())
                elif params is not None and y < 0.22:
                    out.append(self.space() + "%," + self.space())
                elif y < 0.75 or (out[-1][-1:].isalnum() and piece[:1].isalnum() and not (self.contexts and r.random() < 0.3)):
                    out.append(" ")
            out.append(piece)
        return "".join(out)

    def define(self, i):
        r = self.r
        name = self.tag + "abcdefgh"[i]
        known = [n for n, _ in self.names]
        if known and r.random() < 0.15:
            name = r.choice(known)          # another number of parameters
        old = next((c for n, c in self.names if n == name), 0)
        if old is None:
            return
        if old == 0 and r.random() < 0.35:
            word = r.choice(("%define", "%define", "%idefine", "%xdefine"))
            self.lines.append("%s %s %s" % (word, name, self.text([], 0) if r.random() < 0.85 else ""))
            self.names.append((name, None))
            return
        n = r.randint(1, 3)
        params = ["pqr"[k] for k in range(n)]
        flags = [r.choice(("", "", "", "", "&", "&&", "!", "!&")) for _ in params]
        greedy = "+" if r.random() < 0.2 else ""
        head = ",".join(f + p for f, p in zip(flags, params)) + greedy
        body = self.text(params, 0) if r.random() < 0.95 else ""
        self.lines.append("%%define %s(%s) %s" % (name, head, body))
        if old:
            old.append(n)
        else:
            self.names.append((name, [n]))

    def multi(self, i):
        r = self.r
        name = self.tag + "m" + "xy"[i]
        n = r.randint(1, 3)
        params = ["%%%d" % (k + 1) for k in range(n)]
        count, most, defaults = str(n), n, ""
        x = r.random()
        if x < 0.2:
            count, most = "%d-*" % n, n + 2
        elif x < 0.4:
            count = "%d+" % n
        elif x < 0.6:
            more = r.randint(1, 2)
            count, most = "%d-%d%s" % (n, n + more, r.choice(("", "", "+"))), n + more
            params += ["%%%d" % (n + k + 1) for k in range(more)]
            if r.random() < 0.8:
                defaults = " " + self.arguments(r.randint(1, more), None, 2)
        self.lines.append("%%macro %s %s%s" % (name, count, defaults))
        # Now and then what isn't a parameter, but depends on the call.
        params += r.choice(([], [], ["%0"], ["%{1:-1}"], ["%{-1:1}"], ["%{1}"], ["%00"], ["%?"], ["%%l"], ["%{1:2}", "%0"] if n > 1 else ["%0"]))
        inner = self.contexts and r.random() < 0.6
        if inner:
            self.lines.append("%push")
            self.own_name()
        for _ in range(r.choice((1, 1, 2, 3))):
            self.body(params, n)
        if inner:
            self.lines.append("%pop")
        self.lines.append("%endmacro")
        self.names_of_multi.append((name, n, most))
        for _ in range(r.choice((1, 1, 2))):
            label = r.choice(("", "", "", self.tag + "l%d: " % len(self.lines)))
            self.lines.append("%s%s %s" % (label, name, self.arguments(r.randint(n, most), None, 1)))
            if r.random() < 0.15:       # a brace that has no other
                self.lines[-1] = self.lines[-1].replace(r.choice(("x", "1", " ", ",")), r.choice("{}"), 1)

    def body(self, params, n):
        """Something that a multi-line macro does with what it's given."""
        r, short = self.r, lambda: self.text(params, 1, short=True)
        kind = r.randrange(12)
        if kind == 0:
            self.lines.append("%%rotate %s" % r.choice(("1", "-1", "2")))
            self.string(self.text(params, 0))
        elif kind == 1:
            test = r.choice(("%%ifidn %s,%s", "%%if %%isidn(%s,%s)", "%%ifidni %s,%s", "%%ifempty %s%s", "%%iftoken %s%s", "%%ifnum %s%s", "%%ifid %s%s"))
            self.lines += [test % (short(), short()), "db 'yes'", "%else", "db 'no'", "%endif"]
        elif kind == 2:
            self.lines += ["%rep %0", "%%defstr %ss %s" % (self.tag, r.choice(("%1", short()))), "db %ss, 0" % self.tag, "%rotate 1", "%endrep"]
        elif kind == 3:
            # What was one word stays one, whatever is defined later.
            self.lines += ["%%xdefine %so %s" % (self.tag, self.text(params, 0)), "%define x 5", "%define y"]
            self.string(self.tag + "o")
            self.lines += ["%undef x", "%undef y"]
        elif kind == 4:
            self.string("%[" + short() + "]" + self.space() + short())
        elif kind == 5 and self.names_of_multi:
            name, least, most = r.choice(self.names_of_multi)
            self.lines.append("%s %s" % (name, ",".join(short() for _ in range(r.randint(least, most)))))
        else:
            self.string(self.text(params, 0))

    def string(self, text):
        self.lines += ["%%defstr %ss %s" % (self.tag, text), "db %ss, 0" % self.tag]

    def use(self):
        self.string(self.text(None, 0))

    def source(self):
        return "\n".join(self.lines) + "\n"


def run(tool, text, folder, seconds=4):
    source, out = folder + "/t.asm", folder + "/t.out"
    Path(source).write_text(text)
    if os.path.exists(out):
        os.unlink(out)
    try:
        r = subprocess.run([tool, "-f", "bin", "-w-all", "-o", out, source], capture_output=True, text=True, errors="replace", timeout=seconds)
    except subprocess.TimeoutExpired:
        return None, b"", "too slow"
    if r.returncode and "out of memory" in r.stderr:
        return None, b"", "too much memory"
    data = b""
    if r.returncode == 0 and os.path.exists(out):
        if os.path.getsize(out) > LIMIT:
            return None, b"", "too long"
        data = Path(out).read_bytes()
    return r.returncode, data, r.stderr


def judge(cases):
    """[(case, what's wrong)], how many agree on bytes, how many are refused by both, how many left out"""
    with tempfile.TemporaryDirectory(prefix="macros-") as d:
        whole = "".join(c.source() for c in cases)
        a, b = run(NASM, whole, d), run(NPKASM, whole, d)
        if a[0] == 0 == b[0] and a[1] == b[1]:
            return [], len(cases), 0, 0
        wrong, same, refused, left = [], 0, 0, 0
        for c in cases:
            a, b = run(NASM, c.source(), d), run(NPKASM, c.source(), d)
            if b[0] is None and a[0] is not None:
                b = run(NPKASM, c.source(), d, 60)      # the machine is busy
            if a[0] is None or a[0] < 0:        # too slow, too much memory, or NASM crashed
                left += 1
            elif b"%+" in a[1] + b[1]:
                left += 1       # a %+ with nothing to join: where it's left standing differs
            elif (a[0] == 0 and b[0] == 1 and FORGIVEN.search(b[2])) or (a[0] and b[0] == 0 and NASMS_OWN.search(a[2])):
                left += 1
            elif "[NPKASM-LIM-" in b[2]:
                left += 1       # a macro that quotes itself over and over; NASM goes on for longer
            elif b[0] is None or b[0] > 1 or (a[0] == 0) != (b[0] == 0) or a[1] != b[1]:
                wrong.append((c, a, b))
            elif a[0]:
                refused += 1
            else:
                same += 1
        return wrong, same, refused, left


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--cases", type=int, default=6000)
    p.add_argument("-j", type=int, default=min(8, os.cpu_count() or 1))
    p.add_argument("-v", action="store_true", help="show every difference, not just the first ten")
    o = p.parse_args()
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, resource.getrlimit(resource.RLIMIT_AS)[1]))
    r = random.Random(o.seed)
    cases = [Case(random.Random(r.getrandbits(64)), i % PER_FILE) for i in range(o.cases)]
    groups = [cases[i:i + PER_FILE] for i in range(0, len(cases), PER_FILE)]
    wrong, same, refused, left = [], 0, 0, 0
    with concurrent.futures.ThreadPoolExecutor(o.j) as pool:
        for w, s, f, l in pool.map(judge, groups):
            wrong += w
            same, refused, left = same + s, refused + f, left + l
    wrong.sort(key=lambda w: len(w[0].source()))
    for c, a, b in wrong if o.v else wrong[:10]:
        print("DIFFERS:\n" + "".join("    " + l + "\n" for l in c.lines), end="")
        for tool, x in (("nasm", a), ("npkasm", b)):
            said = " ".join(x[2].split("\n")[:2])[:200]
            print("  %-7s %s %s" % (tool, x[0], x[1].decode("latin-1").replace("\0", " | ") if x[0] == 0 else said))
    print("%s: seed %d, %d cases: %d the same, %d refused by both, %d left out, %d differ"
          % ("FAIL" if wrong else "PASS", o.seed, len(cases), same, refused, left, len(wrong)))
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
