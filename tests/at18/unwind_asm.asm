; AT-18 fixture: three %proc styles (frameless rsp, rbp frame, and
; over-aligned rbp+leave frame) chained between C/C++ caller and callee.

extern target_leaf

section .text

; Frameless rsp-only %proc with an early-return path and a body path.
; rdi = mode (0: early return 99, nonzero: call asm_rbp_bridge(rdi))
%proc asm_rsp_bridge saves rbx, r12
    push rbx
    push r12
    sub  rsp, 8
    mov  rbx, 0x1111222233334444
    mov  r12, 0x5555666677778888
    test rdi, rdi
    jnz  .call_next
    mov  rax, 99
    add  rsp, 8
    pop  r12
    pop  rbx
    ret
.call_next:
    call asm_rbp_bridge
    add  rax, 100
    add  rsp, 8
    pop  r12
    pop  rbx
    ret
%endproc

; Classic rbp frame saving all callee-saved registers, clobbering each
; with distinct poison values before calling asm_leave_bridge.
%proc asm_rbp_bridge saves rbx, rbp, r12, r13, r14, r15
    push rbp
    mov  rbp, rsp
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub  rsp, 8
    mov  rbx, 0xaaaa000000000001
    mov  r12, 0xaaaa000000000002
    mov  r13, 0xaaaa000000000003
    mov  r14, 0xaaaa000000000004
    mov  r15, 0xaaaa000000000005
    call asm_leave_bridge
    add  rax, 10
    add  rsp, 8
    pop  r15
    pop  r14
    pop  r13
    pop  r12
    pop  rbx
    pop  rbp
    ret
%endproc

; Placed in a second executable section to test multi-section FDEs,
; dynamic stack realignment (and rsp, -32), rbp-relative save/restore,
; and leave epilogue.
section .text.cold progbits alloc exec nowrite align=16

%proc asm_leave_bridge saves rbx, rbp, r13
    push rbp
    mov  rbp, rsp
    sub  rsp, 16
    mov  [rbp - 8], rbx
    mov  [rbp - 16], r13
    and  rsp, -32
    mov  rbx, 0xbbbb000000000011
    mov  r13, 0xbbbb000000000022
    call target_leaf
    add  rax, 1
    mov  r13, [rbp - 16]
    mov  rbx, [rbp - 8]
    leave
    ret
%endproc
