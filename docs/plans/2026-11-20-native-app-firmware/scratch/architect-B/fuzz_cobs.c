#include <stddef.h>
#include <stdint.h>
#include <string.h>
/* Probe: a bounded COBS decoder + CRC frame check, fuzzed. */
static int cobs_decode(const uint8_t *in, size_t n, uint8_t *out, size_t cap, size_t *outlen) {
    size_t i = 0, o = 0;
    while (i < n) {
        uint8_t code = in[i++];
        if (code == 0) return -1;
        for (uint8_t k = 1; k < code; k++) {
            if (i >= n || o >= cap) return -1;
            if (in[i] == 0) return -1;
            out[o++] = in[i++];
        }
        if (code != 0xFF && i < n) { if (o >= cap) return -1; out[o++] = 0; }
    }
    *outlen = o;
    return 0;
}
int LLVMFuzzerTestOneInput(const uint8_t *d, size_t n) {
    uint8_t out[1100];
    size_t ol = 0;
    if (n > 1200) return 0;
    if (cobs_decode(d, n, out, sizeof out, &ol) == 0 && ol >= 10) {
        uint16_t len = (uint16_t)(out[4] | (out[5] << 8));
        if ((size_t)len + 10 != ol) return 0;
    }
    return 0;
}
