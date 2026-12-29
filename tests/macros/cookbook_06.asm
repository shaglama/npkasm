; Cookbook Recipe 6: Structured if_cc / else_cc / endif_cc using %push,
; %ifctx, %repl, and opposite condition code j%-1.
;
; Promises: structured, nestable conditional blocks without manual labels;
; mismatched else_cc or endif_cc produces the macro's own error message.

%macro if_cc 1
  %push _if
  j%-1 %$else
%endmacro

%macro else_cc 0
  %ifctx _if
    %repl _else
    jmp %$end
%$else:
  %else
    %error "else_cc with no matching if_cc"
  %endif
%endmacro

%macro endif_cc 0
  %ifctx _if
%$else:
    %pop
  %elifctx _else
%$end:
    %pop
  %else
    %error "endif_cc with no matching if_cc"
  %endif
%endmacro

section .text

; Classifies (rdi, rsi) with nested if_cc / else_cc / endif_cc:
;   rdi > 0 and rsi > 0 -> 11
;   rdi > 0 and rsi <= 0 -> 10
;   rdi <= 0 and rsi > 0 -> 1
;   rdi <= 0 and rsi <= 0 -> 0
global r6_classify
r6_classify:
    cmp rdi, 0
    if_cc g
        cmp rsi, 0
        if_cc g
            mov eax, 11
        else_cc
            mov eax, 10
        endif_cc
    else_cc
        cmp rsi, 0
        if_cc g
            mov eax, 1
        else_cc
            xor eax, eax
        endif_cc
    endif_cc
    ret
