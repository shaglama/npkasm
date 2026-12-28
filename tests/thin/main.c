/* The C side of gate AT-25: freestanding, so ld.lld links it with
 * npkasm's object and nothing else. put_line writes its bytes to
 * stdout; _start exits with what run_thin returns. */

static long sys_write(int fd, const void *buf, unsigned long n) {
    long r;
    __asm__ volatile("syscall" : "=a"(r)
                     : "a"(1L), "D"((long)fd), "S"(buf), "d"(n)
                     : "rcx", "r11", "memory");
    return r;
}

static void sys_exit(int code) {
    __asm__ volatile("syscall" ::"a"(60L), "D"((long)code)
                     : "rcx", "r11", "memory");
    __builtin_unreachable();
}

long run_thin(void);

int put_line(const char *s, long n) {
    sys_write(1, s, (unsigned long)n);
    return 0;
}

void _start(void) {
    long r = run_thin();
    sys_exit((int)r);
}
