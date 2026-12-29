; Cookbook Recipe 1: Save and restore registers (%for + %{1:-1} + %rotate -1).
;
; Promises: pushes the listed 64-bit registers in order and pops them in
; reverse order. Changes rsp symmetrically; preserves all listed registers.

%macro save_regs 1-*
  %for r in (%{1:-1})
    push r
  %endfor
%endmacro

%macro restore_regs 1-*
  %rep %0
    %rotate -1
    pop %1
  %endrep
%endmacro

section .text

global r1_pair
r1_pair:
    save_regs rbx, r12, r13
    restore_regs rbx, r12, r13
    ret

global r1_sum_preserve
r1_sum_preserve:
    save_regs rbx, r12, r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov rax, rbx
    add rax, r12
    add rax, r13
    restore_regs rbx, r12, r13
    ret
