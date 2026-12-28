# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spec B's arm link as the station's supervisor takes it (spec C, C4-09; ``supervisor.Supervisor``'s docstring).

``look`` says what a start needs to know: is there a board that speaks this app's protocol, with an arm that is set up, and
is that arm under power. Discovery calls a follower ``ok`` whose servos it never judged; the board judged them when it
started, so its finding is asked as well. Two findings are no reason to stay down (``HEALS``): a joint that stands outside
its range is turned back by hand, and its sentence says that the environment goes on by itself. It does: the arm bridge looks
at every joint before it puts the arm under power (``torque.Power``), and again until it is right.

No port has a name here: spec B's pipe carries none (``Verdict.follower_port`` stays empty). Spec B's packages are loaded by
the first look: the System page has to come up when they do not."""

from __future__ import annotations

from edubotics_proc import spawn
from edubotics_station.supervisor import Verdict

HEALS = frozenset({"ok", "band", "edge_at_boot"})


class ArmLink:
    """``supervisor.Supervisor``'s ``arm_link``. What it logs goes where every child's output goes."""

    def argv(self, ipc_handle: int) -> list[str]:
        return spawn.python_argv("-m", "edubotics_armlink", "--ipc-handle", str(ipc_handle))

    def look(self, connection) -> Verdict:
        from edubotics_armlink import client
        from edubotics_boardproto import _generated as wire
        from edubotics_proc import board_finding
        from edubotics_station.arm_fallback import Session

        with Session(connection) as session:
            follower, leader, code = session.link_state
            verdict = Verdict("ok", follower_state=follower, leader_state=leader)
            if leader == "ok":
                verdict = verdict._replace(leader_code="ok")
            if follower != "ok":
                return verdict._replace(follower_code=code, follower_message=client.sentence(code))
            if code.startswith("leader_"):
                verdict = verdict._replace(leader_code=code, leader_message=client.sentence(code))
            firmware = session.firmware()
            if leader != "ok" and session.leader_in_part_de:         # heard by now: it came before the board's answer
                verdict = verdict._replace(leader_code="leader_fingerprint", leader_message=session.leader_in_part_de)
            found = board_finding.of(firmware)
            verdict = verdict._replace(
                board=found.board, firmware_version=firmware.fw_version, firmware_protocol=wire.BP_PROTOCOL_VERSION,
                torqued=session.powered())
            if found.code in HEALS:
                return verdict
            return verdict._replace(follower_code=found.code, follower_message=found.sentence_de)
