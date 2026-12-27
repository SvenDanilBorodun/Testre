/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The ported guards of the firmware core; see guards.h. */
#include "guards.h"

#include "fbus.h"
#include "generated/bp_codes.h"

/* Mutants of appendix protocol §6.4 exist only in the host mutant tests (-DBP_MUTANT=<n> with
 * -DBP_HOST_BUILD); a firmware build that defines BP_MUTANT does not compile. */
#if defined(BP_MUTANT) && !defined(BP_HOST_BUILD)
#error "BP_MUTANT is for the host mutant tests only"
#endif
#if defined(BP_MUTANT)
#define BP_MUTANT_IS(n) (BP_MUTANT == (n))
#else
#define BP_MUTANT_IS(n) 0
#endif

/* Register 7 (Return_Delay): read and judged only once B9 enables it (guards.h). */
#define FP_RETURN_DELAY BP_FP_RETURN_DELAY_JUDGED
/* The whole Phase byte per model needs B9's recorded values; render.py refuses to render a
 * PHASE_EXPECTED this file does not implement. */
#if BP_FP_CHECK_PHASE_BYTE
#error "the per-model Phase byte check needs B9's record (appendix protocol §6.2, FX-C9)"
#endif

#if BP_MUTANT_IS(9)
#define FP_WINDOW_TOLERANCE 2 /* mutant 9: window tolerance 2 */
#else
#define FP_WINDOW_TOLERANCE BP_FP_WINDOW_TOLERANCE_TICKS
#endif

static const uint8_t k_ids[BP_ARM_N_SERVOS] = BP_ARM_SERVO_IDS_INIT;
static const int32_t k_window_lo[BP_ARM_N_SERVOS] = BP_ARM_WINDOW_LO_INIT;
static const int32_t k_window_hi[BP_ARM_N_SERVOS] = BP_ARM_WINDOW_HI_INIT;
static const int32_t k_max_torque[BP_ARM_N_SERVOS] = BP_FP_MAX_TORQUE_INIT;
static const int32_t k_models[BP_STS_N_ACCEPTED_MODELS] = BP_STS_ACCEPTED_MODELS_INIT;
static const uint8_t k_slot_reg[BP_FP_SLOTS] = BP_FP_SLOT_REG_INIT;

/* The reads of the driver's probe_bus try block, in its order. */
static const uint8_t k_driver_reads[] = {
    BP_FP_SLOT_MODE, BP_FP_SLOT_PHASE, BP_FP_SLOT_MIN_LIMIT, BP_FP_SLOT_MAX_LIMIT,
    BP_FP_SLOT_PRESENT, BP_FP_SLOT_FIRMWARE, BP_FP_SLOT_ANGULAR_RESOLUTION,
};

/* The extended EEPROM set of appendix protocol §6.2, in that list's order. */
typedef struct {
    uint8_t slot;
    uint16_t code;
} fp_extended_t;

static const fp_extended_t k_extended[] = {
    {BP_FP_SLOT_MAX_TORQUE, BP_PROBE_MAX_TORQUE},
    {BP_FP_SLOT_PROTECTION_CURRENT, BP_PROBE_PROTECTION_CURRENT},
    {BP_FP_SLOT_OVERLOAD_TORQUE, BP_PROBE_OVERLOAD_TORQUE},
#if FP_RETURN_DELAY
    {BP_FP_SLOT_RETURN_DELAY, BP_PROBE_RETURN_DELAY},
#endif
    {BP_FP_SLOT_RESPONSE_LEVEL, BP_PROBE_RESPONSE_LEVEL},
};

#define N_DRIVER_READS (sizeof k_driver_reads / sizeof k_driver_reads[0])
#define N_EXTENDED (sizeof k_extended / sizeof k_extended[0])

static int32_t extended_expected(uint8_t slot, size_t index)
{
    switch (slot) {
    case BP_FP_SLOT_MAX_TORQUE: return k_max_torque[index];
    case BP_FP_SLOT_PROTECTION_CURRENT: return BP_PROTECTION_CURRENT;
    case BP_FP_SLOT_OVERLOAD_TORQUE: return BP_OVERLOAD_TORQUE;
    case BP_FP_SLOT_RETURN_DELAY: return BP_RETURN_DELAY;
    default: return BP_RESPONSE_STATUS_LEVEL;
    }
}

