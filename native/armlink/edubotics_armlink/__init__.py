# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link: the process between the engine and the arm (spec B, B13a–B14; shipped in the app).

``transport`` opens a COM port the arm link's way and reads it on a thread of its own; ``board_client``
holds the session with the HAT (A) firmware over it; ``clock`` is the one source of time, injectable so
every logic test runs on simulated time. B14: ``ipc`` (the engine's pipe), ``teleop`` (the relay's rules),
``link`` (the core), ``client`` (``ArmLinkClient``, the engine's side) and ``__main__`` (the process). Stdlib only
(pyserial is imported where a real port is opened).
"""

import logging

logging.getLogger(__name__).addHandler(logging.NullHandler())   # the process that runs it chooses where logs go
