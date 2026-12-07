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

/* The arm spec of native/protocol/arm_spec.py: the V1 follower and the interim leader, as the
 * firmware's integer constants (spec B, B07a). Arrays are initialisers (..._INIT) in joint order. */

#define BP_ARM_PROFILE "v1_studio"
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

/* the interim leader (structurally limp, owner Q-B2) */
#define BP_LEADER_N_SERVOS 6
#define BP_LEADER_SERVO_IDS_INIT {11, 12, 13, 14, 15, 16}
#define BP_LEADER_N_ACCEPTED_MODELS 2
#define BP_LEADER_ACCEPTED_MODELS_INIT {777, 2825}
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

#endif /* BP_ARM_SPEC_H */
