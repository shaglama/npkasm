; Cookbook Recipe 2: Shortest 64-bit immediate load (mov_imm & mov_imm_f).
;
; mov_imm  dst: Reg64, val: Imm -- loads val into dst in the shortest form
;          without modifying flags.
; mov_imm_f dst: Reg64, val: Imm -- same, except val == 0 uses `xor r32, r32`
;          (2 or 3 bytes) and modifies flags (ZF=1, CF=0, OF=0, SF=0).

%define _r32_rax eax
%define _r32_rcx ecx
%define _r32_rdx edx
%define _r32_rbx ebx
%define _r32_rsp esp
%define _r32_rbp ebp
%define _r32_rsi esi
%define _r32_rdi edi
%define _r32_r8  r8d
%define _r32_r9  r9d
%define _r32_r10 r10d
%define _r32_r11 r11d
%define _r32_r12 r12d
%define _r32_r13 r13d
%define _r32_r14 r14d
%define _r32_r15 r15d

%macro mov_imm 2 (dst: Reg64, val: Imm)
  %if (%2) >= 0 && (%2) <= 0xFFFFFFFF
    mov _r32_%+%1, %2
  %elif (%2) >= -0x80000000 && (%2) <= -1
    mov %1, dword %2
  %else
    mov %1, %2
  %endif
%endmacro

%macro mov_imm_f 2 (dst: Reg64, val: Imm)
  %if (%2) == 0
    xor _r32_%+%1, _r32_%+%1
  %else
    mov_imm %1, %2
  %endif
%endmacro

section .text

global r2_rax_small
r2_rax_small:
    mov_imm rax, 1
    ret

global r2_r8_small
r2_r8_small:
    mov_imm r8, 1
    mov rax, r8
    ret

global r2_rax_neg
r2_rax_neg:
    mov_imm rax, -1
    ret

global r2_r8_neg
r2_r8_neg:
    mov_imm r8, -1
    mov rax, r8
    ret

global r2_rax_big
r2_rax_big:
    mov_imm rax, 0x1122334455667788
    ret

global r2_r8_big
r2_r8_big:
    mov_imm r8, 0x1122334455667788
    mov rax, r8
    ret

global r2_rax_zero_f
r2_rax_zero_f:
    mov_imm_f rax, 0
    ret

global r2_r8_zero_f
r2_r8_zero_f:
    mov_imm_f r8, 0
    mov rax, r8
    ret

; Verifies mov_imm preserves ZF across the load (returns 1 if ZF stayed 1).
global r2_preserves_flags
r2_preserves_flags:
    xor ecx, ecx                ; ZF = 1
    mov_imm rax, 0              ; must keep ZF = 1
    sete al
    movzx eax, al
    ret
