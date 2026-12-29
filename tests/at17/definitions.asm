%define A(=a/x, &b, &&c, d+) a b c d
%idefine Cc(a!, b) a
%define G(a,b=) a
%assign N 0x10
%strcat T "a" "b"
%define E()
%imacro qq 1.nolist
%define IN %1
%endmacro
 qq 5
%push
%define %$x 1
%push bar
%define %$y 1
%define %$$z 1
%rep 2
%assign N N+1
%endrep
%define Q %+
%define QQ  a   b
%xdefine R Q %strlen("abc")
%iassign ii 5
%ixdefine jj 5
%idefstr kk 5
%undef kk
%idefalias aa bb
%undefalias aa
%rep 2, nolist
%define P 1
db 1
%endrep
