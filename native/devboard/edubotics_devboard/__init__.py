# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Development and CI doubles of the native kit's hardware (spec B; never shipped).

``feetech_sim`` simulates the Feetech servo bus byte by byte on an injected clock; ``arm_cases``
holds the 12 enumerated arms of B02 and B08 with a reply builder and a simulator loader;
``driver_harness`` runs today's V1 driver and provisioning tool, unchanged, against either.
"""
