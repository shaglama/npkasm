#!/usr/bin/env python3
"""Real sources, written for NASM by other people, through NASM and npkasm: the same object, listing and warnings?

    real.py [PROJECT...] [--all] [--formats FMT,...] [-k WORD] [-j N] [-v]

Each project is pinned by commit. What's needed of it is fetched from GitHub
into build/real the first time; nothing of it is run, both assemblers just
read it. Files that take NASM long are left out unless --all is said.

A file passes when both write the same bytes and the same listing, or when
both refuse it, as they do what is only there to be included. In a listing the
words of the messages aren't compared, and in COFF not when the file was made.
Those of the projects' files that take next to no time are assembled with -g
as well, for STABS, CodeView and Borland's records. CodeView is compared where
all the code is in .text (see cv8-sections in docs/NASM.md). In elf32 it's
DWARF: npkasm's is of another version, so what's compared is which line each
address belongs to.
"""
import argparse, concurrent.futures, os, re, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "nasm"))
import compare as programs
NPKASM = os.environ.get("NPKASM", str(ROOT / "build/npkasm"))
NASM = os.environ.get("NASM", "nasm")
DWARFDUMP = "llvm-dwarfdump-20"
WHERE = ROOT / "build" / "real"
MEMORY = 2 << 30            # for each run
TIMEOUT = 300               # in seconds, for each too
OWN = {"size-guessed", "prefix-hint-dropped"}      # warnings that only npkasm has


def macho_like(f):
    return f in ("macho32", "macho64", "win32")     # these put a _ in front of C's names


def x86inc(f, prefix, *more):
    """The settings that x86inc.asm goes by."""
    long = "64" in f
    given = {"ARCH_X86_64": int(long), "ARCH_X86_32": int(not long), "STACK_ALIGNMENT": 16 if long else 4, "PIC": 1, "private_prefix": prefix}
    return ["-D%s=%s" % kv for kv in given.items()] + (["-DPREFIX"] if macho_like(f) else []) + list(more)


def intel(f):
    return ["-DWIN_ABI" if f == "win64" else "-DLINUX", "-DAS_FEATURE_LEVEL=10", "-DHAVE_AS_KNOWS_AVX512", "-DHAVE_AS_KNOWS_SHANI"]


def config(f, **more):
    """A file that a project's own configure script would write."""
    long = "64" in f
    words = {"ARCH_X86_32": int(not long), "ARCH_X86_64": int(long), **more}
    return "".join("%%define %s %s\n" % kv for kv in words.items())


JPEG = {"elf64": ["-DELF", "-DPIC"], "elf32": ["-DELF", "-DPIC"], "win64": ["-DWIN64", "-DPIC"], "win32": ["-DWIN32", "-DPIC"],
        "macho64": ["-DMACHO", "-DPIC"], "obj": ["-DOBJ32"], "aout": ["-DAOUT"]}
H264 = {"elf64": ["-DUNIX64"], "elf32": ["-DX86_32", "-DX86_32_PICASM"], "win64": ["-DWIN64"], "macho64": ["-DUNIX64", "-DPREFIX"]}

