; Cookbook Recipe 11: 64-byte aligned buffer in .bss using alignb and resb.
;
; Promises: scratch is aligned to a 64-byte boundary, scratch_size == 4096,
; and .bss is SHT_NOBITS so the object stores zero bytes for the buffer.

section .bss nobits alloc write align=64

    resb 1                      ; force alignb to advance to offset 64
    alignb 64
global scratch
scratch:
    resb 4096
global scratch_size
scratch_size equ $ - scratch
