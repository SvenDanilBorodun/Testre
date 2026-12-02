
### compare_nominal_vc_rerun1.json — servo `nominal`, planner `vc`, seed 7


**act / far-start** (n = 8 sources per row)

| pipeline | err rms mrad | tool rms mm | tool p99 mm | lag ms | shape err mrad | acc p99 | acc peak | jerk p99 | jerk peak | ripple mrad/s | join acc max | join jerk max | goal step rad/s | goal-arm max ticks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C: direct 30Hz, Acc50 (spec C/Q10) | 42.5 | 42.0 | 296 | 115 | 4.8 | 7.3 | 7.9 | 163 | 274 | 5.2 | 7.9 | 274 | 50.2 | 327 |
| LR: direct 30Hz, Acc254/max speed | 30.8 | 31.0 | 154 | 81 | 1.8 | 11.6 | 38.0 | 526 | 1339 | 15.8 | 38.0 | 1339 | 50.2 | 327 |
| LRi3: LeRobot ActionInterpolator x3, Acc254 | 31.0 | 31.2 | 154 | 84 | 1.6 | 9.5 | 38.0 | 380 | 1339 | 10.8 | 38.0 | 1339 | 50.2 | 327 |
| lin100, Acc50 | 42.0 | 41.7 | 297 | 101 | 5.7 | 7.3 | 7.9 | 143 | 278 | 4.4 | 7.9 | 278 | 50.2 | 327 |
| lin100, Acc254 | 30.3 | 30.8 | 166 | 64 | 2.2 | 9.1 | 38.0 | 381 | 1337 | 10.5 | 38.0 | 1337 | 50.2 | 327 |
| cubic100, Acc254 | 30.3 | 30.8 | 166 | 64 | 2.2 | 9.1 | 38.0 | 396 | 1337 | 10.9 | 38.0 | 1337 | 50.2 | 327 |
| naive switch (w=1) + lin100, Acc254 | 30.9 | 30.8 | 166 | 65 | 2.4 | 10.8 | 38.0 | 455 | 1337 | 11.4 | 38.0 | 1337 | 50.2 | 327 |
| E1: lin100 + board tracker, Acc254 | 35.0 | 35.6 | 254 | 66 | 3.3 | 8.7 | 24.2 | 199 | 671 | 7.6 | 19.7 | 476 | 3.7 | 146 |
| E1: lin100 + board tracker, Acc50 | 43.0 | 42.7 | 303 | 106 | 6.2 | 6.9 | 7.9 | 97.4 | 249 | 3.8 | 7.8 | 242 | 3.7 | 262 |
| E2: 30Hz rows + board interp + tracker, Acc254 | 34.5 | 35.5 | 250 | 61 | 2.7 | 8.2 | 22.4 | 188 | 569 | 7.7 | 19.7 | 569 | 3.4 | 128 |
| xfade + lin100 + tracker, Acc254 | 34.9 | 35.6 | 254 | 64 | 2.0 | 9.0 | 34.3 | 218 | 1332 | 7.8 | 21.0 | 1332 | 3.7 | 152 |
| E2: 30Hz rows + board interp + tracker, Acc150 | 35.8 | 36.6 | 262 | 67 | 3.2 | 8.0 | 17.8 | 159 | 530 | 6.6 | 17.0 | 500 | 3.4 | 154 |
| E2-ref: 30Hz rows + board interp + Ruckig, Acc254 | 38.9 | 36.7 | 264 | 98 | 6.3 | 16.9 | 36.5 | 447 | 1196 | 10.2 | 28.7 | 1158 | 4.0 | 157 |

**act / late+stall** (n = 8 sources per row)

