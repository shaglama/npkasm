#!/usr/bin/env python3
"""The clock behind __?DATE?__ and __?TIME?__, against two witnesses: the C
library for many zones and moments (every change of daylight saving is one
second away from some of them), and NASM for the present one.

A zone here can have a folder behind it, after a space: the TZDIR to look in.
`few` has no file but posixrules, as where the old names of zones aren't
installed, and `none` hasn't even that."""

import os
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
NPKASM = ROOT / "build/npkasm"
ZONES = [
    None, "", "UTC", ":UTC", "America/Chicago", "Asia/Kolkata", "Europe/London", "Europe/Dublin",
    "Australia/Sydney", "Australia/Lord_Howe", "Pacific/Auckland", "Pacific/Apia", "America/Sao_Paulo",
    "America/St_Johns", "Asia/Tehran", "Africa/Casablanca", "Antarctica/Troll", "EST5EDT", "XYZ-3",
    "XYZ+3:30", "<+05>-5", "CET-1CEST,M3.5.0,M10.5.0/3", "NZST-12NZDT,M9.5.0,M4.1.0/3",
    "EST5EDT few", "EST5EDT none", "PST8PDT none", "America/Chicago few", "AAA3BBB,J60/0,J300", "AAA3BBB2:30,59,300/-1", "AEST-10AEDT,M10.1.0,M4.1.0/3", "nonsense"]
SOURCE = """db __?DATE?__,__?TIME?__,__?UTC_DATE?__,__?UTC_TIME?__
dq __?DATE_NUM?__,__?TIME_NUM?__,__?POSIX_TIME?__,__UTC_DATE_NUM__,__UTC_TIME_NUM__
%defstr y __?TIME_NUM?__
db y,__DATE__
"""


FOLDERS = {}        # what a zone's second word means


def setting(zone):
    """The variables that choose a zone."""
    name, _, folder = (zone or "").partition(" ")
    return {**({} if zone is None else {"TZ": name}), **({"TZDIR": FOLDERS[folder]} if folder else {})}


def environment(zone, **more):
    env = {k: v for k, v in os.environ.items() if k not in ("TZ", "TZDIR", "SOURCE_DATE_EPOCH")}
    return {**env, **setting(zone), **more}


def expected(zone, moments):
    os.environ.pop("TZ", None)
    os.environ.pop("TZDIR", None)
    os.environ.update(setting(zone))
    time.tzset()
    out = []
    for m in moments:
        t = time.localtime(m)
        out.append(f"{t.tm_gmtoff} {t.tm_year * 10000 + t.tm_mon * 100 + t.tm_mday} "
                   f"{t.tm_hour * 10000 + t.tm_min * 100 + t.tm_sec}")
    return out


def changes(zone):
    """The moments around each change of the zone's shift, to 2060."""
    expected(zone, [0])
    shift = lambda m: time.localtime(m).tm_gmtoff
    out = []
    for low in range(0, 2840140800, 86400 * 20):
        high = low + 86400 * 20
        if shift(low) == shift(high):
            continue
        while high - low > 1:
            mid = (low + high) // 2
            low, high = (mid, high) if shift(mid) == shift(low) else (low, mid)
        out += [low, high]
    return out


def main():
    with tempfile.TemporaryDirectory() as zones:
        for name in "few", "none":
            FOLDERS[name] = f"{zones}/{name}"
            os.mkdir(FOLDERS[name])
        shutil.copy("/usr/share/zoneinfo/America/New_York", f"{zones}/few/posixrules")
        return run()


def run():
    build = subprocess.run([ROOT / "scripts/build.sh", "tests/clock/clockcheck.npk"], capture_output=True, text=True, cwd=ROOT)
    if build.returncode:
        sys.exit(build.stdout + build.stderr)
    rng = random.Random(1970)
    bad = count = 0
    for zone in ZONES:
        moments = changes(zone) + [0, 951782400, 4107542399] + [rng.randrange(0, 4000000000) for _ in range(300)]
        got = subprocess.run([ROOT / "build/clockcheck", *map(str, moments)], env=environment(zone), capture_output=True, text=True).stdout.split("\n")
        for m, want, have in zip(moments, expected(zone, moments), got):
            count += 1
            if want != have:
                bad += 1
                if bad < 20:
                    print(f"TZ={zone} at {m}: the C library says {want}, npkasm {have}")
    with tempfile.TemporaryDirectory() as d:
        (pathlib.Path(d) / "t.asm").write_text(SOURCE)

        def bytes_of(tool, env):
            r = subprocess.run([tool, "-fbin", "t.asm", "-o", "t.bin"], cwd=d, env=env, capture_output=True)
            return r.stderr if r.returncode else (pathlib.Path(d) / "t.bin").read_bytes()
        for zone in ZONES:
            for _ in range(5):      # a second can pass between the two
                want, have = bytes_of("nasm", environment(zone)), bytes_of(NPKASM, environment(zone))
                if want == have:
                    break
            count += 1
            if want != have:
                bad += 1
                print(f"TZ={zone} now: NASM says {want}, npkasm {have}")
        fixed = {bytes_of(NPKASM, environment(z, SOURCE_DATE_EPOCH="951782401")) for z in ZONES}
        count += 1
        if len(fixed) != 1 or b"2000-02-2900:00:01" not in fixed.pop():
            bad += 1
            print("SOURCE_DATE_EPOCH isn't taken for the time")
    print(f"clock: {count} moments, {bad} wrong")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main())
