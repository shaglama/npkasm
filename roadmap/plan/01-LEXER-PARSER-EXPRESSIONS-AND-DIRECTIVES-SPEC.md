# 01 — Compatibility Profile, Lexer, Expressions, Effective Addresses & Directives

## 1. The compatibility profile

"NASM-compatible" means the profile in this section, and nothing wider. The reference is one pinned NASM (doc 04 §1), always run with an explicit `-f elf64` or `-f bin`, because NASM's own default output is a flat binary and `npkasm`'s is ELF64.

Every construct is in one of three classes, and every test fixture names its class:

| Class | Meaning | How it's checked |
| :--- | :--- | :--- |
| **S (same)** | The same source gives the same section bytes and the same relocations as the reference. | Byte for byte, in both tools. |
| **T (translated)** | `npkasm` spells it differently, or chooses differently. The fixture holds both sources. | The reference assembles the translation; bytes or meaning are compared, as the fixture says. |
| **X (extension)** | NASM has nothing like it. | Hand-derived answers in the fixture. |

Anything outside the profile is refused by name. It's never guessed at.

### Choices that follow NASM (class S)

Each was checked against NASM 2.16.01; the bytes are what it writes.

| Source (`bits 64`) | Bytes or result |
| :--- | :--- |
| `mov rax, [rax*2]` | `48 8B 04 00`: an index alone with scale 2 is split into `[rax + rax]`. In the same way `*3`, `*5` and `*9` become base + index. |
| `mov rax, [nosplit rax*2]` | `48 8B 04 45 00 00 00 00`: the index-only form with a 32-bit displacement. |
| `[rel sym]`, `[abs sym]`, `default rel`, `default abs` | The only spellings of RIP-relative and absolute addresses. `[rip + sym]` is refused, as NASM refuses it, with a note that names `[rel sym]`. |
| `.loop:` before any ordinary label | Accepted, as the label `.loop`. `npkasm` adds the warning `NPKASM-SYN-012`, which is off unless `-w+orphan-local` is given. |
| `@name:` | An identifier may begin with `@`. |
| `align 8` with no fill | Bytes `90` in every section, data sections included. `align 8, db 0` fills with zeros. Multi-byte NOPs come only with `%use smartalign`. |
| `call sym`, `jmp sym` with an external `sym` | `R_X86_64_PC32`, addend −4. `call sym wrt ..plt` gives `R_X86_64_PLT32`. |
| `jmp short sym` out of range | An error, never a silent widening. |
| `do 1`, `dy 1` | An error: a bare integer isn't accepted at 128 or 256 bits. |

### Choices that differ on purpose (class T or X)

| `npkasm` | Why | Fixture |
| :--- | :--- | :--- |
| `weak sym` | NASM has only `global sym:function weak`. Both spellings are accepted. | T: the `global` form is the translation. |
| A reference to a weak symbol defined in the same section keeps its relocation. | NASM folds it, so a strong definition elsewhere can't replace the weak one. | X: the relocation is given by hand, and a link with a strong override must call the override. |
| `[fs:sym wrt ..tpoff]` → `R_X86_64_TPOFF32` | NASM 2.16.01 has no spelling for it. | T against GNU `as` (`fs:sym@TPOFF`). |
| `%proc`, `%scope`, `%let`, `%for`, typed parameters | Extensions (doc 02). | X |

## 2. Tokens

`npkasm` uses one `Tok` enum for the preprocessor and the parser, as `npkcee` does.

