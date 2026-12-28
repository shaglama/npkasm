; The thin path's source (gate AT-25): a %define, a %macro with one
; argument, data in two sections, a load from another section, and a
; call to an external function. Its object's bytes and relocations must
; equal NASM's; linked with main.c it prints one line and exits 7.

%define EXITVAL 7

%macro call_put 1
    mov rsi, [rel %1]
    call put_line
%endmacro

extern put_line
global run_thin

section .rodata
msg: db "thin path ok", 10

section .data
len_cell: dq 13

section .text
run_thin:
    push rbx
    lea rdi, [rel msg]
    call_put len_cell
    pop rbx
    mov eax, EXITVAL
    ret
