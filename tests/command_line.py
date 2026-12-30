#!/usr/bin/env python3
"""The command line: options, file names, dependencies, limits, and what is
left behind when something goes wrong.

    command_line.py [-v] [WORD...]          only the cases with WORD in them

SAME holds command lines that npkasm and NASM must take alike. Each runs in a
new folder with the files of TREE in it, once with either tool; both must
succeed or both fail, print the same when they succeed, and leave the same
files with the same bytes in them. OWN holds what only npkasm has, or does in
its own way (docs/NASM.md, "Command line and files"), with the exit code and
the message that must come out. The rest are checks with a function each.
"""
import argparse, concurrent.futures, json, os, pathlib, re, shlex, struct, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
NPKASM = os.environ.get("NPKASM", str(ROOT / "build/npkasm"))
NASM = os.environ.get("NASM", "nasm")

TREE = {
    "a.asm": '%include "inc.inc"\nextern foo\nglobal bar\nsection .text\nbar: mov eax, 1\n.l: jmp .l\ncall foo\ndb \'x\', X\n',
    "inc.inc": "%define X 5\n",
    "d.asm": "%ifdef Q\ndb Q\n%else\ndb 99\n%endif\n",
    "e.asm": "mov eax, bogus\n",
    "w.asm": "section .text\nfoo\ndb 300\n",
    "missing.asm": '%include "none.inc"\nincbin "nope.bin"\ndb 1\n',
    "names.asm": '%include "a b.inc"\n%include "c$d.inc"\n%include "e#f.inc"\n%depend "zz.q"\n%include "inc.inc"\n%include "inc.inc"\n'
                 '%use altreg\n%include "sub/x.inc"\nincbin "r.txt"\n%pathsearch QQ "p1.inc"\n',
    "a b.inc": "", "c$d.inc": "", "e#f.inc": "",
    "paths.asm": r"""%depend 'one\ two'
%depend 'end\'
%depend 'a"b&c'
%depend 'path\#file'
%depend 'dir\file'
%depend 'one\ two'
db %depend("x$y#z")
db %depend(%pathsearch("deep.inc"))
""",
    "order.asm": 'incbin "x.inc"\n%include "p1.inc"\n%depend "last"\nincbin "x.inc"\n',
    "probe.asm": 'db %isfile("deep.inc"), %isfile(%pathsearch("deep.inc")), %isfile("lib")\n',
    "source.o": "db 1\n", "nasm.out.asm": "db 1\n",
    "many.asm": "".join(f'%include "some_long_name_{i}.inc"\n' for i in range(9)),
    "sub/x.inc": '%include "y.inc"\n', "sub/y.inc": "nop\n",
    "sym.asm": "extern foo\nglobal bar\ncommon com 4\nsection .text\nbar: call foo\nlocal1: jmp bar\n.x: jmp local1\n",
    "fix1.asm": "%pragma output gprefix A_\n%pragma output gprefix B_\n[gprefix C_]\nglobal bar\nbar: nop\n",
    "fix2.asm": "%pragma elf64 gprefix A_\n%pragma bin lprefix B_\n%pragma elf lprefix L_\nglobal bar\nbar: nop\nfoo: nop\n",
    "reps.asm": "%rep 5\ndb 1\n%endrep\n",
    "limit.asm": "%pragma limit rep 2\n%rep 5\ndb 1\n%endrep\n",
    "deep.asm": "%macro down 1\n%if %1\ndb %1\ndown %1-1\n%endif\n%endmacro\ndown 40\n".replace("%macro", "%rmacro"),
    "calls.asm": "%macro one 0\nnop\n%endmacro\n%macro all 0\n%rep 50\none\n%endrep\n%endmacro\nall\n",
    "line.asm": "%line 100+1 other.x\nmov eax, bogus\n",
    "good_line.asm": "%line 100+1 other.x\ndb __?LINE?__\n%defstr f __?FILE?__\ndb f\n",
    "r.txt": "-fbin\n-DQ=7\n", "r2.txt": "-DQ=7 -fbin\n", "r3.txt": "# not a comment\n",
    "p1.inc": "db 1\n", "p2.inc": "db 2\n",
    "lib/x.inc": "db 'lib'\n", "lib/sub/x.inc": "db 'lib/sub'\n", "lib/deep.inc": '%include "x.inc"\n', "lib2/x.inc": "db 'lib2'\n",
    "libx.inc": "db 'glued'\n", "x.inc": "db 'here'\n",
    "src/m.asm": '%include "x.inc"\n', "src/deep.asm": '%include "deep.inc"\n', "src/sub.asm": '%include "sub/x.inc"\n',
    "src/up.asm": '%include "../lib/x.inc"\n', "src/bin.asm": 'incbin "x.inc"\n', "src/find.asm": '%pathsearch p "deep.inc"\ndb p\n',
    "jumps.asm": "a: jmp b\ntimes 200 nop\nb: jz a\nmov rax, 5\nadd eax, 5\n",
    "avx.asm": "vaddps ymm0, ymm1, ymm2\n", "cpuid.asm": "cpuid\n", "p6.asm": "cmovz eax, ebx\n",
}

