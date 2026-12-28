# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a class that writes code has besides, in a whole lesson (spec C, C4-12b): cubes on its mat, and Python and Java that run.

``Mat`` is the Studio's own (``studio_lesson``): the claw's servo stops at a cube it closes on. Its claw is where this lesson's kit has it, with
the small errors of a real one that the arm check has measured, so a cube is taken because the product knows its kit.

On Windows the programs run in the product's sandbox, laid out as the installer does it. Elsewhere there is none, and the tier serves them
itself (``text_programs``): the same broker, runner and library, with a model of Windows' pipes and without the wall."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))


def mat(arm, cubes: dict):
    import numpy as np
    import kit_camera
    import studio_lesson
    from physical_ai_server.workflow import scene_fixture
    from physical_ai_server.workflow.autocal import chain

    kit = kit_camera.the_kit()

    class Mat(studio_lesson.Mat):
        def claw(self, joints=None) -> tuple:
            joints = np.asarray((joints or self.pose())[:studio_lesson.CLAW])
            x, y, z = chain.ee(kit.kind, joints + kit.dzero, kit.tilts, kit.geometry)[:3, 3]
            return float(x), float(y), float(z) + scene_fixture.LIFT_M

        def _notes(self, what: str, tag: int, where: tuple) -> None:
            super()._notes(what, tag, where)
            self.story[-1] = (what, tag, where, time.time())

        def tells(self) -> dict:
            """Which cubes lie where, which one is in the claw, and what was done with them, by the clock on the wall."""
            return {"lie": [[tag, *at] for tag, at in dict(self.cubes).items() if tag != self.held], "held": self.held, "story": list(self.story)}
    return Mat(arm, cubes)


def serves(folder: str, java_home) -> None:
    """In the robot tier's process, before its boot: where the node would look for its programs, it gets them from here. ``java_home`` was found
    outside: the station hands the tier no such variable on."""
    from edubotics_robot import bootstrap

    installs = bootstrap.install

    def install(*given, **more) -> None:
        installs(*given, **more)
        import text_programs
        from physical_ai_server import physical_ai_server as node_file

        node_file.PhysicalAIServer._init_code_rpc = lambda node: text_programs.serves(folder, java_home)
    bootstrap.install = install
