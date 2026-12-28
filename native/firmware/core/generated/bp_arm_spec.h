/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 *
 * GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/arm_spec.py;
 * change the arm spec and run render.py (render.py --check fails on any drift).
 */
#ifndef BP_ARM_SPEC_H
#define BP_ARM_SPEC_H

/* The arm spec of native/protocol/arm_spec.py: the V1 follower and its leader, as the
 * firmware's integer constants (spec B, B07a). Arrays are initialisers (..._INIT) in joint order. */

#define BP_ARM_PROFILE "v1_studio"
#define BP_ARM_SPEC_HASH_INIT {0x36u, 0x9fu, 0xc4u, 0x3au, 0x55u, 0xc6u, 0x0au, 0x71u} /* every constant of this arm spec (D6): sent in ARM_SPEC after every HELLO_ACK */
#define BP_ARM_N_SERVOS 6
#define BP_ARM_SERVO_IDS_INIT {1, 2, 3, 4, 5, 6}
#define BP_ARM_JOINT_SIGNS_INIT {1, 1, 1, 1, 1, 1}
#define BP_ARM_WINDOW_LO_INIT {1024, 2048, 2048, 796, 1024, 2048} /* Min_Position_Limit, the provisioning fingerprint */
#define BP_ARM_WINDOW_HI_INIT {3072, 4095, 4095, 3300, 3072, 3072} /* Max_Position_Limit */
#define BP_TICKS_PER_REV 4096
#define BP_CENTER_TICK 2048
#define BP_LOOP_HZ 100 /* the driver runs 50 Hz (D-B5) */

/* the goal write and the guard constants (the driver's defaults, compiled in: D-B10) */
#define BP_WRITE_ACCELERATION 50
#define BP_GOAL_SPEED_CAP_STEPS 2840
#define BP_SEED_SPEED_STEPS 200
#define BP_BOOT_POSITION_TOLERANCE_TICKS 400
#define BP_EDGE_REFUSE_MARGIN_TICKS 40
#define BP_TORQUE_ABORT_ERROR_TICKS 2048
#define BP_GOAL_EDGE_MARGIN_TICKS 128
#define BP_GOAL_EDGE_MARGIN_MAX_TICKS 130
#define BP_POST_ENERGISE_READ_ATTEMPTS 2
#define BP_BOOT_TORQUE_ON_ATTEMPTS 3
#define BP_READ_FAIL_STOP_US 1000000
#define BP_BOOT_TORQUE_ON_RETRY_US 1000000

/* servo models: every identity check accepts the set */
#define BP_STS3215_MODEL_NUMBER 777
#define BP_STS3250_MODEL_NUMBER 2825
#define BP_STS_N_ACCEPTED_MODELS 2
#define BP_STS_ACCEPTED_MODELS_INIT {777, 2825}

/* the safety EEPROM of a provisioned follower (the provisioning tool's values) */
#define BP_ARM_MAX_TORQUE 800
#define BP_GRIPPER_MAX_TORQUE 150
#define BP_PROTECTION_CURRENT 310
#define BP_OVERLOAD_TORQUE 80
#define BP_RETURN_DELAY 0
#define BP_RESPONSE_STATUS_LEVEL 1
#define BP_ANGULAR_RESOLUTION_SINGLE_TURN 1
#define BP_FP_MAX_TORQUE_INIT {800, 800, 800, 800, 800, 150} /* Max_Torque_Limit per joint */

/* the leader (structurally limp, owner Q-B2) */
#define BP_LEADER_N_SERVOS 6
#define BP_LEADER_SERVO_IDS_INIT {11, 12, 13, 14, 15, 16}
#define BP_LEADER_N_ACCEPTED_MODELS 1
#define BP_LEADER_ACCEPTED_MODELS_INIT {777}
#define BP_LEADER_WINDOW_LO_INIT {1024, 2048, 2048, 796, 1024, 2048}
#define BP_LEADER_WINDOW_HI_INIT {3072, 4095, 4095, 3300, 3072, 3072}
#define BP_LEADER_MAX_TORQUE 0