# One command line on each line; `NAME=value` words in front go into the
# environment.
SAME = r"""
-felf64 -M a.asm
-felf64 -MD a.asm
-felf64 -MD x.d a.asm
-felf64 -MD -MF z.d -MT tgt a.asm
-felf64 -M -MQ 't$g x' a.asm
-felf64 -M -MT 't$g x' a.asm
-felf64 -M -MT one -MT two a.asm
-felf64 -MP -M a.asm
-felf64 -M -MG missing.asm
-felf64 -MG missing.asm
-felf64 -M missing.asm
-felf64 -MD -o q.obj a.asm
-felf64 -MD -MP a.asm
-felf64 -M -MD z.d a.asm
-M a.asm
-o '' d.asm
-l '' d.asm
-I '' d.asm
-F '' d.asm
-Z '' d.asm
-MD '' d.asm
-M -MF '' d.asm
-M -MT '' d.asm
-M -MQ '' d.asm
--gprefix '' -felf64 a.asm
-felf64 -MD -p p1.inc a.asm
-felf64 -M many.asm
-felf64 -M -MG many.asm
-felf64 -MG -MD x.d many.asm
-felf64 -M names.asm -Isub
-felf64 -MD x.d names.asm -Isub/
-M -MP -Ilib paths.asm
-MW -M -MP -Ilib paths.asm
-M -MQ 'a b$#' -MW -Isub names.asm
-M -MW -MT 'one' -MQ 'a b$#' -Isub names.asm
-M -MW -MQ 'one' -MT 'a b$#' -Isub names.asm
-M -MW -o 'some & file' -MP many.asm
-MD out.d -MP -MW -Isub names.asm
-M -MQ 'one\ two' order.asm
-MD out.d -MP order.asm
-E -MD -MP -o a.i a.asm
-E -MD file.d -MP -MT bar a.asm
-E -MD file.d a.asm
-felf64 -MD -MP source.o
-fbin nasm.out.asm
-Ilib probe.asm
-fbin -M sub/../d.asm
-fbin -M ./d.asm
-felf64 a.asm
-f elf64 a.asm
-felf64 -o out.o a.asm
-felf64 -oout.o a.asm
-felf64 a.asm -o sub/out.o
-felf64 -o nofolder/out.o a.asm
-felf64 -E a.asm
-E -o out.i a.asm
-e a.asm
-fbin -E a.asm -l lst
-felf64 -E fix1.asm
-felf64 -E good_line.asm
-felf64 -E --no-line good_line.asm
-felf64 fix1.asm
-felf64 fix2.asm
-fbin fix2.asm
-felf64 --gprefix Z_ fix1.asm
-felf64 --gprefix G_ sym.asm
-felf64 --prefix=G_ sym.asm
-felf64 --postfix=_G sym.asm
-felf64 --lprefix L_ --lpostfix _P --gpostfix _Z sym.asm
-@ r.txt d.asm
-@ r2.txt d.asm
-@ r3.txt d.asm
-@ nofile.txt d.asm
d.asm -@ r.txt
-felf32 a.asm
-felfx32 a.asm
-felf a.asm
-fELF64 a.asm
-fBIN d.asm
-felf64 -F stabs a.asm
-F stabs -felf64 a.asm
-felf64 -gstabs a.asm
-felf64 -gSTABS a.asm
-felf32 -g -F stabs -o x.o a.asm
-felf64 -F nosuch a.asm
-felf64 -g5 a.asm
-fbin -F dwarf d.asm
-fbin -F stabs d.asm
-fbin -g d.asm
-felf64 -M -F stabs a.asm
-fith d.asm
-fsrec d.asm
-fith -o x.hex d.asm
-fith -F dwarf d.asm
-fwin64 -M a.asm
-fcoff -F cv8 a.asm
-fwin64 -F dwarf a.asm
-fwin32 -F stabs a.asm
-fcoff -gcv8 a.asm
-fmacho64 -M a.asm
-fmacho32 -F stabs a.asm
-fmacho64 -F cv8 a.asm
-faout a.asm
-fobj -M d.asm
-fobj2 -M a.asm
-fobj -F stabs a.asm
-fobj -F borland d.asm
-fobj2 -gborland a.asm
-felf64 -F borland a.asm
-fas86 d.asm
-faoutb -M a.asm
-faout -F stabs a.asm
-faoutb -g d.asm
-fbin d.asm
d.asm
-fbin -o out d.asm
-fbin -a d.asm
-fbin -a p1.inc
-fbin -i . -d Q=3 d.asm
-fbin -d Q=3 d.asm
-fbin -dQ=3 d.asm
-fbin -DQ d.asm
-fbin -D 'Q 5' d.asm
-fbin -DQ=3 -DQ=4 d.asm
-fbin -u Q -DQ=1 d.asm
-fbin -DQ=1 -UQ d.asm
-fbin -P p1.inc -p p2.inc d.asm
-fbin --include p1.inc d.asm
-fbin -P nofile.inc d.asm
-fbin --pragma 'asm zork' d.asm
-fbin --before='db 7' --before 'db 8' d.asm
-fbin --before 'db 7' -P p1.inc -DQ=2 --before 'db Q' d.asm
-fbin --before '%define Z 1' -DZ=2 --before 'db Z' d.asm
-fbin '-DA(x)=x' --before 'db A(3)' d.asm
-fbin '-DB(x)=x+1' --before 'db B(3)' d.asm
-fbin -DA= --before 'db 1 A' d.asm
-fbin --bits 64 a.asm
-fbin --bits=32 d.asm
-fbin --bits 16 p6.asm
-fbin --bits 32 p6.asm
-fbin --bits 7 d.asm
-fbin --no-line good_line.asm
-fbin good_line.asm
-fbin --reproducible d.asm
-fbin --info -o out d.asm
-fbin --debug d.asm
-fbin -O0 --bits 64 jumps.asm
-fbin -O1 --bits 64 jumps.asm
-fbin -O2 --bits 64 jumps.asm
-fbin -Ox --bits 64 jumps.asm
-fbin -O jumps.asm
-fbin -Oz jumps.asm
-fbin -Wall w.asm
-fbin -Wno-all w.asm
-fbin -Wno-number-overflow w.asm
-fbin -Werror w.asm
-fbin -Werror=label-orphan w.asm
-fbin -Werror=all w.asm
-fbin -Werror -Wno-error=label-orphan w.asm
-fbin -Werror -Wno-error w.asm
-fbin -w+zork w.asm
-fbin -w-all w.asm
-fbin -w+unknown-warning -w+zork d.asm
-fbin -w+zork -w+unknown-warning d.asm
-fbin -w+unknown-warning -w+forward -w-pragma -w-reloc-abs d.asm
-felf64 -w+all a.asm
-felf64 -w+error=reloc-abs a.asm
-felf64 -w+error=reloc-rel a.asm
-fbin -w+error=number-overflow w.asm
-fbin --limit-rep 10 reps.asm
-fbin --limit-rep=4 reps.asm
-fbin --limit-rep unlimited reps.asm
-fbin limit.asm
-fbin --limit-mmacros=20 calls.asm
-fbin --limit-mmacros=100 calls.asm
-fbin d.asm e.asm
-fbin
-fbin nofile.asm
-fzork d.asm
-Xzork d.asm
-Fzork d.asm
-felf64 -gzork d.asm
--zork d.asm
-Q d.asm
-fbin -o
-fbin -o out d.asm -o out2
-fbin e.asm
-fbin -o d.asm d.asm
-fbin -l d.asm d.asm
-fbin -Z nofolder/err e.asm
-fbin -Z err.txt d.asm
-fbin -E -o out missing.asm
-fbin -g d.asm
-felf64 -Izz a.asm
-fbin src/m.asm -o out
-fbin -Ilib/ src/m.asm -o out
-fbin -Ilib src/m.asm -o out
-fbin -I lib src/m.asm -o out
-fbin -Ilib2/ -Ilib/ src/m.asm -o out
-fbin -ilib/ src/deep.asm -o out
-fbin -Ilib src/deep.asm -o out
-fbin -Ilib -Ilib2 lib/deep.inc -o out
-fbin src/bin.asm -o out
-fbin -Ilib src/bin.asm -o out
-fbin -Ilib src/find.asm -o out
-fbin src/find.asm -o out
-fbin -Ilib -M src/find.asm
-fbin -Pdeep.inc -Ilib src/m.asm -o out
-fbin -Ilib -Pdeep.inc src/m.asm -o out
-fbin -Ilib src/m.asm
-felf64 -Ilib src/m.asm
-felf64 -l a.lst a.asm
-felf64 -l lib/a.lst a.asm
NASMENV=-DQ=9 d.asm
NASMENV='-DQ=9 -felf64' d.asm
NASMENV='!-DQ="a b"!-fbin' d.asm
NASMENV='-DQ=9' -DQ=8 d.asm
NASMENV='-UQ' -DQ=8 d.asm
NASMENV='--zork' d.asm
"""

