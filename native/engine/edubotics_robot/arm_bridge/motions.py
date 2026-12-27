# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The node's own motions, seen and ended from outside (spec C, C4-09; ``D-20261225-an-interrupted-motion-is-over``).

A program, a playback, a jog and the node's own way home send the arm movements, each planned from the END of the one before
(``chunked_publish``; a program goes on from ``last_full_joints`` in its next block, not from a new reading). So when one of them did
not come to its end, a program has nothing left to go on from, and one that is between two movements neither.

Each is ended by what the node has for it: ``_manual_stop_event``, which every motion by hand looks at twenty times a second and
clears when it begins; ``_manual_exit_gen``, which „Beenden“ counts up and which turns away one that was asked for and has not
begun; ``WorkflowManager.fail``. A simulator run never reaches the arm and is nobody's business here.

``test_arm_bridge_interrupted.py`` runs the node's own; its names are held there."""

from __future__ import annotations

import time

LOOKS_S = 0.01


class Motions:
    def __init__(self, server) -> None:
        """``server()``: the node, or ``None``."""
        self._server = server

    def under_way(self) -> bool:
        """The arm is a program's, though it may stand still just now, or a jog's, a playback's or the node's way home. What was told to
        stop is none any more: it sends nothing more, so nothing can interrupt it. From any thread, and it waits for nobody."""
        return self.a_program() or self.by_hand() and not self._server()._manual_stop_event.is_set()

    def by_hand(self) -> bool:
        server = self._server()
        return getattr(server, "_manual_transient_ops", 0) > 0 and server._manual_lock.locked()

    def a_program(self) -> bool:
        program = getattr(self._server(), "workflow_manager", None)
        return program is not None and program.is_running

    def asks_for_the_torque(self) -> bool:
        """The node itself is at the torque right now: before a jog and a program, for the hand guiding, and when somebody locks the
        arm again. With that the node ends a jog and a playback, a program it does not."""
        switching = getattr(self._server(), "_dxl_torque_lock", None)
        return switching is not None and switching.locked()

    def stop_by_hand(self) -> None:
        """What a student moves by hand ends at its next look. From any thread, and it waits for nobody."""
        stop = getattr(self._server(), "_manual_stop_event", None)
        if stop is not None:
            stop.set()

    def end(self, reason_de: str) -> None:
        """Whatever moves the arm sends nothing any more, and a program ends as failed with this sentence. Never on the link's
        thread: a program in Python or Java is told over a socket."""
        self.stop_by_hand()
        program = getattr(self._server(), "workflow_manager", None)
        if program is not None:
            program.fail(reason_de)

    def over(self, reason_de: str, within_s: float) -> bool:
        """Ends every motion that was asked for before this moment and waits until each is over: those too that have not begun, a
        program whose start is being checked, a playback that is judged at the camera tower, a jog that waits for another."""
        server, end = self._server(), time.monotonic() + within_s
        if getattr(server, "_mode_lock", None) is None:
            return True                          # the node is on its way up: nobody has asked it for anything
        with server._mode_lock:                  # held for a few lines at a time, by every part of the node
            server._manual_exit_gen += 1
        self.end(reason_de)
        while self._programs_on_the_arm(server):
            if time.monotonic() >= end:
                return False
            time.sleep(LOOKS_S)
            self.end(reason_de)                  # it may have begun just now
        if not server._manual_lock.acquire(timeout=max(0.0, end - time.monotonic())):
            return False
        server._manual_lock.release()
        return True

    @staticmethod
    def _programs_on_the_arm(server) -> bool:
        simulated, program = server.sim_workflow_manager, server.workflow_manager
        if simulated is not None and simulated._prev_run_threads_alive():
            return False                         # one program at a time, and this one has no arm
        return server.on_workflow or program is not None and program._prev_run_threads_alive()
