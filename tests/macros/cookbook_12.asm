; Cookbook Recipe 12: 4-way unrolled AVX2 uint32 sum using %for and ymm%[lane].
;
; Promises: sums `rsi` uint32_t elements from `rdi` (wrapping mod 2^32) in
; four parallel 256-bit accumulators with a scalar tail, clearing upper YMM
; state with vzeroupper before returning.

section .text

; uint32_t r12_sum_avx2(const uint32_t *ptr, size_t n)
global r12_sum_avx2
global r12_sum_avx2.four_loads
r12_sum_avx2:
%for lane in (0, 1, 2, 3)
    vpxor ymm%[lane], ymm%[lane], ymm%[lane]
%endfor
    cmp rsi, 32
    jb .reduce
.vec_loop:
.four_loads:
%for lane in (0, 1, 2, 3)
    vpaddd ymm%[lane], ymm%[lane], [rdi + lane * 32]
%endfor
    add rdi, 128
    sub rsi, 32
    cmp rsi, 32
    jae .vec_loop
.reduce:
    vpaddd ymm0, ymm0, ymm1
    vpaddd ymm2, ymm2, ymm3
    vpaddd ymm0, ymm0, ymm2
    vextractf128 xmm1, ymm0, 1
    paddd xmm0, xmm1
    movdqa xmm1, xmm0
    psrldq xmm1, 8
    paddd xmm0, xmm1
    movdqa xmm1, xmm0
    psrldq xmm1, 4
    paddd xmm0, xmm1
    movd eax, xmm0
    vzeroupper
    test rsi, rsi
    jz .done
.tail:
    add eax, dword [rdi]
    add rdi, 4
    dec rsi
    jnz .tail
.done:
    ret