# arguments ; exit code ; what the messages have in them (a regular expression)
OWN = r"""
-v ; 0 ; ^npkasm \S+ \(compatible with NASM version 3\.01\)$
--version ; 0 ; ^npkasm \S+
-h ; 0 ; ^usage: npkasm \[options\] <file>
-fbin ; 2 ; NPKASM-CLI-001
-fzork a.asm ; 2 ; NPKASM-CLI-003
-fzork d.asm ; 2 ; NPKASM-CLI-003
--zork d.asm ; 2 ; NPKASM-CLI-002
-Q d.asm ; 2 ; NPKASM-CLI-002
-Oz d.asm ; 2 ; NPKASM-CLI-001
-Xzork d.asm ; 2 ; NPKASM-CLI-001
--limit-zork=10 d.asm ; 0 ; NPKASM-CLI-004
--limit-rep=zz d.asm ; 2 ; NPKASM-CLI-001
nofile.asm ; 2 ; nofile\.asm
-o nofolder/out d.asm ; 2 ; nofolder/out
-l nofolder/lst d.asm ; 2 ; nofolder/lst
-MD nofolder/d d.asm ; 2 ; nofolder/d
-Z nofolder/err e.asm ; 2 ; nofolder/err
-Z nofolder/err d.asm ; 2 ; nofolder/err
-MDz.d -felf64 a.asm ; 0 ; ^$
-o ./d.asm d.asm ; 2 ; NPKASM-OUT-006
-l sub/../d.asm d.asm ; 2 ; NPKASM-OUT-006
-MD d.asm d.asm ; 2 ; NPKASM-OUT-006
-Z d.asm d.asm ; 2 ; NPKASM-OUT-006
-o out -l ./out d.asm ; 2 ; NPKASM-OUT-007
-MD out -o out d.asm ; 2 ; NPKASM-OUT-007
-Z out -o out d.asm ; 2 ; NPKASM-OUT-007
-o out -E -MD out d.asm ; 2 ; NPKASM-OUT-007
-E -MD nofolder/out.d -o out d.asm ; 2 ; nofolder/out.d
-o sub d.asm ; 2 ; sub
-@ nofile.txt d.asm ; 2 ; nofile\.txt
missing.asm ; 1 ; none\.inc
e.asm ; 1 ; ^e\.asm:1:10: error: .*bogus \[NPKASM-SYN-005\]
-s e.asm ; 1 ; ^e\.asm:1:10: error:
-Xvc e.asm ; 1 ; ^e\.asm\(1,10\) : error:
-Xgnu e.asm ; 1 ; ^e\.asm:1:10: error:
--json-diag e.asm ; 1 ; "NPKASM-SYN-005"
line.asm ; 1 ; ^other\.x:101:10: error:
--no-line line.asm ; 1 ; ^line\.asm:2:10: error:
-w+error=label-orphan w.asm ; 1 ; ^w\.asm:2:1: error: .*NPKASM-SYN-\d+
--limit-rep=4 reps.asm ; 1 ; NPKASM-LIM-005
--limit-macro-levels=30 deep.asm ; 1 ; NPKASM-LIM-
--limit-macro-levels=60 deep.asm ; 0 ; ^$
--limit-mmacros=20 calls.asm ; 1 ; NPKASM-LIM-
--limit-source-bytes=10 a.asm ; 1 ; NPKASM-LIM-
--limit-output-bytes=3 reps.asm ; 1 ; NPKASM-LIM-
--limit-include-depth=1 -Isub -Ilib src/deep.asm ; 1 ; NPKASM-LIM-
-Ov --info --bits 64 jumps.asm ; 0 ; pass
"""