/* the STS register map (address and size in bytes; little-endian words) */
#define BP_REG_FIRMWARE_MAJOR 0
#define BP_REG_FIRMWARE_MAJOR_SIZE 2
#define BP_REG_MODEL_NUMBER 3
#define BP_REG_MODEL_NUMBER_SIZE 2
#define BP_REG_ID 5
#define BP_REG_ID_SIZE 1
#define BP_REG_BAUD_RATE 6
#define BP_REG_BAUD_RATE_SIZE 1
#define BP_REG_RETURN_DELAY 7
#define BP_REG_RETURN_DELAY_SIZE 1
#define BP_REG_RESPONSE_STATUS_LEVEL 8
#define BP_REG_RESPONSE_STATUS_LEVEL_SIZE 1
#define BP_REG_MIN_POSITION_LIMIT 9
#define BP_REG_MIN_POSITION_LIMIT_SIZE 2
#define BP_REG_MAX_POSITION_LIMIT 11
#define BP_REG_MAX_POSITION_LIMIT_SIZE 2
#define BP_REG_MAX_TORQUE_LIMIT 16
#define BP_REG_MAX_TORQUE_LIMIT_SIZE 2
#define BP_REG_PHASE 18
#define BP_REG_PHASE_SIZE 1
#define BP_REG_PROTECTION_CURRENT 28
#define BP_REG_PROTECTION_CURRENT_SIZE 2
#define BP_REG_ANGULAR_RESOLUTION 30
#define BP_REG_ANGULAR_RESOLUTION_SIZE 1
#define BP_REG_HOMING_OFFSET 31
#define BP_REG_HOMING_OFFSET_SIZE 2
#define BP_REG_OPERATING_MODE 33
#define BP_REG_OPERATING_MODE_SIZE 1
#define BP_REG_OVERLOAD_TORQUE 36
#define BP_REG_OVERLOAD_TORQUE_SIZE 1
#define BP_REG_TORQUE_ENABLE 40
#define BP_REG_TORQUE_ENABLE_SIZE 1
#define BP_REG_ACCELERATION 41
#define BP_REG_ACCELERATION_SIZE 1
#define BP_REG_GOAL_POSITION 42
#define BP_REG_GOAL_POSITION_SIZE 2
#define BP_REG_GOAL_TIME 44
#define BP_REG_GOAL_TIME_SIZE 2
#define BP_REG_GOAL_SPEED 46
#define BP_REG_GOAL_SPEED_SIZE 2
#define BP_REG_TORQUE_LIMIT 48
#define BP_REG_TORQUE_LIMIT_SIZE 2
#define BP_REG_LOCK 55
#define BP_REG_LOCK_SIZE 1
#define BP_REG_PRESENT_POSITION 56
#define BP_REG_PRESENT_POSITION_SIZE 2
#define BP_REG_PRESENT_SPEED 58
#define BP_REG_PRESENT_SPEED_SIZE 2
#define BP_REG_PRESENT_LOAD 60
#define BP_REG_PRESENT_LOAD_SIZE 2
#define BP_REG_PRESENT_VOLTAGE 62
#define BP_REG_PRESENT_VOLTAGE_SIZE 1
#define BP_REG_PRESENT_TEMPERATURE 63
#define BP_REG_PRESENT_TEMPERATURE_SIZE 1
#define BP_REG_STATUS 65
#define BP_REG_STATUS_SIZE 1
#define BP_REG_PRESENT_CURRENT 69
#define BP_REG_PRESENT_CURRENT_SIZE 2
#define BP_SIGN_BIT_POSITION 15
#define BP_SIGN_BIT_HOMING_OFFSET 11
#define BP_SIGN_BIT_LOAD 10
#define BP_CURRENT_UNREAD (-32768)

