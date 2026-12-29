; WP-35 Rung 4: Guard-page-safe AVX2 memcpy in npkasm.
; void *memcpy_avx2(void *dst, const void *src, size_t n);
; Never reads outside [src, src+n) or writes outside [dst, dst+n).

section .text
global memcpy_avx2:function

%proc memcpy_avx2
    mov rax, rdi
    cmp rdx, 32
    jb .small

    ; Copy first 32 bytes unaligned.
    vmovdqu ymm0, [rsi]
    vmovdqu [rdi], ymm0
    cmp rdx, 64
    jbe .tail32_short

    ; Save pointers to the final 32-byte window before aligning dst.
    lea r8, [rdi + rdx - 32]
    lea r9, [rsi + rdx - 32]

    ; Advance dst/src so dst is 32-byte aligned (step = 1..32).
    mov rcx, rdi
    and rcx, 31
    mov r10, 32
    sub r10, rcx
    add rdi, r10
    add rsi, r10
    sub rdx, r10

.loop128:
    cmp rdx, 128
    jb .loop32
    vmovdqu ymm0, [rsi]
    vmovdqu ymm1, [rsi + 32]
    vmovdqu ymm2, [rsi + 64]
    vmovdqu ymm3, [rsi + 96]
    vmovdqa [rdi], ymm0
    vmovdqa [rdi + 32], ymm1
    vmovdqa [rdi + 64], ymm2
    vmovdqa [rdi + 96], ymm3
    add rsi, 128
    add rdi, 128
    sub rdx, 128
    jmp .loop128

.loop32:
    cmp rdx, 32
    jb .tail32_final
    vmovdqu ymm0, [rsi]
    vmovdqa [rdi], ymm0
    add rsi, 32
    add rdi, 32
    sub rdx, 32
    jmp .loop32

.tail32_final:
    vmovdqu ymm0, [r9]
    vmovdqu [r8], ymm0
    vzeroupper
    ret

.tail32_short:
    vmovdqu ymm1, [rsi + rdx - 32]
    vmovdqu [rdi + rdx - 32], ymm1
    vzeroupper
    ret

.small:
    cmp rdx, 16
    jb .lt16
    vmovdqu xmm0, [rsi]
    vmovdqu xmm1, [rsi + rdx - 16]
    vmovdqu [rdi], xmm0
    vmovdqu [rdi + rdx - 16], xmm1
    ret

.lt16:
    cmp rdx, 8
    jb .lt8
    mov rcx, [rsi]
    mov r8,  [rsi + rdx - 8]
    mov [rdi], rcx
    mov [rdi + rdx - 8], r8
    ret

.lt8:
    cmp rdx, 4
    jb .lt4
    mov ecx, dword [rsi]
    mov r8d, dword [rsi + rdx - 4]
    mov dword [rdi], ecx
    mov dword [rdi + rdx - 4], r8d
    ret

.lt4:
    cmp rdx, 2
    jb .lt2
    mov cx, word [rsi]
    mov r8w, word [rsi + rdx - 2]
    mov word [rdi], cx
    mov word [rdi + rdx - 2], r8w
    ret

.lt2:
    test rdx, rdx
    jz .done
    mov cl, byte [rsi]
    mov byte [rdi], cl
.done:
    ret
%endproc

section .note.GNU-stack noalloc noexec nowrite progbits