def folder_with_files():
    folder = tempfile.TemporaryDirectory()
    for name, text in TREE.items():
        path = pathlib.Path(folder.name) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return folder


def run(tool, args, root, env=None):
    """(exit code, standard output, standard error, {new or changed file: bytes})"""
    environment = {k: v for k, v in os.environ.items() if k not in ("NASMENV", "SOURCE_DATE_EPOCH")}
    r = subprocess.run([tool, *args], cwd=root, capture_output=True, timeout=20, stdin=subprocess.DEVNULL, env={**environment, **(env or {})})
    made = {}
    for path in pathlib.Path(root).rglob("*"):
        name = str(path.relative_to(root))
        if path.is_file() and (name not in TREE or path.read_text(errors="replace") != TREE[name]):
            made[name] = path.read_bytes()
    return r.returncode, r.stdout, r.stderr, made


def check_same(line):
    words = shlex.split(line)
    env = {}
    while words and re.match(r"[A-Z]+=", words[0]):
        name, env[name] = words[0].split("=", 1)[0], words[0].split("=", 1)[1]
        words.pop(0)
    with folder_with_files() as a, folder_with_files() as b:
        theirs = run(NASM, words, a, env)
        ours = run(NPKASM, ["--no-gnu-stack", *words], b, env)
    if ours[0] not in (0, 1, 2):
        return f"npkasm ended with {ours[0]}: {ours[2].decode(errors='replace')[:300]}"
    if (theirs[0] == 0) != (ours[0] == 0):
        return f"NASM ended with {theirs[0]}, npkasm with {ours[0]}\n   nasm:   {theirs[2][:300]}\n   npkasm: {ours[2][:300]}"
    if theirs[0] == 0 and theirs[1] != ours[1]:
        return f"they print\n   nasm:   {theirs[1][:500]}\n   npkasm: {ours[1][:500]}"
    if theirs[0] == 0 and bool(theirs[2]) != bool(ours[2]):
        return f"only one of them has something to say\n   nasm:   {theirs[2][:300]}\n   npkasm: {ours[2][:300]}"
    if any(name.startswith("err") for name in theirs[3]):      # what -Z got: only that there's something
        for made in (theirs[3], ours[3]):
            made.update({name: bool(data) for name, data in made.items() if name.startswith("err")})
    for made in (theirs[3], ours[3]):
        for name, data in made.items():
            if name.endswith(".obj") and data[:1] == b"\x80":        # OMF: who made it stands in the second record
                first = 3 + struct.unpack_from("<H", data, 1)[0]
                made[name] = data[:first] + data[first + 3 + struct.unpack_from("<H", data, first + 1)[0]:]
    if theirs[3] != ours[3]:
        return f"they write\n   nasm:   {str(theirs[3])[:700]}\n   npkasm: {str(ours[3])[:700]}"
    return ""


