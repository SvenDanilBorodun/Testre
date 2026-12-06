/* VERIFY-B probe (2026-12-02, not product code): the integer motion arithmetic of spec B revision 6 —
 * the E0 target generator, the R4 window rule, the PATH_DECEL stop and the tracker C port (bp_track2.c,
 * copied verbatim from docs/plans/2026-12-02-smooth-motion/sim/c/) — hashed over deterministic streams,
 * run on the host and on the ESP32 under QEMU. A "naive" generator that uses `long` shows why the spec must
 * name int64_t: on Xtensa `long` is 32 bits and q*10^6 overflows above tick 2147. */
#include <stdint.h>
#include <stdio.h>
#include <limits.h>

typedef struct { int32_t Vq, Aq, Jq, Ac, Ae; int64_t Ac2, Ae2; } bp_law_t;
typedef struct { bp_law_t law, stop; int32_t lo, hi; } bp_joint_cfg_t;
typedef struct { int32_t nv, nlin; } bp_track_cfg_t;
typedef struct { int32_t p, v, a; } bp_track_joint_t;
void bp_law_init(bp_law_t *L, int32_t Vq, int32_t Aq, int32_t Jq, int32_t nv);
int32_t bp_track2_step(const bp_track_cfg_t *C, const bp_joint_cfg_t *J, bp_track_joint_t *s,
                       int32_t pt_q, int32_t vt_q, int law);

static uint32_t h;
static void mix(uint32_t v) { h ^= v; h *= 16777619u; }
static uint32_t rs = 12345u;
static uint32_t rnd(void) { rs = rs * 1664525u + 1013904223u; return rs >> 8; }

static int64_t div_rha64(int64_t a, int64_t b) { return a >= 0 ? (a + b / 2) / b : -((-a + b / 2) / b); }
static int32_t clampi(int32_t x, int32_t lo, int32_t hi) { return x < lo ? lo : (x > hi ? hi : x); }

/* E0: goal = div_rha(q*1e6 + v_ff*min(max(age,0), span), 1e6), clamped into W */
static int32_t gen_goal(int32_t q, int32_t vff, uint32_t span, int64_t age, int32_t lo, int32_t hi) {
    int64_t a = age < 0 ? 0 : age;
    if (span == 0) { a = 0; } else if (a > (int64_t)span) { a = span; }
    return clampi((int32_t)div_rha64((int64_t)q * 1000000 + (int64_t)vff * a, 1000000), lo, hi);
}
static int32_t gen_goal_naive_long(int32_t q, int32_t vff, uint32_t span, long age, int32_t lo, int32_t hi) {
    long a = age < 0 ? 0 : age;
    if (span == 0) { a = 0; } else if (a > (long)span) { a = span; }
    long num = (long)q * 1000000L + (long)vff * a;          /* the bug the spec must rule out */
    long g = num >= 0 ? (num + 500000L) / 1000000L : -((-num + 500000L) / 1000000L);
    return clampi((int32_t)g, lo, hi);
}
/* R4: q*1e6 + v_ff*S inside [lo*1e6, hi*1e6] */
static int r4_ok(int32_t q, int32_t vff, int64_t S, int32_t lo, int32_t hi) {
    int64_t x = (int64_t)q * 1000000 + (int64_t)vff * S;
    return x >= (int64_t)lo * 1000000 && x <= (int64_t)hi * 1000000;
}
/* PATH_DECEL (appendix protocol §5.4): T_stop_us, rate step, tau advance */
static void stop_run(int64_t vmax, uint32_t *cycles, int64_t *tau_out) {
    const int64_t A = 5000, DT = 10000, CAP = 2000000;
    if (vmax == 0) { *cycles = 0; *tau_out = 0; return; }
    int64_t ts = (vmax * 1000000 + A - 1) / A;
    ts = ts < DT ? DT : (ts > CAP ? CAP : ts);
    int32_t step = (int32_t)((65536 * DT + ts - 1) / ts);
    int32_t r = 65536; int64_t tau = 0; uint32_t c = 0;
    while (r > 0) { int32_t rn = r - step; if (rn < 0) rn = 0; tau += (DT * (int64_t)(r + rn)) >> 17; r = rn; c++; }
    *cycles = c; *tau_out = tau;
}

