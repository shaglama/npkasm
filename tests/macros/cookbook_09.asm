; Cookbook Recipe 9: Structured record rows built with native struc / istruc.
;
; Promises: emits exact zero-padded rows of `Item` (16 bytes each), with
; offsets Item.id=0, Item.flags=4, Item.value=8, Item_size=16. An `at`
; whose place the value before it already runs into is refused with
; NPKASM-STR-004.

struc Item
    .id:    resd 1
    .flags: resw 1
            resb 2
    .value: resq 1
endstruc

section .rodata align=8

global r9_items
r9_items:
    istruc Item
        at Item.id,    dd 0x11223344
        at Item.flags, dw 0x00A5
        at Item.value, dq 0x0102030405060708
    iend
    istruc Item
        at Item.id,    dd 7
        at Item.value, dq 42
    iend

section .text

; Returns items[0].id + items[0].flags + items[0].value + items[1].id + items[1].value
global r9_check
r9_check:
    lea rdx, [rel r9_items]
    mov eax, dword [rdx + Item.id]
    movzx ecx, word [rdx + Item.flags]
    add rax, rcx
    add rax, qword [rdx + Item.value]
    mov ecx, dword [rdx + Item_size + Item.id]
    add rax, rcx
    add rax, qword [rdx + Item_size + Item.value]
    ret
