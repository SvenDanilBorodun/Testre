/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The gravity model of the collision stop (spec B, B16; appendix protocol §7.4): the float32 port of the V1
 * driver geometry's limp_gravity_torques, from its own chain and link masses (bp_arm_spec.h, rendered from
 * arm_spec.py, which reads them from the driver's source). Pure, no state, no allocation; float32 throughout
 * (the ESP32 has a single-precision FPU). Held to the driver within 1·10⁻⁴ N·m over the whole joint range
 * (test_native_collision.py::GravityModel).
 */
#ifndef BP_GRAVITY_H
#define BP_GRAVITY_H

#include "generated/bp_arm_spec.h"

#define BP_GRAVITY_N BP_COLLISION_JOINTS
/* The joints with a gravity torque (bit j = joint j + 1: joints 2–4), each read from every joint's angle. */
#define BP_GRAVITY_JOINT_MASK 0x0Eu

/* tau[j] (N·m, positive toward a larger joint value) of joints 1–5 at the joint angles q (rad, joint frame):
 * gravity's torque on joints 2–4 of the arm held at q (the torque its servos hold against), tau[0] = tau[4] = 0
 * (joint 1 turns about the vertical, the driver does not model joint 5). */
void bp_gravity_tau(const float q[BP_GRAVITY_N], float tau[BP_GRAVITY_N]);

#endif /* BP_GRAVITY_H */
