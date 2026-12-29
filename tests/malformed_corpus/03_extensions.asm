struc Point
    .x: resq 1
    .y: resq 1
endstruc

%macro bump 2 (dst:reg64, amt:imm)
    %scope s
        %let delta = (amt) * 2
        add dst, delta
    %endscope
%endmacro

section .rodata
origin:
istruc Point
    at Point.x, dq 10
    at Point.y, dq 20
iend

section .text
%proc work, saves rbx, r12
    mov rbx, rdi
    %for reg in rbx, r12
        bump reg, 4
    %endfor
    lea rax, [rbx + r12]
    ret
%endproc
