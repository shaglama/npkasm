#!/usr/bin/env python3
"""The output formats besides elf64 and bin, in the hands of other tools.

That the files are NASM's is for tests/nasm to say. Here a linker takes them,
what it makes runs where this machine can run it, and debuggers' tools read
the debug information.
"""
import hashlib
import pathlib
import re
import struct
import subprocess
import sys
import tempfile

from at25_thin import ROOT, tool

VERSION = "20.1.8"

NPKASM = ROOT / "build/npkasm"

HELLO32 = """
global _start, say
extern greeting, length, twice, twice2, counter, table, _GLOBAL_OFFSET_TABLE_
section .text
_start: push dword [length]
        call twice                  ; which puts 38 in counter
        add  esp, 4
        cmp  dword [counter], 38
        jne  bad
        mov  esi, [table+4]         ; the address of say, from a table that the linker fills in
        jmp  esi
bad:    mov  ebx, 1
        jmp  exit
say:    mov  eax, 4
        mov  ebx, 1
        mov  ecx, greeting
        mov  edx, [length]
        int  0x80
        call here
here:   pop  ebx
        add  ebx, _GLOBAL_OFFSET_TABLE_ + $$ - here wrt ..gotpc
        mov  eax, [ebx+counter wrt ..got]
        mov  eax, [eax]             ; 38 again, by way of the global offset table
        lea  ecx, [ebx+mine wrt ..gotoff]
        sub  eax, [ecx]
        call twice2 wrt ..plt
        mov  ebx, eax               ; 42 when it all came right
exit:   mov  eax, 1
        int  0x80
section .data
mine:   dd 17
"""

OTHER32 = """
global greeting:data, length:data 4, twice:function, twice2:function, table
extern say
section .rodata
greeting: db "hello from 32 bits", 10
length: dd $ - greeting
section .data
table:  dd 0, say
common  counter 4:4
section .text
twice:  mov eax, [esp+4]
        add eax, eax
        mov [counter], eax
        ret
twice2: add eax, eax
        ret
"""

X32 = """
default rel
global _start, pointer
extern other
section .text
_start: mov  eax, [pointer]
        call other wrt ..plt
        mov  edx, [other wrt ..got]
        mov  ecx, value
        ret
section .data
value:  dd 5
pointer: dd value + 4, other - $
"""

WIN64 = """
default rel
global  main:function
extern  add_them, table, shared
section .text
main:   sub     rsp, 40
        mov     byte [flag], 7              ; the immediate stands behind the distance
        mov     dword [number+4], 1200000
        lea     rax, [table]
        mov     rcx, [rax]                  ; the address of number, from the other file's table
        mov     edx, [rcx+4]
        movzx   ecx, byte [flag]
        call    add_them                    ; 1200007
        lea     rdx, [main]
        mov     r8d, [offsets]              ; from the image's start
        mov     r9d, [offsets+4]
        sub     r9, r8                      ; how far number is from main
        add     r9, rdx
        lea     rcx, [number]
        cmp     r9, rcx
        jne     .bad
        add     eax, [shared]               ; 34560 more
        add     rsp, 40
        ret
.bad:   xor     eax, eax
        add     rsp, 40
        ret
main_end:
section .rdata
offsets: dd     main wrt ..imagebase, number wrt ..imagebase
section .data
        dd      1
number: dq      0
        global  number
section .bss
flag:   resb    1
section .pdata
        dd      main, main_end, unwind
section .xdata
unwind: db      1, 4, 1, 0, 4, 0x42, 0, 0
section .rdata$once comdat=2:only
        db      "once only"
"""

WIN64_OTHER = """
global  add_them, table, shared
extern  number
section .text
add_them: lea   eax, [rcx+rdx]
        ret
section .data
table:  dq      number
shared: dd      34560
section .rdata$once comdat=2:only
        db      "once only"
"""

WIN32 = """
global  _one, _two, _handler
export  _one
export  _two
safeseh _handler
section .text
_one:   mov     eax, text
        call    _two
        ret
_two:   xor     eax, eax
        ret
_handler: ret
section .rdata
text:   db      "text", 0
"""

ROM = """
        org  0x1fff0
        bits 32
start:  jmp  near far_away
        times 700 db $-$$ & 0xff
section .data align=64
        dd   start, far_away
section high start=0x30005
far_away: ret
"""

LINES = """
global _start
section .text
_start: nop
        inc  eax
%macro twice 1
        add  %1, 1
        add  %1, 2
%endmacro
        twice ebx
        ret
section .more exec
other:  nop
        ret
"""


