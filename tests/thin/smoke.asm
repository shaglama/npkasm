%define K 41
%define K2 K + 1
%macro twomov 2
    mov %1, %2
    mov %2, %1
%endmacro
%macro withdef 1-2 99
    mov eax, %2
%endmacro
%macro locals 1
    %%again: nop
    mov ecx, %1
%endmacro
extern ext_fn
global start_here
section .rodata
table: db 1, 2, 3
       dw 0x1234, -1
       dd table, ext_fn + 4
       dq -7
       times 3 db 9
section .data
cell: dq 0
buf_len equ 64
mod_a: dd 20 % 6
mod_b: dd buf_len % 30
mod_c: dd buf_len %% 30
section .bss
scratch: resb buf_len
section .text
start_here:
    push rbp
    mov rbp, rsp
    push r12
    push 5
    push 1000
    xor eax, eax
    xor rax, rax
    add eax, 1
    add rax, 1000
    sub rsp, 32
    add rsp, 32
    mov rax, [rbp + rax]
    mov rax, [rax + rbp]
    mov rax, [rax*2]
    mov rax, [nosplit rax*2]
    mov rax, [rbx + rcx*4 - 8]
    mov rax, [rsp + 8]
    mov rax, [r12 + r13]
    mov rax, [rel table]
    mov rax, [abs table]
    mov eax, [rel table + 2]
    mov [rel cell], rax
    mov qword [rel cell], 42
    mov rax, table
    mov eax, table
    mov rax, dword table
    mov rax, 0x1122334455667788
    mov al, 65
    mov spl, 1
    lea rdx, [rbx + 16]
    twomov rax, rcx
    withdef 5
    withdef 5, 6
    locals K2
    mov eax, K2
    call ext_fn
    call ext_fn wrt ..plt
    pop r12
    pop rbp
    ret 0
plain:
    nop
    jmp ext_fn
.lab:
    xor ecx, ecx
