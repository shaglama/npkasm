; Cookbook Recipe 5: Length-prefixed NUL-terminated string using %00,
; %ifempty, %strlen, and %%local.
;
; Promises: places the 8-byte length directly before the label, the NUL-
; terminated bytes at the label, and defines <label>.len as an equ.
; Refuses calls without a leading label.

%macro lstr 1 (text: Str)
  %ifempty %00
    %error "lstr needs a label in front"
  %else
    %strlen %%n %1
    dq %%n
    %00: db %1, 0
    %00.len equ %%n
  %endif
%endmacro

section .rodata

global greeting
global greeting.len
greeting: lstr "The Quiet Ward"
