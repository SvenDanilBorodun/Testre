# What the collision residual would see: max |acceleration| (rad/s^2, motion band) while |omega| <= 0.05 rad/s (residual_probe.py)

Cell: vc / none (12 ACT streams, 6 teleop episodes; worst over runs).

| case | pipe | armed acc max | share of armed samples above 5 rad/s^2 |
|---|---|---|---|
| ACT normal | C (Acc 50) | 6.9 / 10.8 | 0.00 % / 0.04 % |
| ACT normal | E0-50 | 6.8 / 12.9 | 0.00 % / 0.03 % |
| ACT normal | E0 (Acc 254) | 13.6 / 12.9 | 0.04 % / 0.03 % |
| ACT normal | E2 (tracker) | 6.9 / 6.5 | 0.00 % / 0.00 % |
| ACT far-start | C (Acc 50) | 6.9 / 45.3 | 0.01 % / 0.09 % |
| ACT far-start | E0-50 | 6.8 / 45.3 | 0.01 % / 0.09 % |
| ACT far-start | E0 (Acc 254) | 13.6 / 45.3 | 0.07 % / 0.09 % |
| ACT far-start | E2 (tracker) | 6.9 / 6.5 | 0.01 % / 0.01 % |
| teleop | T-C (Acc 50) | 6.8 / 15.8 | 0.13 % / 0.11 % |
| teleop | T-0 (Acc 254) | 16.6 / 15.8 | 0.15 % / 0.11 % |
| teleop | T-E (tracker) | 29.1 / 22.0 | 0.32 % / 0.28 % |
