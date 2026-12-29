; WP-35 Rung 5: Freestanding Nitpick runtime assembly floor in npkasm.
; Replaces all assembly routines of .nitpick/runtime/npkrt.ll:
;   _start, npk_sys6, npk_switch_stack, npk_fs_switch_call,
;   __morestack, __morestack_non_split, npk_clone_raw, npk_sigreturn,
;   plus the GNU split-stack / no-split-stack / non-exec-stack ELF notes.

extern npk_start
extern npk_stack_exhausted
extern npk_stack_foreign
extern npk_fs_stack_top
extern npk_fs_stack_limit
extern npk_failsafe

section .text

global _start:function
_start:
    xor ebp, ebp
    mov rdi, rsp
    and rsp, -16
    call npk_start
    hlt

; int64 npk_sys6(nr, a1, a2, a3, a4, a5, a6)
; SysV ABI args: rdi=nr, rsi=a1, rdx=a2, rcx=a3, r8=a4, r9=a5, [rsp+8]=a6
; Linux syscall: rax=nr, rdi=a1, rsi=a2, rdx=a3, r10=a4, r8=a5, r9=a6
global npk_sys6:function
npk_sys6:
    mov rax, rdi
    mov rdi, rsi
    mov rsi, rdx
    mov rdx, rcx
    mov r10, r8
    mov r8,  r9
    mov r9,  [rsp + 8]
    syscall
    ret

; Switch main thread from kernel stack to runtime-managed stack.
; rdi = new stack top (16-aligned), rsi = entry function (noreturn).
global npk_switch_stack:function
npk_switch_stack:
    mov rsp, rdi
    xor ebp, ebp
    call rsi
    hlt

; Run failsafe on its dedicated stack and limit word (edi = error code).
global npk_fs_switch_call:function
npk_fs_switch_call:
    push rbp
    mov rbp, rsp
    push rbx
    push r12
    mov rbx, [fs:0x70]
    mov rsp, [rel npk_fs_stack_top]
    mov r12, [rel npk_fs_stack_limit]
    mov [fs:0x70], r12
    call npk_failsafe
    mov [fs:0x70], rbx
    lea rsp, [rbp - 16]
    pop r12
    pop rbx
    pop rbp
    ret

; Split-stack exhaustion entry points.
global __morestack:function
__morestack:
    and rsp, -16
    call npk_stack_exhausted
    hlt

global __morestack_non_split:function
__morestack_non_split:
    and rsp, -16
    call npk_stack_foreign
    hlt

; Thread clone trampoline:
; rdi=flags, rsi=child_stack_top, rdx=ctid, rcx=tls, r8=fn, r9=arg
global npk_clone_raw:function
npk_clone_raw:
    sub rsi, 16
    mov [rsi], r8
    mov [rsi + 8], r9
    mov r10, rdx
    mov r8, rcx
    mov eax, 56
    syscall
    test rax, rax
    jz .child
    ret
.child:
    xor ebp, ebp
    pop r11
    pop rdi
    call r11
    xor edi, edi
    mov eax, 60
    syscall
    hlt

; Signal restorer trampoline (rt_sigreturn = 15).
global npk_sigreturn:function
npk_sigreturn:
    mov eax, 15
    syscall

section .note.GNU-split-stack progbits noalloc noexec nowrite
section .note.GNU-no-split-stack progbits noalloc noexec nowrite
section .note.GNU-stack progbits noalloc noexec nowrite
