#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The native engine's trust in the operating system's certificate store, for the processes this package starts itself
(spec C, P17). They import nothing of the robot tier, whose own first line does it for every other process."""


def trust_the_system_store():
    """First in the process. In the images there is no engine and nothing changes: their store is the image's own."""
    try:
        from edubotics_proc import net_trust
    except ImportError:
        return
    net_trust.trust_the_system_store()
