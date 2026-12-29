%define ADD1(x) ((x) + 1)
%xdefine SNAP ADD1(41)
%assign CNT 0

%macro emit_n 1-3 0, 1
    %push blk
    %assign %$v %1
    %if %0 >= 2
        mov rax, %2
    %endif
    %rep 3
        add rax, %3
        %assign CNT CNT + 1
    %endrep
    %pop
%endmacro

%defstr S "abcdef"
%strlen SL S
%substr SUB S 2, 3
%strcat CAT S, "_tail"

section .text
    emit_n 2, SNAP, 7
    %ifdef SNAP
        nop
    %elif SL == 6
        xor eax, eax
    %else
        ret
    %endif
    mov eax, CNT
    ret
