# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r14_spin_ends_on_shutdown (Appendix 1 R14, corrected; IDEA-C1 condition c): a stop from outside ends ``spin``.

Five children of ``main()``'s shape (``children/r14_main_shape.py``) are stopped at different moments after
they spin: by SIGINT under real rclpy, by the control channel's ``shutdown`` event under the runtime. BOTH sides
are judged by the package's own ``ros_shutdown.ended_by_shutdown`` alone: each loop returned or raised an error
that rule accepts, the ``finally`` ran once, the child exited 0. Which error came out (real rclpy raises
``ExternalShutdownException`` from a waiting ``SingleThreadedExecutor``, ``RCLError`` in the race window) is
recorded, never compared (the vendored executor raises where rclpy raises).
"""

from pathlib import Path
import subprocess
import time

CHILD = Path(__file__).resolve().parents[1] / "children" / "r14_main_shape.py"
DELAYS_S = (0.0, 0.07, 0.15, 0.33, 0.6)
CHILD_TIMEOUT_S = 60


def run(side):
    import harness

    trials = []
    for delay in DELAYS_S:
        child = subprocess.Popen(side.child([str(CHILD)], control=True), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE)
        ready = child.stdout.readline()
        if ready.strip() == b"READY":
            time.sleep(delay)
            side.stop(child)
        try:
            out, err = child.communicate(timeout=CHILD_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            child.kill()
            out, err = child.communicate()
        try:
            outcome = harness.parse(out.decode("utf-8", "replace"))
        except ValueError:
            outcome = {"error": err.decode("utf-8", "replace")[-2000:]}
        trials.append({"delay_s": delay, "ready": ready.strip() == b"READY", "exit": child.returncode, **outcome})
    return {"trials": trials}
