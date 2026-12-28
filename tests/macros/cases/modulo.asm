%define SEVEN 7
x equ 20
y equ 6
section .data
a: dd 20 % 6
c: dd x % y
d: dd x%y
e: dd x %% y
f: dd SEVEN
