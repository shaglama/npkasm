#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Recipe 1 */
extern int64_t r1_sum_preserve(int64_t a, int64_t b, int64_t c);

/* Recipe 2 */
extern uint64_t r2_rax_small(void);
extern uint64_t r2_r8_small(void);
extern int64_t r2_rax_neg(void);
extern int64_t r2_r8_neg(void);
extern uint64_t r2_rax_big(void);
extern uint64_t r2_r8_big(void);
extern uint64_t r2_rax_zero_f(void);
extern uint64_t r2_r8_zero_f(void);
extern int32_t r2_preserves_flags(void);

/* Recipe 3 */
extern int64_t r3_getpid(void);
extern int64_t r3_write3(int fd, const char *buf);

/* Recipe 4 */
extern int64_t hash_buf(int64_t x);
int64_t mix(int64_t x) { return x * 3 + 1; }

/* Recipe 5 */
extern const char greeting[];

/* Recipe 6 */
extern int32_t r6_classify(int64_t a, int64_t b);

/* Recipe 7 */
extern int64_t r7_sum_to(int64_t n);

/* Recipe 8 */
extern const uint32_t crc32_table[256];
extern uint32_t r8_crc32(const uint8_t *buf, size_t len);

/* Recipe 9 */
extern uint64_t r9_check(void);

/* Recipe 10 */
extern int64_t r10_dispatch(uint32_t idx);

/* Recipe 11 */
extern uint8_t scratch[];

/* Recipe 12 */
extern uint32_t r12_sum_avx2(const uint32_t *ptr, size_t n);

static void check(int cond, const char *msg) {
    if (!cond) {
        fprintf(stderr, "AT-08 runner FAIL: %s\n", msg);
        exit(1);
    }
}

int main(int argc, char **argv) {
    int run_avx2 = (argc > 1 && strcmp(argv[1], "--avx2") == 0);

    /* Recipe 1 */
    check(r1_sum_preserve(10, 20, 30) == 60, "r1_sum_preserve");

    /* Recipe 2 */
    check(r2_rax_small() == 1, "r2_rax_small");
    check(r2_r8_small() == 1, "r2_r8_small");
    check(r2_rax_neg() == -1, "r2_rax_neg");
    check(r2_r8_neg() == -1, "r2_r8_neg");
    check(r2_rax_big() == 0x1122334455667788ULL, "r2_rax_big");
    check(r2_r8_big() == 0x1122334455667788ULL, "r2_r8_big");
    check(r2_rax_zero_f() == 0, "r2_rax_zero_f");
    check(r2_r8_zero_f() == 0, "r2_r8_zero_f");
    check(r2_preserves_flags() == 1, "r2_preserves_flags");

    /* Recipe 3: getpid twice + write 3 bytes to pipe */
    int64_t p1 = r3_getpid();
    int64_t p2 = r3_getpid();
    check(p1 > 0 && p1 == p2 && p1 == (int64_t)getpid(), "r3_getpid");
    int fds[2];
    check(pipe(fds) == 0, "pipe");
    check(r3_write3(fds[1], "npk") == 3, "r3_write3");
    char got[4] = {0};
    check(read(fds[0], got, 3) == 3 && memcmp(got, "npk", 3) == 0, "r3_pipe_read");
    close(fds[0]);
    close(fds[1]);

    /* Recipe 4 */
    check(hash_buf(14) == 43, "r4_hash_buf");

    /* Recipe 5: qword length sits directly before greeting */
    uint64_t glen = 0;
    memcpy(&glen, greeting - 8, 8);
    check(glen == 14 && strcmp(greeting, "The Quiet Ward") == 0, "r5_lstr");

    /* Recipe 6: nested if_cc / else_cc / endif_cc */
    check(r6_classify(5, 5) == 11, "r6(+,+)");
    check(r6_classify(5, 0) == 10, "r6(+,0)");
    check(r6_classify(-1, 5) == 1, "r6(-,+)");
    check(r6_classify(-1, -1) == 0, "r6(-,-)");

    /* Recipe 7: while_cc for 0, 1, 10 turns */
    check(r7_sum_to(0) == 0, "r7(0)");
    check(r7_sum_to(1) == 1, "r7(1)");
    check(r7_sum_to(10) == 55, "r7(10)");

    /* Recipe 8: CRC-32 table and "123456789" */
    check(crc32_table[1] == 0x77073096U, "r8_table[1]");
    check(crc32_table[255] == 0x2D02EF8DU, "r8_table[255]");
    check(r8_crc32((const uint8_t *)"123456789", 9) == 0xCBF43926U, "r8_crc32");

    /* Recipe 9: istruc rows */
    uint64_t want9 = 0x11223344ULL + 0x00A5ULL + 0x0102030405060708ULL + 7ULL + 42ULL;
    check(r9_check() == want9, "r9_check");

    /* Recipe 10: jump table on 0, last(3), last+1(4), 0xFFFFFFFF */
    check(r10_dispatch(0) == 100, "r10(0)");
    check(r10_dispatch(3) == 400, "r10(3)");
    check(r10_dispatch(4) == -1, "r10(4)");
    check(r10_dispatch(0xFFFFFFFFU) == -1, "r10(0xFFFFFFFF)");

    /* Recipe 11: 64-byte aligned 4096-byte .bss scratch buffer */
    check(((uintptr_t)scratch % 64U) == 0U, "r11_align64");
    scratch[0] = 0xAB;
    scratch[4095] = 0xCD;
    check(scratch[0] == 0xAB && scratch[4095] == 0xCD, "r11_rw");

    /* Recipe 12: AVX2 4-way unrolled sum on 0, 31, 32, 33, 4096 elements */
    if (run_avx2) {
        static const size_t lens[] = {0, 31, 32, 33, 4096};
        uint32_t buf[4096];
        for (size_t i = 0; i < 4096; i++) {
            buf[i] = (uint32_t)((i * 2654435761ULL) ^ (i + 17U));
        }
        for (size_t k = 0; k < sizeof(lens) / sizeof(lens[0]); k++) {
            size_t n = lens[k];
            uint32_t want = 0;
            for (size_t i = 0; i < n; i++) {
                want += buf[i];
            }
            uint32_t got12 = r12_sum_avx2(buf, n);
            check(got12 == want, "r12_sum_avx2");
        }
    }

    return 0;
}
