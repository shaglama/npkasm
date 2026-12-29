; AT-19 fixture: multi-section code + %include + macros + %proc.
%include "step_inc.asm"

%macro local_mul 0
    shl rax, 1
    add rax, 1
%endmacro

section .text

%proc dwarf_entry
    sub rsp, 8
    mov rax, rdi
    local_mul
    inc_add2 rax
%define EMIT_INC_CODE
%include "step_inc.asm"
    call cold_finish
    add rsp, 8
    ret
%endproc

section .text.cold progbits alloc exec nowrite align=16

%proc cold_finish
    add rax, 100
    add rax, 200
    ret
%endproc
