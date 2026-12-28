%define LOAD(dst, src) mov dst, src
%define TWICE(x) (x + x)
section .data
v: dd TWICE(21)
section .text
global f
f:
    LOAD(rax, rbx)
    LOAD(eax, 9)
    ret