static void verdict(bp_fp_verdict_t *out, uint8_t ok, uint8_t servo, uint16_t code, uint8_t reg, int32_t read,
                    int32_t expected)
{
    out->ok = ok;
    out->servo = servo;
    out->code = code;
    out->reg = reg;
    out->read = (uint16_t)read;
    out->expected = (uint16_t)expected;
}

static int32_t distance(int32_t a, int32_t b)
{
    return a > b ? a - b : b - a;
}

static int accepted_model(int32_t model)
{
    size_t k;
    for (k = 0; k < BP_STS_N_ACCEPTED_MODELS; k++)
        if (model == k_models[k]) return 1;
    return 0;
}

/* Ping and model of servo index (steps 2 and 3 for one servo); 1 when there is a finding. */
static int identity_finding(size_t i, const int32_t *v, bp_fp_verdict_t *out)
{
    if (v[BP_FP_SLOT_PING] != 1) {
        verdict(out, 0u, k_ids[i], BP_PROBE_MISSING, 0u, 0, 0);
        return 1;
    }
    if (!accepted_model(v[BP_FP_SLOT_MODEL])) { /* an unreadable model is a wrong model, as in the driver */
        verdict(out, 0u, k_ids[i], BP_PROBE_MODEL, k_slot_reg[BP_FP_SLOT_MODEL],
                v[BP_FP_SLOT_MODEL] < 0 ? 0 : v[BP_FP_SLOT_MODEL], 0);
        return 1;
    }
    return 0;
}

/* Step 4 for one servo: the driver's provisioning fingerprint and boot plausibility. */
static int driver_finding(size_t i, const int32_t *v, bp_fp_verdict_t *out)
{
    size_t k;
    int32_t present;
    uint8_t id = k_ids[i];
    for (k = 0; k < N_DRIVER_READS; k++) {
        if (v[k_driver_reads[k]] < 0) {
            verdict(out, 0u, id, BP_PROBE_READ_FAILED, k_slot_reg[k_driver_reads[k]], 0, 0);
            return 1;
        }
    }
    if (v[BP_FP_SLOT_MODE] != 0) {
        verdict(out, 0u, id, BP_PROBE_MODE, k_slot_reg[BP_FP_SLOT_MODE], v[BP_FP_SLOT_MODE], 0);
        return 1;
    }
    if ((v[BP_FP_SLOT_PHASE] & (1 << BP_PHASE_MULTITURN_BIT)) != 0) {
        verdict(out, 0u, id, BP_PROBE_PHASE, k_slot_reg[BP_FP_SLOT_PHASE], v[BP_FP_SLOT_PHASE],
                v[BP_FP_SLOT_PHASE] & ~(1 << BP_PHASE_MULTITURN_BIT));
        return 1;
    }
    if (distance(v[BP_FP_SLOT_MIN_LIMIT], k_window_lo[i]) > FP_WINDOW_TOLERANCE) {
        verdict(out, 0u, id, BP_PROBE_WINDOW, k_slot_reg[BP_FP_SLOT_MIN_LIMIT], v[BP_FP_SLOT_MIN_LIMIT],
                k_window_lo[i]);
        return 1;
    }
    if (distance(v[BP_FP_SLOT_MAX_LIMIT], k_window_hi[i]) > FP_WINDOW_TOLERANCE) {
        verdict(out, 0u, id, BP_PROBE_WINDOW, k_slot_reg[BP_FP_SLOT_MAX_LIMIT], v[BP_FP_SLOT_MAX_LIMIT],
                k_window_hi[i]);
        return 1;
    }
    present = bp_fbus_decode_sm((uint16_t)v[BP_FP_SLOT_PRESENT], BP_SIGN_BIT_POSITION);
    if (!bp_boot_band_ok((uint8_t)i, present, BP_BOOT_POSITION_TOLERANCE_TICKS)) {
        verdict(out, 0u, id, BP_PROBE_BAND, k_slot_reg[BP_FP_SLOT_PRESENT], v[BP_FP_SLOT_PRESENT], 0);
        return 1;
    }
    /* The register edge (a negative or over-range reading included): nothing is torqued at boot,
     * so no transition gate (the driver's boot half of the edge guard). */
    if (bp_edge_parked(present, BP_EDGE_REFUSE_MARGIN_TICKS)) {
        verdict(out, 0u, id, BP_PROBE_EDGE_AT_BOOT, k_slot_reg[BP_FP_SLOT_PRESENT], v[BP_FP_SLOT_PRESENT], 0);
        return 1;
    }
    return 0;
}