MACHO = """
default rel
subsections_via_symbols
build_version macos, 11, 0
global _main:private_extern, _start
extern _seven, _words, _step, _shared
section .text
helper: lea  eax, [rdi+rdi]
        ret
_main:  push rbx
        mov  edi, 10
        call helper                 ; 20
        mov  ebx, eax
        call _step                  ; adds 300 to it
        add  ebx, eax
        add  ebx, [_seven]          ; 7
        mov  rax, [_words wrt ..gotpcrel]
        add  ebx, [rax+4]           ; 1000
        mov  rax, _words+8
        add  ebx, [rax]             ; 230000
        cmp  dword [_seven+4], 8    ; the field isn't the last of its instruction
        jne  .bad
        mov  dword [count+4], 1000000
        add  ebx, [count+4]
        mov  rax, [table+8]
        call rax                    ; 4000 more
        add  ebx, eax
        add  rbx, [_shared wrt ..gotpcrel]
        sub  rbx, [_shared wrt ..gotpcrel]
        movsxd rax, dword [away]
        lea  rcx, [away]
        add  rax, rcx
        jmp  rax
.bad:   mov  ebx, 1
.done:  mov  eax, ebx
        pop  rbx
        ret
_start: jmp  _main
section .data
table:  dq helper, more
away:   dd _main.done-$
section .rodata
        dq table
section .bss
count:  resd 2
section __TEXT,__more code
more:   mov  eax, 4000
        ret
"""

MACHO_OTHER = """
global _seven, _words, _step
section .text
_step:  mov  eax, 300
        ret
        align 16, int3
section __TEXT,__const align=8
_seven: dd 7, 8
section .data align=16
_words: dd 1, 1000, 230000
common _shared 16
"""


def run(*cmd, cwd=None):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=30, cwd=cwd, errors="replace")
    assert r.returncode == 0, f"{' '.join(map(str, cmd))}\n{r.stdout[-1500:]}{r.stderr[-1500:]}"
    return r.stdout


def assemble(folder, name, source, fmt, *options):
    (folder / f"{name}.asm").write_text(source)
    run(NPKASM, "-f", fmt, "-Werror", *options, "-o", f"{name}.o", f"{name}.asm", cwd=folder)
    return folder / f"{name}.o"


def elf32(folder):
    """Two files that need each kind of relocation the i386 has for ordinary programs, linked and run."""
    objects = [assemble(folder, "hello", HELLO32, "elf32"), assemble(folder, "other", OTHER32, "elf32")]
    run(tool("ld.lld-20", ["--version"], VERSION), "-m", "elf_i386", "-o", folder / "hello", *objects)
    r = subprocess.run([folder / "hello"], capture_output=True, text=True, timeout=30)
    assert (r.returncode, r.stdout) == (42, "hello from 32 bits\n"), (r.returncode, r.stdout)


def x32(folder):
    """No kernel here runs x32 programs, so look at what the linker filled in. It's
    GNU ld, because LLVM's writes 8 bytes into slots of 4 in the global offset table."""
    objects = [assemble(folder, "x", X32, "elfx32"), assemble(folder, "y", "global other:function\nother: ret\n", "elfx32")]
    run(tool("ld", ["--version"], "2.46"), "-m", "elf32_x86_64", "-o", folder / "x32", *objects)
    symbols = {m[2]: int(m[1], 16) for m in re.finditer(r"^([0-9a-f]+) \S (\S+)$", run("nm", folder / "x32"), re.M)}
    text = run("objdump", "-d", "-M", "intel", "--no-show-raw-insn", folder / "x32")
    assert f"# {symbols['pointer']:x} <pointer>" in text and f"call   {symbols['other']:x} <other>" in text, text
    assert re.search(rf"mov +ecx,{symbols['value']:#x}", text), text
    data = re.search(r"^ [0-9a-f]+ ((?:[0-9a-f]{8} ){3})", run("objdump", "-s", "-j", ".data", folder / "x32"), re.M)[1].split()
    words = [int.from_bytes(bytes.fromhex(w), "little") for w in data]
    assert words == [5, symbols["value"] + 4, symbols["other"] - symbols["pointer"] & 0xffffffff], (words, symbols)


def pe_image(path):
    """What a loader makes of an .exe or a .dll: (image base, entry, memory, {name: (address, size)})"""
    data = pathlib.Path(path).read_bytes()
    pe = struct.unpack_from("<I", data, 60)[0]
    count, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    wide = struct.unpack_from("<H", data, pe + 24)[0] == 0x20b
    entry = struct.unpack_from("<I", data, pe + 40)[0]
    base = struct.unpack_from("<Q", data, pe + 48)[0] if wide else struct.unpack_from("<I", data, pe + 52)[0]
    memory = bytearray(struct.unpack_from("<I", data, pe + 80)[0])
    sections = {}
    for i in range(count):
        at = pe + 24 + optional + 40 * i
        name, size, address, raw, place = struct.unpack_from("<8sIIII", data, at)
        memory[address:address + min(size, raw)] = data[place:place + min(size, raw)]
        sections[name.rstrip(b"\0").decode()] = (address, size)
    return base, entry, memory, sections


