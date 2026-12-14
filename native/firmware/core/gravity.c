/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The gravity model; see gravity.h. The driver's link_frames and limp_gravity_torques step by step: each
 * joint's origin and rotation accumulated along the chain (fixed rotation, then the joint's own about its
 * axis), then τ_j = −g Σ_{frames f ≥ j} m_f (u_j × (c_f − o_j))_z with u_j the joint's torque axis. The driver
 * turns every frame by π about z into its world frame; that negates x and y of both vectors of the cross
 * product, so its z component, all this reads, is the same number, and the turn is left out here. */
#include "gravity.h"

#include <math.h>
#include <stdint.h>

/* Mutants exist only in the host mutant tests (-DBP_MUTANT=<n> with -DBP_HOST_BUILD); a firmware build that
 * defines BP_MUTANT does not compile. Here 174 and 175 (test_native_collision.py::Mutants). */
#if defined(BP_MUTANT) && !defined(BP_HOST_BUILD)
#error "BP_MUTANT is for the host mutant tests only"
#endif
#if defined(BP_MUTANT)
#define BP_MUTANT_IS(n) (BP_MUTANT == (n))
#else
#define BP_MUTANT_IS(n) 0
#endif

#define N BP_GRAVITY_N

static const float k_xyz[N][3] = BP_GRAVITY_JOINT_XYZ_INIT;
static const float k_fixed[N][3][3] = BP_GRAVITY_FIXED_ROT_INIT;
static const float k_axis[N][3] = BP_GRAVITY_JOINT_AXES_INIT;
static const float k_torque_axis[3] = BP_GRAVITY_TORQUE_AXIS_INIT;
static const uint8_t k_mass_frame[N] = BP_GRAVITY_MASS_FRAME_INIT;
static const float k_mass_kg[N] = BP_GRAVITY_MASS_KG_INIT;
static const float k_mass_com[N][3] = BP_GRAVITY_MASS_COM_INIT;

static void mat_mul(const float a[3][3], const float b[3][3], float out[3][3])
{
    int i, j;
    for (i = 0; i < 3; i++)
        for (j = 0; j < 3; j++) out[i][j] = a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j];
}

static void apply(const float r[3][3], const float v[3], float out[3])
{
    int i;
    for (i = 0; i < 3; i++) out[i] = r[i][0] * v[0] + r[i][1] * v[1] + r[i][2] * v[2];
}

/* The rotation by th about a unit axis (the driver's _axis_rot; the axis is normalised by the render). */
static void axis_rot(const float axis[3], float th, float out[3][3])
{
    const float ax = axis[0], ay = axis[1], az = axis[2];
    const float c = cosf(th), s = sinf(th), t = 1.0f - c;
    out[0][0] = t * ax * ax + c;
    out[0][1] = t * ax * ay - s * az;
    out[0][2] = t * ax * az + s * ay;
    out[1][0] = t * ax * ay + s * az;
    out[1][1] = t * ay * ay + c;
    out[1][2] = t * ay * az - s * ax;
    out[2][0] = t * ax * az - s * ay;
    out[2][1] = t * ay * az + s * ax;
    out[2][2] = t * az * az + c;
}

void bp_gravity_tau(const float q[N], float tau[N])
{
    float rot[N + 1][3][3], pos[N + 1][3];
    int i, j, m;
    for (i = 0; i < 3; i++) {
        for (j = 0; j < 3; j++) rot[0][i][j] = i == j ? 1.0f : 0.0f;
        pos[0][i] = 0.0f;
    }
    for (i = 0; i < N; i++) {
        float step[3], fixed[3][3], turn[3][3];
        apply(rot[i], k_xyz[i], step);
        for (j = 0; j < 3; j++) pos[i + 1][j] = pos[i][j] + step[j];
        mat_mul(rot[i], k_fixed[i], fixed);
        axis_rot(k_axis[i], q[i], turn);
        mat_mul(fixed, turn, rot[i + 1]);
    }
    for (j = 0; j < N; j++) tau[j] = 0.0f;
    for (j = 2; j <= 4; j++) { /* the driver's joints 2–4 (BP_GRAVITY_JOINT_MASK) */
        float u[3], t = 0.0f;
        apply(rot[j], k_torque_axis, u);
        for (m = 0; m < N; m++) {
            const int f = k_mass_frame[m];
            float c[3], w0, w1;
#if BP_MUTANT_IS(174)
            if (f <= j) continue;
#else
            if (f < j) continue;
#endif
            apply(rot[f], k_mass_com[m], c);
            w0 = c[0] + pos[f][0] - pos[j][0];
            w1 = c[1] + pos[f][1] - pos[j][1];
#if BP_MUTANT_IS(175)
            t -= BP_GRAVITY_M_S2 * k_mass_kg[m] * (u[1] * w0 - u[0] * w1);
#else
            t -= BP_GRAVITY_M_S2 * k_mass_kg[m] * (u[0] * w1 - u[1] * w0);
#endif
        }
        tau[j - 1] = t;
    }
}
