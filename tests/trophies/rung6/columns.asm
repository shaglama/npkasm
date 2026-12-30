; WP-35 Rung 6: the two inner loops of noom's renderer (c/src/render_25d.c), a
; pixel column of a wall and one of a floor or a ceiling. The game, built with
; these in place of its own, has to paint the same 720 frames.

struc   AssetBank
.pal_rgb:       resd    256
.cmaps:         resb    4 * 32 * 256    ; [colour map][shade][colour]
.textures:      resb    16 * 64 * 64    ; [texture][v][u]
endstruc

struc   PlaneRow
.dist:          resd    1
.cmap:          resd    1
endstruc

WIDTH   equ     320
HORIZON equ     80
FRAC    equ     16                      ; v has this many bits behind the point

; The n-th argument on the stack, from 0, with `pushed` registers on top of it.
%define arg(n) [rsp + 8 + 8 * (pushed + n)]

section .text

; void draw_tex_column(uint8_t *fb, const AssetBank *ab, int cmap_id, int x, int y0, int y1,
;                      int proj_y0, int proj_y1, int tex_id, int tex_u, int v_span, int shade, bool skip_zero);
%define proj_y0         arg(0)
%define proj_y1         arg(1)
%define tex_id          arg(2)
%define tex_u           arg(3)
%define v_span          arg(4)
%define shade           arg(5)
%define skip_zero       arg(6)

; Paints the column at rdi, r9d pixels: the texture's column is at rsi, its
; colours' shade at rdx, v is in r8d and grows by eax. `masked` leaves out what
; has colour 0.
%macro column 1
%ifidn %1, masked
  %define leave_out     jz %%next
%else
  %define leave_out
%endif
%%pixel:
        mov     ecx, r8d
        shr     ecx, FRAC - 6           ; v * 64, a row of the texture
        and     ecx, 63 << 6
        add     r8d, eax
        movzx   ecx, byte [rsi + rcx]
        test    ecx, ecx
        leave_out
        movzx   ecx, byte [rdx + rcx]
        mov     [rdi], cl
%%next:
        add     rdi, WIDTH
        dec     r9d
        jnz     %%pixel
%endmacro

%proc draw_tex_column
%define pushed 0
        cmp     r8d, r9d
        jg      .none
        ; fb + y0 * 320 + x
        imul    eax, r8d, WIDTH
        add     eax, ecx
        add     rdi, rax
        ; how many pixels there are
        sub     r9d, r8d
        inc     r9d
        ; the shade's colours
        and     edx, 3
        shl     edx, 5
        xor     eax, eax
        mov     ecx, shade
        test    ecx, ecx
        cmovs   ecx, eax
        mov     eax, 31
        cmp     ecx, eax
        cmovg   ecx, eax
        lea     ecx, [rdx + rcx]
        shl     ecx, 8
        lea     r10, [rsi + rcx + AssetBank.cmaps]
        ; the texture's column
        mov     eax, tex_id
        and     eax, 15
        shl     eax, 12
        mov     ecx, tex_u
        and     ecx, 63
        add     eax, ecx
        lea     rsi, [rsi + rax + AssetBank.textures]
        ; how far v goes with each pixel, and where it begins
        mov     ecx, proj_y1
        sub     ecx, proj_y0
        mov     eax, 1
        cmp     ecx, eax
        cmovl   ecx, eax
        mov     eax, v_span
        shl     eax, FRAC
        cdq
        idiv    ecx
        sub     r8d, proj_y0
        imul    r8d, eax
        mov     rdx, r10
        cmp     byte skip_zero, 0
        jne     .masked
        column  opaque
.none:
        ret
.masked:
        column  masked
        ret
%endproc

; void draw_flat_column(uint8_t *fb, const AssetBank *ab, const PlaneRow *rows, int x, int y0, int y1,
;                       int cam_x, int cam_y, int cos_a, int sin_a, int tex_id);
%define cam_x           arg(0)
%define cam_y           arg(1)
%define cos_a           arg(2)
%define sin_a           arg(3)
%define flat_id         arg(4)

%proc draw_flat_column saves rbx, rbp, r12, r13, r14
        cmp     r8d, r9d
        jg      .none
%assign pushed 0
%macro  keep 1-*
  %rep %0
        push    %1
    %assign pushed pushed + 1
    %rotate 1
  %endrep
%endmacro
        keep    rbx, rbp, r12, r13, r14
        mov     rbp, rdx                ; the rows
        imul    eax, r8d, WIDTH
        add     eax, ecx
        add     rdi, rax
        ; the ray through this column, turned by where the player looks
        sub     ecx, WIDTH / 2
        mov     r10d, sin_a
        mov     r11d, cos_a
        mov     ebx, WIDTH / 2
        mov     eax, r10d
        neg     eax
        imul    eax, ecx
        cdq
        idiv    ebx
        add     eax, r11d
        movsxd  r12, eax
        mov     eax, r11d
        imul    eax, ecx
        cdq
        idiv    ebx
        add     eax, r10d
        movsxd  r13, eax
        ; the texture, the colours, and where the player stands
        mov     eax, flat_id
        and     eax, 15
        shl     eax, 12
        lea     r14, [rsi + rax + AssetBank.textures]
        add     rsi, AssetBank.cmaps
        movsxd  r10, dword cam_x
        shl     r10, 16
        movsxd  r11, dword cam_y
        shl     r11, 16
        sub     r8d, HORIZON
        sub     r9d, HORIZON
.pixel:
        mov     eax, r8d                ; how far from the horizon
        neg     eax
        cmovs   eax, r8d
        movsxd  rbx, dword [rbp + rax * PlaneRow_size + PlaneRow.dist]
        mov     ecx, [rbp + rax * PlaneRow_size + PlaneRow.cmap]
        mov     rdx, rbx
        imul    rdx, r12
        imul    rbx, r13
        add     rdx, r10
        add     rbx, r11
        shr     rdx, 27                 ; u
        shr     rbx, 27 - 6             ; v * 64
        and     edx, 63
        and     ebx, 63 << 6
        add     ebx, edx
        movzx   ebx, byte [r14 + rbx]
        add     ebx, ecx
        movzx   ebx, byte [rsi + rbx]
        mov     [rdi], bl
        add     rdi, WIDTH
        inc     r8d
        cmp     r8d, r9d
        jle     .pixel
        pop     r14
        pop     r13
        pop     r12
        pop     rbp
        pop     rbx
.none:
        ret
%endproc
