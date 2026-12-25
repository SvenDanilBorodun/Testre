# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The loose STS3215 gets the number 6, for the checklist's ``spare-servo`` (spec B, B17).

A servo from the shop has the number 1, and in the claw's place the board would only miss a number 6: nothing would be said about the
check of a servo's registers. The number is written by the provisioning tool's own ``assign_id``, which refuses unless this one servo is
alone on the bus; every other register stays as the shop sent it. A servo that has the number already is left alone.

    python native/bench/spare_number.py --bench --port COM6 --arm-serial loose-STS3215
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_bus, driver_ast, record  # noqa: E402

GATE = "SPARE-NUMBER"
FACTORY, CLAW = 1, 6
SCAN_IDS = range(0, 253)
TIMEOUT_S = 0.2                      # the provisioning tool's


def announcement(_args):
    return announce.Announcement("Nothing moves: one register of the loose servo is written.", None, announce.LIMP)


def give(bus):
    """The number the servo had. ``SystemExit`` with the tool's words when it cannot be given."""
    found = [sid for sid in SCAN_IDS if bus.ping(sid)]
    if found == [CLAW]:
        return CLAW
    if found != [FACTORY]:
        raise SystemExit(f"ONE loose servo with the number {FACTORY} alone on the bus; answered: {found[:8] or 'none'}")
    tool = driver_ast.load_tool()
    theirs, tool.fb = tool.fb, bus.fb        # the errors it catches are this bus's
    try:
        tool.assign_id(bus, FACTORY, CLAW)
    finally:
        tool.fb = theirs
    return FACTORY


def run(bus, args, started_at, script=__file__):
    had = give(bus)
    folder = record.write_record(GATE, script, started_at=started_at, rig=record.rig(args), firmware=None, parameters={"port": args.port},
                                 summary={"had": had, "has": CLAW}, proposed_bar={}, verdict="no_bar", notes=args.notes,
                                 records_dir=args.records_dir)
    print(f"the loose servo answers as number {CLAW}\nrecord: {folder}", flush=True)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    bench_bus.add_port_arguments(ap)
    record.add_rig_arguments(ap)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = record.utc_now()
    bus = bench_bus.open_servos(args.port, SCAN_IDS, loose=True, timeout_s=TIMEOUT_S, eeprom_ids=(FACTORY, CLAW))
    try:
        run(bus, args, started_at)
    finally:
        bus.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
