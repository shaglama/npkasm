; Rung 3 (AT-14): 512-byte 16-bit real-mode boot sector that prints a line
; through BIOS teletype (int 0x10, AH=0x0E) and halts. Assembles to the same
; 512 bytes under npkasm -f bin and nasm -f bin, ending with 55 AA.

bits 16
org 0x7c00

start:
    cli
    xor ax, ax
    mov ds, ax
    mov es, ax
    mov ss, ax
    mov sp, 0x7c00
    sti
    cld
    mov si, message
.print:
    lodsb
    or al, al
    jz .halt
    mov ah, 0x0e
    int 0x10
    jmp .print
.halt:
    hlt
    jmp .halt

message:
    db "npkasm boot sector ok", 13, 10, 0

times 510 - ($ - $$) db 0
dw 0xaa55
