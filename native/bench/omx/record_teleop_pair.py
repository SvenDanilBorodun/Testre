# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""OMX-LAG, the recording: the OMX leader's and follower's joint states during free teleop (spec B, B02;
appendix proofs §2).

Runs inside today's WSL product's ``physical_ai_server`` container on the OMX rig (rclpy is there): it
subscribes ``/leader/joint_states`` and ``/joint_states`` and writes ``leader.csv.gz`` and ``follower.csv.gz``
(arrival on the wall clock, header stamp, every joint in radians as the wire carried it) and ``meta.json``. It
only listens. Teleoperate freely for the whole run, every joint at least 0.5 rad peak to peak; three runs of
60 s. ``teleop_lag.py`` analyses them on the PC and writes the OMX-LAG record.

    docker exec -it physical_ai_server bash -lc 'source /opt/ros/jazzy/setup.bash && \
        python3 /tmp/edubotics-bench/omx/record_teleop_pair.py --out /tmp/omx-lag/run1 --seconds 60'
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import ros_capture  # noqa: E402

HEAD = ["t_arrival_ns", "stamp_ns"]
TOPICS = (("/leader/joint_states", "leader"), ("/joint_states", "follower"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="a new folder for this run")
    ap.add_argument("--seconds", type=float, default=60.0)
    args = ap.parse_args(argv)
    os.makedirs(args.out)
    from sensor_msgs.msg import JointState  # noqa: PLC0415 - inside the server container only

    tables = {name: ros_capture.Table(os.path.join(args.out, f"{name}.csv.gz"), HEAD) for _t, name in TOPICS}
    print(f"Recording {args.seconds:.0f} s: teleoperate every joint through at least 0.5 rad.", flush=True)
    try:
        started, ended, interrupted = ros_capture.spin(
            "edubotics_bench_omx_lag",
            [(topic, JointState, tables[name].add_joint_state) for topic, name in TOPICS], args.seconds)
    finally:
        for table in tables.values():
            table.close()
    counts = {name: t.messages for name, t in tables.items()}
    ros_capture.write_meta(args.out, {
        "v": 1, "tool": "omx/record_teleop_pair", "seconds": args.seconds, "started_wall_ns": started,
        "ended_wall_ns": ended, "interrupted": interrupted, "messages": counts,
        "skipped": {name: t.skipped for name, t in tables.items()},
        "names": {name: t.names for name, t in tables.items()}})
    print(f"messages {counts} in {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
