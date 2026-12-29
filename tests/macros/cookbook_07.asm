; Cookbook Recipe 7: Bottom-tested while_cc loop using %push / %ifctx / %+1.
;
; Promises: jumps straight to the condition on entry and loops back to the
; body with a single conditional jump per iteration (handles 0, 1, or N turns).

%macro while_cc 0
  %push _while
  jmp %$test
%$body:
%endmacro

%macro while_test 0
  %ifctx _while
%$test:
  %else
    %error "while_test with no matching while_cc"
  %endif
%endmacro

%macro endwhile_cc 1
  %ifctx _while
    j%+1 %$body
    %pop
  %else
    %error "endwhile_cc with no matching while_cc"
  %endif
%endmacro

section .text

; Computes 1 + 2 + ... + rdi (0 when rdi <= 0), exercising 0, 1 and 10 turns.
global r7_sum_to
r7_sum_to:
    xor eax, eax
    while_cc
        add rax, rdi
        dec rdi
    while_test
        test rdi, rdi
    endwhile_cc g
    ret
