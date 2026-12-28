%define LANE 3
section .text
global f
f:
    mov eax, %[LANE]
    ret
