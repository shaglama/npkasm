section .data
%assign i 0
%rep 4
    dd i
    %assign i i+1
    %if i == 2
        %exitrep
    %endif
%endrep
