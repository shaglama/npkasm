/* Link with relocations.asm. The two threads must see separate TLS blocks. */
#include <pthread.h>

int external_value = 0x11223344;
_Thread_local int external_tls = 11;
extern _Thread_local int internal_tls, zero_tls;
extern int shared_word;
extern int check_addresses(void);
extern int check_tls(int, int, int);

int external_func(void) { return shared_word; }
int hook(void) { return 7; }

static void *worker(void *unused) {
    (void)unused;
    if (check_tls(11, 13, 0)) return &external_value;
    external_tls = 41;
    internal_tls = 43;
    zero_tls = 47;
    return check_tls(41, 43, 47) ? &external_value : 0;
}

int main(void) {
    if (check_addresses()) return 1;
    if (check_tls(11, 13, 0)) return 2;
    external_tls = 23;
    internal_tls = 29;
    zero_tls = 31;
    pthread_t thread;
    void *result;
    if (pthread_create(&thread, 0, worker, 0)) return 3;
    if (pthread_join(thread, &result) || result) return 4;
    if (check_tls(23, 29, 31)) return 5;
    return 0;
}