/* register 40 (Torque_Enable) takes only these values, in every build variant */
#define BP_SAFE_TORQUE_ENABLE_N 2
#define BP_SAFE_TORQUE_ENABLE_INIT {0, 1}

/* the status byte: the named bits in the bus module's table order; every other bit by value */
#define BP_STATUS_BITS_N 5
#define BP_STATUS_BITS_INIT {0x01u, 0x02u, 0x04u, 0x08u, 0x20u}
#define BP_STATUS_BIT_VOLTAGE 0x01u
#define BP_STATUS_BIT_ANGLE_SENSOR 0x02u
#define BP_STATUS_BIT_OVERHEAT 0x04u
#define BP_STATUS_BIT_OVERCURRENT 0x08u
#define BP_STATUS_BIT_OVERLOAD 0x20u
#define BP_STATUS_KNOWN_MASK 0x2Fu

/* the boot fingerprint (appendix protocol §6.1 G1/G2, §6.2) */
#define BP_FP_WINDOW_TOLERANCE_TICKS 1
#define BP_PHASE_MULTITURN_BIT 4
#define BP_FP_CHECK_RETURN_DELAY 0 /* B9 decides (FX-C9) */
#define BP_FP_CHECK_PHASE_BYTE 0 /* B9's record brings it (FX-C9) */
#define BP_FP_SLOT_PING 0
#define BP_FP_SLOT_MODEL 1
#define BP_FP_SLOT_MODE 2
#define BP_FP_SLOT_PHASE 3
#define BP_FP_SLOT_MIN_LIMIT 4
#define BP_FP_SLOT_MAX_LIMIT 5
#define BP_FP_SLOT_PRESENT 6
#define BP_FP_SLOT_FIRMWARE 7
#define BP_FP_SLOT_ANGULAR_RESOLUTION 8
#define BP_FP_SLOT_MAX_TORQUE 9
#define BP_FP_SLOT_PROTECTION_CURRENT 10
#define BP_FP_SLOT_OVERLOAD_TORQUE 11
#define BP_FP_SLOT_RETURN_DELAY 12
#define BP_FP_SLOT_RESPONSE_LEVEL 13
#define BP_FP_SLOTS 14
#define BP_FP_SLOT_REG_INIT {0, 3, 33, 18, 9, 11, 56, 0, 30, 16, 28, 36, 7, 8}
#define BP_FP_SLOT_SIZE_INIT {0, 2, 1, 1, 2, 2, 2, 2, 1, 2, 2, 1, 1, 1} /* 0 = the ping */

/* the provisioning passthrough's WRITE allowlist (appendix protocol §3.5; B10 enforces it) */
#define BP_PASSTHROUGH_WRITE_MASK_LO 0xF0071F80u /* registers 0..31 */
#define BP_PASSTHROUGH_WRITE_MASK_HI 0x00800113u /* registers 32..63 */
#define BP_PASSTHROUGH_REG40_N 1
#define BP_PASSTHROUGH_REG40_INIT {0}

/* the kernel (B08; appendix protocol §5): the per-mode Acceleration, the stop generator, the
 * watchdogs, the BOOT key, the event rates (compiled in, no wire switch: D-B10) */