| pipeline | err rms mrad | tool rms mm | tool p99 mm | lag ms | shape err mrad | acc p99 | acc peak | jerk p99 | jerk peak | ripple mrad/s | join acc max | join jerk max | goal step rad/s | goal-arm max ticks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C: direct 30Hz, Acc50 (spec C/Q10) | 16.9 | 9.3 | 32.0 | 109 | 4.3 | 3.7 | 7.8 | 156 | 262 | 5.0 | 7.8 | 262 | 17.3 | 257 |
| LR: direct 30Hz, Acc254/max speed | 12.1 | 7.7 | 24.8 | 80 | 2.6 | 6.7 | 28.5 | 408 | 1256 | 15.6 | 28.5 | 1256 | 17.3 | 169 |
| LRi3: LeRobot ActionInterpolator x3, Acc254 | 12.5 | 8.0 | 27.6 | 84 | 2.5 | 5.1 | 22.5 | 281 | 1145 | 10.1 | 22.5 | 1145 | 5.5 | 122 |
| lin100, Acc50 | 15.4 | 7.6 | 26.8 | 96 | 4.9 | 3.3 | 7.8 | 136 | 262 | 4.1 | 7.6 | 262 | 15.2 | 242 |
| lin100, Acc254 | 10.2 | 6.0 | 19.4 | 63 | 2.8 | 5.2 | 27.0 | 278 | 1083 | 9.9 | 27.0 | 1083 | 15.2 | 177 |
| cubic100, Acc254 | 10.1 | 6.0 | 19.4 | 63 | 2.8 | 5.3 | 27.1 | 301 | 1100 | 10.2 | 27.1 | 1100 | 15.8 | 178 |
| naive switch (w=1) + lin100, Acc254 | 11.6 | 6.4 | 21.3 | 64 | 3.5 | 6.8 | 32.6 | 357 | 1149 | 11.0 | 32.6 | 1149 | 26.5 | 253 |
| E1: lin100 + board tracker, Acc254 | 12.0 | 6.9 | 23.5 | 66 | 5.0 | 3.2 | 15.5 | 155 | 481 | 7.2 | 15.5 | 385 | 3.5 | 134 |
| E1: lin100 + board tracker, Acc50 | 16.5 | 8.4 | 28.9 | 101 | 7.4 | 2.6 | 7.7 | 88.8 | 220 | 3.5 | 7.7 | 220 | 3.5 | 249 |
| E2: 30Hz rows + board interp + tracker, Acc254 | 10.0 | 5.9 | 20.0 | 62 | 3.1 | 3.9 | 16.4 | 158 | 571 | 7.4 | 16.4 | 462 | 3.7 | 142 |
| xfade + lin100 + tracker, Acc254 | 11.5 | 6.5 | 22.1 | 64 | 4.7 | 3.8 | 31.8 | 176 | 742 | 7.4 | 27.9 | 517 | 4.3 | 171 |
| E2: 30Hz rows + board interp + tracker, Acc150 | 10.8 | 6.2 | 21.0 | 69 | 3.3 | 3.7 | 15.0 | 137 | 480 | 6.2 | 15.0 | 410 | 3.7 | 168 |
| E2-ref: 30Hz rows + board interp + Ruckig, Acc254 | 16.4 | 9.7 | 41.4 | 97 | 8.2 | 11.2 | 33.2 | 437 | 973 | 9.7 | 33.2 | 973 | 4.4 | 177 |

**act / normal** (n = 8 sources per row)

