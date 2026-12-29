; AT-16. Exercise every relocation in one linked ELF program.
extern external_value, external_func, external_tls
common shared_word 4:4
global check_addresses:function, check_tls:function
global hook:function weak
global hidden_word:data hidden
global internal_tls:data, zero_tls:data

section .data
    dd 0
hidden_word: dd 0x12345678
local_word:  dd 0x76543210
ptr:         dq external_value
low_ptr:     dd external_value
delta32:     dd external_value - $
delta64:     dq external_value - $

section .tdata
    dd 0
internal_tls: dd 13
private_tls:  dd 17
section .tbss
zero_tls: resd 1

section .text
    nop
hook:
    mov eax, 99
    ret
hook_delta: dq hook - $

check_addresses:
    push rbx
    mov rbx, external_value
    mov eax, external_value
    cmp rax, rbx
    jne .bad
    mov rax, dword external_value
    cmp rax, rbx
    jne .bad
    cmp rbx, [rel ptr]
    jne .bad
    cmp ebx, [rel low_ptr]
    jne .bad
    lea rcx, [rel delta32]
    movsxd rax, dword [rcx]
    add rax, rcx
    cmp rax, rbx
    jne .bad
    lea rax, [rel delta64]
    add rax, [rax]
    cmp rax, rbx
    jne .bad
    mov rax, [rel external_value wrt ..got]
    cmp rax, rbx
    jne .bad
    mov rax, [rel hidden_word wrt ..got]
    cmp dword [rax], 0x12345678
    jne .bad
    cmp dword [abs local_word], 0x76543210
    jne .bad
    cmp byte [rel external_value], 0x44
    jne .bad
    cmp word [rel external_value], 0x3344
    jne .bad
    cmp dword [rel external_value], 0x11223344
    jne .bad
    mov dword [rel shared_word], 42
    call external_func wrt ..plt
    cmp eax, 42
    jne .bad
    ; The strong C definition must win even in this section.
    lea rax, [rel hook_delta]
    add rax, [rax]
    lea rdx, [rel hook]
    cmp rax, rdx
    jne .bad
    call hook
    cmp eax, 7
    jne .bad
    xor eax, eax
    pop rbx
    ret
.bad:
    mov eax, 1
    pop rbx
    ret

; int check_tls(int external, int internal, int zero_fill)
check_tls:
    mov rax, [rel external_tls wrt ..gottpoff]
    cmp edi, [fs:rax]
    jne .bad
    cmp edi, [fs:external_tls wrt ..tpoff]
    jne .bad
    mov rax, [rel internal_tls wrt ..gottpoff]
    cmp esi, [fs:rax]
    jne .bad
    cmp esi, [fs:internal_tls wrt ..tpoff]
    jne .bad
    cmp edx, [fs:zero_tls wrt ..tpoff]
    jne .bad
    cmp dword [fs:private_tls wrt ..tpoff], 17
    jne .bad
    xor eax, eax
    ret
.bad:
    mov eax, 1
    ret