#define BP_ACCELERATION_MOVING 50
#define BP_ACCELERATION_TELEOP 50
#define BP_ACCELERATION_SETPOINT 50
#define BP_A_STOP_TICKS_S2 5000
#define BP_T_STOP_CAP_US 2000000
#define BP_EXECUTOR_QUEUE_POINTS 512
#define BP_T_LINK_US 1000000
#define BP_T_STREAM_US 1000000
#define BP_T_IDLE_TORQUE_OFF_US 300000000
#define BP_T_IDLE_RETRY_US 1000000
#define BP_SILENT_GOAL_TICKS 100
#define BP_STOP_KEY_DEBOUNCE_CYCLES 3
#define BP_PROBE_RETRY_US 1000000
#define BP_SETPOINT_REFUSED_EVENT_US 1000000
#define BP_STATUS_BITS_EVENT_US 5000000
#define BP_HEALTH_WARN_TEMP_C 60
#define BP_HEALTH_WARN_CURRENT_RAW 231
#define BP_HEALTH_WARN_CURRENT_US 10000000
#define BP_HEALTH_WARN_VOLTAGE_DV 108
#define BP_HEALTH_WARN_EVENT_US 5000000
#define BP_LINK_TIMEOUT_MS_MIN 200
#define BP_LINK_TIMEOUT_MS_MAX 1000
#define BP_TELEOP_TIMEOUT_MS_MIN 200
#define BP_TELEOP_TIMEOUT_MS_MAX 1000

/* the target generator and SETPOINT's acceptance R0–R4 (§5.4; owner MD1/MD2) */
#define BP_GENERATOR_GRACE_US 10000
#define BP_H_TELE_US 30000
#define BP_SPAN_MIN_US 5000
#define BP_SPAN_MAX_US 100000
#define BP_SETPOINT_V_INIT {1698, 2260, 1673, 1105, 1028, 2840} /* R1's V_j, ticks/s */
#define BP_SETPOINT_LO_INIT {1024, 2048, 2048, 796, 1024, 2048} /* W_j = the window ∩ the command band */
#define BP_SETPOINT_HI_INIT {3072, 3967, 3967, 3300, 3072, 3072}

/* the tracker (§5.4 „Tracker"; owner MD6/MD8; compiled only with BP_TRACKER): Q8 per 10 ms cycle.
 * The render asserted isqrt32_ok for this table (largest radicand 837846825 < 2^31). */
#define BP_TRACKER_VQ_INIT {4347, 5786, 4283, 2829, 2632, 7270}
#define BP_TRACKER_AQ_INIT {216, 608, 339, 404, 475, 384}
#define BP_TRACKER_JQ_INIT {88, 203, 113, 179, 263, 154}
#define BP_TRACKER_STOP_AQ 650
#define BP_TRACKER_STOP_JQ 512
#define BP_TRACKER_NV 2
#define BP_TRACKER_NLIN 8
#define BP_TRACKER_Q 256
#define BP_TRACKER_SCALE_PCT_MIN 20
#define BP_TRACKER_SCALE_PCT_MAX 100

/* the collision stop (B16; appendix protocol §7.4). The detector's constants and the per-joint
 * model of joints 1–5 (float32 literals; its B6 record: none, design values). Scope: TELEOP once a B6 record
 * names the model (until then only what CONFIG key 1 asks for), plus CONFIG key 1's bits compiled in.
 * Speeds compare as integers: |ω| ≤ g ⇔ |vel| ≤ ⌊g / RAD_PER_TICK⌋. */
#define BP_COLLISION_JOINTS 5
#define BP_COLLISION_FITTED 0 /* 0: armed only where CONFIG key 1 asks; a production build refuses it (collision.c) */
#define BP_COLLISION_SCOPE_COMPILED_ADD 0x0u /* COLLISION_SCOPE_COMPILED teleop */
#define BP_COLLISION_GATE_STEPS 32 /* 0.05 rad/s */
#define BP_COLLISION_DEBOUNCE_CYCLES 15
#define BP_COLLISION_STALE_CYCLES 3 /* a position at most this many cycles old feeds the model; more missed in a row restart a count */
#define BP_COLLISION_TAIL_REST_US 300000 /* a path's end is judged until the arm has rested this long */
#define BP_COLLISION_TAIL_MAX_US 1250000 /* and at most this long after its last point */
#define BP_COLLISION_SETTLE_US 500000
#define BP_COLLISION_RELAX_EVERY_US 350000
#define BP_COLLISION_RELAX_SENDS 2
#define BP_COLLISION_A_INIT {340.0f, 204.0f, 204.0f, 340.0f, 340.0f}
#define BP_COLLISION_B_INIT {0.0f, 0.0f, 0.0f, 0.0f, 0.0f}
#define BP_COLLISION_C_INIT {0.0f, 0.0f, 0.0f, 0.0f, 0.0f}
#define BP_COLLISION_D_INIT {0.0f, 0.0f, 0.0f, 0.0f, 0.0f}
#define BP_COLLISION_THETA_INIT {300.0f, 300.0f, 300.0f, 300.0f, 300.0f}
#define BP_COLLISION_OMEGA0_STEPS_INIT {32, 32, 32, 32, 32}
#define BP_HANG_TICKS_PER_LOAD_INIT {0.0f, -0.068f, -0.082f, -0.164f, 0.0f} /* goal - reading = k * load: what a hold at the measured position adds (bp_collision_hold) */
#define BP_RAD_PER_TICK_F 0.0015339807878856412f

