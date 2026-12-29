; Cookbook Recipe 8: Compile-time IEEE CRC-32 table built with %rep and
; %assign, plus an x86-64 CRC-32 routine using it.
;
; Promises: crc32_table[1] == 0x77073096, crc32_table[255] == 0x2D02EF8D,
; and r8_crc32("123456789", 9) == 0xCBF43926.

section .rodata align=4

global crc32_table
crc32_table:
%assign _idx 0
%rep 256
  %assign _crc _idx
  %rep 8
    %assign _crc (_crc >> 1) ^ (0xEDB88320 * (_crc & 1))
  %endrep
    dd _crc
  %assign _idx _idx + 1
%endrep

section .text

; uint32_t r8_crc32(const uint8_t *buf, size_t len)
global r8_crc32
r8_crc32:
    mov eax, 0xFFFFFFFF
    lea r8, [rel crc32_table]
    test rsi, rsi
    jz .done
.loop:
    movzx ecx, byte [rdi]
    xor cl, al
    movzx edx, cl
    shr eax, 8
    xor eax, dword [r8 + rdx * 4]
    inc rdi
    dec rsi
    jnz .loop
.done:
    not eax
    ret
