; Cookbook Recipe 3: Linux x86-64 system call wrapper with register
; clobber checking at preprocessor time.
;
; Promises: loads rax, rdi, rsi, rdx, r10, r8, r9 in order and executes
; `syscall`. Refuses at the call site any argument naming a register
; already overwritten by an earlier argument load.
; Changes: rax (return value), rcx, r11, and the argument registers used.

%macro _sys_chk 2
  %ifidni %1, %2
    %error "linux_sys: argument reads a register already clobbered by an earlier load"
  %endif
%endmacro

%macro linux_sys 1-7
  %if %0 >= 2
    %ifnidni %2, rax
      _sys_chk %2, rax
    %else
      %error "linux_sys: arg 1 reads rax after syscall number loaded rax"
    %endif
  %endif
  %if %0 >= 3
    _sys_chk %3, rax
    _sys_chk %3, rdi
  %endif
  %if %0 >= 4
    _sys_chk %4, rax
    _sys_chk %4, rdi
    _sys_chk %4, rsi
  %endif
  %if %0 >= 5
    _sys_chk %5, rax
    _sys_chk %5, rdi
    _sys_chk %5, rsi
    _sys_chk %5, rdx
  %endif
  %if %0 >= 6
    _sys_chk %6, rax
    _sys_chk %6, rdi
    _sys_chk %6, rsi
    _sys_chk %6, rdx
    _sys_chk %6, r10
  %endif
  %if %0 >= 7
    _sys_chk %7, rax
    _sys_chk %7, rdi
    _sys_chk %7, rsi
    _sys_chk %7, rdx
    _sys_chk %7, r10
    _sys_chk %7, r8
  %endif
  %ifnidni %1, rax
    mov rax, %1
  %endif
  %if %0 >= 2
    %ifnidni %2, rdi
      mov rdi, %2
    %endif
  %endif
  %if %0 >= 3
    %ifnidni %3, rsi
      mov rsi, %3
    %endif
  %endif
  %if %0 >= 4
    %ifnidni %4, rdx
      mov rdx, %4
    %endif
  %endif
  %if %0 >= 5
    %ifnidni %5, r10
      mov r10, %5
    %endif
  %endif
  %if %0 >= 6
    %ifnidni %6, r8
      mov r8, %6
    %endif
  %endif
  %if %0 >= 7
    %ifnidni %7, r9
      mov r9, %7
    %endif
  %endif
  syscall
%endmacro

section .text

; SYS_getpid = 39
global r3_getpid
r3_getpid:
    linux_sys 39
    ret

; SYS_write = 1 (rdi = fd, rsi = buf, rdx = 3)
global r3_write3
r3_write3:
    linux_sys 1, rdi, rsi, 3
    ret