# repo, commit; `take`: what's fetched; `files`: what's assembled, but for `skip`; `slow`: only with --all;
# `formats`: these, and all of them with --all; `include`: folders; `options`: by format; `made`: files that are written here
PROJECTS = {
    "dav1d": dict(repo="https://github.com/videolan/dav1d", commit="5d6387559f488f5f5216b8d057a917979c768e2b",
        take=["/src/x86/*.asm", "/src/ext/x86/"], files=["src/x86/*.asm"], slow=r"avx|itx|mc|ipred|filmgrain|looprestoration|cdef",
        formats="elf64", include=["src", "", "include"], options=lambda f: [],
        made=lambda f: {"config.asm": config(f, PIC=1, STACK_ALIGNMENT=16 if "64" in f else 4, FORCE_VEX_ENCODING=0,
                                             private_prefix="dav1d") + ("%define PREFIX 1\n" if macho_like(f) else "")}),
    "x264": dict(repo="https://github.com/mirror/x264", commit="c24e06c2e184345ceb33eb20a15d1024d9fd3497",
        take=["/common/x86/*.asm", "/tools/*.asm"], files=["common/x86/*.asm"], skip=r"x86inc|x86util", slow=r"pixel|mc-|dct-a|deblock|quant|sad-a",
        formats="elf64,elf32", include=["common/x86", ""], options=lambda f: x86inc(f, "x264", "-DHIGH_BIT_DEPTH=0", "-DBIT_DEPTH=8")),
    "isa-l": dict(repo="https://github.com/intel/isa-l", commit="0ffa80654c81af2b03e9713b044a48ce6db292df",
        take=["*.asm", "*.inc"], files=["erasure_code/*.asm", "crc/*.asm", "raid/*.asm", "mem/*.asm", "igzip/*.asm"],
        formats="elf64,win64", include=["include", "erasure_code", "crc", "raid", "mem", "igzip", ""], options=intel),
    "isa-l_crypto": dict(repo="https://github.com/intel/isa-l_crypto", commit="96769e838a255c50c3eb2ae0ac64c2169fb316cb",
        take=["*.asm", "*.inc"], files=["*/*.asm"], slow=r"aes/.*(vaes|gcm|xts|cbc)",
        formats="elf64", include=["include", "aes", "md5_mb", "mh_sha1", "mh_sha256", "mh_sha1_murmur3_x64_128", "rolling_hash", "sha1_mb",
                                  "sha256_mb", "sha512_mb", "sm3_mb", "fips", ""], options=lambda f: intel(f) + ["-DSAFE_DATA", "-DSAFE_PARAM"]),
    "ipsec-mb": dict(repo="https://github.com/intel/intel-ipsec-mb", commit="9a691004278e34c85df42fe8902dbaf6564b2214",
        take=["/lib/"], files=["lib/*/*.asm"], slow=r"lib/avx|gcm|zuc|snow|chacha|cbc|cntr|ctr|docsis|mb_mgr",
        formats="elf64", include=["lib", "", "lib/include"],
        options=lambda f: [intel(f)[0], "-DAESNI_EMU", "-DSAFE_DATA", "-DSAFE_PARAM", "-DSAFE_LOOKUP", "-DSAFE_OPTIONS", "-DAVX_IFMA"]),
    "openh264": dict(repo="https://github.com/cisco/openh264", commit="d6f1960cdd746f6dc2702d90a4162d483b932782",
        take=["*.asm"], files=["codec/*/x86/*.asm", "codec/*/*/x86/*.asm"],
        formats="elf64,elf32,win64,macho64", include=["codec/common/x86"], options=lambda f: H264.get(f, ["-DUNIX64"]) + ["-DHAVE_AVX2"]),
    "libvpx": dict(repo="https://github.com/webmproject/libvpx", commit="c178e2fa2dce5e72d48414952b0b7595f6f4492e",
        take=["*.asm"], files=["vp8/*/x86/*.asm", "vp9/*/x86/*.asm", "vpx_dsp/x86/*.asm", "vpx_ports/*.asm"], skip=r"_arm|arm64", slow=r"highbd_|sad4d|avg_|subpixel_8t|variance",
        formats="elf64", include=[""], options=lambda f: [],
        made=lambda f: {"vpx_config.asm": config(f, VPX_ARCH_X86=int("64" not in f), VPX_ARCH_X86_64=int("64" in f), CONFIG_PIC=1,
                                                 CONFIG_VP9_HIGHBITDEPTH=1, CONFIG_POSTPROC=1, CONFIG_VP9_POSTPROC=1, CONFIG_ENCODERS=1, CONFIG_BIG_ENDIAN=0)}),
    "svt-av1": dict(repo="https://github.com/AOMediaCodec/SVT-AV1", commit="2b58f5bf1c63c14972979094cb7eed2f99f6a1ad",
        take=["/Source/Lib/ASM_*/*.asm"], files=["Source/Lib/ASM_*/*.asm"], skip=r"x86inc|abi_support|x64inc|x64Macro", slow=r"ASM_AVX2|subpel|8t",
        formats="elf64,win64", include=["Source/Lib/ASM_AVX2", "Source/Lib/ASM_SSE2", "Source/Lib/ASM_SSSE3", ""], options=lambda f: x86inc(f, "svt")),
    "libjpeg-turbo": dict(repo="https://github.com/libjpeg-turbo/libjpeg-turbo", commit="3c5fa570b24d37a0038e8ab66d04712f9dd56020",
        take=["/simd/nasm/", "/simd/x86_64/*.asm", "/simd/i386/*.asm"], files=lambda f: ["simd/%s/*.asm" % ("x86_64" if "64" in f else "i386")], skip=r"ext-|jsimdcpuext",
        formats="elf64,elf32,win64,win32,macho64,obj,aout", include=["simd/nasm", "simd/x86_64", "simd/i386"],
        options=lambda f: JPEG[f] + (["-D__x86_64__"] if "64" in f else [])),
    "mikeos": dict(repo="https://github.com/mig-hub/mikeOS", commit="685306a87ddf1a41c069ec7670d24c7d2023ff20",
        take=["*.asm", "*.inc"], files=["source/kernel.asm", "source/bootload/bootload.asm", "programs/*.asm"],
        formats="bin", include=["source", "programs"], options=lambda f: []),
    "ffmpeg": dict(repo="https://github.com/FFmpeg/FFmpeg", commit="eb25bbe1475d5b6d305b16f433106c730f620b9f",
        take=["*.asm"], files=["lib*/x86/*.asm"], skip=r"x86inc|x86util", slow=r"hevc|vp9|vvc|h264|scale|tx_float|output|yuv2|dsputil|pred|lossless|idct|fdct|pixel|resample|rematrix|colorspace|loopfilter|yadif|vc1dsp_mc|qpel|flacdsp|me_cmp",
        formats="elf64,elf32,win64", include=["", "libavcodec/x86", "libavutil/x86"], options=lambda f: ["-DPIC", "-Pconfig.asm"] + (["-DPREFIX"] if macho_like(f) else []),
        made=lambda f: {"config.asm": config(f, HAVE_ALIGNED_STACK=1, HAVE_PRIVATE_EXTERN=1, HAVE_X86_SSE2AVX=0, CONFIG_RV40_DECODER=1, CONFIG_VC1DSP=1, CONFIG_TTA_ENCODER=1,
                                             CONFIG_TTA_DECODER=1, **{"HAVE_%s_EXTERNAL" % x: 1 for x in "MMX SSE SSE2 SSSE3 AVX FMA3 FMA4 XOP AVX2 AVX512 AVX512ICL".split()}),
                         "config_components.asm": ""}),
    "boringssl": dict(repo="https://github.com/google/boringssl", commit="f24cd3cd5e22fcfda0080cfe2da127db5b26e8d3",
        take=["/gen/**/*-win.asm"], files=lambda f: ["gen/*/*x86_64-win.asm" if f == "win64" else "gen/*/*86-win.asm"],
        formats="win64,win32", include=[""], options=lambda f: []),
    "syslinux": dict(repo="https://github.com/geneC/syslinux", commit="5e426532210bb830d2d7426eb8d8c154d9dfcba6",
        take=["*.asm", "*.inc", "*.mac"], files=["core/*.asm", "mbr/*.asm", "memdisk/*.asm", "dosutil/*.asm", "diag/*/*.asm", "com32/*/*.asm", "com32/*/*/*.asm"],
        formats="bin,elf32,elf64", include=["core", "mbr", "memdisk", "dosutil", ""], options=lambda f: ["-DDATE_STR=\"0x5555\"", "-DHEXDATE=0x5555", "-DDATE='x'"]),
    "freedos": dict(repo="https://github.com/FDOS/kernel", commit="ad37e3a4c44011568157eac83bd3510b149982f7",
        take=["*.asm", "*.inc", "*.mac"],
        files=lambda f: ["kernel/*.asm", "drivers/*.asm", "utils/*.asm"] if f == "obj" else ["boot/*.asm", "test/*.asm", "test/*/*.asm", "test/lmacros/tests/*.asm"],
        formats="obj,bin", include=["kernel", "hdr", "drivers", "boot", "test/lmacros", ""], options=lambda f: ["-DXCPU=86", "-DWATCOM"] if f == "obj" else ["-DISFAT16"]),
}
WARNING = re.compile(r"^(?:.*/)?([^:\n/]+:\d+):(?:\d+:)? (?:warning|error): .*-w\+([a-z0-9-]+)\]$", re.M)


