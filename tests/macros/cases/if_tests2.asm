%define NUM 5
%define STXT "hi"
section .data
%ifstr "x"
d: dd 4
%endif
%ifstr 5
e: dd 5
%endif
%ifstr STXT
e2: dd 52
%endif
%ifid NUM
f: dd 6
%endif
%ifid 5
g: dd 7
%endif
%iftoken 5
h: dd 8
%endif
%iftoken 5 6
i: dd 9
%endif
%iftoken [rax]
i2: dd 92
%endif
%ifempty
j: dd 10
%endif
%ifempty 5
k: dd 11
%endif
