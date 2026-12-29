%define A 5
%xdefine B A+1
%assign C 7
%macro m 2
 db %1
%if %2
 db %2
%endif
%endmacro
%macro q 0.nolist
 db 9
%endmacro
%macro v 1+
 db %1
%endmacro
%macro opt 1-3 6, 7
 db %1,%2,%3
%endmacro
x: m A, 0
 m {1,2}, B
 q
 v 1, 2, 3
 opt 1
 opt 1, 2
%define F(a,b) a+b
 db F(1,2)
%idefine zed 3
 db Zed
%undef A
%rep 2
 db C
%assign C C+1
%endrep
 resb 3
 dd x
%defstr S hello world
 db S
 times 3 db 1
 mov eax, [x]
%deftok T 'eax'
 mov T, 1
%include "i.inc"
