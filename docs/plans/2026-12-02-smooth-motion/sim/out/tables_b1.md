# B1: the stream stops while the arm moves (b1_probe.py, revision 2)

## (i) isolated: joint 2 near HOME, a target moving at v0 freezes

Cell: overshoot past the last commanded position / swing-back / rest minus last commanded (mrad) / time to rest (ms).

**planner vc**

| v0 rad/s | rev-1 tracker, frozen target | rev-2 BRAKE, stop limits | rev-2 BRAKE, normal limits | no tracker, frozen goal, Acc 254 | no tracker, frozen goal, Acc 50 |
|---|---|---|---|---|---|
| 0.5 | 1 / 0.7 / +0 / 233 | 3 / 0.0 / +3 / 126 | 6 / 0.0 / +6 / 136 | -2 / 0.0 / -2 / 116 | -2 / 0.0 / -2 / 146 |
| 1.0 | 7 / 5.4 / +1 / 324 | 12 / 0.0 / +12 / 160 | 18 / 0.0 / +18 / 168 | -2 / 0.0 / -2 / 145 | -2 / 0.0 / -2 / 214 |
| 2.0 | 48 / 47.0 / +1 / 445 | 49 / 0.0 / +49 / 212 | 66 / 0.0 / +66 / 220 | -2 / 0.0 / -2 / 183 | -2 / 0.0 / -2 / 343 |
| 3.0 | 128 / 126.6 / +1 / 535 | 109 / 0.0 / +109 / 253 | 148 / 0.0 / +148 / 269 | -2 / 0.0 / -2 / 213 | -2 / 0.0 / -2 / 466 |
| 4.0 | 242 / 241.0 / +1 / 616 | 196 / 0.0 / +196 / 294 | 262 / 0.0 / +262 / 313 | -2 / 0.0 / -2 / 240 | -2 / 0.0 / -2 / 590 |

**planner none**

| v0 rad/s | rev-1 tracker, frozen target | rev-2 BRAKE, stop limits | rev-2 BRAKE, normal limits | no tracker, frozen goal, Acc 254 | no tracker, frozen goal, Acc 50 |
|---|---|---|---|---|---|
| 0.5 | 1 / 0.7 / +0 / 226 | 3 / 0.0 / +3 / 124 | 6 / 0.0 / +6 / 134 | -2 / 0.0 / -2 / 114 | -2 / 0.0 / -2 / 114 |
| 1.0 | 7 / 5.9 / +1 / 319 | 12 / 0.0 / +12 / 152 | 18 / 0.0 / +18 / 161 | -2 / 0.0 / -2 / 137 | -2 / 0.0 / -2 / 137 |
| 2.0 | 50 / 48.8 / +1 / 440 | 49 / 0.0 / +49 / 192 | 66 / 0.0 / +66 / 199 | -2 / 0.0 / -2 / 158 | -2 / 0.0 / -2 / 158 |
| 3.0 | 132 / 131.1 / +1 / 530 | 109 / 0.0 / +109 / 210 | 148 / 0.0 / +148 / 231 | -2 / 0.0 / -2 / 153 | -2 / 0.0 / -2 / 153 |
| 4.0 | 248 / 246.4 / +1 / 611 | 196 / 0.0 / +196 / 233 | 262 / 0.0 / +262 / 259 | 6 / 4.8 / +1 / 156 | 6 / 4.8 / +1 / 156 |

## (ii)-(iv) in context, worst joint per event, worst event

Cell: swing-back max (mrad) / travel from the event to the rest point, max (mrad).  Teleop: a relay stall at the fastest moment of each of 6 SO-100 episodes.  Holds: every gap > 60 ms between executed rows under slow round trips (6 episodes + 12 ACT streams).  Link loss: nothing reaches the board from the fastest moment on.

| teleop pipe | 0.25 s stall vc | 0.25 s stall none | 1.2 s stall vc | 1.2 s stall none |
|---|---|---|---|---|
| T-C (direct, Acc50) | 0.8 / 215 | 0.4 / 90 | 0.8 / 218 | 0.4 / 90 |
| T-0 (direct, Acc254) | 0.7 / 121 | 0.4 / 90 | 0.7 / 121 | 0.4 / 90 |
| T-E rev1 (tracker, frozen target) | 59.6 / 191 | 65.0 / 169 | 112.9 / 143 | 115.1 / 119 |
| T-E rev2 (tracker, brake in place) | 0.6 / 233 | 0.6 / 199 | 0.6 / 233 | 0.6 / 200 |
| T-E rev2 final (extrap 30 ms, per-joint) | 1.4 / 270 | 1.5 / 248 | 1.4 / 271 | 1.5 / 249 |

| inference pipe | holds vc | holds none | link loss vc | link loss none |
|---|---|---|---|---|
| C (direct, Acc50) | 14.1 / 116 | 3.5 / 69 | 0.0 / 250 | 0.0 / 94 |
| lin100 (Acc254) | 2.1 / 69 | 0.4 / 56 | 0.4 / 175 | 0.4 / 143 |
| E0 (board interp, Acc254) | 0.3 / 54 | 0.0 / 45 | 0.4 / 145 | 0.4 / 111 |
| E2 rev1 (tracker, frozen target) | 17.9 / 63 | 19.5 / 50 | 129.7 / 101 | 131.1 / 68 |
| E2 rev2 (tracker, brake in place) | 1.4 / 89 | 1.3 / 76 | 0.4 / 230 | 0.4 / 197 |
| E2 rev2 final (per-joint) | 2.7 / 90 | 2.7 / 77 | 0.4 / 230 | 0.4 / 197 |