- **Lines.** A backslash directly before a newline joins the next line while the file is read. This happens before comments are taken off, so a comment that ends in a backslash takes the next line with it (class S). The `LineMap` keeps, for each joined line, the offset at which each physical line starts, so any byte maps back to its physical line and column.
- **Comments.** `;` to the end of the joined line, except inside a string.
- **Numbers.** Hex `0x1f`, `0h1f`, `1fh`, `$01f` (a digit must follow `$`; NASM calls this form obsolete); binary `0b`, `0y`, `1010b`; octal `0o`, `0q`, `77q`, `77o`; decimal, with an optional `d`. `_` is allowed between digits. A number that needs more than 64 bits is an error (`NPKASM-LEX-003`).
- **Strings.** `'…'` and `"…"` hold their bytes as they stand. `` `…` `` reads C escapes and `\u`, `\U`. In an expression a string of 1 to 8 bytes is a number, packed with its first byte lowest; a longer one is an error. In `db`–`dy` a string is its bytes, padded with zeros to the element's width.
- **Encoding.** Source is bytes. Bytes of 0x80 and above are allowed in strings, comments and identifiers and are never decoded. A NUL outside a string is an error.
- **Identifiers.** First character `[A-Za-z_.?@]` or a byte ≥ 0x80, then also digits, `$`, `#` and `~`. A leading `$` marks an identifier that would otherwise be a reserved word (`$eax`).
- **Labels.** `foo:` sets `cur_global`. `.x` belongs to it, as `foo.x`. `..@17.done` comes from a macro's `%%done` and leaves `cur_global` alone. A symbol defined twice with different values is an error at the second place, with a note at the first.

## 3. Expressions

### 3.1 Values

Every value is a 64-bit pattern together with one class:

| Class | Holds | Example |
| :--- | :--- | :--- |
| `Abs(n)` | a number | `4*8` |
| `Sec(s, off)` | a place in section `s` | a label, `$`, `$$` |
| `Ext(sym, add)` | an external symbol plus a number | `printf + 4` |
| `Diff(a, place)` | a symbol minus the place being written | `x - $` |

`+` and `-` with an `Abs` keep the class. `Sec(s,a) - Sec(s,b)` is `Abs(a-b)` for fixed places. A weak definition can move at link time, so `weak_label-$` stays a `Diff` even in the same section. Subtracting a weak symbol from itself still cancels it.

`Ext` or `Sec` of another section minus a fixed place in the current section is `Diff`, which only a 4- or 8-byte data item or a RIP displacement can hold. Every other operator needs `Abs` on both sides. Anything else is `NPKASM-EXP-009`, including subtracting a replaceable weak symbol from a different place.

### 3.2 Operators, from loosest to tightest

`?:` · `||` · `^^` · `&&` · `= == <> != < <= > >= <=>` · `|` · `^` · `&` · `<< >> <<< >>>` · `+ -` · `* / // % %%` · unary `+ - ~ !`

- Arithmetic wraps at 64 bits (`+%`, `-%`, `*%`). `/` and `%` are unsigned, `//` and `%%` signed. `>>` and `<<` are logical, `>>>` keeps the sign. So `-7/2` is `0x7FFFFFFFFFFFFFFC` and `-7//2` is −3 (class S).
- Dividing by zero is an error, and so is `INT64_MIN // -1`. A shift count outside 0 to 63 is an error too (class T: NASM's answer is whatever the machine's own shift does, so `1<<64` is 1).
- Comparisons and the logical operators give 0 or 1; `<=>` gives −1, 0 or 1. Comparisons are signed.
- Whether a value fits is asked where it's used, never in the middle. A `db` accepts −128 to 255, and so on by width; outside that it's a warning that can be made an error, and the value is cut to the width (class S).

### 3.3 Critical expressions

An expression is **critical** when its value decides how many bytes are written and nothing can be laid out without it: the count of `times`, of `resb`–`resy` and of `incbin`, the operand of `align`, `alignb` and `org`, and everything that `%if`, `%assign`, `%rep` and `%[…]` read.

- A critical expression may use only symbols that are already defined above it. A forward reference is `NPKASM-EXP-011`, in `equ` chains too. NASM refuses it for `times` in the same way.
- `equ` may refer forward if no critical expression uses it.
- Preprocessor expressions are read before any address exists. `%if`, `%assign` and `%[…]` therefore take numbers, strings and macros, and never labels or `$` (`NPKASM-EXP-012`). NASM's assembler mode does accept `%if $-start`, but its `-E` mode refuses it, so this is class T: the fixture uses a constant.

This rule is what makes layout converge (doc 03 §3).

## 4. Effective addresses

