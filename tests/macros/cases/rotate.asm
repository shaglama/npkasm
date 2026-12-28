%macro pops 3
    pop %1
    %rotate 1
    pop %1
    %rotate 1
    pop %1
%endmacro
section .text
global f
f:
    pops rax, rbx, rcx
    ret
