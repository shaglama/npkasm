; WP-35 Rung 4: ChaCha20 block & stream XOR (RFC 8439) in npkasm.
; void chacha20_block(uint8_t out[64], const uint8_t key[32], uint32_t counter, const uint8_t nonce[12]);
; void chacha20_xor(uint8_t *dst, const uint8_t *src, size_t len,
;                   const uint8_t key[32], uint32_t counter, const uint8_t nonce[12]);

section .rodata
align 16
chacha_const:
    dd 0x61707865, 0x3320646e, 0x79622d32, 0x6b206574

%macro CHACHA_QR 4
    mov eax, dword [rsp + (%1)*4]
    mov ebx, dword [rsp + (%2)*4]
    mov ecx, dword [rsp + (%3)*4]
    mov edx, dword [rsp + (%4)*4]
    add eax, ebx
    xor edx, eax
    rol edx, 16
    add ecx, edx
    xor ebx, ecx
    rol ebx, 12
    add eax, ebx
    xor edx, eax
    rol edx, 8
    add ecx, edx
    xor ebx, ecx
    rol ebx, 7
    mov dword [rsp + (%1)*4], eax
    mov dword [rsp + (%2)*4], ebx
    mov dword [rsp + (%3)*4], ecx
    mov dword [rsp + (%4)*4], edx
%endmacro

section .text
global chacha20_block:function
global chacha20_xor:function

%proc chacha20_block saves rbx
    push rbx
    sub rsp, 144
    mov [rsp + 128], rdi

    ; Initial 4x4 state in [rsp + 64..127] and working copy in [rsp + 0..63].
    vmovdqa xmm0, [rel chacha_const]
    vmovdqu [rsp + 0],  xmm0
    vmovdqu [rsp + 64], xmm0

    vmovdqu ymm1, [rsi]
    vmovdqu [rsp + 16], ymm1
    vmovdqu [rsp + 80], ymm1

    mov dword [rsp + 48],  edx
    mov dword [rsp + 112], edx

    mov eax, dword [rcx + 0]
    mov dword [rsp + 52],  eax
    mov dword [rsp + 116], eax
    mov eax, dword [rcx + 4]
    mov dword [rsp + 56],  eax
    mov dword [rsp + 120], eax
    mov eax, dword [rcx + 8]
    mov dword [rsp + 60],  eax
    mov dword [rsp + 124], eax

    ; 10 double rounds (20 rounds total).
    mov r8d, 10
.double_round:
    CHACHA_QR 0, 4,  8, 12
    CHACHA_QR 1, 5,  9, 13
    CHACHA_QR 2, 6, 10, 14
    CHACHA_QR 3, 7, 11, 15
    CHACHA_QR 0, 5, 10, 15
    CHACHA_QR 1, 6, 11, 12
    CHACHA_QR 2, 7,  8, 13
    CHACHA_QR 3, 4,  9, 14
    dec r8d
    jnz .double_round

    mov rdi, [rsp + 128]
    vmovdqu ymm0, [rsp + 0]
    vpaddd  ymm0, ymm0, [rsp + 64]
    vmovdqu [rdi + 0], ymm0
    vmovdqu ymm1, [rsp + 32]
    vpaddd  ymm1, ymm1, [rsp + 96]
    vmovdqu [rdi + 32], ymm1
    vzeroupper

    add rsp, 144
    pop rbx
    ret
%endproc

%proc chacha20_xor saves rbx, rbp, r12, r13, r14, r15
    push rbx
    push rbp
    push r12
    push r13
    push r14
    push r15
    sub rsp, 72

    mov r12, rdi        ; dst
    mov r13, rsi        ; src
    mov r14, rdx        ; len
    mov r15, rcx        ; key
    mov ebx, r8d        ; counter
    mov rbp, r9         ; nonce

.blk_loop:
    test r14, r14
    jz .done
    lea rdi, [rsp]
    mov rsi, r15
    mov edx, ebx
    mov rcx, rbp
    call chacha20_block
    inc ebx

    cmp r14, 64
    jb .tail

    vmovdqu ymm0, [r13]
    vpxor   ymm0, ymm0, [rsp]
    vmovdqu [r12], ymm0
    vmovdqu ymm1, [r13 + 32]
    vpxor   ymm1, ymm1, [rsp + 32]
    vmovdqu [r12 + 32], ymm1

    add r12, 64
    add r13, 64
    sub r14, 64
    jmp .blk_loop

.tail:
    xor ecx, ecx
.tail_byte:
    mov al, byte [r13 + rcx]
    xor al, byte [rsp + rcx]
    mov byte [r12 + rcx], al
    inc rcx
    cmp rcx, r14
    jb .tail_byte

.done:
    vzeroupper
    add rsp, 72
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbp
    pop rbx
    ret
%endproc

section .note.GNU-stack noalloc noexec nowrite progbits
