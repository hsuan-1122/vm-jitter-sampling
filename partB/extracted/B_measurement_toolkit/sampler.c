#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

/* Linux scheduling probe. All allocation/page touches precede measurement;
 * all CSV formatting, disk I/O and virtual-signal evaluation follow it. */
static int64_t now_ns(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) { perror("clock_gettime"); exit(1); }
    return (int64_t)t.tv_sec * 1000000000LL + t.tv_nsec;
}
int main(int argc, char **argv) {
    if (argc != 5) {
        fprintf(stderr, "Usage: sampler OUTPUT.csv RATE_HZ SECONDS TONE_HZ\n"); return 2;
    }
    char *end;
    double fs = strtod(argv[2], &end);
    if (*end || !isfinite(fs) || fs < 1 || fs > 1000000) return 2;
    double seconds = strtod(argv[3], &end);
    if (*end || !isfinite(seconds) || seconds <= 0 || seconds > 3600) return 2;
    double tone = strtod(argv[4], &end);
    if (*end || !isfinite(tone) || tone <= 0 || tone >= fs / 2) return 2;
    int64_t period = llround(1e9 / fs);
    size_t n = (size_t)floor(seconds * 1e9 / (double)period);
    if (n < 32 || n > 20000000) { fprintf(stderr, "Use 32..20000000 samples\n"); return 2; }
    FILE *out = fopen(argv[1], "wx");
    if (!out) { perror("output"); return 1; }
    volatile int64_t *actual = malloc(n * sizeof(*actual));
    if (!actual) { perror("malloc"); fclose(out); return 1; }
    for (size_t i = 0; i < n; ++i) actual[i] = 0;
    int64_t start = now_ns() + 100000000LL;
    for (size_t i = 0; i < n; ++i) {
        int64_t target = start + (int64_t)i * period;
        struct timespec deadline = {target / 1000000000LL, target % 1000000000LL};
        int rc;
        do { rc = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &deadline, NULL); }
        while (rc == EINTR);
        if (rc) { fprintf(stderr, "clock_nanosleep error %d\n", rc); free((void *)actual); fclose(out); return 1; }
        actual[i] = now_ns() - start;
    }
    fprintf(out, "sample_index,target_time_ns,actual_time_ns,read_end_time_ns,value\n");
    for (size_t i = 0; i < n; ++i) {
        int64_t t = actual[i];
        double v = sin(2.0 * 3.14159265358979323846 * tone * ((double)t / 1e9));
        fprintf(out, "%zu,%lld,%lld,%lld,%.17g\n", i,
                (long long)((int64_t)i * period), (long long)t, (long long)t, v);
    }
    free((void *)actual);
    if (fclose(out)) { perror("close output"); return 1; }
    return 0;
}