#ifdef ESP_PLATFORM
void app_main(void)
#else
int main(void)
#endif
{
    static const int32_t LO[6] = {1024, 2048, 2048, 796, 1024, 2048};
    static const int32_t HI[6] = {3072, 3967, 3967, 3300, 3072, 3072};
    uint32_t h_gen, h_naive, h_r4, h_stop, h_track; uint32_t naive_diff = 0;
    h = 2166136261u;
    for (int i = 0; i < 200000; i++) {
        int j = i % 6;
        int32_t q = LO[j] + (int32_t)(rnd() % (uint32_t)(HI[j] - LO[j] + 1));
        int32_t vff = (int32_t)(rnd() % 5681) - 2840;
        uint32_t span = (rnd() & 1) ? 0 : 5000 + rnd() % 95001;
        int64_t age = (int64_t)(rnd() % 160000) - 2000;
        int32_t g = gen_goal(q, vff, span, age, LO[j], HI[j]);
        int32_t gn = gen_goal_naive_long(q, vff, span, (long)age, LO[j], HI[j]);
        if (g != gn) naive_diff++;
        mix((uint32_t)g);
    }
    h_gen = h; rs = 12345u; h = 2166136261u;
    for (int i = 0; i < 200000; i++) {
        int j = i % 6;
        int32_t q = LO[j] + (int32_t)(rnd() % (uint32_t)(HI[j] - LO[j] + 1));
        int32_t vff = (int32_t)(rnd() % 5681) - 2840;
        uint32_t span = (rnd() & 1) ? 0 : 5000 + rnd() % 95001;
        int64_t age = (int64_t)(rnd() % 160000) - 2000;
        mix((uint32_t)gen_goal_naive_long(q, vff, span, (long)age, LO[j], HI[j]));
    }
    h_naive = h; rs = 777u; h = 2166136261u;
    for (int i = 0; i < 200000; i++) {
        int j = i % 6;
        int32_t q = (int32_t)(rnd() % 4096);
        int32_t vff = (int32_t)(rnd() % 65535) - 32767;
        int64_t S = (rnd() & 1) ? 30000 : 15000 + rnd() % 100001;
        mix((uint32_t)r4_ok(q, vff, S, LO[j], HI[j]));
    }
    h_r4 = h; h = 2166136261u;
    for (int64_t v = 0; v <= 2840; v++) { uint32_t c; int64_t t; stop_run(v, &c, &t); mix(c); mix((uint32_t)t); }
    { static const int64_t VS[] = {5000, 20000, 204800}; for (unsigned k = 0; k < 3; k++) {
        uint32_t c; int64_t t; stop_run(VS[k], &c, &t); mix(c); mix((uint32_t)t); } }
    h_stop = h; h = 2166136261u; rs = 4242u;
    {   /* the tracker: per-joint limits in Q8 per cycle^k from the MD8 table, W bands, random TRACK/BRAKE streams */
        const double TPR = 4096.0 / 6.283185307179586, DT = 0.01;
        static const double V[6] = {2.60, 3.47, 2.57, 1.70, 1.58, 4.36}, A[6] = {12.9, 36.4, 20.3, 24.2, 28.5, 23.0},
                            J[6] = {527, 1216, 677, 1073, 1576, 920};
        bp_track_cfg_t C = {2, 8}; bp_joint_cfg_t JC[6]; bp_track_joint_t S[6];
        for (int j = 0; j < 6; j++) {
            int32_t Vq = (int32_t)(V[j] * TPR * DT * 256 + 0.999), Aq = (int32_t)(A[j] * TPR * DT * DT * 256 + 0.999),
                    Jq = (int32_t)(J[j] * TPR * DT * DT * DT * 256 + 0.999);
            if (Vq > (int32_t)(2840 * DT * 256)) Vq = (int32_t)(2840 * DT * 256);
            bp_law_init(&JC[j].law, Vq, Aq, Jq, 2);
            bp_law_init(&JC[j].stop, Vq, (int32_t)(39.0 * TPR * DT * DT * 256 + 0.999), (int32_t)(3068 * TPR * DT * DT * DT * 256 + 0.999), 2);
            JC[j].lo = LO[j] * 256; JC[j].hi = HI[j] * 256;
            S[j].p = ((LO[j] + HI[j]) / 2) * 256; S[j].v = 0; S[j].a = 0;
        }
        for (int k = 0; k < 60000; k++) for (int j = 0; j < 6; j++) {
            int32_t tgt = (LO[j] + (int32_t)(rnd() % (uint32_t)(HI[j] - LO[j] + 1))) * 256;
            int32_t vt = (int32_t)(rnd() % 1455) - 727;
            int law = (rnd() % 10) == 0;
            if ((rnd() % 4) != 0) tgt = S[j].p + ((int32_t)(rnd() % 2001) - 1000);
            tgt = clampi(tgt, JC[j].lo, JC[j].hi);
            mix((uint32_t)bp_track2_step(&C, &JC[j], &S[j], tgt, vt, law));
        }
    }
    h_track = h;
    printf("VERIFYB gen=%08lx naive_long=%08lx naive_differs=%lu r4=%08lx stop=%08lx track=%08lx char_min=%d sizeof_long=%u\n",
           (unsigned long)h_gen, (unsigned long)h_naive, (unsigned long)naive_diff, (unsigned long)h_r4,
           (unsigned long)h_stop, (unsigned long)h_track, (int)CHAR_MIN, (unsigned)sizeof(long));
#ifndef ESP_PLATFORM
    return 0;
#endif
}
