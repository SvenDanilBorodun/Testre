# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""X7, the recording: what the server commanded and what the V1's encoders did, during the X7 program (spec B,
B02; appendix proofs §2.1 X7).

Runs inside today's WSL product's ``physical_ai_server`` container on the V1 with the tower kit (rclpy is there;
copy ``native/bench`` in first, the README says how). It subscribes, and only subscribes:

- ``/leader/joint_trajectory`` — every message the server put on the command rail (one row per point: its
  arrival, the message's stamp, its index, the point's index and ``time_from_start``, the six joints in radians)
  → ``rail.csv.gz``;
- ``/joint_states`` — the driver's encoder readings at its 50 Hz (today's driver reads and publishes at
  ``LOOP_HZ`` 50 and owns its bus; nothing else may master it) with their header stamps and arrival times
  → ``joint_states.csv.gz``;

and writes ``meta.json``. Start it, then start the X7 program from the run bar at the tempo given here; stop
it with Ctrl+C after the program ended (or let ``--seconds`` run out). ``x7_analyze.py`` reads the folder.

    docker exec -it physical_ai_server bash -lc 'source /opt/ros/jazzy/setup.bash && \
        source /root/ros2_ws/install/setup.bash && \
        python3 /tmp/edubotics-bench/x7/x7_record.py --out /tmp/x7/tempo1 --tempo 1'
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import ros_capture  # noqa: E402

# The V1's joints in the driver's order (feetech_arm_node.JOINT_NAMES; test_native_bench_x7.py holds them equal).
JOINT_NAMES = ("joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint")
RAIL_HEAD = ["t_arrival_ns", "stamp_ns", "msg", "point", "t_from_start_ns"]
STATE_HEAD = ["t_arrival_ns", "stamp_ns"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="a new folder for this recording")
    ap.add_argument("--tempo", type=float, choices=(1.0, 2.0), required=True, help="the run bar's tempo")
    ap.add_argument("--seconds", type=float, default=1800.0)
    args = ap.parse_args(argv)
    os.makedirs(args.out)
    from sensor_msgs.msg import JointState  # noqa: PLC0415 - inside the server container only
    from trajectory_msgs.msg import JointTrajectory  # noqa: PLC0415

    rail = ros_capture.Table(os.path.join(args.out, "rail.csv.gz"), RAIL_HEAD, JOINT_NAMES)
    states = ros_capture.Table(os.path.join(args.out, "joint_states.csv.gz"), STATE_HEAD, JOINT_NAMES)
    print(f"Recording (tempo {args.tempo:g}): start the X7 program now; Ctrl+C once it has ended.", flush=True)
    try:
        started, ended, interrupted = ros_capture.spin(
            "edubotics_bench_x7", [("/leader/joint_trajectory", JointTrajectory, rail.add_trajectory),
                                   ("/joint_states", JointState, states.add_joint_state)], args.seconds)
    finally:
        rail.close()
        states.close()
    counts = {"rail": rail.messages, "joint_states": states.messages}
    ros_capture.write_meta(args.out, {
        "v": 1, "tool": "x7/x7_record", "tempo": args.tempo, "started_wall_ns": started, "ended_wall_ns": ended,
        "interrupted": interrupted, "messages": counts,
        "skipped": {"rail": rail.skipped, "joint_states": states.skipped}})
    print(f"messages {counts} in {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