def call_at(base, entry, memory):
    """Puts an image where it wants to be, in a process of its own, and calls its entry. Its code must be 64-bit and call nobody."""
    code = "import ctypes, sys; m = open(sys.argv[1], 'rb').read(); c = ctypes.CDLL(None); c.mmap.restype = ctypes.c_void_p; " \
           "c.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]; b = int(sys.argv[2]); " \
           "assert c.mmap(b, len(m) + 4095 & -4096, 7, 0x100022, -1, 0) == b; ctypes.memmove(b, m, len(m)); " \
           "print(ctypes.CFUNCTYPE(ctypes.c_uint64)(b + int(sys.argv[3]))())"
    with tempfile.NamedTemporaryFile() as f:
        f.write(memory)
        f.flush()
        return int(run(sys.executable, "-c", code, f.name, base, entry))


def lld_link(folder, output, *args):
    return run("lld-link-20", "/nologo", "/nodefaultlib", "/subsystem:console", f"/out:{folder / output}", *args)


def win64(folder):
    """Two files that need each relocation of win64, with COMDAT sections in both, linked and run."""
    objects = [assemble(folder, "main", WIN64, "win64"), assemble(folder, "other", WIN64_OTHER, "win64")]
    lld_link(folder, "a.exe", "/entry:main", "/base:0x230000000", "/fixed", "/opt:noref", *objects)
    base, entry, memory, sections = pe_image(folder / "a.exe")
    assert call_at(base, entry, memory) == 1234567
    # The table of .pdata: where main begins and ends, and what unwinds it.
    at, size = sections[".pdata"]
    begin, end, info = struct.unpack_from("<III", memory, at)
    assert size == 12 and begin == entry and memory[end - 1] == 0xc3 and memory[info] == 1, (begin, end, info)
    assert memory.count(b"once only") == 1, "the linker is to keep one copy of a COMDAT section"


def win32(folder):
    """Handlers, exports and addresses, as the linker understood them."""
    obj = assemble(folder, "dll", WIN32, "win32")
    lld_link(folder, "a.dll", "/dll", "/noentry", "/safeseh", "/base:0x10000000", obj)
    dump = run("llvm-readobj-20", "--coff-exports", "--coff-load-config", folder / "a.dll")
    assert re.findall(r"^  Name: (\w+)", dump, re.M) == ["one", "two"], dump       # it takes C's _ off
    base, _, memory, _ = pe_image(folder / "a.dll")
    one, two = (int(x, 16) for x in re.findall(r"^  RVA: 0x([0-9A-F]+)", dump, re.M))
    assert memory[one] == 0xb8 and memory[struct.unpack_from("<I", memory, one + 1)[0] - base:][:4] == b"text"      # mov eax, text
    assert one + 10 + struct.unpack_from("<i", memory, one + 6)[0] == two                                 # call _two


def codeview(folder, fmt):
    """-g for Windows: LLVM's linker makes a .pdb of it, in which the lines and labels are found again."""
    obj = assemble(folder, "lines", LINES.replace(" exec", " code"), fmt, "-g")
    lld_link(folder, "a.exe", "/entry:start" if fmt == "win32" else "/entry:_start", "/debug", f"/pdb:{folder / 'a.pdb'}", *(["/safeseh:no"] if fmt == "win32" else []), obj)
    text = run("llvm-pdbutil-20", "dump", "--l", "--symbols", folder / "a.pdb")
    assert "lines.asm (MD5: " + hashlib.md5((folder / "lines.asm").read_bytes()).hexdigest().upper() + ")" in text, text
    rows = [(int(line), int(at, 16)) for m in re.finditer(r"line/addr entries = \d+\n((?: +\d+ [0-9A-F]+.*\n)+)", text)
            for line, at in re.findall(r"(\d+) ([0-9A-F]{8})", m[1])]
    assert [line for line, _ in rows] == [4, 5, 7, 8, 11, 13, 14], (rows, text)
    assert re.findall(r"S_LABEL32.*`(\w+)`", text) == ["_start", "other"], text


def macho_image(path):
    """The same of a macOS program that has a place of its own."""
    data = path.read_bytes()
    at, segments, entry = 32, [], None
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        kind, size = struct.unpack_from("<II", data, at)
        if kind == 0x19:
            name, address, room, place, length = struct.unpack_from("<16sQQQQ", data, at + 8)
            segments += [(address, room, data[place:place + length])] if not name.startswith(b"__PAGEZERO") else []
        elif kind == 0x80000028:
            entry = struct.unpack_from("<Q", data, at + 8)[0]
        at += size
    base = min(address for address, _, _ in segments)
    memory = bytearray(max(address + room for address, room, _ in segments) - base)
    for address, _, content in segments:
        memory[address - base:address - base + len(content)] = content
    return base, entry, memory


