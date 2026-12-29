#!/usr/bin/env python3
"""AT-12 / Rung 1 (WP-32, doc 03 s.2, doc 04 s.3): 400+ encoder cases
covering doc 03's known answers (hand-derived bytes), every GPR/SIMD/VEX/
BMI/16-bit/32-bit encoding boundary and neighbour against NASM 3.01, and
refusals and warnings with their expected NPKASM diagnostic codes.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

from at25_thin import ROOT, ObjectFile, tool

NPKASM = ROOT / "build" / "npkasm"

# ---------------------------------------------------------------------------
# 1. Doc 03 section 2 Known Answers: hand-derived bytes AND NASM 3.01 check.
# (mode, instruction, exact_hex)
KNOWN_ANSWERS = [
    (64, "vpxor ymm1, ymm2, ymm3",         "c5edefcb"),
    (64, "vpxor ymm9, ymm2, ymm3",         "c56defcb"),
    (64, "vpxor ymm1, ymm2, ymm11",        "c4c16defcb"),
    (64, "vpxor ymm1, ymm2, [rax+r12*4]",  "c4a16def0ca0"),
    (64, "andn rax, rbx, rcx",             "c4e2e0f2c1"),
    (64, "shlx rax, rbx, rcx",             "c4e2f1f7c3"),
    (64, "rorx rax, rbx, 5",               "c4e3fbf0c305"),
    (64, "tzcnt rax, rbp",                 "f3480fbcc5"),
    (64, "lzcnt rax, rbp",                 "f3480fbdc5"),
    (64, "mov rax, [r13+r12]",             "4b8b442500"),
    (64, "enter 16, 0",                    "c8100000"),
    (16, "jmp near $+300",                 "e92901"),
    (16, "mov eax, [ebx+esi]",             "67668b0433"),
    (32, "mov ax, [bp+4]",                 "67668b4604"),
    (64, "push strict qword 1",            "6801000000"),
    # Form-selection hand-derived examples from doc 03 s.1.
    (64, "add eax, 1",                     "83c001"),
    (64, "add eax, 1000",                  "05e8030000"),
    (64, "add al, 1",                      "0401"),
    (64, "mov rax, 1",                     "b801000000"),
    (64, "mov rax, -1",                    "48c7c0ffffffff"),
    (64, "mov rax, 0x100000000",           "48b80000000001000000"),
    (64, "push r8",                        "4150"),
    (64, "pop r15",                        "415f"),
    (64, "mov spl, 1",                     "40b401"),
    (64, "mov bpl, dil",                   "4088fd"),
    (64, "mov sil, r8b",                   "4488c6"),
    (64, "mov rax, [rsp]",                 "488b0424"),
    (64, "mov rax, [r12]",                 "498b0424"),
    (64, "mov rax, [rbp]",                 "488b4500"),
    (64, "mov rax, [r13]",                 "498b4500"),
    (64, "mov rax, [abs 0x1234]",          "488b042534120000"),
]

# ---------------------------------------------------------------------------
# 2. 64-bit corpus: neighbours of every table family, REX/SIB/ModR/M/VEX edges.
CASES_64 = [
    # --- REX 0x40..0x4F and byte register edges ---
    "mov al, bl", "mov ah, bh", "mov ch, dh", "mov spl, bpl", "mov sil, dil",
    "mov spl, al", "mov al, dil", "mov r8b, spl", "mov r15b, sil", "mov r9b, r10b",
    "add spl, 1", "add bpl, 0x7f", "add sil, -128", "add dil, 0xff", "add r8b, 5",
    "cmp r12b, r13b", "xor r14b, r15b", "test spl, 1", "test ah, 0x80",
    "mov byte [rax], 1", "mov byte [r8], 1", "mov byte [rax+r8], 1",
    "mov byte [r8+r9], 1", "mov qword [rax], 1", "mov qword [r8], 1",
    "mov qword [rax+r8], 1", "mov qword [r8+r9], 1",
    # --- ModR/M & SIB special registers and displacement edges ---
    "mov eax, [rax]", "mov eax, [rcx]", "mov eax, [rdx]", "mov eax, [rbx]",
    "mov eax, [rsp]", "mov eax, [rbp]", "mov eax, [rsi]", "mov eax, [rdi]",
    "mov eax, [r8]", "mov eax, [r9]", "mov eax, [r10]", "mov eax, [r11]",
    "mov eax, [r12]", "mov eax, [r13]", "mov eax, [r14]", "mov eax, [r15]",
    "mov rax, [rax+127]", "mov rax, [rax-128]", "mov rax, [rax+128]", "mov rax, [rax-129]",
    "mov rax, [rsp+127]", "mov rax, [rsp-128]", "mov rax, [rsp+128]", "mov rax, [rsp-129]",
    "mov rax, [rbp+0]", "mov rax, [rbp+127]", "mov rax, [rbp-128]", "mov rax, [rbp+128]",
    "mov rax, [r12+r13*1]", "mov rax, [r12+r13*2+1]", "mov rax, [r12+r13*4-1]",
    "mov rax, [r12+r13*8+256]", "mov rax, [r13+r12*2]", "mov rax, [r13+r12*4]",
    "mov rax, [r13+r12*8-128]", "mov rax, [rax+r12*1]", "mov rax, [rbx+r12*4+16]",
    "mov rax, [r12*2]", "mov rax, [r12*4+8]", "mov rax, [r12*8-8]",
    "mov rax, [rax*2]", "mov rax, [rcx*4+0x100]", "mov rax, [rbp*2]", "mov rax, [r13*4]",
    "mov rax, [nosplit rbx*2]", "mov rax, [byte rbx+0]", "mov rax, [dword rbx+1]",
    "mov rax, [eax]", "mov rax, [esp]", "mov rax, [ebp]", "mov rax, [r8d+r12d*4+16]",
    "mov rax, [rel cell]", "mov rax, [rel cell+16]", "lea r15, [rel cell-8]",
    "mov rax, [fs:0x28]", "mov rax, [gs:rbx+8]", "mov rax, [fs:r12+r13*2+4]",
    # --- Form selection and strict widths ---
    "add rax, 1", "add rax, 127", "add rax, -128", "add rax, 128", "add rax, -129",
    "add rax, strict dword 1", "add eax, strict dword 1", "add rbx, strict dword -1",
    "add ax, 1", "add ax, 127", "add ax, 128", "add ax, strict word 1",
    "sub rax, 0x7fffffff", "sub rcx, -128", "sub rdx, 128",
    "and rax, 0xff", "and rax, -16", "or r8, 1", "or r8, 0x1000", "xor r9, -1",
    "cmp al, 0x7f", "cmp ax, 0x1234", "cmp eax, 0x12345678", "cmp rax, 0x7fffffff",
    "cmp rax, -1", "test al, 0x55", "test ax, 0x5555", "test eax, 0x12345678",
    "test rax, 0x7fffffff", "test r8, -1", "test byte [r12], 0x80",
    "mov rax, strict qword 1", "mov rax, strict dword 1", "mov eax, 0xffffffff",
    "mov r8, 1", "mov r8, -1", "mov r8, 0x123456789abcdef0", "mov ax, 0x1234",
    "mov r8w, 0xabcd", "mov r8d, 0x89abcdef", "mov qword [rbx], -1",
    "mov dword [r12+8], 0x12345678", "mov word [r13+4], 0x1234",
    # --- Stack, xchg, unary, mul/imul/div ---
    "push rax", "push rbp", "push r12", "push r15", "push word ax", "push qword [rbx]",
    "push 1", "push -128", "push 127", "push 128", "push -129", "push strict byte 1",
    "pop rax", "pop rbp", "pop r12", "pop r15", "pop word ax", "pop qword [r12]",
    "xchg rax, rax", "xchg eax, eax", "xchg rax, r8", "xchg r8, rax", "xchg r8, r9",
    "xchg ax, cx", "xchg r12w, ax", "xchg byte [rbx], al", "xchg dword [r8], r9d",
    "inc al", "inc ax", "inc eax", "inc rax", "inc r8b", "inc r8w", "inc r8d", "inc r8",
    "dec byte [rbx]", "dec word [rbx]", "dec dword [rbx]", "dec qword [rbx]",
    "neg al", "neg ax", "neg eax", "neg rax", "not r15", "not qword [r12+8]",
    "mul r8b", "mul r9w", "mul r10d", "mul r11", "div r12", "idiv r13",
    "imul r14", "imul r8, r9", "imul r10d, dword [r11]", "imul ax, bx, 7",
    "imul eax, ebx, 127", "imul eax, ebx, 128", "imul rax, rbx, -128",
    "imul rax, rbx, -129", "imul r8, qword [r9+8], 1000",
    # --- Shifts, rotates, bit ops, extensions, atomics ---
    "shl al, 1", "shl al, cl", "shl al, 3", "shr r8w, 1", "sar r9d, cl", "rol r10, 1",
    "ror r11, cl", "rcl r12, 7", "rcr r13, 1", "shl qword [r14], 1", "shr dword [r15], cl",
    "shld rax, rbx, 1", "shld r8, r9, cl", "shrd r10d, r11d, 15", "shrd qword [r12], r13, cl",
    "bt rax, rbx", "bt r8, 63", "bts qword [r9], r10", "btr dword [r11], 31",
    "btc word [r12], 15", "bsf r8, r9", "bsr r10d, r11d", "bsf ax, bx",
    "tzcnt rax, rbx", "tzcnt r8, r9", "tzcnt eax, dword [r12]", "tzcnt ax, word [r13]",
    "lzcnt rax, rbx", "lzcnt r10, r11", "lzcnt r12d, dword [r13]", "lzcnt r14w, r15w",
    "popcnt rax, rbx", "popcnt r8, r9", "popcnt eax, dword [r12]", "popcnt ax, bx",
    "movzx eax, al", "movzx eax, spl", "movzx eax, ah", "movzx r8d, r9b",
    "movzx rax, word [r12]", "movzx r10, r11b", "movsx rax, r8b", "movsx r9, word [r10]",
    "movsxd r11, r12d", "movsxd rax, dword [r13+4]",
    "bswap eax", "bswap r8d", "bswap rax", "bswap r15",
    "lock inc qword [rbx]", "lock add dword [r8], 1", "lock sub qword [r9], r10",
    "lock cmpxchg qword [r12], r13", "lock xadd dword [r14], r15d", "lock bts qword [rbx], 3",
    "movbe ax, word [rbx]", "movbe r8d, dword [r9]", "movbe r10, qword [r11]",
    "movbe qword [r12], r13", "crc32 eax, bl", "crc32 eax, word [rbx]",
    "crc32 r8d, r9d", "crc32 r10, r11b", "crc32 r12, qword [r13]",
    # --- All 16 conditional codes for jcc, setcc, cmovcc ---
    "jo ext_t", "jno ext_t", "jb ext_t", "jae ext_t", "je ext_t", "jne ext_t",
    "jbe ext_t", "ja ext_t", "js ext_t", "jns ext_t", "jp ext_t", "jnp ext_t",
    "jl ext_t", "jge ext_t", "jle ext_t", "jg ext_t",
    "seto al", "setno bl", "setb cl", "setae dl", "sete spl", "setne bpl",
    "setbe sil", "seta dil", "sets r8b", "setns r9b", "setp r10b", "setnp r11b",
    "setl r12b", "setge r13b", "setle r14b", "setg r15b",
    "cmovo rax, rbx", "cmovno r8, r9", "cmovb eax, ebx", "cmovae r10d, r11d",
    "cmove ax, bx", "cmovne r12w, r13w", "cmovbe rax, qword [r14]", "cmova r15, rcx",
    "cmovs rdx, rsi", "cmovns rdi, rbp", "cmovp r8, qword [r9+8]", "cmovnp rax, r10",
    "cmovl r11, r12", "cmovge r13, r14", "cmovle r15, rax", "cmovg rbx, rcx",
    # --- Control, string, system ---
    "call ext_t", "call rax", "call r12", "call qword [r13+8]",
    "jmp ext_t", "jmp rbx", "jmp r15", "jmp qword [r12]",
    "ret", "ret 16", "retf", "retf 8", "leave", "enter 0, 0", "enter 256, 3",
    "nop", "pause", "int3", "int 3", "int 0x80", "ud2", "hlt", "syscall", "sysret",
    "cpuid", "rdtsc", "lfence", "mfence", "sfence", "clflush [r12+16]",
    "prefetchnta [r8]", "prefetcht0 [r9+64]", "prefetcht1 [r10]", "prefetcht2 [r11]",
    "pushf", "popf", "lahf", "sahf", "clc", "stc", "cmc", "cld", "std",
    "cbw", "cwde", "cdqe", "cwd", "cdq", "cqo", "xlat",
    "movsb", "movsw", "movsd", "movsq", "rep movsb", "rep movsq",
    "stosb", "stosw", "stosd", "stosq", "rep stosb", "rep stosq",
    "lodsb", "lodsw", "lodsd", "lodsq", "scasb", "scasq", "repne scasb", "repe cmpsb",
    # --- SSE..SSE4.2 ---
    "movaps xmm0, xmm1", "movaps xmm8, xmm15", "movups xmm9, [r12+16]",
    "movapd xmm10, [r13]", "movupd [r14], xmm11",
    "movdqa xmm0, xmm1", "movdqa xmm12, [r15+32]", "movdqu [rax+r12*4], xmm13",
    "movss xmm0, xmm1", "movss xmm8, dword [rbx]", "movsd xmm9, xmm10", "movsd qword [r12], xmm11",
    "addps xmm0, xmm1", "subpd xmm8, xmm9", "mulss xmm10, xmm11", "divsd xmm12, [r13]",
    "sqrtps xmm1, xmm2", "sqrtpd xmm9, [r10]", "rsqrtps xmm3, xmm4", "rcpps xmm5, xmm6",
    "minps xmm0, xmm7", "maxpd xmm8, xmm15", "andps xmm1, xmm2", "andnps xmm3, xmm4",
    "orpd xmm5, xmm6", "xorps xmm8, xmm8", "ucomiss xmm0, xmm1", "ucomisd xmm8, [r9]",
    "paddb xmm0, xmm1", "paddw xmm2, xmm3", "paddd xmm4, xmm5", "paddq xmm8, xmm9",
    "psubb xmm10, xmm11", "psubd xmm12, xmm13", "pmulld xmm14, xmm15",
    "pand xmm0, xmm8", "pandn xmm1, xmm9", "por xmm2, xmm10", "pxor xmm3, xmm11",
    "shufps xmm0, xmm1, 0x1b", "pshufb xmm8, xmm9", "palignr xmm10, xmm11, 4",
    "pslld xmm0, 3", "psrld xmm8, 7", "psrad xmm9, 1", "psllq xmm10, 12",
    "pcmpeqb xmm0, xmm1", "pcmpgtd xmm8, xmm9", "pmovmskb eax, xmm0", "pmovmskb r8d, xmm15",
    "movd eax, xmm0", "movd r8d, xmm15", "movq rax, xmm0", "movq xmm15, r12",
    "cvtsi2ss xmm0, eax", "cvtsi2sd xmm8, r12", "cvttss2si eax, xmm1", "cvttsd2si r13, xmm9",
    "pmovzxbd xmm0, dword [rbx]", "pmovsxwd xmm8, qword [r12]",
    "haddps xmm0, xmm1", "hsubpd xmm8, [r9]", "dpps xmm10, xmm11, 0xf1",
    "blendps xmm0, xmm1, 0xa", "roundss xmm0, xmm1, 1", "roundpd xmm8, xmm9, 2",
    "pextrb eax, xmm0, 4", "pinsrb xmm8, eax, 6", "pextrq r12, xmm15, 1", "pinsrq xmm9, r13, 1",
    # --- AVX / AVX2 / VEX2 vs VEX3 boundaries ---
    "vaddps xmm0, xmm1, xmm2", "vaddps ymm0, ymm1, ymm2",
    "vaddps ymm8, ymm9, ymm10", "vaddpd ymm15, ymm14, [r12+r13*4+32]",
    "vsubss xmm1, xmm2, xmm3", "vmulsd xmm9, xmm10, xmm11", "vdivps ymm4, ymm5, [rbx]",
    "vmovaps ymm0, [rax]", "vmovups [r8+32], ymm15", "vmovdqa ymm1, ymm2", "vmovdqu ymm9, [r12]",
    "vpaddd ymm0, ymm1, ymm2", "vpaddd ymm8, ymm1, ymm2", "vpaddd ymm0, ymm1, ymm10",
    "vpaddq ymm12, ymm13, ymm14", "vpsubb ymm0, ymm7, [r15]",
    "vpand ymm1, ymm2, ymm3", "vpandn ymm9, ymm10, ymm11", "vpor ymm12, ymm13, ymm14",
    "vpxor ymm0, ymm0, ymm0", "vpxor ymm8, ymm8, ymm8", "vpxor ymm15, ymm14, [r12+r13*8]",
    "vshufps ymm0, ymm1, ymm2, 0xe4", "vpshufb ymm8, ymm9, ymm10", "vpalignr ymm1, ymm2, ymm3, 8",
    "vpslld ymm0, ymm1, 5", "vpsrld ymm8, ymm9, 13", "vpsllq ymm10, ymm11, 17",
    "vpmovmskb eax, ymm0", "vpmovmskb r8d, ymm15",
    "vbroadcastss ymm0, xmm1", "vbroadcastss ymm8, [r12]",
    "vbroadcastsd ymm9, xmm10", "vbroadcastf128 ymm11, [r13]",
    "vperm2f128 ymm0, ymm1, ymm2, 0x21", "vpermilps ymm8, ymm9, 0x1b",
    "vextractf128 xmm0, ymm1, 1", "vinsertf128 ymm8, ymm9, xmm10, 1",
    "vpmovzxbd ymm0, qword [rbx]", "vpmovzxdq ymm8, [r12]",
    "vblendpd ymm0, ymm1, ymm2, 3", "vroundss xmm8, xmm9, xmm10, 9",
    "vzeroupper", "vzeroall",
    # --- BMI1 / BMI2 ---
    "andn eax, ebx, ecx", "andn r8, r9, r10", "andn r11, r12, qword [r13+8]",
    "bextr eax, ebx, ecx", "bextr r8, r9, r10", "bextr r11, qword [r12], r13",
    "blsi eax, ebx", "blsi r8, r9", "blsmsk eax, dword [rbx]", "blsmsk r10, r11",
    "blsr ecx, edx", "blsr r12, qword [r13]",
    "bzhi eax, ebx, ecx", "bzhi r8, r9, r10",
    "mulx eax, ebx, ecx", "mulx r8, r9, r10", "mulx r11, r12, qword [r13]",
    "pdep eax, ebx, ecx", "pdep r8, r9, r10",
    "pext eax, ebx, ecx", "pext r11, r12, qword [r13]",
    "rorx eax, ebx, 7", "rorx r8, r9, 31", "rorx r10, qword [r11], 19",
    "sarx eax, ebx, ecx", "sarx r8, r9, r10",
    "shlx eax, ebx, ecx", "shlx r11, qword [r12], r13",
    "shrx eax, ebx, ecx", "shrx r14, r15, rcx",
]

# ---------------------------------------------------------------------------
# 3. 16-bit and 32-bit mode neighbour cases (assembled with -f bin vs NASM).
CASES_16 = [
    "mov ax, [bx+si]", "mov ax, [bx+di]", "mov ax, [bp+si]", "mov ax, [bp+di]",
    "mov ax, [si]", "mov ax, [di]", "mov ax, [bp]", "mov ax, [bx]",
    "mov ax, [bp+0]", "mov ax, [bp+127]", "mov ax, [bp-128]", "mov ax, [bp+128]",
    "mov ax, [bx+si+1]", "mov ax, [bx+di-1]", "mov ax, [0x1234]",
    "mov eax, 0x12345678", "add ax, 1", "add ax, 300", "add eax, 1", "add eax, 300",
    "push ax", "push eax", "pop bx", "pop ebx", "mov ax, ds", "mov ds, ax",
    "lea bx, [si+0x20]", "mov byte [bx], 0xaa", "mov dword [si], 0x11223344",
    "inc word [di]", "cmp ax, 0x1234", "call $+0x100",
]

CASES_32 = [
    "mov eax, [ebx]", "mov eax, [esp]", "mov eax, [ebp]", "mov eax, [ebx+esi*4+8]",
    "mov eax, [0x12345678]", "mov ax, 0x1234", "add eax, 1", "add eax, 1000",
    "mov eax, [bx+si]", "mov eax, [bp+4]", "push eax", "push ax", "pop ebx",
    "lea edi, [esi+ecx*2-16]", "vpxor ymm1, ymm2, ymm3", "andn eax, ebx, ecx",
    "tzcnt eax, ebp", "lzcnt eax, ebp", "call $+0x200", "jmp $+0x200",
]

# ---------------------------------------------------------------------------
# 4. Refusals: (mode, instruction, expected_error_substring), which NASM refuses as well
REFUSALS = [
    # High-byte register + REX conflicts (NPKASM-ENC-004)
    (64, "mov ah, spl",              "ENC-004"),
    (64, "mov bh, bpl",              "ENC-004"),
    (64, "mov ch, sil",              "ENC-004"),
    (64, "mov dh, dil",              "ENC-004"),
    (64, "mov ah, r8b",              "ENC-004"),
    (64, "mov r9b, bh",              "ENC-004"),
    (64, "add ch, [r8]",             "ENC-004"),
    (64, "cmp dh, [rax+r12]",        "ENC-004"),
    (64, "xchg ah, r15b",            "ENC-004"),
    (64, "mov [r12], ah",            "ENC-004"),
    # Operand / size / mode refusals in 64-bit
    (64, "mov [rax], [rbx]",         "ENC-001"),
    (64, "mov al, ax",               "ENC-001"),
    (64, "add eax, rbx",             "ENC-001"),
    (64, "lea rax, rbx",             "ENC-001"),
    (64, "push eax",                 "ENC-006"),
    (64, "pop ebx",                  "ENC-006"),
    (64, "push dword 1",             "ENC-006"),
    (64, "shl rax, bl",              "ENC-008"),
    (64, "vpxor xmm0, ymm1, xmm2",   "ENC-001"),
    (64, "andn rax, ebx, rcx",       "ENC-001"),
    # 16-bit and 32-bit mode refusals (REX, 64-bit regs, high XMM/YMM)
    (16, "mov rax, rbx",             "ENC-006"),
    (16, "mov r8d, eax",             "ENC-006"),
    (16, "vpxor ymm8, ymm1, ymm2",   "ENC-006"),
    (32, "mov rax, rbx",             "ENC-006"),
    (32, "mov r9d, eax",             "ENC-006"),
    (32, "vaddps ymm0, ymm1, ymm9",  "ENC-006"),
    (32, "mov spl, 1",               "ENC-006"),
    (32, "andn rax, rbx, rcx",       "ENC-006"),
    (16, "mov ax, [cx]",             "EA-002"),
]

# 5. What's odd and assembled all the same: (mode, instruction, bytes, the warning), as in NASM.
ODDITIES = [
    (64, "lock mov rax, rbx",        "f04889d8",   "ENC-010"),
    (64, "lock add rax, rbx",        "f04801d8",   "ENC-010"),
    (64, "lock nop",                 "f090",       "ENC-010"),
    (64, "lock push rax",            "f050",       "ENC-010"),
    (64, "rep nop",                  "f390",       None),
    (64, "rep add rax, rbx",         "f34801d8",   None),
    (64, "repne mov rax, rbx",       "f24889d8",   None),
    (64, "movzx rax, eax",           "8bc0",       None),
    (64, "add rax, strict byte 200", "4883c0c8",   "EXP-003"),
    (64, "push byte 200",            "6ac8",       "EXP-003"),
    (32, "push byte 0xffffff80",     "6a80",       None),
    (16, "mov eax, [rel $$]",        "66a10000",   None),
    (32, "mov eax, [rel $$]",        "a100000000", None),
    (16, "syscall",                  "0f05",       None),
]


def asm_elf_bytes(tmp, tool_args, body, prefix=""):
    src = tmp / "case.asm"
    out = tmp / "case.o"
    src.write_text(f"extern ext_t\nsection .bss\ncell: resq 1\nsection .text\n{prefix}{body}\n")
    r = subprocess.run([*tool_args, str(src), "-o", str(out)], capture_output=True, text=True)
    if r.returncode != 0:
        return None, r.stdout + r.stderr
    return ObjectFile(out).content()[".text"][3], ""


def asm_bin_bytes(tmp, tool_args, bits, body):
    src = tmp / "case.asm"
    out = tmp / "case.bin"
    src.write_text(f"bits {bits}\n{body}\n")
    r = subprocess.run([*tool_args, "-f", "bin", str(src), "-o", str(out)], capture_output=True, text=True)
    if r.returncode != 0:
        return None, r.stdout + r.stderr
    return out.read_bytes(), ""


def main():
    nasm = tool("nasm", ["-v"], "3.01")
    total_cases = len(KNOWN_ANSWERS) + len(CASES_64) + len(CASES_16) + len(CASES_32) + len(REFUSALS) + len(ODDITIES)
    assert total_cases >= 400, f"Rung 1 requires >= 400 cases, have {total_cases}"

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        failures = []

        # 1. Known answers: exact hand-derived bytes + NASM check.
        for bits, insn, want_hex in KNOWN_ANSWERS:
            want = bytes.fromhex(want_hex)
            if bits == 64:
                got, err = asm_elf_bytes(tmp, [str(NPKASM), "-felf64"], f"    {insn}")
                ref, rerr = asm_elf_bytes(tmp, [nasm, "-f", "elf64"], f"    {insn}")
            else:
                got, err = asm_bin_bytes(tmp, [str(NPKASM)], bits, f"    {insn}")
                ref, rerr = asm_bin_bytes(tmp, [nasm], bits, f"    {insn}")
            if got != want:
                failures.append(f"KNOWN({bits}) {insn}: got={got.hex() if got else err} want={want_hex}")
            if ref != want:
                failures.append(f"KNOWN-ORACLE({bits}) {insn}: nasm={ref.hex() if ref else rerr} want={want_hex}")

        # 2. 64-bit corpus: fast whole-file compare, narrow down on mismatch.
        body64 = "\n".join("    " + c for c in CASES_64)
        got64, err64 = asm_elf_bytes(tmp, [str(NPKASM), "-felf64"], body64)
        ref64, rerr64 = asm_elf_bytes(tmp, [nasm, "-f", "elf64"], body64)
        if got64 is None or ref64 is None or got64 != ref64:
            for c in CASES_64:
                g, e = asm_elf_bytes(tmp, [str(NPKASM), "-felf64"], f"    {c}")
                r, re_ = asm_elf_bytes(tmp, [nasm, "-f", "elf64"], f"    {c}")
                if g != r:
                    failures.append(f"64 {c}: npkasm={g.hex() if g is not None else e.strip()} nasm={r.hex() if r is not None else re_.strip()}")

        # 3. 16-bit and 32-bit corpora.
        for bits, cases in ((16, CASES_16), (32, CASES_32)):
            body = "\n".join("    " + c for c in cases)
            g, e = asm_bin_bytes(tmp, [str(NPKASM)], bits, body)
            r, re_ = asm_bin_bytes(tmp, [nasm], bits, body)
            if g is None or r is None or g != r:
                for c in cases:
                    gc, ec = asm_bin_bytes(tmp, [str(NPKASM)], bits, f"    {c}")
                    rc, rec = asm_bin_bytes(tmp, [nasm], bits, f"    {c}")
                    if gc != rc:
                        failures.append(f"{bits} {c}: npkasm={gc.hex() if gc is not None else ec.strip()} nasm={rc.hex() if rc is not None else rec.strip()}")

        # 4. Refusals.
        for bits, insn, code in REFUSALS:
            if bits == 64:
                g, e = asm_elf_bytes(tmp, [str(NPKASM), "-felf64"], f"    {insn}")
                r, _ = asm_elf_bytes(tmp, [nasm, "-f", "elf64"], f"    {insn}")
            else:
                g, e = asm_bin_bytes(tmp, [str(NPKASM)], bits, f"    {insn}")
                r, _ = asm_bin_bytes(tmp, [nasm], bits, f"    {insn}")
            if g is not None:
                failures.append(f"REFUSE({bits}) {insn}: npkasm accepted ({g.hex()}), expected {code}")
            elif f"NPKASM-{code}" not in e:
                failures.append(f"REFUSE({bits}) {insn}: expected NPKASM-{code}, got: {e.strip()}")
            if r is not None:
                failures.append(f"REFUSE-ORACLE({bits}) {insn}: nasm unexpectedly accepted ({r.hex()})")

        # 5. Oddities, with the warning that goes with them and no other.
        for bits, insn, want_hex, code in ODDITIES:
            src, out = tmp / "odd.asm", tmp / "odd.bin"
            src.write_text(f"bits {bits}\n    {insn}\n")
            for name, command in ("npkasm", str(NPKASM)), ("nasm", nasm):
                r = subprocess.run([command, "-f", "bin", str(src), "-o", str(out)], capture_output=True, text=True)
                if r.returncode != 0 or out.read_bytes().hex() != want_hex:
                    failures.append(f"ODD({bits}) {insn}: {name}: {out.read_bytes().hex() if r.returncode == 0 else r.stderr.strip()}, not {want_hex}")
                if ("warning" in r.stderr) != (code is not None) or (name == "npkasm" and code and f"NPKASM-{code}" not in r.stderr):
                    failures.append(f"ODD({bits}) {insn}: {name} says {r.stderr.strip() or 'nothing'}, not {code}")

    if failures:
        sys.exit("unit_encoder FAIL:\n  " + "\n  ".join(failures[:30]))

    print(
        f"AT-12 (Rung 1) pass: {total_cases} encoder cases "
        f"({len(KNOWN_ANSWERS)} hand-derived, {len(CASES_64)} 64-bit, "
        f"{len(CASES_16)} 16-bit, {len(CASES_32)} 32-bit, {len(REFUSALS)} refusals, {len(ODDITIES)} oddities) verified"
    )


if __name__ == "__main__":
    main()