| pipeline | err rms mrad | tool rms mm | tool p99 mm | lag ms | shape err mrad | acc p99 | acc peak | jerk p99 | jerk peak | ripple mrad/s | join acc max | join jerk max | goal step rad/s | goal-arm max ticks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C: direct 30Hz, Acc50 (spec C/Q10) | 17.1 | 9.3 | 32.1 | 111 | 4.1 | 3.5 | 7.8 | 158 | 268 | 5.2 | 7.6 | 268 | 14.0 | 269 |
| LR: direct 30Hz, Acc254/max speed | 12.3 | 7.7 | 24.9 | 81 | 1.8 | 7.0 | 30.0 | 453 | 1251 | 15.8 | 30.0 | 1251 | 14.0 | 146 |
| LRi3: LeRobot ActionInterpolator x3, Acc254 | 12.6 | 8.0 | 26.4 | 84 | 1.6 | 5.3 | 29.3 | 295 | 1192 | 10.7 | 29.3 | 1192 | 6.6 | 157 |
| lin100, Acc50 | 15.4 | 7.5 | 28.3 | 96 | 4.7 | 3.2 | 7.7 | 136 | 262 | 4.4 | 7.5 | 262 | 12.7 | 249 |
| lin100, Acc254 | 10.1 | 5.9 | 20.5 | 64 | 2.2 | 5.1 | 26.2 | 290 | 1180 | 10.4 | 26.2 | 1180 | 12.7 | 156 |
| cubic100, Acc254 | 10.1 | 5.9 | 20.8 | 64 | 2.2 | 5.3 | 26.4 | 309 | 1181 | 10.8 | 26.4 | 1181 | 13.5 | 158 |
| naive switch (w=1) + lin100, Acc254 | 11.5 | 6.1 | 21.2 | 65 | 2.4 | 6.5 | 32.3 | 356 | 1136 | 11.3 | 32.3 | 1136 | 21.2 | 199 |
| E1: lin100 + board tracker, Acc254 | 11.1 | 6.3 | 22.3 | 66 | 3.3 | 3.3 | 24.2 | 147 | 671 | 7.6 | 13.7 | 476 | 3.7 | 146 |
| E1: lin100 + board tracker, Acc50 | 16.0 | 7.8 | 30.6 | 99 | 5.1 | 2.5 | 7.7 | 87.4 | 242 | 3.8 | 7.5 | 242 | 3.7 | 262 |
| E2: 30Hz rows + board interp + tracker, Acc254 | 10.2 | 5.9 | 20.3 | 61 | 2.6 | 3.2 | 12.2 | 144 | 569 | 7.6 | 11.7 | 569 | 3.2 | 128 |
| xfade + lin100 + tracker, Acc254 | 10.6 | 5.9 | 21.4 | 63 | 1.9 | 3.7 | 34.3 | 163 | 1332 | 7.8 | 21.0 | 1332 | 3.7 | 152 |
| E2: 30Hz rows + board interp + tracker, Acc150 | 11.1 | 6.2 | 21.2 | 67 | 3.2 | 3.0 | 12.1 | 131 | 530 | 6.5 | 12.0 | 500 | 3.2 | 154 |
| E2-ref: 30Hz rows + board interp + Ruckig, Acc254 | 18.3 | 8.4 | 30.0 | 98 | 6.3 | 10.7 | 35.1 | 390 | 1118 | 10.1 | 28.7 | 1118 | 4.0 | 157 |

**act / slow** (n = 8 sources per row)

