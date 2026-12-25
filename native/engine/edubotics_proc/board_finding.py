# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a board found on its servos, in spec B's words (spec C, C4-09): for the station's look at the arms and for the arm
bridge. The board looks when it starts, and again only while something is wrong; what it said comes with the session's first
answer (``ArmLinkClient.firmware_info``) and says nothing about what a hand did since."""

from __future__ import annotations

from typing import NamedTuple, Optional

from edubotics_boardproto import codes, texts_de

NOT_PROBED_YET = 0


class Finding(NamedTuple):
    """``code``: ``ok``, or why no torque can come on. ``notes_de``: what is no reason, but worth a line. ``board``: which one it
    is (``number_of``)."""

    code: str = "ok"
    sentence_de: str = ""
    notes_de: tuple = ()
    board: Optional[str] = None


def of(firmware) -> Finding:
    """``firmware``: spec B's ``FirmwareInfo``. Raises ``ConnectionError`` when the board did not say who it is."""
    if not firmware.result.ok:
        raise ConnectionError(f"the board did not say who it is ({firmware.result.code})")
    known, board = codes.BY_VALUE.get(firmware.probe_code), number_of(firmware.mac)
    if firmware.probe_code == NOT_PROBED_YET or known is not None and known.name == "ok":
        return Finding(notes_de=_notes(firmware.servos), board=board)
    from edubotics_armlink import client, link   # its whole core: only a board that found something needs it

    params = link.probe_params(firmware.probe_code, {"servos": firmware.servos})
    params = {name: value for name, value in params.items() if value != []}      # ``FirmwareInfo`` has no ids beyond the six
    return Finding("provision_fault" if known is None else known.name, client.sentence("provision_fault", params), board=board)


def number_of(mac: Optional[bytes]) -> Optional[str]:
    """The number every chip is made with, as text; ``None`` for a board that says none."""
    return mac.hex() if mac and any(mac) else None


def _notes(servos) -> tuple:
    """Another firmware on one servo, a suspect one, an angular resolution that is not 1: today's driver says each at every
    start and goes on."""
    present = [servo for servo in servos or () if servo["present"]]
    versions = {servo["id"]: (servo["fw_major"], servo["fw_minor"]) for servo in present}
    resolution = [(servo["id"], servo["angular_resolution"]) for servo in present
                  if servo["angular_resolution"] != texts_de.ANGULAR_RESOLUTION_SINGLE_TURN]
    try:
        return tuple(texts_de.sentence("fw_note", versions=versions, resolution=resolution).splitlines())
    except ValueError:                           # nothing to say
        return ()