/* Step 5 for one servo: the extended EEPROM set, its reads first. */
static int extended_finding(size_t i, const int32_t *v, bp_fp_verdict_t *out)
{
    size_t k;
    for (k = 0; k < N_EXTENDED; k++) {
        if (v[k_extended[k].slot] < 0) {
            verdict(out, 0u, k_ids[i], BP_PROBE_READ_FAILED, k_slot_reg[k_extended[k].slot], 0, 0);
            return 1;
        }
    }
    for (k = 0; k < N_EXTENDED; k++) {
        int32_t want = extended_expected(k_extended[k].slot, i);
        if (v[k_extended[k].slot] != want) {
            verdict(out, 0u, k_ids[i], k_extended[k].code, k_slot_reg[k_extended[k].slot], v[k_extended[k].slot],
                    want);
            return 1;
        }
    }
    return 0;
}

void bp_fingerprint_check(const bp_probe_servo_t servos[BP_ARM_N_SERVOS], bp_fp_verdict_t *out)
{
    size_t i;
    int any_alive = 0;
    verdict(out, 1u, 0u, BP_PROBE_OK, 0u, 0, 0);

    /* 1–3: the bus as a whole (the driver pings all six, then reads every model). */
    for (i = 0; i < BP_ARM_N_SERVOS; i++)
        if (servos[i].v[BP_FP_SLOT_PING] == 1) any_alive = 1;
    if (!any_alive) {
        verdict(out, 0u, 0u, BP_PROBE_ALL_SILENT, 0u, 0, 0);
        return;
    }
    for (i = 0; i < BP_ARM_N_SERVOS; i++) {
        if (servos[i].v[BP_FP_SLOT_PING] != 1) {
            verdict(out, 0u, k_ids[i], BP_PROBE_MISSING, 0u, 0, 0);
            return;
        }
    }
    for (i = 0; i < BP_ARM_N_SERVOS; i++)
        if (identity_finding(i, servos[i].v, out)) return;
    /* 4: the provisioning fingerprint and the boot plausibility, servo by servo. */
    for (i = 0; i < BP_ARM_N_SERVOS; i++)
        if (driver_finding(i, servos[i].v, out)) return;
    /* 5: the extended EEPROM set, only where the driver's own probe would have accepted. */
    for (i = 0; i < BP_ARM_N_SERVOS; i++)
        if (extended_finding(i, servos[i].v, out)) return;
}

void bp_fingerprint_servo(uint8_t index, const bp_probe_servo_t *servo, bp_fp_verdict_t *out)
{
    if (index >= BP_ARM_N_SERVOS) { /* no such joint: nothing can be judged */
        verdict(out, 0u, 0u, BP_PROBE_MISSING, 0u, 0, 0);
        return;
    }
    verdict(out, 1u, k_ids[index], BP_PROBE_OK, 0u, 0, 0);
    if (identity_finding(index, servo->v, out) || driver_finding(index, servo->v, out) ||
        extended_finding(index, servo->v, out))
        return;
}

uint8_t bp_describe_status_bits(uint8_t status, uint8_t named[BP_STATUS_BITS_N], uint8_t *unnamed)
{
    static const uint8_t bits[BP_STATUS_BITS_N] = BP_STATUS_BITS_INIT;
    uint8_t n = 0u, known = 0u;
    size_t k;
    for (k = 0; k < BP_STATUS_BITS_N; k++) {
        known = (uint8_t)(known | bits[k]);
        if ((status & bits[k]) != 0u) named[n++] = bits[k];
    }
    for (k = n; k < BP_STATUS_BITS_N; k++) named[k] = 0u;
    *unnamed = (uint8_t)(status & (uint8_t)~known);
    return n;
}

/* ── the torque-on guards (B07), each line for line the driver's ─────────── */
#define TICK_MAX (BP_TICKS_PER_REV - 1)
#define ALL_JOINTS ((uint8_t)((1u << BP_ARM_N_SERVOS) - 1u))

/* max(lo, min(hi, value)): the driver's clamp, in its order. */
static int64_t clamp_into(int64_t value, int64_t lo, int64_t hi)
{
    int64_t upper = value < hi ? value : hi;
    return lo > upper ? lo : upper;
}

