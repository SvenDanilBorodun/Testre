# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spec B's arm link as the station's supervisor takes it (spec C, C4-09; ``supervisor.Supervisor``'s docstring).

``look`` says what a start needs to know: is there a board that speaks this app's protocol, with an arm that is set up.
Discovery calls a follower ``ok`` whose servos it never judged; the board judged them, so its probe is asked as well. Two
of its findings are no reason to stay down (``HEALS``): a joint that stands outside its range is turned back by hand, and
its sentence says that the environment goes on by itself. It does: the arm bridge puts the arm under power when it has.

No port has a name here: spec B's pipe carries none (``Verdict.follower_port`` stays empty)."""

from __future__ import annotations

from edubotics_armlink import client, link
from edubotics_boardproto import _generated as wire
from edubotics_boardproto import codes
from edubotics_proc import spawn
from edubotics_station.arm_fallback import Session
from edubotics_station.supervisor import Verdict

HEALS = frozenset({"ok", "band", "edge_at_boot"})
NOT_PROBED_YET = 0


class ArmLink:
    """``supervisor.Supervisor``'s ``arm_link``. What it logs goes where every child's output goes."""

    def argv(self, ipc_handle: int) -> list[str]:
        return spawn.python_argv("-m", "edubotics_armlink", "--ipc-handle", str(ipc_handle))

    def look(self, connection) -> Verdict:
        with Session(connection) as session:
            follower, leader, code = session.link_state
            verdict = Verdict("ok", follower_state=follower, leader_state=leader)
            if leader == "ok":
                verdict = verdict._replace(leader_code="ok")
            if follower != "ok":
                return verdict._replace(follower_code=code, follower_message=client.sentence(code))
            if code.startswith("leader_"):
                verdict = verdict._replace(leader_code=code, leader_message=client.sentence(code))
            return _judged(verdict, session.firmware())


def _judged(verdict: Verdict, firmware: client.FirmwareInfo) -> Verdict:
    """The board's own finding on its servos, in spec B's words."""
    if not firmware.result.ok:
        raise ConnectionError(f"the board did not say who it is ({firmware.result.code})")
    verdict = verdict._replace(firmware_version=firmware.fw_version, firmware_protocol=wire.BP_PROTOCOL_VERSION)
    finding = codes.BY_VALUE.get(firmware.probe_code)
    if firmware.probe_code == NOT_PROBED_YET or finding is not None and finding.name in HEALS:
        return verdict
    params = link.probe_params(firmware.probe_code, {"servos": firmware.servos})
    params = {name: value for name, value in params.items() if value != []}      # ``FirmwareInfo`` has no ids beyond the six
    return verdict._replace(follower_code="provision_fault" if finding is None else finding.name,
                            follower_message=client.sentence("provision_fault", params))