def check_own(line):
    args, code, pattern = (part.strip() for part in line.split(" ; "))
    with folder_with_files() as folder:
        got, out, err, made = run(NPKASM, shlex.split(args), folder)
    if got != int(code):
        return f"ended with {got}, not {code}: {(out + err).decode(errors='replace')[:300]}"
    if not re.search(pattern, (out + err).decode(errors="replace"), re.M):
        return f"nothing like {pattern!r} in {(out + err).decode(errors='replace')[:300]!r}"
    if got and made:
        return f"failed, and left {sorted(made)} behind"
    return ""


# --- checks with a function each -------------------------------------------

def says(root, *args, code, pattern="", env=None):
    got, out, err, made = run(NPKASM, list(args), root, env)
    text = (out + err).decode(errors="replace")
    assert got == code, f"{' '.join(args)}: ended with {got}, not {code}: {text[:300]}"
    assert re.search(pattern, text, re.M), f"{' '.join(args)}: nothing like {pattern!r} in {text[:300]!r}"
    return out, err, made


def full_disk():
    """Every kind of file, onto a disk that's full."""
    with folder_with_files() as root:
        for option in ("-o", "-l", "-MD", "-MF"):
            more = ["-MD"] if option == "-MF" else []
            says(root, *more, option, "/dev/full", "d.asm", code=2, pattern="/dev/full")
        with open("/dev/full", "wb") as full:
            r = subprocess.run([NPKASM, "-E", "a.asm"], cwd=root, stdout=full, stderr=subprocess.PIPE)
        assert r.returncode == 2, f"-E onto a full disk ended with {r.returncode}"