| pipeline | err rms mrad | tool rms mm | tool p99 mm | lag ms | shape err mrad | acc p99 | acc peak | jerk p99 | jerk peak | ripple mrad/s | join acc max | join jerk max | goal step rad/s | goal-arm max ticks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C: direct 30Hz, Acc50 (spec C/Q10) | 16.0 | 9.3 | 30.9 | 106 | 4.1 | 3.8 | 8.1 | 170 | 365 | 5.1 | 8.5 | 327 | 11.2 | 281 |
| LR: direct 30Hz, Acc254/max speed | 12.1 | 7.8 | 24.6 | 80 | 2.6 | 6.9 | 29.4 | 453 | 1234 | 15.9 | 29.4 | 1234 | 11.2 | 161 |
| LRi3: LeRobot ActionInterpolator x3, Acc254 | 13.6 | 9.0 | 27.5 | 87 | 3.6 | 6.0 | 28.4 | 319 | 1121 | 10.3 | 28.3 | 1121 | 6.7 | 147 |
| lin100, Acc50 | 14.2 | 7.7 | 25.1 | 90 | 5.7 | 3.7 | 7.8 | 141 | 270 | 4.1 | 7.4 | 270 | 16.3 | 269 |
| lin100, Acc254 | 9.9 | 6.4 | 20.2 | 63 | 4.6 | 5.6 | 25.3 | 309 | 1077 | 9.7 | 24.3 | 1077 | 16.3 | 180 |
| cubic100, Acc254 | 9.9 | 6.4 | 20.2 | 63 | 4.6 | 6.1 | 25.0 | 333 | 1058 | 10.0 | 24.4 | 1058 | 16.6 | 185 |
| naive switch (w=1) + lin100, Acc254 | 10.0 | 6.5 | 20.6 | 63 | 4.6 | 6.2 | 27.8 | 335 | 1077 | 10.2 | 27.8 | 1077 | 22.2 | 221 |
| E1: lin100 + board tracker, Acc254 | 10.5 | 6.9 | 21.8 | 66 | 4.7 | 4.2 | 25.9 | 199 | 689 | 7.6 | 22.4 | 473 | 3.5 | 142 |
| E1: lin100 + board tracker, Acc50 | 14.7 | 7.9 | 25.9 | 93 | 5.9 | 3.1 | 7.9 | 112 | 272 | 3.7 | 7.9 | 258 | 3.5 | 271 |
| E2: 30Hz rows + board interp + tracker, Acc254 | 9.0 | 6.1 | 20.8 | 57 | 3.4 | 4.2 | 31.1 | 195 | 919 | 7.7 | 18.7 | 645 | 3.2 | 123 |
| xfade + lin100 + tracker, Acc254 | 10.2 | 6.7 | 21.9 | 66 | 4.6 | 4.5 | 29.2 | 206 | 695 | 7.6 | 22.8 | 535 | 4.0 | 155 |
| E2: 30Hz rows + board interp + tracker, Acc150 | 9.6 | 6.3 | 21.6 | 62 | 3.4 | 3.8 | 22.4 | 164 | 763 | 6.5 | 16.3 | 503 | 3.2 | 155 |
| E2-ref: 30Hz rows + board interp + Ruckig, Acc254 | 17.3 | 9.4 | 38.2 | 106 | 7.9 | 14.2 | 37.4 | 522 | 1244 | 10.4 | 32.8 | 1244 | 4.4 | 192 |

**act-te / local-te** (n = 8 sources per row)

| pipeline | err rms mrad | tool rms mm | tool p99 mm | lag ms | shape err mrad | acc p99 | acc peak | jerk p99 | jerk peak | ripple mrad/s | goal step rad/s | goal-arm max ticks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TE local: direct 30Hz, Acc50 | 16.3 | 9.0 | 28.9 | 104 | 3.5 | 2.3 | 7.8 | 111 | 263 | 4.8 | 8.7 | 266 |
| TE local: direct 30Hz, Acc254 | 11.8 | 7.6 | 23.3 | 79 | 1.2 | 4.6 | 16.8 | 325 | 995 | 15.4 | 8.7 | 150 |
| TE local + E2 tracker, Acc254 | 8.4 | 5.3 | 15.8 | 55 | 1.3 | 2.0 | 11.3 | 78.0 | 197 | 7.4 | 2.8 | 117 |

**perfect / far-start** (n = 6 sources per row)