def git(folder, *words):
    return subprocess.run(["git", "-C", str(folder), "-c", "advice.detachedHead=false", *words], capture_output=True, text=True, check=False)


def fetch(name):
    """The project's folder, at its commit; or what went wrong."""
    p, folder = PROJECTS[name], WHERE / name
    taken = folder / ".git" / "taken"           # what an earlier run has fetched
    if taken.exists() and taken.read_text() == p["commit"] + repr(p["take"]):
        return folder, ""
    folder.mkdir(parents=True, exist_ok=True)
    r = None
    for words in (["init", "-q"], ["config", "core.autocrlf", "false"], ["sparse-checkout", "set", "--no-cone", *p["take"]],
                  ["fetch", "-q", "--depth", "1", "--filter=blob:none", p["repo"], p["commit"]],
                  ["config", "remote.origin.url", p["repo"]], ["config", "remote.origin.promisor", "true"],
                  ["config", "remote.origin.partialclonefilter", "blob:none"], ["checkout", "-q", p["commit"]]):
        r = git(folder, *words)
        if r.returncode != 0:
            return None, "git %s: %s" % (words[0], r.stderr.strip()[:300])
    taken.write_text(p["commit"] + repr(p["take"]))
    return folder, ""


def assemble(tool, f, source, options, out, own):
    listing = out + ".lst"
    r = subprocess.run(["prlimit", "--as=%d" % MEMORY, tool, "-f", f, *own, *options, str(source), "-o", out, "-l", listing],
                       capture_output=True, text=True, errors="replace", timeout=TIMEOUT, cwd=source.parent, check=False)
    if r.returncode != 0:
        return r, None, []
    data = Path(out).read_bytes()
    if f in ("win64", "win32", "coff"):
        data = data[:4] + bytes(4) + data[8:]       # when it was made
    if f in ("obj", "obj2"):                        # who made it, which is the second record
        first = 3 + int.from_bytes(data[1:3], "little")
        data = data[:first] + data[first + 3 + int.from_bytes(data[first + 1:first + 3], "little"):]
    rows = [l for l in Path(listing).read_text(errors="replace").split("\n") if "******************" not in l]
    return r, data, rows


