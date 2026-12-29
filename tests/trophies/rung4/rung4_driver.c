/* WP-35 Rung 4 driver: verifies SHA-256 (FIPS 180-4), ChaCha20 (RFC 8439),
 * and AVX2 memchr + memcpy across 10,000 seeded buffers (len 0..4096,
 * every alignment 0..63, PROT_NONE guard page right after buffer end). */

#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

extern void sha256_transform(uint32_t state[8], const uint8_t block[64]);
extern void chacha20_block(uint8_t out[64], const uint8_t key[32],
                           uint32_t counter, const uint8_t nonce[12]);
extern void chacha20_xor(uint8_t *dst, const uint8_t *src, size_t len,
                         const uint8_t key[32], uint32_t counter,
                         const uint8_t nonce[12]);
extern void *memchr_avx2(const void *s, int c, size_t n);
extern void *memcpy_avx2(void *dst, const void *src, size_t n);

static void sha256_hash(const uint8_t *msg, size_t len, uint8_t out[32]) {
    uint32_t st[8] = {
        0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
        0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u,
    };
    size_t i = 0;
    while (len - i >= 64) {
        sha256_transform(st, msg + i);
        i += 64;
    }
    uint8_t pad[128];
    memset(pad, 0, sizeof(pad));
    size_t rem = len - i;
    if (rem) memcpy(pad, msg + i, rem);
    pad[rem] = 0x80;
    size_t pad_len = (rem + 1 + 8 <= 64) ? 64 : 128;
    uint64_t bits = (uint64_t)len * 8u;
    for (int k = 0; k < 8; k++) {
        pad[pad_len - 1 - k] = (uint8_t)(bits >> (k * 8));
    }
    sha256_transform(st, pad);
    if (pad_len == 128) sha256_transform(st, pad + 64);
    for (int w = 0; w < 8; w++) {
        out[w * 4 + 0] = (uint8_t)(st[w] >> 24);
        out[w * 4 + 1] = (uint8_t)(st[w] >> 16);
        out[w * 4 + 2] = (uint8_t)(st[w] >> 8);
        out[w * 4 + 3] = (uint8_t)(st[w]);
    }
}

static void hex_to_bytes(const char *hex, uint8_t *out, size_t n) {
    for (size_t i = 0; i < n; i++) {
        unsigned v = 0;
        sscanf(hex + i * 2, "%2x", &v);
        out[i] = (uint8_t)v;
    }
}

