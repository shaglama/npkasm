extern ext_fn
global entry:function
global datum:data
global weak_sym:data weak

section .rodata
msg: db "hello\n", 0
msg_len equ $ - msg

section .data
datum: dq 0x123456789abcdef0
weak_sym: dd ext_fn - $, 42
rel_tbl: dq datum - $, msg

section .bss
buf: resq 16

section .text
entry:
    push rbp
    mov rbp, rsp
    lea rax, [rel msg]
    mov rcx, [rel ext_fn wrt ..got]
    add rax, rcx
    cmp rax, 127
    jne .skip
    call ext_fn wrt ..plt
.skip:
    mov rdx, [fs:0x28]
    xor eax, eax
    pop rbp
    ret
