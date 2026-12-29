#include <stdint.h>
#include <stdio.h>

extern int64_t dwarf_entry(int64_t x);

int main(void) {
    // (((5 * 2 + 1) + 3 + 4) + 10 + 20) + 100 + 200 = 348
    int64_t r = dwarf_entry(5);
    if (r != 348) {
        fprintf(stderr, "got %lld, want 348\n", (long long)r);
        return 1;
    }
    return 0;
}
