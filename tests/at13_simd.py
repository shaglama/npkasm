#!/usr/bin/env python3
"""AT-13: SIMD and BMI encodings against the oracle, one by one."""

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from at25_thin import ObjectFile

CASES = [
    # moves
    "movaps xmm0, xmm1", "movaps xmm0, [rbx]", "movaps [rbx], xmm0",
    "vmovaps ymm0, [rbx]", "vmovaps [rbx], ymm7", "movups xmm3, [rsi+4]",
    "movapd xmm0, xmm9", "vmovupd ymm2, [rbx]", "movdqa xmm0, [rax]",
    "vmovdqu ymm1, [rdx]", "movss xmm0, xmm1", "movss xmm0, [rbx]",
    "vmovss xmm3, [rbx]", "vmovsd xmm5, [rbx]", "vmovss xmm3, xmm2, xmm1", "movsd xmm0, [rbx]", "vmovsd xmm0, xmm1, xmm2",
    "movhlps xmm0, xmm1", "movlhps xmm0, xmm1", "movlps xmm0, [rbx]",
    "movhps xmm0, [rbx]", "movlpd xmm0, [rbx]", "movmskps eax, xmm1",
    "vmovmskpd eax, ymm3", "movntps [rbx], xmm0", "vmovntdq [rbx], ymm1",
    "movntdqa xmm0, [rbx]", "vmovd xmm0, eax", "vmovq xmm0, rax", "vmovq rax, xmm0", "vmovd eax, xmm0",
    "movq xmm0, rax", "movq rax, xmm0", "vmovq xmm0, xmm1", "movq [rbx], xmm0",
    # arithmetic
    "addps xmm0, xmm1", "addpd xmm0, [rbx]", "vaddps ymm0, ymm1, [rbx]",
    "vaddps xmm8, xmm9, xmm10", "vsubsd xmm0, xmm1, [rbx]", "mulpd xmm2, xmm3",
    "divps xmm0, [rcx]", "minss xmm0, xmm1", "maxpd xmm5, xmm6",
    "sqrtps xmm0, xmm1", "vsqrtpd ymm0, [rbx]", "sqrtss xmm0, xmm1",
    "vsqrtss xmm0, xmm1, xmm2", "rsqrtps xmm0, [rbx]", "rcpps xmm1, xmm2",
    "andps xmm0, [rbx]", "xorpd xmm3, xmm3", "vandnps ymm0, ymm1, ymm2",
    "cmpps xmm0, xmm1, 3", "vcmppd ymm0, ymm1, ymm2, 6", "cmpss xmm0, xmm1, 0",
    "comiss xmm0, [rbx]", "vucomisd xmm0, xmm1", "shufps xmm0, xmm1, 0x1b",
    "vshufpd ymm0, ymm1, [rbx], 5", "unpcklps xmm0, xmm1", "vunpckhpd ymm0, ymm1, ymm2",
    "haddps xmm0, xmm1", "vhsubpd ymm0, ymm1, [rbx]", "addsubps xmm2, xmm3",
    "movsldup xmm0, [rbx]", "vmovddup ymm0, [rbx]",
    # conversions
    "cvtps2pd xmm0, xmm1", "vcvtpd2ps xmm0, ymm1", "cvttss2si rax, xmm0",
    "cvtss2si eax, [rbx]", "vcvtsd2si r8, xmm9", "cvtsi2ss xmm0, rax",
    "cvtsi2sd xmm0, dword [rbx]", "vcvtsi2ss xmm0, xmm1, rcx",
    "cvtss2sd xmm0, xmm1", "vcvtsd2ss xmm0, xmm1, [rbx]", "cvtdq2pd xmm0, [rbx]",
    "cvttpd2dq xmm0, xmm1", "vcvtpd2dq xmm0, ymm1", "cvttps2dq xmm0, xmm1",
    # integer vector
    "paddq xmm0, xmm1", "vpaddsb ymm0, ymm1, ymm2", "pmullw xmm3, [rbx]",
    "pmaddwd xmm0, xmm1", "pcmpeqd xmm4, xmm5", "vpcmpgtq ymm0, ymm1, [rbx]",
    "packuswb xmm0, xmm1", "vpackssdw ymm2, ymm3, ymm4", "punpcklqdq xmm0, xmm1",
    "pxor xmm7, xmm7", "vpxor ymm8, ymm9, ymm10", "psadbw xmm0, xmm1",
    "pmaxsw xmm0, [rbx]", "vpminud xmm0, xmm1, xmm2",
    "psllw xmm0, xmm1", "vpsllq ymm0, ymm1, xmm2", "psrlw xmm0, 3",
    "vpsrad ymm0, ymm1, 7", "vpslldq ymm2, ymm3, 5", "psrldq xmm0, 15",
    "pshufb xmm0, xmm1", "vphaddw ymm0, ymm1, [rbx]", "pmulhrsw xmm0, xmm1",
    "pabsd xmm1, xmm2", "vpabsb ymm0, ymm1", "palignr xmm0, xmm1, 7",
    "vpalignr ymm0, ymm1, ymm2, 13",
    "pmovmskb eax, xmm0", "vpmovmskb rax, ymm1", "pextrw eax, xmm0, 5",
    "pinsrw xmm0, eax, 3", "pinsrw xmm0, word [rbx], 3",
    "pmovsxbw xmm0, xmm1", "vpmovzxdq ymm0, [rbx]", "vpmovsxbw xmm0, [rbx]",
    "pmovsxbq xmm0, word [rbx]", "vpmovzxbd ymm0, qword [rbx]",
    "roundps xmm0, xmm1, 2", "vroundss xmm0, xmm1, xmm2, 9",
    "blendps xmm0, xmm1, 0xa", "vblendpd ymm0, ymm1, ymm2, 3",
    "dpps xmm0, xmm1, 0xf1", "mpsadbw xmm0, xmm1, 5",
    "extractps eax, xmm0, 2", "extractps [rbx], xmm0, 1",
    "insertps xmm0, xmm1, 0x10", "vinsertps xmm0, xmm1, [rbx], 0x20",
    "pextrb eax, xmm0, 4", "pextrb byte [rbx], xmm0, 4", "pextrq rax, xmm0, 1",
    "pinsrb xmm0, eax, 6", "vpinsrd xmm0, xmm1, [rbx], 2", "pinsrq xmm0, rax, 1",
    "ldmxcsr [rbx]", "stmxcsr [rbx]", "vldmxcsr [rbx]", "lddqu xmm0, [rsi]",
    # AVX lane moves
    "vbroadcastss ymm0, [rbx]", "vbroadcastss xmm0, xmm1", "vbroadcastsd ymm0, xmm1",
    "vbroadcastf128 ymm0, [rbx]", "vextractf128 [rbx], ymm0, 1",
    "vextractf128 xmm3, ymm0, 0", "vinsertf128 ymm0, ymm1, xmm2, 1",
    "vperm2f128 ymm0, ymm1, ymm2, 0x21", "vpermilps ymm0, ymm1, 0x1b",
    "vpermilpd ymm0, [rbx], 3", "vpermilps ymm0, ymm1, ymm2",
    "vzeroupper", "vzeroall",
    # BMI
    "andn eax, ebx, ecx", "andn rax, rbx, [rcx]", "bextr eax, [rbx], ecx",
    "bzhi rax, rbx, rcx", "sarx eax, [rbx], ecx", "shlx rax, rbx, rcx",
    "shrx eax, ebx, ecx", "rorx rax, [rbx], 13", "rorx eax, ebx, 5",
    "pdep rax, rbx, rcx", "pext eax, ebx, [rcx]", "mulx rdx, rax, [rbx]",
    "mulx edx, eax, ebx", "blsi rax, [rbx]", "blsmsk eax, ebx", "blsr rax, rbx",
]