| pipeline | err rms mrad | tool rms mm | tool p99 mm | lag ms | shape err mrad | acc p99 | acc peak | jerk p99 | jerk peak | ripple mrad/s | join acc max | join jerk max | goal step rad/s | goal-arm max ticks | inf-vs-tele rms mrad | inf-vs-tele p99 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C: direct 30Hz, Acc50 (spec C/Q10) | 50.3 | 49.5 | 305 | 119 | 6.9 | 7.4 | 8.5 | 193 | 272 | 5.0 | 8.5 | 262 | 50.0 | 326 | 38.2 | 210 |
| LR: direct 30Hz, Acc254/max speed | 35.7 | 35.7 | 150 | 80 | 2.1 | 13.1 | 38.0 | 571 | 1338 | 20.4 | 38.0 | 1338 | 50.0 | 326 | 28.0 | 31.7 |
| LRi3: LeRobot ActionInterpolator x3, Acc254 | 36.5 | 36.2 | 150 | 84 | 2.2 | 11.3 | 38.0 | 401 | 1338 | 12.2 | 38.0 | 1338 | 50.0 | 326 | – | – |
| lin100, Acc50 | 47.4 | 47.9 | 305 | 99 | 7.1 | 7.4 | 8.5 | 173 | 268 | 3.6 | 8.5 | 265 | 50.0 | 326 | 37.9 | 210 |
| lin100, Acc254 | 32.8 | 34.0 | 150 | 60 | 2.4 | 11.0 | 38.0 | 370 | 1333 | 9.7 | 38.0 | 1333 | 50.0 | 326 | 27.5 | 11.0 |
| cubic100, Acc254 | 32.8 | 34.0 | 150 | 60 | 2.3 | 11.3 | 38.0 | 393 | 1333 | 9.6 | 38.0 | 1333 | 50.0 | 326 | – | – |
| naive switch (w=1) + lin100, Acc254 | 32.8 | 34.0 | 150 | 60 | 2.4 | 11.0 | 38.0 | 370 | 1333 | 9.7 | 38.0 | 1333 | 50.0 | 326 | – | – |
| E1: lin100 + board tracker, Acc254 | 37.1 | 38.8 | 253 | 62 | 2.5 | 11.2 | 29.2 | 286 | 771 | 7.6 | 20.3 | 732 | 3.4 | 121 | 32.2 | 72.3 |
| E1: lin100 + board tracker, Acc50 | 48.5 | 49.1 | 312 | 101 | 7.2 | 7.2 | 8.7 | 171 | 279 | 3.3 | 8.7 | 279 | 3.4 | 208 | 38.8 | 225 |
| E2: 30Hz rows + board interp + tracker, Acc254 | 36.2 | 38.2 | 253 | 56 | 2.3 | 11.5 | 28.6 | 290 | 784 | 7.7 | 28.6 | 784 | 3.4 | 121 | 32.2 | 71.5 |
| xfade + lin100 + tracker, Acc254 | 37.1 | 38.8 | 253 | 62 | 2.5 | 11.2 | 29.2 | 286 | 771 | 7.6 | 20.3 | 732 | 3.4 | 121 | – | – |
| E2: 30Hz rows + board interp + tracker, Acc150 | 38.0 | 39.8 | 266 | 64 | 2.9 | 10.8 | 21.3 | 264 | 744 | 6.3 | 21.3 | 744 | 3.4 | 138 | 33.2 | 98.6 |
| E2-ref: 30Hz rows + board interp + Ruckig, Acc254 | 44.5 | 43.6 | 268 | 90 | 13.1 | 19.2 | 32.0 | 614 | 1055 | 11.4 | 30.5 | 1023 | 4.0 | 155 | – | – |

**perfect / late+stall** (n = 6 sources per row)