/* the gravity model: the driver geometry's chain and link masses (arm_spec.py reads them from its
 * source), the fixed rotations as arm_spec computes them, the joint axes normalised */
#define BP_GRAVITY_M_S2 9.81f
#define BP_GRAVITY_JOINT_XYZ_INIT {{0.0f, 0.0f, 0.0502f}, {0.0f, 0.0f, 0.04175f}, {0.1555f, -0.032f, 0.0f}, {0.0f, 0.2225f, 0.0f}, {0.0f, 0.07195f, 0.0f}}
#define BP_GRAVITY_FIXED_ROT_INIT {{{-3.673205103346574e-06f, 0.9999999999932537f, -0.0f}, {-0.9999999999932537f, -3.673205103346574e-06f, 0.0f}, {-0.0f, 0.0f, 1.0f}}, {{-3.673205103346574e-06f, 3.6732051033217936e-06f, -0.9999999999865075f}, {0.9999999999932537f, 1.3492435731251315e-11f, -3.6732051033217936e-06f}, {-0.0f, -0.9999999999932537f, -3.673205103346574e-06f}}, {{-3.673205103346574e-06f, -0.9999999999662689f, -7.346410206594026e-06f}, {-0.9999999999932537f, 3.673205103247453e-06f, 2.6984871462320583e-11f}, {-0.0f, 7.346410206643587e-06f, -0.9999999999730151f}}, {{1.0f, 0.0f, 0.0f}, {0.0f, 1.0f, 0.0f}, {-0.0f, 0.0f, 1.0f}}, {{1.0f, 0.0f, -0.0f}, {0.0f, -3.673205103346574e-06f, 0.9999999999932537f}, {-0.0f, -0.9999999999932537f, -3.673205103346574e-06f}}}
#define BP_GRAVITY_JOINT_AXES_INIT {{0.0f, 0.0f, -1.0f}, {0.0f, 0.0f, -1.0f}, {0.0f, 0.0f, -1.0f}, {0.0f, 0.0f, -1.0f}, {0.0f, 0.0f, -1.0f}}
#define BP_GRAVITY_TORQUE_AXIS_INIT {0.0f, 0.0f, -1.0f}
#define BP_GRAVITY_MASS_FRAME_INIT {1, 2, 3, 4, 5}
#define BP_GRAVITY_MASS_KG_INIT {0.253097683962784f, 0.388301176905213f, 0.317446031504148f, 0.256065656080656f, 0.30701261006065406f}
#define BP_GRAVITY_MASS_COM_INIT {{0.0014217215445681f, 3.24703152565498e-06f, 0.0275743625548369f}, {0.12811481583066f, -0.0115179757353191f, -0.000207657247117798f}, {2.59027387794486e-06f, 0.182679465418246f, 0.00113446328979427f}, {0.0122049931515026f, 0.0509912087404549f, -2.39491178951612e-05f}, {0.0015755841586445984f, 0.002980658262625324f, 0.022707471784525f}}

#endif /* BP_ARM_SPEC_H */