def one(tmp, tool_args, case):
    src = os.path.join(tmp, "one.asm")
    out = os.path.join(tmp, "one.o")
    with open(src, "w") as f:
        f.write(f"section .text\n    {case}\n")
    r = subprocess.run([*tool_args, src, "-o", out], capture_output=True, text=True)
    if r.returncode != 0:
        return None, (r.stdout + r.stderr).strip().splitlines()[-1:] or ["failed"]
    return ObjectFile(out).content()[".text"][3], None


def main():
    npkasm = os.path.join(ROOT, "build", "npkasm")
    bad = []
    with tempfile.TemporaryDirectory() as tmp:
        for case in CASES:
            mine, err1 = one(tmp, [npkasm, "-felf64"], case)
            theirs, err2 = one(tmp, ["nasm", "-f", "elf64"], case)
            if mine is None:
                bad.append(f"{case}: npkasm {err1}")
            elif theirs is None:
                bad.append(f"{case}: nasm {err2} (case bug)")
            elif mine != theirs:
                bad.append(f"{case}: nasm={theirs.hex()} npkasm={mine.hex()}")
    if bad:
        sys.exit("AT-13 fail:\n" + "\n".join(bad[:50]) + (f"\n... {len(bad)} bad of {len(CASES)}" if len(bad) > 50 else ""))
    print(f"AT-13 pass: {len(CASES)} SIMD/BMI forms encode as the reference's do")


if __name__ == "__main__":
    main()