| pipeline | err rms mrad | tool rms mm | tool p99 mm | lag ms | shape err mrad | acc p99 | acc peak | jerk p99 | jerk peak | ripple mrad/s | join acc max | join jerk max | goal step rad/s | goal-arm max ticks | inf-vs-tele rms mrad | inf-vs-tele p99 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C: direct 30Hz, Acc50 (spec C/Q10) | 33.7 | 27.2 | 119 | 118 | 7.5 | 6.1 | 8.6 | 189 | 270 | 5.0 | 8.6 | 261 | 8.3 | 190 | 6.0 | 22.5 |
| LR: direct 30Hz, Acc254/max speed | 23.1 | 18.5 | 80.4 | 80 | 3.2 | 10.0 | 24.8 | 527 | 1013 | 20.4 | 24.6 | 920 | 8.3 | 125 | 6.2 | 23.3 |
| LRi3: LeRobot ActionInterpolator x3, Acc254 | 24.3 | 19.6 | 84.7 | 84 | 3.4 | 8.1 | 24.6 | 344 | 834 | 12.2 | 24.6 | 831 | 4.3 | 99.7 | – | – |
| lin100, Acc50 | 28.7 | 23.2 | 102 | 99 | 7.5 | 6.0 | 8.6 | 169 | 268 | 3.6 | 7.7 | 262 | 5.1 | 178 | 2.2 | 7.1 |
| lin100, Acc254 | 17.7 | 14.2 | 61.0 | 60 | 3.2 | 8.0 | 25.3 | 320 | 778 | 9.7 | 25.3 | 778 | 5.1 | 97.1 | 1.5 | 5.2 |
| cubic100, Acc254 | 17.7 | 14.2 | 61.1 | 60 | 3.1 | 8.3 | 26.0 | 345 | 868 | 9.6 | 26.0 | 780 | 5.1 | 98.1 | – | – |
| naive switch (w=1) + lin100, Acc254 | 17.7 | 14.2 | 61.0 | 60 | 3.2 | 8.0 | 25.3 | 320 | 778 | 9.7 | 25.3 | 778 | 5.1 | 97.1 | – | – |
| E1: lin100 + board tracker, Acc254 | 19.2 | 15.0 | 64.5 | 62 | 4.7 | 8.1 | 28.7 | 259 | 837 | 7.7 | 28.7 | 837 | 2.6 | 101 | 3.1 | 11.2 |
| E1: lin100 + board tracker, Acc50 | 29.4 | 23.8 | 105 | 100 | 7.9 | 6.4 | 8.7 | 165 | 278 | 3.4 | 8.7 | 268 | 2.6 | 177 | 3.7 | 14.9 |
| E2: 30Hz rows + board interp + tracker, Acc254 | 17.1 | 13.6 | 60.2 | 58 | 3.4 | 8.5 | 28.7 | 277 | 775 | 7.8 | 26.8 | 775 | 2.6 | 100 | 3.3 | 12.6 |
| xfade + lin100 + tracker, Acc254 | 19.2 | 15.0 | 64.5 | 62 | 4.7 | 8.1 | 28.7 | 259 | 837 | 7.7 | 28.7 | 837 | 2.6 | 101 | – | – |
| E2: 30Hz rows + board interp + tracker, Acc150 | 19.1 | 15.3 | 69.4 | 65 | 3.9 | 8.2 | 21.4 | 260 | 636 | 6.4 | 21.4 | 636 | 2.6 | 119 | 3.3 | 12.6 |
| E2-ref: 30Hz rows + board interp + Ruckig, Acc254 | 27.9 | 21.2 | 96.2 | 90 | 12.3 | 17.3 | 33.8 | 605 | 1049 | 11.4 | 33.6 | 965 | 3.7 | 138 | – | – |

**perfect / normal** (n = 6 sources per row)

