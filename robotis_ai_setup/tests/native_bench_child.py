# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One bench program in a process of its own, on the simulated arm at this computer's pace, with its real keyboard (spec B, B17): what
``test_native_bench_keyboard.py`` starts behind a real terminal.

    python native_bench_child.py <records folder> <image> <program.py> <its arguments …>

``image``: what the board runs, or ``usb`` when SW1 gives the servos to this computer. stderr hears of the servos, never of the program:
``<<POWER ON>>`` when the first of them holds, ``<<POWER OFF>>`` when the last lets go, ``<<MOVES>>`` when a joint under power moved.
"""

from __future__ import annotations

import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase, fs  # noqa: E402
from native_bench_play import Table  # noqa: E402

import sitting  # noqa: E402


class Case(ArmCase):
    def runTest(self):
        pass


def told(what):
    print(f"<<{what}>>", file=sys.stderr, flush=True)


def main(argv):
    records_dir, image, program, *own = argv
    case = Case()
    table = Table(case, wall=True, terminal=True)
    if image == "usb":
        table.at = sitting.USB
        table.sw1(True)
    else:
        table.flash(image)
    if program == "b7_goal_write_autotorque.py":
        table.loose = fs.factory_servo(1, raw=2000)
    look, was = table.watch.look, [False]

    def looks(t_us):
        before = list(table.watch.rest or [])
        look(t_us)
        now = any(table.watch.torque)
        if now != was[0]:
            told("POWER ON" if now else "POWER OFF")
        elif now and before and any(abs(b - a) > 30 for a, b in zip(before, table.watch.rest)):
            told("MOVES")
        was[0] = now
    table.watch.look = looks
    if program.startswith(("x3", "x12", "b12", "b13")):
        return behind_a_leader(case, program, own, records_dir)
    with table.patched():
        return importlib.import_module(program[:-3]).main([*own, "--records-dir", records_dir])


def behind_a_leader(case, program, own, records_dir):
    """The leader's programs on the simulated pair, whose time is its own: it stands while a question waits."""
    from native_bench_pair import SimPair, resting  # noqa: PLC0415
    from lib import pair  # noqa: PLC0415
    module = importlib.import_module(program[:-3])

    def session(args, run, **_kw):
        sim = SimPair(resting)

        def wait(seconds, until=None):
            end = sim.now() + seconds
            while sim.now() < end:
                if until is not None and until():
                    return True
                sim.rig.run_for(max(sim.rig.quantum_s, min(0.05, end - sim.now())))
            return until is not None and until()
        with pair.Pair(sim.make, wait=wait, clock=sim) as link:
            real = link.energise

            def energise():
                real()
                told("POWER ON")
            link.energise = energise
            link.connect()
            return run(link)
    module.pair.session = session
    return module.main([*own, "--records-dir", records_dir])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
