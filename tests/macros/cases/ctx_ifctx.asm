%push outer
%push inner
section .data
%ifctx inner
a: dd 1
%endif
%ifctx outer
b: dd 2
%endif
%pop
%ifctx outer
c: dd 3
%endif
%pop
