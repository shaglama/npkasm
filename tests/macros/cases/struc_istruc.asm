struc Point
    .x: resq 1
    .y: resq 1
    .tag: resb 4
    resb 4
endstruc
section .data
sizes: dd Point, Point.x, Point.y, Point.tag, Point_size
pt: istruc Point
    at Point.x, dq 11
    at Point.tag, db "hi"
iend
pt2: istruc Point
    at Point.y, dq 22
iend
section .text
global f
f:
    mov rax, [rel pt + Point.y]
    ret
