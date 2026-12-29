; edge tokens: hex, bin, oct, char, floats, backslash joins
section .rodata
    db 0xFF, 0FFh, $0a, 1010_0101b, 0b1100, 77o, 'ABCD', "hi\n\t\"\\", `back\x41`
    dd 3.14159265
    dq -1.5e-10
    dw __float16__(1.5)

section .text
    mov \
        rax, \
        1 + 2 * 3 - (4 << 2) | (7 & 3) ^ ~0
    ret
