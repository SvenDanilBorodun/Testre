/* The proposed firmware motion shaper (tracker), integer arithmetic only: the C port of sim/tracker.py::TrackerI.
 * No float, no division by a variable other than the fixed n_v / n_lin / Q; one integer square root per joint.
 * State and targets in Q8 ticks (int32 fits: 4096*256 = 2^20), velocities Q8 ticks/cycle, accel Q8 ticks/cycle^2.
 * Build (host): cc -O2 -std=c11 -shared -fPIC -o libbptrack.so bp_track.c
 */
#include <stdint.h>

typedef struct {
    int32_t Vq, Aq, Jq, nv, nlin;   /* limits (Q8, per cycle) and the two time constants in cycles */
    int64_t Ac, Ac2;                /* A*c = A^2/(2J) + A*n_v (Q8 ticks/cycle) and its square */
} bp_track_lim_t;

typedef struct { int32_t p, v, a; } bp_track_joint_t;

static inline int32_t clamp32(int32_t x, int32_t lo, int32_t hi) { return x < lo ? lo : (x > hi ? hi : x); }

/* a / b rounded half away from zero, b > 0 (the executor's div_round_half_away) */
static inline int32_t div_rha32(int32_t a, int32_t b) { return a >= 0 ? (a + b / 2) / b : -((-a + b / 2) / b); }

/* floor(sqrt(n)) for n >= 0, bit by bit (at most 32 iterations for n < 2^64) */
static uint32_t isqrt64(uint64_t n) {
    uint64_t x = 0, bit = (uint64_t)1 << 62;
    while (bit > n) bit >>= 2;
    while (bit) {
        if (n >= x + bit) { n -= x + bit; x = (x >> 1) + bit; }
        else x >>= 1;
        bit >>= 2;
    }
    return (uint32_t)x;
}

void bp_track_init(bp_track_lim_t *L, int32_t Vq, int32_t Aq, int32_t Jq, int32_t nv, int32_t nlin) {
    L->Vq = Vq; L->Aq = Aq; L->Jq = Jq; L->nv = nv; L->nlin = nlin;
    L->Ac = ((int64_t)Aq * Aq) / (2 * (int64_t)Jq) + (int64_t)Aq * nv;
    L->Ac2 = L->Ac * L->Ac;
}

/* One cycle for one joint: returns the Goal_Position (ticks) to write this cycle. */
int32_t bp_track_step(const bp_track_lim_t *L, bp_track_joint_t *s, int32_t pt_q, int32_t vt_q) {
    s->p += s->v;
    int32_t goal = div_rha32(s->p, 256);
    int32_t e = pt_q - s->p;
    int64_t d = e >= 0 ? e : -(int64_t)e;
    int64_t wb = (int64_t)isqrt64((uint64_t)(L->Ac2 + 2 * d * L->Aq)) - L->Ac;
    int64_t wl = d / L->nlin;
    int64_t w = wb < wl ? wb : wl;
    int64_t vd = (int64_t)vt_q + (e >= 0 ? w : -w);
    int32_t v_des = (int32_t)(vd < -L->Vq ? -L->Vq : (vd > L->Vq ? L->Vq : vd));
    int32_t a_des = clamp32(div_rha32(v_des - s->v, L->nv), -L->Aq, L->Aq);
    int32_t a = clamp32(a_des, s->a - L->Jq, s->a + L->Jq);
    s->v = clamp32(s->v + a, -L->Vq, L->Vq);
    s->a = a;
    return goal;
}

/* Batch entry for the host test: n_cycles x n_joints targets in, goals out. */
void bp_track_run(const bp_track_lim_t *L, bp_track_joint_t *s, int n_joints, int n_cycles,
                  const int32_t *pt_q, const int32_t *vt_q, int32_t *goals) {
    for (int k = 0; k < n_cycles; k++)
        for (int j = 0; j < n_joints; j++)
            goals[k * n_joints + j] = bp_track_step(L, &s[j], pt_q[k * n_joints + j], vt_q[k * n_joints + j]);
}