def closed_folder():
    """A folder nothing can be written to; what's there stays as it was."""
    if os.geteuid() == 0:
        return
    with folder_with_files() as root:
        shut = pathlib.Path(root, "shut")
        shut.mkdir()
        (shut / "old.o").write_text("old")
        (shut / "old.o").chmod(0o444)
        shut.chmod(0o555)
        try:
            says(root, "-o", "shut/new.o", "d.asm", code=2, pattern="shut/new.o")
            says(root, "-o", "shut/old.o", "d.asm", code=2, pattern="shut/old.o")
            assert (shut / "old.o").read_text() == "old"
        finally:
            shut.chmod(0o755)


def old_output():
    """After an error the output of an earlier run is gone, as with NASM, and the listing is a new one that has the error."""
    for args in (["e.asm"], ["nofile.asm"], ["missing.asm"], ["-Werror", "w.asm"], ["-E", "missing.asm"], ["-l", "lst", "e.asm"], ["-felf64", "e.asm"]):
        for tool in (NASM, NPKASM):
            with folder_with_files() as root:
                pathlib.Path(root, "out").write_text("old")
                pathlib.Path(root, "lst").write_text("old")
                code, _, _, made = run(tool, ["-fbin", "-o", "out", *args], root)
                assert code in (1, 2) and "out" not in made, f"{tool} {args}: {code}, {sorted(made)}"
                assert tool == NASM or "-l" not in args or b" error: " in made.get("lst", b""), f"{args}: {code}, {sorted(made)}"
    with folder_with_files() as root:
        pathlib.Path(root, "out").write_text("old")
        pathlib.Path(root, "link").symlink_to("/dev/null")
        assert "out" in run(NPKASM, ["-fbin", "--keep-all", "-o", "out", "e.asm"], root)[3], "--keep-all doesn't"
        assert run(NPKASM, ["-fbin", "-o", "link", "e.asm"], root)[0] == 1 and pathlib.Path(root, "link").is_symlink(), "a device went"
    # An empty build variable mustn't select (or clean up) a default path.
    with folder_with_files() as root:
        for name in ("d", "d.d"):
            pathlib.Path(root, name).write_bytes(b"old")
        for option in ("-o", "-MD"):
            _, _, made = says(root, option, "", "d.asm", code=2)
            assert made == {"d": b"old", "d.d": b"old"}, (option, made)


