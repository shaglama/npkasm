; Cookbook Recipe 10: Relocation-free PIC jump table using `dd target - table`.
;
; Promises: compares the unsigned index against the target count, jumps to
; `default` when out of bounds, and dispatches through a relative 32-bit
; table in the same section with zero ELF relocations.

%macro jump_table 3-*
    cmp %1, %0 - 2
    jae %2
    lea rcx, [rel %%table]
    movsxd rax, dword [rcx + %1 * 4]
    add rax, rcx
    jmp rax
%%table:
  %for tgt in (%{3:-1})
    dd tgt - %%table
  %endfor
%endmacro

section .text

; int64_t r10_dispatch(uint32_t idx)
global r10_dispatch
r10_dispatch:
    mov edi, edi                ; zero-extend 32-bit unsigned index
    jump_table rdi, .default, .case0, .case1, .case2, .case3
.case0:
    mov eax, 100
    ret
.case1:
    mov eax, 200
    ret
.case2:
    mov eax, 300
    ret
.case3:
    mov eax, 400
    ret
.default:
    mov rax, -1
    ret