def macho64(folder):
    """Two files that need each relocation of 64-bit Mach-O but the one for thread-local variables, linked and run."""
    objects = [assemble(folder, "main", MACHO, "macho64"), assemble(folder, "other", MACHO_OTHER, "macho64")]
    run(tool("ld64.lld-20", ["--version"], VERSION), "-arch", "x86_64", "-platform_version", "macos", "11.0", "11.0",
        "-no_pie", "-e", "_start", "-o", folder / "prog", *objects)
    assert call_at(*macho_image(folder / "prog")) == 1235327


def macho_dwarf(folder, fmt):
    """-g for macOS, where debuggers read an object as it is. This one has code in two sections."""
    dump = tool("llvm-dwarfdump-20", ["--version"], VERSION)
    obj = assemble(folder, "lines", LINES.replace("section .more exec", "section __TEXT,__more code"), fmt, "-g")
    assert "No errors." in run(dump, "--verify", obj)
    rows = [(int(m[1], 16), int(m[2])) for m in re.finditer(r"^0x([0-9a-f]+) +(\d+) .*", run(dump, "--debug-line", obj), re.M) if "end_sequence" not in m[0]]
    assert [line for _, line in rows] == [4, 5, 10, 11, 13, 14] and len({at for at, _ in rows}) == 6, rows


def hex_files(folder, fmt, reader):
    """objcopy makes of the text what -f bin writes."""
    text = assemble(folder, "rom", ROM, fmt)
    flat = folder / "rom.bin"
    run(NPKASM, "-f", "bin", "-o", flat, folder / "rom.asm")
    run(tool("objcopy", ["--version"], "2.46"), "-I", reader, "-O", "binary", text, folder / "back.bin")
    assert (folder / "back.bin").read_bytes() == flat.read_bytes()


def dwarf(folder, fmt, emulation):
    """-g in files with addresses of 4 bytes, before and after linking."""
    dump = tool("llvm-dwarfdump-20", ["--version"], VERSION)
    obj = assemble(folder, "lines", LINES, fmt, "-g")
    run(tool("ld.lld-20", ["--version"], VERSION), "-m", emulation, "-o", folder / "lines", obj)
    for path in [folder / "lines"] if fmt == "elfx32" else [obj, folder / "lines"]:      # LLVM can't relocate an x32 object
        assert "No errors." in run(dump, "--verify", path)
        table = run(dump, "--debug-line", path)
        lines = [int(m[1]) for m in re.finditer(r"^0x[0-9a-f]+ +(\d+) .*", table, re.M) if "end_sequence" not in m[0]]
        assert lines == [4, 5, 10, 11, 13, 14], (path, lines)
        assert re.search(r"addr_size\W+0x04", run(dump, "--debug-info", path)), "the addresses aren't 4 bytes wide"


def stabs(folder, fmt):
    """objdump reads .stab, and gives a macro's instructions the lines of its body."""
    obj = assemble(folder, "stab", LINES, fmt, "-F", "stabs")
    text = run("objdump", "--stabs", obj)
    rows = re.findall(r"^\d+ +(SO|SOL|SLINE) +\d+ +(\d+) +([0-9a-f]+)", text, re.M)
    assert [int(line) for kind, line, _ in rows if kind == "SLINE"] == [4, 5, 7, 8, 11, 13, 14], text
    assert "stab.asm" in text and rows[0][0] == rows[-1][0] == "SO", text


CHECKS = {
    "elf32": lambda d: elf32(d),
    "elfx32": lambda d: x32(d),
    "win64": lambda d: win64(d),
    "win32": lambda d: win32(d),
    "cv8 win64": lambda d: codeview(d, "win64"),
    "cv8 win32": lambda d: codeview(d, "win32"),
    "ith": lambda d: hex_files(d, "ith", "ihex"),
    "srec": lambda d: hex_files(d, "srec", "srec"),
    "dwarf elf32": lambda d: dwarf(d, "elf32", "elf_i386"),
    "dwarf elfx32": lambda d: dwarf(d, "elfx32", "elf32_x86_64"),
    "stabs elf32": lambda d: stabs(d, "elf32"),
    "stabs elf64": lambda d: stabs(d, "elf64"),
    "macho64": lambda d: macho64(d),
    "dwarf macho64": lambda d: macho_dwarf(d, "macho64"),
    "dwarf macho32": lambda d: macho_dwarf(d, "macho32"),
}


def main():
    failed = 0
    for name, check in CHECKS.items():
        with tempfile.TemporaryDirectory() as folder:
            try:
                check(pathlib.Path(folder))
            except AssertionError as e:
                failed += 1
                print(f"FAIL {name}: {e}")
    print(f"{'FAIL' if failed else 'PASS'}: {len(CHECKS)} checks of the other formats, {failed} wrong")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
