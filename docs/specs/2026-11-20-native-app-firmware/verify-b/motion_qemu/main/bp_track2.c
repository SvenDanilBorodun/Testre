/* Revision 2 of the board tracker, integer only: the C port of sim/tracker2.py::TrackerI2.
 * Per-joint limits, the TRACK and BRAKE laws (BRAKE: target = own position every cycle, v_t = 0, stop limits),
 * the clamp band as a hard state bound and as a braking constraint (edge_speed: a full acceleration reversal), a 32-bit integer square root (the render-time
 * check `isqrt32_ok` in tracker2.py guarantees the radicand < 2^31 for the limits it accepts).
 * Build (host): cc -O2 -std=c11 -shared -fPIC -o libbptrack2.so bp_track2.c
 */
#include <stdint.h>

typedef struct { int32_t Vq, Aq, Jq, Ac, Ae; int64_t Ac2, Ae2; } bp_law_t;
typedef struct { bp_law_t law, stop; int32_t lo, hi; } bp_joint_cfg_t;
typedef struct { int32_t nv, nlin; } bp_track_cfg_t;
typedef struct { int32_t p, v, a; } bp_track_joint_t;

static inline int32_t clamp32(int32_t x, int32_t lo, int32_t hi) { return x < lo ? lo : (x > hi ? hi : x); }
static inline int32_t div_rha32(int32_t a, int32_t b) { return a >= 0 ? (a + b / 2) / b : -((-a + b / 2) / b); }

/* floor(sqrt(n)), n < 2^31 guaranteed by the render-time check: 16 iterations of 32-bit work */
static uint32_t isqrt32(uint32_t n) {
    uint32_t x = 0, bit = (uint32_t)1 << 30;
    while (bit > n) bit >>= 2;
    while (bit) {
        if (n >= x + bit) { n -= x + bit; x = (x >> 1) + bit; }
        else x >>= 1;
        bit >>= 2;
    }
    return x;
}

static inline int32_t brake_speed(const bp_law_t *L, int32_t d) {   /* d >= 0, Q8 ticks */
    return (int32_t)isqrt32((uint32_t)(L->Ac2 + 2 * (int64_t)d * L->Aq)) - L->Ac;
}

/* the band-edge constraint: the reaction of a full acceleration reversal (Ae = A^2/J + A*nv) */
static inline int32_t edge_speed(const bp_law_t *L, int32_t d) {
    return (int32_t)isqrt32((uint32_t)(L->Ae2 + 2 * (int64_t)d * L->Aq)) - L->Ae;
}

void bp_law_init(bp_law_t *L, int32_t Vq, int32_t Aq, int32_t Jq, int32_t nv) {
    L->Vq = Vq; L->Aq = Aq; L->Jq = Jq;
    L->Ac = (int32_t)(((int64_t)Aq * Aq) / (2 * (int64_t)Jq) + (int64_t)Aq * nv);
    L->Ac2 = (int64_t)L->Ac * L->Ac;
    L->Ae = (int32_t)(((int64_t)Aq * Aq) / (int64_t)Jq + (int64_t)Aq * nv);
    L->Ae2 = (int64_t)L->Ae * L->Ae;
}

/* law: 0 = TRACK, 1 = BRAKE. Returns the Goal_Position (ticks) written this cycle. */
int32_t bp_track2_step(const bp_track_cfg_t *C, const bp_joint_cfg_t *J, bp_track_joint_t *s,
                       int32_t pt_q, int32_t vt_q, int law) {
    int32_t p = s->p + s->v;
    if (p < J->lo || p > J->hi) {
        p = clamp32(p, J->lo, J->hi);
        if ((p == J->hi && s->v > 0) || (p == J->lo && s->v < 0)) { s->v = 0; s->a = 0; }
    }
    s->p = p;
    int32_t goal = div_rha32(p, 256);
    const bp_law_t *L;
    int32_t v_des;
    if (law == 1) {
        L = &J->stop;
        v_des = 0;
    } else {
        L = &J->law;
        int32_t e = pt_q - p;
        int32_t d = e >= 0 ? e : -e;
        int32_t wb = brake_speed(L, d);
        int32_t wl = d / C->nlin;
        int32_t w = wb < wl ? wb : wl;
        int64_t vd = (int64_t)vt_q + (e >= 0 ? w : -w);
        v_des = (int32_t)(vd < -L->Vq ? -L->Vq : (vd > L->Vq ? L->Vq : vd));
        v_des = clamp32(v_des, -edge_speed(L, p - J->lo), edge_speed(L, J->hi - p));
    }
    int32_t a_des = clamp32(div_rha32(v_des - s->v, C->nv), -L->Aq, L->Aq);
    int32_t a = clamp32(a_des, s->a - L->Jq, s->a + L->Jq);
    s->v = clamp32(s->v + a, -L->Vq, L->Vq);
    s->a = a;
    return goal;
}

void bp_track2_run(const bp_track_cfg_t *C, const bp_joint_cfg_t *J, bp_track_joint_t *s, int n_joints,
                   int n_cycles, const int32_t *pt_q, const int32_t *vt_q, const int32_t *law, int32_t *goals) {
    for (int k = 0; k < n_cycles; k++)
        for (int j = 0; j < n_joints; j++)
            goals[k * n_joints + j] = bp_track2_step(C, &J[j], &s[j], pt_q[k * n_joints + j],
                                                     vt_q[k * n_joints + j], law[k * n_joints + j]);
}
