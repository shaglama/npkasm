; Included file for AT-19: defines a macro and emits inline code when included.
%macro inc_add2 1
    add %1, 3
    add %1, 4
%endmacro

%ifdef EMIT_INC_CODE
    add rax, 10
    add rax, 20
%endif