| pipeline | err rms mrad | tool rms mm | tool p99 mm | lag ms | shape err mrad | acc p99 | acc peak | jerk p99 | jerk peak | ripple mrad/s | join acc max | join jerk max | goal step rad/s | goal-arm max ticks | inf-vs-tele rms mrad | inf-vs-tele p99 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C: direct 30Hz, Acc50 (spec C/Q10) | 33.6 | 27.1 | 119 | 117 | 6.7 | 5.7 | 8.5 | 189 | 272 | 5.0 | 8.5 | 262 | 8.3 | 196 | 5.6 | 21.2 |
| LR: direct 30Hz, Acc254/max speed | 23.0 | 18.5 | 80.3 | 80 | 2.1 | 9.6 | 26.1 | 519 | 1033 | 20.3 | 26.1 | 888 | 8.3 | 124 | 5.8 | 22.2 |
| LRi3: LeRobot ActionInterpolator x3, Acc254 | 24.3 | 19.5 | 85.1 | 84 | 2.2 | 7.7 | 24.6 | 337 | 834 | 12.1 | 21.1 | 742 | 4.4 | 100 | – | – |
| lin100, Acc50 | 28.5 | 23.0 | 102 | 99 | 6.7 | 5.5 | 8.5 | 167 | 265 | 3.6 | 8.5 | 265 | 3.4 | 163 | 1.1 | 4.1 |
| lin100, Acc254 | 17.6 | 14.1 | 61.3 | 60 | 2.3 | 7.4 | 25.0 | 301 | 761 | 9.5 | 20.1 | 761 | 3.4 | 92.6 | 1.2 | 4.4 |
| cubic100, Acc254 | 17.6 | 14.1 | 61.2 | 60 | 2.3 | 7.8 | 26.6 | 325 | 862 | 9.4 | 20.9 | 862 | 3.5 | 93.7 | – | – |
| naive switch (w=1) + lin100, Acc254 | 17.6 | 14.1 | 61.3 | 60 | 2.3 | 7.4 | 25.0 | 301 | 761 | 9.5 | 20.1 | 761 | 3.4 | 92.6 | – | – |
| E1: lin100 + board tracker, Acc254 | 18.2 | 14.6 | 64.1 | 62 | 2.4 | 7.7 | 29.2 | 251 | 771 | 7.5 | 20.3 | 732 | 2.6 | 96.0 | 1.8 | 6.4 |
| E1: lin100 + board tracker, Acc50 | 29.1 | 23.6 | 105 | 99 | 6.6 | 6.1 | 8.7 | 165 | 279 | 3.3 | 8.7 | 279 | 2.6 | 172 | 1.9 | 6.9 |
| E2: 30Hz rows + board interp + tracker, Acc254 | 16.8 | 13.5 | 60.6 | 56 | 2.2 | 7.6 | 28.6 | 254 | 784 | 7.6 | 28.6 | 784 | 2.6 | 101 | 2.7 | 10.2 |
| xfade + lin100 + tracker, Acc254 | 18.2 | 14.6 | 64.1 | 62 | 2.4 | 7.7 | 29.2 | 251 | 771 | 7.5 | 20.3 | 732 | 2.6 | 96.0 | – | – |
| E2: 30Hz rows + board interp + tracker, Acc150 | 18.8 | 15.3 | 69.5 | 64 | 2.8 | 7.4 | 21.3 | 242 | 744 | 6.2 | 21.3 | 744 | 2.6 | 121 | 2.7 | 10.4 |
| E2-ref: 30Hz rows + board interp + Ruckig, Acc254 | 28.9 | 21.8 | 91.0 | 89 | 12.0 | 17.3 | 32.0 | 612 | 1055 | 11.3 | 29.5 | 1024 | 3.4 | 129 | – | – |

**perfect / slow** (n = 6 sources per row)

