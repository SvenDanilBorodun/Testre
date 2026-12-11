/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 *
 * GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/bp_schema.py;
 * change the schema and run render.py (render.py --check fails on any drift).
 */
#ifndef BP_FLAT_H
#define BP_FLAT_H

#include <stddef.h>

#include "generated/bp_msgs.h"

/* Host-only: the values of a decoded message in wire order as decimal text, separated
 * by one space (the same text edubotics_boardproto._generated.flat writes). Returns the
 * length written, or -1 when cap is too small. */
int bp_msg_flat(const bp_msg_t *m, char *buf, size_t cap);

#endif /* BP_FLAT_H */