def protect_inputs():
    """No writer or error cleanup can replace a source, even through another link."""
    for option in (["-o"], ["-l"], ["-Z"], ["-MD"], ["-M", "-MF"], ["-E", "-o"]):
        for link in ("hardlink_to", "symlink_to"):
            with folder_with_files() as root:
                alias = pathlib.Path(root, "alias")
                source = pathlib.Path(root, "d.asm")
                getattr(alias, link)(source)
                says(root, *option, "alias", "d.asm", code=2, pattern="NPKASM-OUT-006")
                assert alias.samefile(source) and source.read_text() == TREE["d.asm"], (option, link)
    for name, args in (("inc.inc", ["-felf64", "a.asm"]), ("p1.inc", ["-Pp1.inc", "d.asm"]),
                       ("x.inc", ["src/bin.asm"]), ("r.txt", ["-@r.txt", "d.asm"])):
        for option in ("-Z", "-o"):
            with folder_with_files() as root:
                path = pathlib.Path(root, name)
                pathlib.Path(root, "alias").hardlink_to(path)
                says(root, option, "alias", *args, code=2, pattern="NPKASM-OUT-006")
                assert path.read_text() == TREE[name], (name, option)
    with folder_with_files() as root:
        alias = pathlib.Path(root, "alias")
        source = pathlib.Path(root, "e.asm")
        alias.hardlink_to(source)
        says(root, "-o", "alias", "e.asm", code=1)
        assert alias.samefile(source) and source.read_text() == TREE["e.asm"]
        path = pathlib.Path(root, "map.asm")
        path.write_text("[map all alias]\ndb 1\n")
        alias.unlink()
        alias.hardlink_to(path)
        says(root, "map.asm", code=2, pattern="NPKASM-OUT-006")
        assert alias.samefile(path) and path.read_text() == "[map all alias]\ndb 1\n"
        _, err, _ = says(root, "--json-diag", "-Z", "alias", "map.asm", code=2)
        report = json.loads(err)
        assert report["exitCode"] == 2 and report["diagnostics"][-1]["code"] == "NPKASM-OUT-006", report


def next_to_the_file():
    """An included file is also looked for next to the one that asks."""
    with folder_with_files() as root:
        pathlib.Path(root, "x.inc").unlink()
        pathlib.Path(root, "src/x.inc").write_text("db 'src'\n")
        got = run(NPKASM, ["-fbin", "-o", "out", "src/m.asm"], root)
        assert got[0] == 0 and got[3]["out"] == b"src", f"{got[0]}, {got[3].get('out')}"

        # Scanning alone must find the same nested includes and binary inputs as assembly.
        pathlib.Path(root, "src/x.inc").write_text('%include "y.inc"\nincbin "blob"\n')
        pathlib.Path(root, "src/y.inc").write_text("db 1\n")
        pathlib.Path(root, "src/blob").write_bytes(b"src")
        rule = b"out : src/m.asm src/x.inc src/y.inc src/blob\n\n"
        for flag in ("-M", "-MG"):
            out, _, _ = says(root, flag, "-o", "out", "src/m.asm", code=0)
            assert out == rule, out
        _, _, made = says(root, "-MD", "out.d", "-o", "out", "src/m.asm", code=0)
        assert made["out.d"] == rule and made["out"] == b"\x01src", made["out.d"]


def output_limit():
    """The limit includes padding, metadata and textual encoding. Equality is allowed."""
    with folder_with_files() as root:
        for fmt in ("bin", "ith", "srec", "elf64", "elf32", "elfx32", "win32", "win64", "coff",
                    "macho32", "macho64", "aout", "aoutb", "as86", "obj", "obj2"):
            args = ["-f", fmt, "-g", "-o", "out", "d.asm"]
            _, _, made = says(root, *args, code=0)
            size = len(made["out"])
            says(root, *args, f"--limit-output-bytes={size}", code=0)
            _, _, made = says(root, *args, f"--limit-output-bytes={size - 1}", code=1, pattern="NPKASM-LIM-007")
            assert "out" not in made, fmt


