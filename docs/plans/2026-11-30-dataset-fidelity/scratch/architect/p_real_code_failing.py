"""Run inside the shipped server image (rclpy, cv_bridge, torch present) against the CHECKED-OUT
package (mounted read-only as /pkg). Two failing-test candidates on today's code:

FT3  get_latest_data's camera choice is the per-camera NEWEST frame (the one rule).
     Today: _pick_synced_camera_msgs walks back to an older pair when the two cameras' stamps
     never meet within 15 ms.
FT4  an inference action is published with the teleop broadcaster's time_from_start (0 s).
     Today: 1.5 / fps.
"""
import sys
from collections import deque
from types import SimpleNamespace

sys.path.insert(0, '/pkg')

from physical_ai_server.communication.communicator import Communicator  # noqa: E402
from physical_ai_server.data_processing.data_converter import DataConverter  # noqa: E402
import numpy as np  # noqa: E402
from trajectory_msgs.msg import JointTrajectory  # noqa: E402

# ── FT3 ──────────────────────────────────────────────────────────────────────
c = Communicator.__new__(Communicator)
names = ['gripper', 'scene']
c.camera_topic_msgs = {}
c._camera_recent_msgs = {}
T = 1 / 30
base = 1_760_000_000.0
for n, phase in (('gripper', 0.0), ('scene', 0.0167)):     # two 30 Hz cameras, 16.7 ms apart
    ring = deque(maxlen=Communicator._CAMERA_SYNC_HISTORY)
    for k in range(8):
        s_ns = int((base + phase + k * T) * 1e9)
        ring.append((s_ns, SimpleNamespace(name=n, k=k)))
    c._camera_recent_msgs[n] = ring
    c.camera_topic_msgs[n] = ring[-1][1]
got = c._pick_synced_camera_msgs()
print('FT3 cameras 16.7 ms apart, 8-deep rings:',
      {n: (got[n].k, 'newest' if got[n].k == 7 else f'{(7 - got[n].k) * 33.3:.0f} ms older') for n in names})
for slop_off in (0.0145, 0.0155):
    for n, phase in (('gripper', 0.0), ('scene', slop_off)):
        ring = deque(maxlen=8)
        for k in range(8):
            ring.append((int((base + phase + k * T) * 1e9), SimpleNamespace(name=n, k=k)))
        c._camera_recent_msgs[n] = ring
        c.camera_topic_msgs[n] = ring[-1][1]
    got = c._pick_synced_camera_msgs()
    print(f'FT3 cameras {1000 * slop_off:.1f} ms apart:', {n: got[n].k for n in names})
# with 15.625 ms quantised stamps (Windows default tick, Python 3.11 time.time_ns):
q = 0.015625
for n, phase in (('gripper', 0.003), ('scene', 0.010)):
    ring = deque(maxlen=8)
    for k in range(8):
        s = base + phase + k * T
        ring.append((int((s // q) * q * 1e9), SimpleNamespace(name=n, k=k)))
    c._camera_recent_msgs[n] = ring
    c.camera_topic_msgs[n] = ring[-1][1]
got = c._pick_synced_camera_msgs()
print('FT3 true 7 ms apart, stamps quantised 15.625 ms:', {n: got[n].k for n in names})

# ── FT4 ──────────────────────────────────────────────────────────────────────
dc = DataConverter()
dc.set_action_duration_from_fps(30)
msgs = dc.tensor_array2joint_msgs(np.zeros(6, np.float32), {'leader': JointTrajectory},
                                  {'joint_order.leader': [f'j{i}' for i in range(6)]})
tfs = msgs['leader'].points[0].time_from_start
print(f'FT4 inference time_from_start at 30 fps: {tfs.sec}.{tfs.nanosec:09d} s '
      f'(teleop broadcaster: 0.000000000 s)')
