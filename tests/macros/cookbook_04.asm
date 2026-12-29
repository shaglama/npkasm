; Cookbook Recipe 4: Checked %proc with stack alignment, callee-saved
; register tracking, and automatic .eh_frame unwind table generation.
;
; Entry leaves depth at 8. Four pushes make 40, so 16 more makes 56? Wait:
; push rbp (16), push rbx (24), push r12 (32), sub rsp, 16 (48, 48 % 16 == 0).

extern mix

section .text

%proc hash_buf saves rbx, r12
    push rbp
    mov  rbp, rsp
    push rbx
    push r12
    sub  rsp, 16
    call mix
    add  rsp, 16
    pop  r12
    pop  rbx
    pop  rbp
    ret
%endproc
