# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The engine's proof of life for the board (spec C, C4-09; SPEC-B §8.5).

One heartbeat says: a worker of the node's executor just ran, and the node's sensor loop turned within the last
``FRESH_S``. So the engine can act, and it can see the arm. When either is not so nothing is sent, and the board stops the
arm 1.0 s after the last one. That is why nothing here helps a heartbeat along: no worker is kept free for it, no thread of
its own sends one, and a tick that comes late sends one and not the ones that are missing."""

from __future__ import annotations

import time

from edubotics_runtime import cospin
from edubotics_runtime.logger import Logger

PERIOD_S = 0.05
FRESH_S = 0.25                   # the loop turns every 0.1 s; ``signal_status.INGEST_ALIVE_S`` (1.0 s) is another question
LATE_S = 0.5                     # half of what the board waits
_LOGGER = Logger("edubotics_arm_bridge")


class Heartbeat:
    def __init__(self, link, server) -> None:
        """``server()``: the node called ``physical_ai_server``, or ``None``."""
        self._link, self._server = link, server
        self.flows = False                   # one was handed over: the engine sees the arm and can act
        self.lost = 0                        # handed to an arm link that is gone
        self._last = None

    def attach(self, node, group) -> None:
        node.create_timer(PERIOD_S, self.beat, callback_group=group)

    def beat(self) -> None:
        server, now = self._server(), time.monotonic()
        turned = getattr(server, "_sensor_alive_mono", None)
        if turned is None or now - turned >= FRESH_S:
            return
        if self._last is not None and now - self._last > LATE_S:
            _LOGGER.warning(f"no heartbeat for {now - self._last:.2f} s; {cospin.busy_workers(server.executor)} workers of the "
                            f"node are busy now")
        self._last, self.flows = now, True
        if not self._link.heartbeat(now - turned):
            self.lost += 1
