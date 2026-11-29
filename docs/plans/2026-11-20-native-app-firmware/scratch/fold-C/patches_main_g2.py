import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')

# ---------- §3.1 ----------
d.rep("""| Arm-link client API and dev IPC (B14), soft board (B08) | SPEC-B §8.2–§8.8 as revised on 2026-11-25 (heartbeat §8.5, `traj` §8.6, clock mapping §8.7) | only `arm_bridge/link_adapter.py` changes; `link_iface.py` is C's | C4-09, C5-01 … C5-04, C6-01 |""",
"""| Arm-link client API and dev IPC (B14), soft board (B08) | SPEC-B §8.2–§8.11 as its revision 4 states them (the seam terms of `scratch/fold-seam.md`, FINAL 2026-11-28; §12.2 M21–M30 lists what revision 4 changed for C) | only `arm_bridge/link_adapter.py` changes; `link_iface.py` is C's | C4-09, C5-01 … C5-04, C6-01 |""")
d.rep("""| S1–S5, S-J (sandbox) | AppContainer + Job + named pipes pass as a standard user | confirm the failure, then the owner decides O11 (Blockly only, WASM, …): C6-02 … C6-04 are replaced, never silently weakened | C6-02, C6-03, C6-04, C7-01 (JDK) |""",
"""| S1–S5, S-J (sandbox) — **with the additions F-26 asks of spec B's spikes**: the container reads its runtime in a PER-USER layout only after a package-SID grant; the data pipe in the container's named-object namespace with the SDDL of C6-02; what the memory limit does to CPython and to the JVM; the Job's UI limits; `asyncio.run()` and `socket.socketpair()` inside a container; an LPAC variant recorded in S5 | AppContainer + Job + named pipes pass as a standard user, in both install layouts | confirm the failure, then the owner decides O11 (Blockly only, WASM, …): C6-02 … C6-04 are replaced, never silently weakened; on ONE PC where the broker's self-test fails, text programs are refused there and Blockly works (C6-03) | C6-02, C6-03, C6-04, C7-01 (JDK) |""")
d.rep("""| S7 (stack imports and records), S8 (size) | the curated cp313 lock works on the embeddable CPython; **CONFIRMED today only that it RESOLVES** (97 packages, numpy 2.2.6, opencv-python-headless 4.13.0.92, no torchcodec) | a missing wheel → another version inside LeRobot's range; the embeddable layout breaks DLL loading → the full python.org layout | C4-01, C7-01 |""",
"""| S7 (stack imports and records), S8 (size) | the curated cp313 lock works on BOTH interpreter bases of `python.pin` (python.org's embeddable 3.13.17 for the unsigned pilot, python-build-standalone 3.13.x for signed releases — owner R10) with the VC++ runtime shipped app-locally; **CONFIRMED only that the pins RESOLVE and that every named pin has a cp313 `win_amd64` wheel** (P15, P35) | a missing wheel → another version inside LeRobot's range; the embeddable layout breaks DLL loading → python-build-standalone's layout for the pilot too, which needs the owner (it reverses R10) | C4-01, C7-01 |""")
d.rep("""| S16 (MSMF in the headless OpenCV wheel) | one OpenCV provider for every process | the capture process alone gets `opencv-python` in its own site directory | C4-10 |""",
"""| S16 (camera capture through Media Foundation) — **revision 3's default is REFUTED at the source**: `opencv-python-headless` is built with `-DWITH_MSMF=OFF` | the capture process has its own site directory with the FULL `opencv-python` at the WSL GUI's pin (5.0.0.93 today); the engine keeps the headless wheel; S16 CONFIRMS that MSMF captures there as a standard user | a finding for the owner; `EDUBOTICS_CAMERA_BACKEND=dshow` stays the diagnostic rollback it is today, never a silent fallback | C4-10 |""")
d.rep("""| S10 (Daten with a concurrent reader), S9 (paths) | quiesce the sidecar's readers + retry is enough | generation directories + a pointer file, inside `hub_sync.swap_in` / `recover` | C5-05 |""",
"""| S10 (Daten with a concurrent reader), S9 (paths) — **S10 must run with real-time protection ON and a FOREIGN process holding one mp4 and one parquet open, for at least 200 swaps** (GitHub's Windows image has Defender's real-time scanning disabled, so a plain CI pass cannot see the problem) | on Windows a dataset is swapped by generation directories and an atomically replaced pointer file — no directory rename (NTFS refuses one while any file inside is open) | the two-step swap with our own readers quiesced and a bounded retry, its residual written down (an owner information) | C5-05 (+ a `SCHOOL-PC` row with the school's scanner) |""")
d.rep("""| S11 (timer jitter) | `time.sleep` ticker + `timeBeginPeriod(1)` + throttling opt-out meets the bar spec B records | a high-resolution waitable timer behind `runtime/timer.py::_wait_until` | C4-04, C5-01 |""",
"""| S11 (timer jitter) | `time.sleep` as the only pacing wait (already a high-resolution waitable timer on CPython 3.13) + `timeBeginPeriod(1)` and the throttling opt-out PER PROCESS (robot tier, capture) meets the bar spec B records | a dedicated deadline thread per periodic lane and a raised priority class, behind `runtime/timer.py::_wait_until` | C4-04, C5-01 (+ a `SCHOOL-PC` measurement with the window minimised and on battery) |""")
d.rep("""| S12 (a second Windows account) | 401, no data | fix in `zones.py` before anything else ships | C4-07 |""",
"""| S12 (a second Windows account) — **extended (F-11): another account binds `0.0.0.0:P` and `[::]:P`, before and after the station; a second bind of `127.0.0.1:P` by the same and by another account, with and without `SO_REUSEADDR`** | 401, no data; our exclusive `127.0.0.1:P` listener cannot be taken or shadowed, and the host only ever navigates to the IP literal and the reported port | fix in `zones.py` / `net.py` before anything else ships | C4-06, C4-07 |""")

