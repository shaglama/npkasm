#!/usr/bin/env python3
"""Doc 04 section 2.4 (WP-34): Combined debugger and unwinder gate (AT-18 + AT-19).

Verifies:
  1. .eh_frame exact Recipe 4 bytes, _Unwind_Backtrace, GDB stepi across every
     instruction of a %proc, and C++ throw/catch unwinding through %proc (AT-18).
  2. DWARF 5 .debug_line/.debug_info/.debug_abbrev/.debug_str with zero
     llvm-dwarfdump --verify warnings and GDB file:line stops across an
     included file, macro (--debug-macros=call and =body), and two sections (AT-19).
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    for script in ("tests/at18_ehframe.py", "tests/at19_dwarf.py"):
        r = subprocess.run([sys.executable, str(ROOT / script)], check=False)
        if r.returncode != 0:
            sys.exit(r.returncode)
    print("debug_cfi pass: AT-18 (.eh_frame/unwinder) and AT-19 (DWARF 5/GDB) both pass")


if __name__ == "__main__":
    main()
