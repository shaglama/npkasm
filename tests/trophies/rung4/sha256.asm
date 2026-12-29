; WP-35 Rung 4: SHA-256 block compression (FIPS 180-4) in npkasm.
; void sha256_transform(uint32_t state[8], const uint8_t block[64]);

section .rodata
align 16
sha256_k:
    dd 0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5
    dd 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5
    dd 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3
    dd 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174
    dd 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc
    dd 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da
    dd 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7
    dd 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967
    dd 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13
    dd 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85
    dd 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3
    dd 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070
    dd 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5
    dd 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3
    dd 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208
    dd 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2

%macro SHA256_ROUND 9
    ; S1 = ror(e, 6) ^ ror(e, 11) ^ ror(e, 25)
    mov eax, %5
    mov edx, %5
    mov ebx, %5
    ror eax, 6
    ror edx, 11
    ror ebx, 25
    xor eax, edx
    xor eax, ebx
    ; ch = g ^ (e & (f ^ g))
    mov edx, %6
    xor edx, %7
    and edx, %5
    xor edx, %7
    ; temp1 = h + S1 + ch + K[i] + W[i]
    add eax, edx
    add eax, %8
    add eax, dword [rbp + rcx*4 + (%9)*4]
    add eax, dword [rsp + rcx*4 + (%9)*4]
    ; d += temp1
    add %4, eax
    ; S0 = ror(a, 2) ^ ror(a, 13) ^ ror(a, 22)
    mov edx, %1
    mov ebx, %1
    mov esi, %1
    ror edx, 2
    ror ebx, 13
    ror esi, 22
    xor edx, ebx
    xor edx, esi
    ; maj = (a & b) | (c & (a | b))
    mov ebx, %1
    mov esi, %1
    and ebx, %2
    or  esi, %2
    and esi, %3
    or  ebx, esi
    ; h = temp1 + S0 + maj
    add eax, edx
    add eax, ebx
    mov %8, eax
%endmacro

section .text
global sha256_transform:function

%proc sha256_transform saves rbx, rbp, r12, r13, r14, r15
    push rbx
    push rbp
    push r12
    push r13
    push r14
    push r15
    sub rsp, 264
    mov [rsp + 256], rdi

    ; Load 16 big-endian words into W[0..15] at [rsp + 0..60].
    xor ecx, ecx
.load_w:
    mov eax, dword [rsi + rcx*4]
    bswap eax
    mov dword [rsp + rcx*4], eax
    inc rcx
    cmp rcx, 16
    jl .load_w

    ; Expand W[16..63].
.expand_w:
    mov eax, dword [rsp + rcx*4 - 60]
    mov edx, eax
    mov ebx, eax
    ror eax, 7
    ror edx, 18
    shr ebx, 3
    xor eax, edx
    xor eax, ebx

    mov edx, dword [rsp + rcx*4 - 8]
    mov ebx, edx
    mov ebp, edx
    ror edx, 17
    ror ebx, 19
    shr ebp, 10
    xor edx, ebx
    xor edx, ebp

    add eax, dword [rsp + rcx*4 - 64]
    add eax, dword [rsp + rcx*4 - 28]
    add eax, edx
    mov dword [rsp + rcx*4], eax
    inc rcx
    cmp rcx, 64
    jl .expand_w

    ; Working variables a..h in r8d..r15d.
    mov r8d,  dword [rdi + 0]
    mov r9d,  dword [rdi + 4]
    mov r10d, dword [rdi + 8]
    mov r11d, dword [rdi + 12]
    mov r12d, dword [rdi + 16]
    mov r13d, dword [rdi + 20]
    mov r14d, dword [rdi + 24]
    mov r15d, dword [rdi + 28]

    lea rbp, [rel sha256_k]
    xor ecx, ecx
.rounds:
    SHA256_ROUND r8d,  r9d,  r10d, r11d, r12d, r13d, r14d, r15d, 0
    SHA256_ROUND r15d, r8d,  r9d,  r10d, r11d, r12d, r13d, r14d, 1
    SHA256_ROUND r14d, r15d, r8d,  r9d,  r10d, r11d, r12d, r13d, 2
    SHA256_ROUND r13d, r14d, r15d, r8d,  r9d,  r10d, r11d, r12d, 3
    SHA256_ROUND r12d, r13d, r14d, r15d, r8d,  r9d,  r10d, r11d, 4
    SHA256_ROUND r11d, r12d, r13d, r14d, r15d, r8d,  r9d,  r10d, 5
    SHA256_ROUND r10d, r11d, r12d, r13d, r14d, r15d, r8d,  r9d,  6
    SHA256_ROUND r9d,  r10d, r11d, r12d, r13d, r14d, r15d, r8d,  7
    add rcx, 8
    cmp rcx, 64
    jl .rounds

    mov rdi, [rsp + 256]
    add dword [rdi + 0],  r8d
    add dword [rdi + 4],  r9d
    add dword [rdi + 8],  r10d
    add dword [rdi + 12], r11d
    add dword [rdi + 16], r12d
    add dword [rdi + 20], r13d
    add dword [rdi + 24], r14d
    add dword [rdi + 28], r15d

    add rsp, 264
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbp
    pop rbx
    ret
%endproc

section .note.GNU-stack noalloc noexec nowrite progbits
