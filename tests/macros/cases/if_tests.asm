%define NUM 5
section .data
%ifnum 5
a: dd 1
%endif
%ifnum 2+3
b: dd 1
%endif
%ifnum NUM
c: dd 1
%endif
%ifstr "x"
d: dd 1
%endif
%ifstr 5
e: dd 1
%endif
%ifid NUM
f: dd 1
%endif
%ifid 5
g: dd 1
%endif
%iftoken 5
h: dd 1
%endif
%iftoken 5 6
i: dd 1
%endif
%ifempty
j: dd 1
%endif
%ifempty 5
k: dd 1
%endif
