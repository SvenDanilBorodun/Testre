"""FT3 on the REAL Communicator._pick_synced_camera_msgs (shipped image, checked-out package):
two 30 Hz cameras with a mean stamp offset `off`, per-frame stamp jitter `sd`, optional
quantisation `q` (Python 3.11 time.time_ns on Windows). Fraction of calls that do NOT return the
newest frame of every camera, and the age of the oldest returned frame."""
import random, sys
from collections import deque
from types import SimpleNamespace
sys.path.insert(0, '/pkg')
from physical_ai_server.communication.communicator import Communicator
T = 1 / 30
def trial(rng, off, sd, q):
    c = Communicator.__new__(Communicator)
    c.camera_topic_msgs, c._camera_recent_msgs = {}, {}
    for n, ph in (('gripper', 0.0), ('scene', off)):
        ring = deque(maxlen=8)
        for k in range(8):
            s = 1_760_000_000.0 + rng.random() * 0 + ph + k * T + rng.gauss(0, sd)
            if q: s = (s // q) * q
            ring.append((int(s * 1e9), SimpleNamespace(k=k)))
        c._camera_recent_msgs[n] = ring
        c.camera_topic_msgs[n] = ring[-1][1]
    got = c._pick_synced_camera_msgs()
    return max(7 - got[n].k for n in ('gripper', 'scene'))
rng = random.Random(3)
for off, sd, q in ((0.005, 0.002, 0), (0.0135, 0.002, 0), (0.0165, 0.002, 0), (0.016, 0.004, 0),
                   (0.007, 0.0005, 0.015625), (0.012, 0.0005, 0.015625), (0.007, 0.0005, 0.001)):
    ages = [trial(rng, off, sd, q) for _ in range(2000)]
    walked = sum(1 for a in ages if a > 0) / len(ages)
    print(f'offset {1000*off:5.1f} ms jitter {1000*sd:3.1f} ms q {1000*q:6.3f} ms: not newest '
          f'{100*walked:5.1f} %  max walk-back {max(ages)} frames ({max(ages)*33.3:.0f} ms)  '
          f'mean {sum(ages)/len(ages)*33.3:5.1f} ms')