def without_name(data):
    """A COFF object's parts, without the assembler's name; or nothing where there's code outside of .text."""
    parts = programs.read_coff(data)
    outside = [n for n, (_, flags) in parts[0].items() if int(flags, 16) & 0x20 and not n.endswith(".text")]
    return None if outside else parts


def without_chance(theirs, ours):
    """NASM's OMF object with 0 for the type of each label that has none in npkasm's (see borland-untyped in docs/NASM.md)."""
    out, at = bytearray(theirs), 0
    while at + 3 <= len(ours) == len(out):
        kind, stop = ours[at], at + 2 + int.from_bytes(ours[at + 1:at + 3], "little")
        p, changed = at + 5, False
        while kind in (0x88, 0x89) and ours[at + 3:at + 5] == b"\xc0\xe6" and p < stop:
            p += 1 + ours[p]
            if ours[p:p + 2] == bytes(2):
                out[p:p + 2], changed = bytes(2), True
            p += 2
            for _ in range(2):                      # the group and the segment
                p += 2 if ours[p] & 0x80 else 1
            p += 4 if kind == 0x89 else 2
        if changed:
            out[stop] = -sum(out[at:stop]) & 255
        at = stop + 1
    return bytes(out)


def dwarf_lines(path):
    """Which line each address belongs to, as [((sequence, address), file, line)]."""
    dump = subprocess.run([DWARFDUMP, "--debug-line", path], capture_output=True, text=True, check=True).stdout
    rows, names, number, sequence = [], {}, "", 0
    for m in re.finditer(r"^(debug_line\[)|^file_names\[ *(\d+)\]|^ +name: \"(.*)\"|^0x([0-9a-f]+) +(\d+) +\d+ +(\d+) .*?(end_sequence)?$", dump, flags=re.M):
        if m[1]:
            names = {}
        elif m[2]:
            number = m[2]
        elif m[3] is not None:
            names[number] = os.path.basename(m[3])
        elif m[7]:
            sequence += 1
        elif rows and rows[-1][0] == (sequence, int(m[4], 16)):
            rows[-1] = (rows[-1][0], names.get(m[6]), int(m[5]))
        elif not (rows and rows[-1][0][0] == sequence and rows[-1][2] == int(m[5])):        # NASM forgets one of the same number in another file
            rows.append(((sequence, int(m[4], 16)), names.get(m[6]), int(m[5])))
    return rows