# ---------- §3.2 ----------
d.rep("""1. **R-1 State stream.** Follower position, velocity, signed load fraction, per-servo status, torque
   mask, mode / command source, latch mask, board time (64-bit µs) and PC arrival (monotonic ns), in
   order, no duplicates, at the rate spec B measures; nothing lost across an engine stall of 2 s
   (`SOURCE_STOPPED_S`). *Met* (`on_follower`).""",
"""1. **R-1 State stream.** Follower position, velocity, signed load fraction, per-servo status, torque
   mask, mode / command source, latch mask, board time (64-bit µs) and PC arrival (monotonic ns), in
   order, no duplicates, at the rate spec B measures; nothing lost across an engine stall of 2 s
   (`SOURCE_STOPPED_S`). *Met* (`on_follower`). Since spec B's revision 4: every sample carries
   `boot_id` (a board restart is visible in the data, which is what resets the clock mapping), and a
   read in which a servo did not answer is never delivered — the engine sees a gap, never a frozen
   angle (the arm link counts it as `partial_samples`).""")
d.rep("""6. **R-6 Torque** on with `Goal = Present` seeding, off always; a refusal carries a code and the
   German sentence. *Met* (`energise`, `torque_off`, `Result.sentence_de`).""",
"""6. **R-6 Torque** on with `Goal = Present` seeding, off always; a refusal carries a code and the
   German sentence. *Met* (`energise`, `torque_off`, `Result.sentence_de`). The boot energise's retry
   is the ENGINE's (C4-09, F-18): retryable `read`, `read_after_energise`, `not_probed`, `busy` three
   times 1.0 s apart; physical `edge`, `wrongway` shown at once; once more whenever the board's probe
   heals.""")
d.rep("""9. **R-9 Discovery verdicts** for the System page: follower found / not provisioned / unconverted,
   leader found / missing, port busy, app too old, firmware too old. *Met* (`on_link_state`,
   `firmware_info`).""",
"""9. **R-9 Discovery verdicts** for the System page: follower found / not provisioned / unconverted,
   leader found / absent / lost, port busy, a silent port, app too old, firmware too old. *Met*
   (`on_link_state`, `firmware_info`). **A missing leader is a verdict, not an error** (owner R6):
   `follower='ok', leader='absent'`, code `leader_absent`; `leader_ok` / `leader_lost` follow a leader
   that is plugged in or pulled later; `teleop_prepare()` and `teleop_on()` answer `leader_absent`.""")
d.rep("""11. **R-11 One starter, one client.** The station starts the process; the robot tier is the client;
    a scan with the robot tier down uses its own short-lived process. *Compatible* with "one client at
    a time; restart = new process + new authkey".""",
"""11. **R-11 One starter, one client.** The station starts the process; the robot tier is the client;
    with the robot tier down the STATION is the one client of a short-lived arm-link process of its
    own — for discovery, and to switch the torque off when the tier is dead or hung at „Stoppen"
    (owner R7). *Met* by spec B's revision 4: ONE pre-connected duplex pipe per arm-link process,
    created by the station and handed to both children (no name, no listener, no authkey); a new
    client needs a new arm-link process and a new pair, so the arm link and the robot tier restart as
    a pair.""")
d.rep("""    `setpoint_lost` latch ENDS the run through the node's one `_end_inference` with a German sentence
    (conductor's decision).""",
"""    `setpoint_lost` latch ENDS the run through the node's one `_end_inference` with a German sentence
    (conductor's decision, confirmed by the owner 2026-11-25).
16. **R-16 Stops the board decides without the engine are states the engine can read.** *Met* by spec
    B's revision 4, each a latch that only `clear_latch` clears and C clears only inside a student's
    activation: `RESTART_HOLD` (the board restarted and adopted a held arm), `STOP_KEY` (the HAT's
    BOOT key: stop and hold, owner R4; `clear_latch` is refused `stop_key_held` while it is pressed),
    `IDLE_TORQUE_OFF` (300 s without a heartbeat: torque off, owner R5 — the arm is limp when the app
    comes back, and the engine does not energise it by itself), `COLLISION` (C5-03).
17. **R-17 A firmware update is a long, streamed call**, outside the 2.0 s request timeout and never
    on the heartbeat group. *Met* (`firmware_update` with `FW_UPDATE_TIMEOUT_S` = 120 s, a progress
    callback, an update-only session, the arm link's own confirm).""")
d.save()
