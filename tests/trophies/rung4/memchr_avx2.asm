; WP-35 Rung 4: Guard-page-safe AVX2 memchr in npkasm.
; void *memchr_avx2(const void *s, int c, size_t n);
; Never reads a single byte before s or at/beyond s + n.

section .text
global memchr_avx2:function

%proc memchr_avx2
    test rdx, rdx
    jz .not_found

    ; Broadcast low byte of esi across all 32 lanes of ymm0.
    movzx eax, sil
    imul eax, eax, 0x01010101
    vmovd xmm0, eax
    vbroadcastss ymm0, xmm0

    cmp rdx, 32
    jb .tail16

    ; First 32 bytes unaligned (safe: rdx >= 32).
    vmovdqu ymm1, [rdi]
    vpcmpeqb ymm1, ymm1, ymm0
    vpmovmskb eax, ymm1
    test eax, eax
    jnz .found_vec

    ; Align rdi up to the next 32-byte boundary (step = 1..32).
    mov rcx, rdi
    and rcx, 31
    mov r8, 32
    sub r8, rcx
    add rdi, r8
    sub rdx, r8

    ; Aligned 32-byte main loop.
.loop32:
    cmp rdx, 32
    jb .tail16
    vpcmpeqb ymm1, ymm0, [rdi]
    vpmovmskb eax, ymm1
    test eax, eax
    jnz .found_vec
    add rdi, 32
    sub rdx, 32
    jmp .loop32

.tail16:
    cmp rdx, 16
    jb .tail_scalar
    vmovdqu xmm1, [rdi]
    vpcmpeqb xmm1, xmm1, xmm0
    vpmovmskb eax, xmm1
    test eax, eax
    jnz .found_vec
    add rdi, 16
    sub rdx, 16

.tail_scalar:
    test rdx, rdx
    jz .not_found
.byte_loop:
    cmp byte [rdi], sil
    je .found_scalar
    inc rdi
    dec rdx
    jnz .byte_loop

.not_found:
    xor eax, eax
    vzeroupper
    ret

.found_vec:
    tzcnt eax, eax
    lea rax, [rdi + rax]
    vzeroupper
    ret

.found_scalar:
    mov rax, rdi
    vzeroupper
    ret
%endproc

section .note.GNU-stack noalloc noexec nowrite progbits