int bp_boot_band_ok(uint8_t joint, int32_t present, int32_t tolerance)
{
    int64_t lo, hi;
    if (joint >= BP_ARM_N_SERVOS) return 0; /* no such joint: not plausible */
    lo = (int64_t)k_window_lo[joint] - tolerance;
    hi = (int64_t)k_window_hi[joint] + tolerance;
#if BP_MUTANT_IS(10)
    return lo < present && present < hi; /* mutant 10: `<` for `<=` */
#else
    return lo <= present && present <= hi;
#endif
}

int bp_edge_parked(int32_t present, int32_t margin)
{
    int64_t low, high, nearer;
    if (margin <= 0) return 0; /* the driver's rollback: guard disabled */
#if BP_MUTANT_IS(13)
    if (present < 0 || present > TICK_MAX) return 0; /* mutant 13: the domain stops at the register */
#endif
    low = present;
    high = (int64_t)TICK_MAX - present;
    nearer = low < high ? low : high;
#if BP_MUTANT_IS(3)
    return nearer <= margin; /* mutant 3: `d <= m` */
#else
    return nearer < margin;
#endif
}

/* The transition gate: 1 when the edge rule judges this torque-on. */
static int edge_judged(uint8_t torque_mask, uint8_t bus_fault)
{
#if BP_MUTANT_IS(4)
    (void)torque_mask; /* mutant 4: the edge rule without the transition gate */
    (void)bus_fault;
    return 1;
#else
    int all_on = (torque_mask & ALL_JOINTS) == ALL_JOINTS;
    return !(all_on && bus_fault == 0u);
#endif
}

uint8_t bp_edge_refusal(const int32_t present[BP_ARM_N_SERVOS], uint8_t torque_mask, uint8_t bus_fault)
{
    uint8_t refused = 0u;
    size_t k;
    if (!edge_judged(torque_mask, bus_fault)) return 0u;
    for (k = 0; k < BP_ARM_N_SERVOS; k++)
        if (bp_edge_parked(present[k], BP_EDGE_REFUSE_MARGIN_TICKS)) refused = (uint8_t)(refused | (1u << k));
    return refused;
}

uint8_t bp_band_refusal(const int32_t present[BP_ARM_N_SERVOS])
{
    uint8_t outside = 0u;
    size_t k;
    for (k = 0; k < BP_ARM_N_SERVOS; k++)
        if (!bp_boot_band_ok((uint8_t)k, present[k], BP_BOOT_POSITION_TOLERANCE_TICKS)) outside = (uint8_t)(outside | (1u << k));
    return outside;
}

int bp_seed_effective_goal(uint8_t joint, int32_t present, int32_t *written, int32_t *effective)
{
    int32_t tick;
    if (joint >= BP_ARM_N_SERVOS) return 0;
#if BP_MUTANT_IS(12)
    tick = bp_cmd_clamp(present, BP_GOAL_EDGE_MARGIN_TICKS); /* mutant 12: the seed under the command clamp */
#else
    tick = (int32_t)clamp_into(present, 0, TICK_MAX);
#endif
    *written = tick;
    *effective = (int32_t)clamp_into(tick, k_window_lo[joint], k_window_hi[joint]);
    return 1;
}

int bp_wrong_way(int32_t goal, int32_t present, int32_t threshold)
{
    int64_t error, naive, wrapped;
    if (threshold <= 0) return 0; /* the driver's rollback: check disabled */
    error = (int64_t)goal - present;
    naive = error < 0 ? -error : error;
    wrapped = BP_TICKS_PER_REV - naive;
#if BP_MUTANT_IS(1)
    return naive >= threshold && wrapped < naive; /* mutant 1: `naive >= th` */
#elif BP_MUTANT_IS(2)
    return naive > threshold && wrapped <= naive; /* mutant 2: `wrapped <= naive` */
#else
    return naive > threshold && wrapped < naive;
#endif
}

int32_t bp_cmd_clamp(int32_t tick, int32_t margin)
{
    int64_t t = clamp_into(tick, 0, TICK_MAX); /* rad_to_tick's unconditional register clamp */
    if (margin <= 0) return (int32_t)t;         /* the driver's rollback: clamp disabled */
#if BP_MUTANT_IS(5)
    return (int32_t)clamp_into(t, margin, (int64_t)BP_TICKS_PER_REV - margin); /* mutant 5: 4096 − m */
#elif BP_MUTANT_IS(6)
    return (int32_t)clamp_into(t, (int64_t)margin - 1, (int64_t)TICK_MAX - margin); /* mutant 6: lower m − 1 */
#else
    return (int32_t)clamp_into(t, margin, (int64_t)TICK_MAX - margin);
#endif
}