def compare(job):
    name, f, source, options = job
    with tempfile.TemporaryDirectory(prefix="real-") as d:
        t0 = time.time()
        a, x, xl = assemble(NASM, f, source, options, d + "/nasm", [])
        t1 = time.time()
        b, y, yl = assemble(NPKASM, f, source, options, d + "/npkasm", ["--no-gnu-stack"])
        t2 = time.time()
        style = {"elf64": "stabs", "elf32": "dwarf", "win64": "cv8", "win32": "cv8", "obj": "borland"}.get(f)
        debug = []
        if style and x is not None and x == y and t1 - t0 < 1:
            for tool, own in ((NASM, []), (NPKASM, ["--no-gnu-stack", "--debug-macros=body"])):       # into the same file: CodeView has its name
                r, data, _ = assemble(tool, f, source, options, d + "/debug", [*own, "-g", "-F", style])
                debug.append(data if data is None or style in ("stabs", "borland") else dwarf_lines(d + "/debug") if style == "dwarf" else without_name(data))
        if style == "borland" and debug and None not in debug:
            debug[0] = without_chance(*debug)
    warned = [sorted({w for w in WARNING.findall(r.stderr) if w[1] not in OWN}) for r in (a, b)]
    wrong = ""
    if x is None or y is None:
        if x is not None or y is not None or b.returncode != 1:
            wrong = "nasm ended with %d and npkasm with %d\n    nasm:   %s\n    npkasm: %s" % (
                a.returncode, b.returncode, a.stderr[:200].strip(), b.stderr[:400].strip())
    elif x != y:
        i = next((i for i in range(min(len(x), len(y))) if x[i] != y[i]), min(len(x), len(y)))
        wrong = "%d and %d bytes, and the first that differ are at %#x: %s and %s" % (len(x), len(y), i, x[i:i + 12].hex(" "), y[i:i + 12].hex(" "))
    elif xl != yl:
        i = next((i for i in range(min(len(xl), len(yl))) if xl[i] != yl[i]), min(len(xl), len(yl)))
        wrong = "the listings, from line %d on\n    nasm:   %s\n    npkasm: %s" % (i + 1, *((l[i] if i < len(l) else "")[:160] for l in (xl, yl)))
    elif debug and debug[0] is not None and debug[0] != debug[1]:       # NASM can't do -F cv8 without a line of code
        wrong = "what -F %s writes" % style
    elif warned[0] != warned[1]:
        wrong = "only nasm warns %s\n    only npkasm warns %s" % tuple([w for w in p if w not in q][:4] for p, q in (warned, warned[::-1]))
    return job, wrong, x is None, t1 - t0, t2 - t1


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("projects", nargs="*", metavar="PROJECT", help=", ".join(PROJECTS))
    p.add_argument("--all", action="store_true", help="the slow files too")
    p.add_argument("--formats", help="these, and not the project's own")
    p.add_argument("-k", metavar="WORD", help="only files whose path has it")
    p.add_argument("-j", type=int, default=min(8, os.cpu_count() or 1))
    p.add_argument("-v", action="store_true", help="show every difference, not just the first ten")
    o = p.parse_args()
    chosen = o.projects or list(PROJECTS)
    if any(n not in PROJECTS for n in chosen):
        sys.exit("the projects are " + ", ".join(PROJECTS))
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        fetched = dict(zip(chosen, pool.map(fetch, chosen)))
    for name, (folder, trouble) in fetched.items():
        if folder is None:
            sys.exit("FAIL: %s can't be fetched: %s" % (name, trouble))
    jobs = []
    for name in chosen:
        project, folder = PROJECTS[name], fetched[name][0]
        for f in (o.formats or project["formats"]).split(","):
            include = [folder / i for i in project["include"]]
            if "made" in project:
                made = WHERE / "made" / name / f
                made.mkdir(parents=True, exist_ok=True)
                for file, text in project["made"](f).items():
                    (made / file).write_text(text)
                include.insert(0, made)
            options = [w for i in include for w in ("-I", str(i) + "/")] + project["options"](f)
            patterns = project["files"](f) if callable(project["files"]) else project["files"]
            for source in sorted({s for g in patterns for s in folder.glob(g)}):
                path = str(source.relative_to(folder))
                if ("skip" in project and re.search(project["skip"], path)) or (o.k and o.k not in path):
                    continue
                if not o.all and "slow" in project and re.search(project["slow"], path):
                    continue
                jobs.append((name, f, source, options))
    wrong, same, refused, took = 0, {}, 0, [0.0, 0.0]
    with concurrent.futures.ThreadPoolExecutor(o.j) as pool:
        for job, trouble, both, t0, t1 in pool.map(compare, jobs):
            took = [took[0] + t0, took[1] + t1]
            if trouble:
                wrong += 1
                if o.v or wrong <= 10:
                    print("FAIL %s [%s] %s: %s" % (job[0], job[1], job[2].relative_to(WHERE / job[0]), trouble))
            elif both:
                refused += 1
            else:
                same[job[0]] = same.get(job[0], 0) + 1
    print("%s: %d files of %d projects the same (%s), %d refused by both, %d wrong; nasm %.0f s, npkasm %.0f s" % (
        "FAIL" if wrong or not same else "PASS", sum(same.values()), len(same), ", ".join("%s %d" % kv for kv in same.items()),
        refused, wrong, *took))
    sys.exit(1 if wrong or not same else 0)


if __name__ == "__main__":
    main()
