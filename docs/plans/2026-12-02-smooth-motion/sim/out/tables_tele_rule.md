# The TELEOP stale rule (tele_probe2.py)

| cond | planner | pipe | lag ms | tool rms mm | jerk p99 | ripple mrad/s | cycles in BRAKE % | acc peak | stall 0.25 s swing-back / travel mrad | stall 1.2 s swing-back / travel mrad |
|---|---|---|---|---|---|---|---|---|---|---|
| base | vc | T-0 | 60 | 15.1 | 358 | 16.3 | 0.0 | 25.5 | 0.7 / 121 | 0.7 / 121 |
| base | vc | T-E brake15 | 64 | 16.3 | 297 | 9.3 | 0.0 | 31.4 | 0.3 / 233 | 0.3 / 233 |
| base | vc | T-E brake30 | 64 | 16.3 | 297 | 9.3 | 0.0 | 31.4 | 0.7 / 245 | 0.7 / 246 |
| base | vc | T-E extrap20 | 58 | 15.1 | 311 | 9.5 | 0.0 | 32.5 | 0.7 / 248 | 0.7 / 248 |
| base | vc | T-E extrap30 | 58 | 15.1 | 311 | 9.5 | 0.0 | 32.5 | 1.4 / 270 | 1.4 / 271 |
| base | vc | T-E extrap50 | 58 | 15.1 | 311 | 9.5 | 0.0 | 32.5 | 4.5 / 316 | 4.5 / 317 |
| base | none | T-0 | 52 | 13.1 | 346 | 24.8 | 0.0 | 30.1 | 0.4 / 90 | 0.4 / 90 |
| base | none | T-E brake15 | 56 | 14.3 | 283 | 19.4 | 0.0 | 28.5 | 0.3 / 199 | 0.3 / 200 |
| base | none | T-E brake30 | 56 | 14.3 | 283 | 19.4 | 0.0 | 28.5 | 0.7 / 226 | 0.7 / 226 |
| base | none | T-E extrap20 | 50 | 12.9 | 297 | 19.6 | 0.0 | 29.2 | 0.7 / 224 | 0.7 / 224 |
| base | none | T-E extrap30 | 50 | 12.9 | 297 | 19.6 | 0.0 | 29.2 | 1.5 / 248 | 1.5 / 249 |
| base | none | T-E extrap50 | 50 | 12.9 | 297 | 19.6 | 0.0 | 29.2 | 4.5 / 294 | 4.6 / 295 |
| windows | vc | T-0 | 62 | 15.7 | 407 | 18.6 | 0.0 | 25.3 | – | – |
| windows | vc | T-E brake15 | 86 | 21.8 | 419 | 10.0 | 2.8 | 31.5 | – | – |
| windows | vc | T-E brake30 | 66 | 16.7 | 295 | 9.5 | 0.0 | 31.1 | – | – |
| windows | vc | T-E extrap20 | 63 | 16.2 | 344 | 9.8 | 0.4 | 31.3 | – | – |
| windows | vc | T-E extrap30 | 60 | 15.3 | 321 | 9.7 | 0.0 | 31.3 | – | – |
| windows | vc | T-E extrap50 | 60 | 15.3 | 321 | 9.7 | 0.0 | 31.3 | – | – |
| windows | none | T-0 | 54 | 13.4 | 428 | 28.4 | 0.0 | 32.6 | – | – |
| windows | none | T-E brake15 | 76 | 19.7 | 413 | 19.8 | 2.8 | 39.6 | – | – |
| windows | none | T-E brake30 | 56 | 14.5 | 287 | 19.5 | 0.0 | 27.9 | – | – |
| windows | none | T-E extrap20 | 54 | 14.0 | 326 | 19.8 | 0.4 | 28.2 | – | – |
| windows | none | T-E extrap30 | 50 | 13.2 | 308 | 19.8 | 0.0 | 28.2 | – | – |
| windows | none | T-E extrap50 | 50 | 13.2 | 308 | 19.8 | 0.0 | 28.2 | – | – |