static void check_sha256(void) {
    struct { const char *msg; const char *want; } vecs[] = {
        { "", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855" },
        { "abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" },
        { "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq",
          "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1" },
        { "abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmnhijklmno"
          "ijklmnopjklmnopqklmnopqrlmnopqrsmnopqrstnopqrstu",
          "cf5b16a778af8380036ce59e7b0492370b249b11e8f07a51afac45037afee9d1" },
    };
    uint8_t got[32], want[32];
    for (size_t i = 0; i < sizeof(vecs) / sizeof(vecs[0]); i++) {
        sha256_hash((const uint8_t *)vecs[i].msg, strlen(vecs[i].msg), got);
        hex_to_bytes(vecs[i].want, want, 32);
        if (memcmp(got, want, 32) != 0) {
            fprintf(stderr, "SHA-256 vector %zu mismatch\n", i);
            exit(1);
        }
    }
    /* FIPS 180-4 1,000,000 x 'a' vector */
    uint8_t *big = malloc(1000000);
    if (!big) exit(2);
    memset(big, 'a', 1000000);
    sha256_hash(big, 1000000, got);
    free(big);
    hex_to_bytes("cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0", want, 32);
    if (memcmp(got, want, 32) != 0) {
        fprintf(stderr, "SHA-256 1M 'a' vector mismatch\n");
        exit(1);
    }
}

static void check_chacha20(void) {
    /* RFC 8439 Section 2.3.2 block test vector */
    uint8_t key[32];
    for (int i = 0; i < 32; i++) key[i] = (uint8_t)i;
    uint8_t nonce1[12] = { 0, 0, 0, 9, 0, 0, 0, 0x4a, 0, 0, 0, 0 };
    uint8_t blk[64], want_blk[64];
    chacha20_block(blk, key, 1, nonce1);
    hex_to_bytes(
        "10f1e7e4d13b5915500fdd1fa32071c4c7d1f4c733c068030422aa9ac3d46c4e"
        "d2826446079faa0914c2d705d98b02a2b5129cd1de164eb9cbd083e8a2503c4e",
        want_blk, 64);
    if (memcmp(blk, want_blk, 64) != 0) {
        fprintf(stderr, "ChaCha20 RFC 8439 s.2.3.2 block mismatch\n");
        exit(1);
    }

    /* RFC 8439 Section 2.4.2 encryption test vector */
    uint8_t nonce2[12] = { 0, 0, 0, 0, 0, 0, 0, 0x4a, 0, 0, 0, 0 };
    const char *pt =
        "Ladies and Gentlemen of the class of '99: "
        "If I could offer you only one tip for the future, sunscreen would be it.";
    size_t len = strlen(pt); /* 114 bytes */
    uint8_t ct[128], rt[128], want_ct[114];
    hex_to_bytes(
        "6e2e359a2568f98041ba0728dd0d6981e97e7aec1d4360c20a27afccfd9fae0b"
        "f91b65c5524733ab8f593dabcd62b3571639d624e65152ab8f530c359f0861d8"
        "07ca0dbf500d6a6156a38e088a22b65e52bc514d16ccf806818ce91ab7793736"
        "5af90bbf74a35be6b40b8eedf2785e42874d",
        want_ct, 114);
    chacha20_xor(ct, (const uint8_t *)pt, len, key, 1, nonce2);
    if (memcmp(ct, want_ct, len) != 0) {
        fprintf(stderr, "ChaCha20 RFC 8439 s.2.4.2 ciphertext mismatch\n");
        exit(1);
    }
    chacha20_xor(rt, ct, len, key, 1, nonce2);
    if (memcmp(rt, pt, len) != 0) {
        fprintf(stderr, "ChaCha20 round-trip mismatch\n");
        exit(1);
    }
}

static uint64_t xorshift64(uint64_t *st) {
    uint64_t x = *st;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    *st = x;
    return x;
}

static void *ref_memchr(const void *s, int c, size_t n) {
    const uint8_t *p = (const uint8_t *)s;
    uint8_t target = (uint8_t)c;
    for (size_t i = 0; i < n; i++) {
        if (p[i] == target) return (void *)(p + i);
    }
    return NULL;
}

static void ref_memcpy(void *dst, const void *src, size_t n) {
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    for (size_t i = 0; i < n; i++) d[i] = s[i];
}

/* Allocate 2 readable/writable pages followed by 1 PROT_NONE guard page. */
static uint8_t *alloc_guarded(size_t *guard_off) {
    long ps = sysconf(_SC_PAGESIZE);
    size_t page = (size_t)(ps > 0 ? ps : 4096);
    size_t rw_bytes = 2 * page; /* >= 8192 bytes */
    uint8_t *base = mmap(NULL, rw_bytes + page, PROT_READ | PROT_WRITE,
                         MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (base == MAP_FAILED) {
        perror("mmap");
        exit(2);
    }
    if (mprotect(base + rw_bytes, page, PROT_NONE) != 0) {
        perror("mprotect");
        exit(2);
    }
    *guard_off = rw_bytes;
    return base;
}

static void check_avx2_buffers(void) {
    size_t src_guard = 0, dst_guard = 0;
    uint8_t *src_map = alloc_guarded(&src_guard);
    uint8_t *dst_map = alloc_guarded(&dst_guard);
    uint8_t expected[4096];
    uint64_t rng = 0x20261229beefcafeULL;

    const int N_BUFFERS = 10000;
    for (int i = 0; i < N_BUFFERS; i++) {
        /* Guarantee every length 0..64, 4096, and every alignment 0..63 are hit,
         * plus uniform coverage across 0..4096. */
        size_t len;
        size_t align = (size_t)(i % 64);
        if (i < 512) {
            len = (size_t)(i % 128);
        } else if (i < 640) {
            len = 4096 - (size_t)(i - 512);
        } else {
            len = (size_t)(xorshift64(&rng) % 4097);
        }

        /* Place buffer ending right against the PROT_NONE guard page on odd
         * iterations, and at exact requested alignment (0..63) near the guard
         * page on even iterations (leaving < 64 bytes before PROT_NONE). */
        uint8_t *src;
        uint8_t *dst;
        if (i & 1) {
            /* Exact end == guard page boundary: reading even 1 byte past len faults! */
            src = src_map + src_guard - len;
            dst = dst_map + dst_guard - len;
        } else {
            /* Exact alignment mod 64, placed as close to guard page as alignment allows. */
            size_t max_start = src_guard - len;
            size_t s_off = max_start - ((max_start - align) & 63u);
            size_t d_align = (size_t)((i / 64 + i) % 64);
            size_t d_off = max_start - ((max_start - d_align) & 63u);
            src = src_map + s_off;
            dst = dst_map + d_off;
        }

        /* Fill src with seeded bytes; plant sentinel byte before dst to catch underwrite. */
        for (size_t k = 0; k < len; k++) {
            src[k] = (uint8_t)(xorshift64(&rng) & 0xFFu);
        }
        uint8_t pre_canary = 0xA5;
        if (dst > dst_map) dst[-1] = pre_canary;
        /* Pre-poison dst so stale bytes can't pass by accident. */
        memset(dst, 0x5A, len);

        /* 1. Verify memcpy_avx2 */
        ref_memcpy(expected, src, len);
        void *ret = memcpy_avx2(dst, src, len);
        if (ret != dst) {
            fprintf(stderr, "memcpy_avx2 iter %d returned wrong ptr\n", i);
            exit(1);
        }
        if (dst > dst_map && dst[-1] != pre_canary) {
            fprintf(stderr, "memcpy_avx2 iter %d clobbered byte before dst\n", i);
            exit(1);
        }
        if (len > 0 && memcmp(dst, expected, len) != 0) {
            fprintf(stderr, "memcpy_avx2 iter %d (len=%zu) data mismatch\n", i, len);
            exit(1);
        }

        /* 2. Verify memchr_avx2: test needle present (early, middle, last byte) & absent. */
        int needle_present = (len > 0) ? (int)src[xorshift64(&rng) % len] : 0x42;
        int needle_last = (len > 0) ? (int)src[len - 1] : 0x42;
        int needle_miss = 0xFE;
        /* Also test upper-bit garbage in int c parameter. */
        int needles[4] = {
            needle_present | 0x7700,
            needle_last,
            needle_miss,
            (int)(xorshift64(&rng) & 0xFFu),
        };
        for (int t = 0; t < 4; t++) {
            void *got = memchr_avx2(src, needles[t], len);
            void *want = ref_memchr(src, needles[t], len);
            if (got != want) {
                fprintf(stderr, "memchr_avx2 iter %d (len=%zu, c=0x%x): got=%p want=%p\n",
                        i, len, needles[t], got, want);
                exit(1);
            }
        }
    }

    long ps = sysconf(_SC_PAGESIZE);
    size_t page = (size_t)(ps > 0 ? ps : 4096);
    munmap(src_map, src_guard + page);
    munmap(dst_map, dst_guard + page);
}

int main(void) {
    check_sha256();
    check_chacha20();
    check_avx2_buffers();
    puts("Rung 4 pass: SHA-256 (5 FIPS 180-4 vectors), ChaCha20 (RFC 8439 s.2.3.2 & s.2.4.2), AVX2 memchr & memcpy (10,000 guarded buffers)");
    return 0;
}