- `mov rax, table` is the address of `table`; `mov rax, [table]` is the 8 bytes there. `mov rax, table` writes `48 B8` with `R_X86_64_64`; `mov rax, dword table` writes `48 C7 C0` with `R_X86_64_32S`; `mov eax, table` writes `B8` with `R_X86_64_32`.
- The start mode is `default abs`. Under `default rel` an address with no register becomes RIP-relative, unless it says `abs` or has an `fs:` or `gs:` prefix; `[rel fs:…]` said outright still works.
- What stands in the brackets is reduced to `base + index*scale + value`. An expression that leaves more than two registers, a scale outside 1, 2, 4, 8 after the splits of §1, a register times a register, or a negative scale is `NPKASM-EA-002`.
- Base and index are both 64-bit or both 32-bit (the latter with prefix 67); in 16-bit addressing only `bx`/`bp` with `si`/`di` are allowed. Anything mixed is `NPKASM-EA-003`.
- `rsp` can't be an index: with scale 1 it's swapped with the base, otherwise it's an error. `r12` **can** be an index, because `REX.X` tells it from `rsp`.
- Which register is base when both could be follows the reference: `[rbp + rax]` writes `48 8B 44 05 00` and `[rax + rbp]` writes `48 8B 04 28`.
- A displacement is signed: with 64-bit addressing it must be in −2³¹ … 2³¹−1, or be written as the same pattern in 64 bits. `[byte …]` and `[dword …]` fix its width.

## 5. Data, space and structures

- `db dw dd dq dt do dy` are 1, 2, 4, 8, 10, 16 and 32 bytes. `dt` takes floats, `do` and `dy` strings and floats, as in §1. Floats are converted exactly and rounded to nearest even.
- `resb`–`resy` reserve space. Outside a NOBITS section they write zeros, with a warning (class S). Data in a NOBITS section is refused; NASM only warns, and drops it.
- `times n stmt` with `n` ≥ 0; a negative count is an error.
- `incbin "path"[, start[, len]]` copies the file's bytes untouched: no line joining, no decoding. A start or length past the end is an error.
- **Finding files.** `%include` and `incbin` look in the directory of the file that holds the directive, then in each `-I` directory in order. Each lookup goes through `nfs.open_beneath` on that directory, so a name that leaves it is refused. An absolute path is refused unless `--allow-absolute-include` is given (class T).
- `struc` defines its name as 0, each `.field` as its offset, and `<name>_size`. Fields may only be reserved space. `istruc`/`at`/`iend` fill gaps with zeros; an `at` that goes backwards or a field longer than its place is `NPKASM-STR-004`.

## 6. Sections and symbols

| Section | Type | Flags | Alignment | Entry size |
| :--- | :--- | :--- | :---: | :---: |
| `.text` | PROGBITS | A X | 16 | 0 |
| `.rodata` | PROGBITS | A | 4 | 0 |
| `.data` | PROGBITS | A W | 4 | 0 |
| `.bss` | NOBITS | A W | 4 | 0 |
| `.tdata` | PROGBITS | A W T | 4 | 0 |
| `.tbss` | NOBITS | A W T | 4 | 0 |
| `.init_array`, `.fini_array`, `.preinit_array` | INIT_ARRAY, FINI_ARRAY, PREINIT_ARRAY | A W | 8 | 8 |
| `.note.*` | NOTE | A | 4 | 0 |
| any other name | PROGBITS | A | 1 | 0 |

`.note.*` differs from NASM 2.16.01, which makes it PROGBITS, and `.init_array` has W, which NASM leaves off: both are class T. The attributes on a `section` line replace the defaults; a second line for the same section may repeat them but not change them.

- `global name[:function|:data [size]] [weak|strong] [default|hidden|protected|internal]`, `extern`, `common name size[:align]`.
- A label in `.tdata` or `.tbss` has the symbol type TLS.
- `$$` is the start of the current section's part of this file; `$` is the start of the current statement, or of the current repetition under `times`.

## 7. Modes

`bits 64` is the default for ELF64. `bits 16` and `bits 32` are accepted only with `-f bin` (doc 03 §5).