def many_dependencies():
    """The rule and phony targets fit in a small address space, including repeated file names."""
    with folder_with_files() as root:
        names = [f"module {i}/file.asm" for i in range(5000)]
        source = "".join(f'%depend "{name}"\n' for name in names + names[::-1])
        pathlib.Path(root, "big.asm").write_text(source)
        args = ["-M", "-MP", "big.asm"]
        want = subprocess.run([NASM, *args], cwd=root, capture_output=True, check=True).stdout
        got = subprocess.run(["prlimit", "--as=134217728", NPKASM, *args], cwd=root, capture_output=True, timeout=20)
        assert got.returncode == 0 and got.stdout == want, (got.returncode, len(got.stdout), len(want))


def line_ends():
    """The same program with each kind of line end."""
    want = None
    for end in (b"\n", b"\r\n", b"\0"):
        with folder_with_files() as root:
            pathlib.Path(root, "t.asm").write_bytes(end.join([b"%define A 5", b"db A, \\", b"  7", b"x: dw x", b""]))
            theirs = run(NASM, ["-fbin", "-o", "out", "t.asm"], root)[3].get("out")
            ours = run(NPKASM, ["-fbin", "-o", "out", "t.asm"], root)[3].get("out")
            assert ours == theirs, f"{end}: {ours} and {theirs}"
            want = want or ours
            assert ours == want or end == b"\0", f"{end}: {ours}"


def cpu_levels():
    """`cpu` keeps out what came later."""
    levels = [("8086", 0), ("386", 0), ("486", 0), ("586", 1), ("686", 2), ("x64", 2), ("default", 3)]
    for level, taken in levels:
        for number, name in enumerate(("cpuid", "p6", "avx"), 1):
            with folder_with_files() as root:
                codes = [run(tool, ["-fbin", "--before", "cpu " + level, "--bits", "32", name + ".asm", "-o", "out"], root)[0] for tool in (NASM, NPKASM)]
            assert codes == ([0, 0] if number <= taken else [1, 1]), f"cpu {level}, {name}: {codes}"


def same_twice():
    """The same input gives the same bytes, with the clock's help too."""
    with folder_with_files() as root:
        pathlib.Path(root, "t.asm").write_text("db __?DATE?__, __?TIME?__\ndq __?POSIX_TIME?__\n")
        env = {"SOURCE_DATE_EPOCH": "1700000000", "TZ": "UTC"}
        one = run(NPKASM, ["-fbin", "-o", "out", "t.asm"], root, env)[3]["out"]
        two = run(NPKASM, ["-fbin", "-o", "out", "t.asm"], root, env)[3]["out"]
        assert one == two and one.startswith(b"2023-11-1422:13:20"), one


CHECKS = [full_disk, closed_folder, old_output, protect_inputs, next_to_the_file, output_limit, many_dependencies, line_ends, cpu_levels, same_twice]


def attempt(job):
    kind, what = job
    try:
        if kind == "check":
            globals()[what]()
            return ""
        return check_same(what) if kind == "same" else check_own(what)
    except (AssertionError, KeyError, subprocess.TimeoutExpired) as e:
        return f"{type(e).__name__} {e}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-v", action="store_true")
    ap.add_argument("words", nargs="*")
    args = ap.parse_args()
    jobs = [("same", line) for line in SAME.strip().splitlines()] + [("own", line) for line in OWN.strip().splitlines()] + [("check", f.__name__) for f in CHECKS]
    jobs = [j for j in jobs if not args.words or any(w in j[1] for w in args.words)]
    with concurrent.futures.ProcessPoolExecutor(min(os.cpu_count() or 2, 8)) as pool:
        results = list(pool.map(attempt, jobs, chunksize=4))
    failed = 0
    for (kind, what), wrong in zip(jobs, results):
        if wrong:
            failed += 1
            print(f"FAIL {kind}: {what}\n   {wrong}")
        elif args.v:
            print(f"ok   {kind}: {what}")
    print(f"{'FAIL' if failed else 'PASS'}: {len(jobs)} command lines and checks, {failed} wrong")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
