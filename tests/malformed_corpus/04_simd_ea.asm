default rel
section .bss
cell: resq 8

section .text
    vmovdqu ymm0, [rdi]
    vpaddd ymm1, ymm0, ymm2
    vpshufb ymm3, ymm1, ymm0
    vpmovmskb eax, ymm3
    andn r8, r9, r10
    pdep r11, r12, [rsi + r13*4 - 128]
    tzcnt rcx, qword [cell]
    crc32 rax, byte [rsp + 16]
    mov rax, [nosplit rbx*2 + 8]
    align 16
    times 4 nop
    vzeroupper
    ret
