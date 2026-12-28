%define LANE 3
%strlen MSG_LEN "hello, world"
%substr PART "hello, world", 8, 5
%strcat BOTH "foo", "bar"
%defstr RAW hello world
%deftok TOKS "xmm7"
section .rodata
n: dq MSG_LEN
p: db PART
b: db BOTH
r: db RAW
section .text
global f
f:
    mov eax, MSG_LEN
    nop
    ret
