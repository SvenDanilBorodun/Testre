/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The kernel states of appendix protocol §5.1 as they travel in HELLO_ACK and STATE
 * (`kernel_state u8`), in the order the appendix lists them. B03 reaches the boot states only;
 * B08's kernel adds the rest. The numbers are part of the wire: they belong in bp_schema.py's
 * enumerations once the kernel's WP may edit it (B08), and must keep these values.
 */
#ifndef BP_STATES_H
#define BP_STATES_H

#define BP_KSTATE_BOOT_PROBING 0
#define BP_KSTATE_BUS_SILENT 1
#define BP_KSTATE_PROVISION_FAULT 2
#define BP_KSTATE_LIMP 3
#define BP_KSTATE_HOLD 4
#define BP_KSTATE_MIXED_TORQUE 5
#define BP_KSTATE_MOVING 6
#define BP_KSTATE_STOPPING 7
#define BP_KSTATE_TELEOP 8
#define BP_KSTATE_SETPOINT 9
#define BP_KSTATE_PASSTHROUGH 10
#define BP_KSTATE_UPDATE 11

#endif /* BP_STATES_H */