| pipeline | err rms mrad | tool rms mm | tool p99 mm | lag ms | shape err mrad | acc p99 | acc peak | jerk p99 | jerk peak | ripple mrad/s | join acc max | join jerk max | goal step rad/s | goal-arm max ticks | inf-vs-tele rms mrad | inf-vs-tele p99 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C: direct 30Hz, Acc50 (spec C/Q10) | 34.4 | 27.7 | 121 | 119 | 7.8 | 6.2 | 8.6 | 192 | 269 | 5.1 | 8.3 | 269 | 8.3 | 205 | 6.5 | 23.6 |
| LR: direct 30Hz, Acc254/max speed | 23.7 | 18.8 | 76.8 | 80 | 4.8 | 10.1 | 30.8 | 535 | 1114 | 20.5 | 30.8 | 1033 | 8.3 | 130 | 6.3 | 22.9 |
| LRi3: LeRobot ActionInterpolator x3, Acc254 | 24.8 | 19.8 | 85.0 | 84 | 3.3 | 8.1 | 24.6 | 340 | 722 | 12.2 | 24.6 | 722 | 4.4 | 102 | – | – |
| lin100, Acc50 | 29.1 | 23.4 | 102 | 99 | 7.2 | 5.9 | 8.6 | 171 | 264 | 3.6 | 7.6 | 260 | 3.4 | 169 | 1.7 | 6.1 |
| lin100, Acc254 | 18.0 | 14.5 | 62.5 | 60 | 2.7 | 7.9 | 22.8 | 312 | 831 | 9.8 | 22.1 | 739 | 3.4 | 96.1 | 1.3 | 5.1 |
| cubic100, Acc254 | 18.1 | 14.6 | 62.6 | 60 | 2.6 | 8.1 | 24.3 | 347 | 949 | 9.8 | 21.9 | 762 | 3.4 | 96.1 | – | – |
| naive switch (w=1) + lin100, Acc254 | 18.0 | 14.5 | 62.5 | 60 | 2.7 | 7.9 | 22.8 | 312 | 831 | 9.8 | 22.1 | 739 | 3.4 | 96.1 | – | – |
| E1: lin100 + board tracker, Acc254 | 18.8 | 15.1 | 66.5 | 62 | 2.5 | 8.0 | 28.9 | 264 | 769 | 7.8 | 23.2 | 485 | 2.8 | 104 | 2.3 | 8.4 |
| E1: lin100 + board tracker, Acc50 | 29.9 | 24.1 | 106 | 101 | 7.0 | 6.4 | 8.7 | 168 | 281 | 3.4 | 7.9 | 267 | 2.8 | 182 | 2.6 | 9.7 |
| E2: 30Hz rows + board interp + tracker, Acc254 | 18.7 | 14.7 | 63.7 | 59 | 5.1 | 8.9 | 31.6 | 287 | 950 | 7.8 | 19.8 | 649 | 3.4 | 120 | 4.1 | 15.3 |
| xfade + lin100 + tracker, Acc254 | 18.8 | 15.1 | 66.5 | 62 | 2.5 | 8.0 | 28.9 | 264 | 769 | 7.8 | 23.2 | 485 | 2.8 | 104 | – | – |
| E2: 30Hz rows + board interp + tracker, Acc150 | 20.8 | 16.4 | 72.9 | 66 | 5.5 | 8.4 | 21.5 | 267 | 684 | 6.4 | 17.1 | 617 | 3.4 | 136 | 4.1 | 16.6 |
| E2-ref: 30Hz rows + board interp + Ruckig, Acc254 | 29.9 | 23.1 | 91.6 | 92 | 14.6 | 18.2 | 32.7 | 632 | 1269 | 11.4 | 28.2 | 1077 | 3.2 | 117 | – | – |

**teleop / tele** (n = 6 sources per row)

| pipeline | err rms mrad | tool rms mm | tool p99 mm | lag ms | shape err mrad | acc p99 | acc peak | jerk p99 | jerk peak | ripple mrad/s | goal step rad/s | goal-arm max ticks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| T-C: relay 100Hz direct, Acc50 (spec B TELEOP) | 30.5 | 24.7 | 107 | 98 | 7.3 | 5.8 | 8.6 | 194 | 269 | 5.3 | 4.3 | 166 |
| T-LR: relay 100Hz direct, Acc254 | 18.7 | 15.1 | 62.3 | 60 | 2.2 | 8.1 | 25.5 | 358 | 875 | 16.3 | 4.3 | 96.9 |
| T-E: relay 100Hz + board tracker (vff diff), Acc254 | 20.1 | 16.3 | 70.6 | 64 | 3.1 | 8.8 | 30.5 | 288 | 768 | 9.3 | 2.8 | 104 |
| T-E: relay 100Hz + board tracker (vff diff), Acc50 | 31.8 | 25.8 | 113 | 103 | 7.1 | 6.6 | 8.8 | 181 | 288 | 4.3 | 2.8 | 187 |
| T-E: relay 100Hz + board tracker (vff diff), Acc150 | 22.2 | 18.0 | 80.2 | 71 | 3.6 | 8.4 | 22.0 | 274 | 783 | 7.7 | 2.8 | 126 |

holds per run (median, max): act/far-start: 0, 0; act/late+stall: 1, 1; act/normal: 0, 0; act/slow: 2, 4; perfect/far-start: 0, 0; perfect/late+stall: 1, 1; perfect/normal: 0, 0; perfect/slow: 2, 3
