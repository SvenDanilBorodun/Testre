# Zero-trust timing review: timestamp-based frame selection vs LeRobot's loop (Sonnet 5.5, effort xhigh, 2026-11-30)

The first review of this question, before `PROPOSAL.md` existed. The reviewer could not write a report file (sub-agents return text), so the conductor saved its final message here verbatim in substance. Its probes are in `scratch/timing-review/` beside this file (copied from the session scratchpad).

CONFIRMED = observed (command, test or line named); PLAUSIBLE = argued from code; REFUTED = shown false.

**A harness bug it made and fixed:** its first adversarial run looked up stream items by list position instead of by index, which produced a fake "48 % of frames misaligned after a camera dropout". It traced one case and fixed `sim_lib.edu_frames`; every number below is from the fixed harness. The simulator is its own; it imported only `capture_timeline.py`, unmodified (sha256 `5b312e65…`, equal to the copy in `physical-ai-server-opi:2.41.2`).

## 1. Verdict

1. The sampler is correct as implemented: about 60 adversarial scenarios, no invariant failed (slots strictly increasing, R non-decreasing, nothing from the future, state and action at or before R, the chosen frame never stepping back). CONFIRMED.
2. Against a model of LeRobot 0.5.1's loop it removes repeat/skip aliasing and keeps the timeline exact: at 1.5 ms camera jitter 0 % repeats/skips against LeRobot's mean 2 % + 2 % per take (bimodal: 7 of 24 takes above 2 % excess, up to 17 % each); at 4–8 ms jitter 0.01–4 % against 5–12 %. CONFIRMED in simulation, not on hardware.
3. The advantage is conditional: it holds only while stamp-only noise stays below about 6.5 ms SD; above that it is worse than LeRobot's loop. The real Windows stamp jitter (rig gate G3) is unmeasured.
4. It costs things LeRobot's loop does not: arm state and action are taken at the image's time (a repeated camera frame duplicates the arm sample); inference sees an image about 20 ms older relative to the state than the dataset does; a camera stamp clock stepping backward goes unflagged.
5. "Better for learning" is not demonstrated: every difference is tens of milliseconds (about 0.3–1.5° at 0.5–1 rad/s), against 60–140 ms of unmeasured image latency. Only an A/B training run on the same raw rig data can decide.

## 2. Findings

**F1 (major). Training and inference no longer see the same kind of observation.** CONFIRMED by simulation and code reading; size on a rig PLAUSIBLE.
- Recording: `SlotSampler.decide_due` — the image at its mapped stamp time R, state/action the newest at or before R.
- Inference (`_inference_timer_callback`, `_cloud_inference_tick_body` / `_cloud_build_obs`): `communicator.get_latest_data()` — cameras paired by `_pick_synced_camera_msgs` (15 ms slop, 8-deep ring, newest-first walk-back), follower the latest message. KNOWN-ISSUES C3 accepts this.
- `infer_cmp.out`, 30 takes of 10 s, skew = state time minus true image content time:

  | Case | Train (slot sampler) | Inference |
  |---|---|---|
  | 1 camera, 30 Hz | mean 67.0, SD 3.3 ms | mean 86.6, SD 11.0 (+19.5 ms) |
  | 2 cameras, 30/30 Hz | mean 72.9, SD 9.4, p95 94.7 | mean 98.5, SD 23.7, p95 141.9, max 320.6 |

- A LeRobot-loop dataset has mean 74.6, SD 9.6 and LeRobot's inference reads the same way, so it matches by construction. The old EduBotics recorder (latest cached message at a tick) matched inference exactly (86.6 / 11.0); round 5 broke that identity.
- The picker serves a non-newest image on 27.6 % of ticks, 2+ frames old on 3.7 %, 3+ on 1.1 % (up to 5 frames, ≈ 167 ms); its copy agrees with the real method (extracted by AST) on 3000 random rings (`f65_equiv.py`).
- KNOWN-ISSUES G3's "LeRobot's `read_latest()` has the same convention and so does inference, so training and inference agree" is half right: the pipeline latency is shared, the frame-age jitter (uniform over one frame, mean ≈ 17 ms) is removed from the dataset only. REFUTED as stated.

**F2 (major). The advantage rests on an unmeasured property.** CONFIRMED in simulation.
- `camera_bridge.py` stamps `time.time_ns()` after `cap.read()` returns, in a Python thread of the GUI; `timeBeginPeriod(1)` is set (granularity ≈ 1 ms); quantising stamps to 15.6 ms was harmless in its probe.
- `stamp_sweep.out` (40 takes per row, noise on the stamp only):

  | Stamp-only noise SD (ms) | 0–4 | 5 | 6 | 8 | 10 | 15 |
  |---|---|---|---|---|---|---|
  | Sampler excess repeats+skips | 0.00–0.08 % | 0.50 % | 2.38 % | 12.2 % | 25.7 % | 47.9 % |

  LeRobot's loop stays at 4.8 % throughout; break-even ≈ 6.5 ms. With noise shared by arrival and stamp the sampler stays ahead up to ≈ 10 ms. The repo's own G3 table agrees in kind. The owner's bar (SD ≤ 4 ms) is inside the break-even; no rig has been shown to meet it.

**F3 (medium). Arm data is sampled at the image's time.** CONFIRMED.
- `_decide` sets `r` to the largest chosen image time; `fol`/`lea` are the newest at or before it, so a repeated image repeats state and action.
- `arm_dup_probe.out`, frames whose state and action equal the previous frame: 29 Hz camera 3.3 %, 27 Hz 10 %, 25 Hz 16.7 %, 20 Hz 33 %, 15 Hz 50 %; with two cameras the faster carries R (0 %). Arm-time increments SD 4.9 ms clean, 7–10 ms at 4–6 ms jitter (LeRobot 0.3 ms).
- The tower camera needs only ≥ 10 Hz (`MIN_MODE_FPS`) and reports `fps_low` below 27 while streaming, so such a take silently carries duplicated arm labels.

**F4 (medium). The follower is driven differently at inference than in the data.** PLAUSIBLE; needs a rig. Teleop: `time_from_start = 0` at 100 Hz (`joint_trajectory_command_broadcaster.cpp:336`). Inference and cloud: `time_from_start = 1.5/fps` ≈ 50 ms (`data_converter.set_action_duration_from_fps`), re-sent every 33 ms. *(The later critic showed the servos run a time-based profile, `Drive Mode 4`; see REVIEW-CRITIC.md Blocker 1.)*

**F5 (minor, documented as m3).** A backward step of a camera's stamp clock (−0.05 … −0.45 s) misaligns ≈ 61 frames (skew off by 50–200 ms, 2.7–3 % repeat/skip pairs) with no warning; −1.0 s is flagged as a gap. Forward steps and rate errors up to 10 000 ppm are harmless; one absurd stamp (1e19) shifts the map by 0.5 s for up to 2 s.

**F6 (minor, new).** A 0.1–0.5 s dropout leaves ≈ 5 spurious repeat/skip pairs: the rate series resets only at gaps > 0.5 s (`RATE_RESET_GAP_S`), the phase predictor drifts (`dark_debug.out`); the 0.25 s gap rule does not fire.

**F7 (held).** `decide_due` mean 0.04 ms / p99 0.06 / max 0.13 ms per tick on an M-series host (`perf_probe.out`; the Pi unmeasured). A 0.3 s process stall loses nothing, 0.6 s loses 11 slots (warned), 1.0 s 23 (gap, re-record). A follower-stream stall ≥ 0.6 s trips the gap rule. A camera falling to 15–22 Hz gives only honest repeats.

## 3. Train/inference consistency
Not consistent in image–arm alignment (F1); consistent elsewhere (same conversion functions; the JPEG layer at both ends). One camera: inference image +19.5 ms older; two cameras: +25.6 ms, SD × 2.5, tail to 320 ms. Action execution differs (F4). The cloud's re-plan every 5 steps with a 0.7 blend is not how ACT was trained (noted, out of scope).

## 4. Round-5 numbers
- Reproduced: `test_capture_timeline.py` + `test_record_slot_tick.py` 72 passed; `record_fsm_smoke.py` in `physical-ai-server-opi:2.41.2` with the real LeRobot 0.5.1 writer (`lerobot_record.py`, `camera_opencv.py` md5-equal to tag v0.5.1): `slot_sampler_take` 300/300 frames, 0 repeats/skips/lost (cameras 29.97/30.02 Hz, 3 ms jitter, a 300 ms stall). The two `shutdown_*` scenarios fail only because that image predates `ros_shutdown` (version skew).
- Not reproducible here: the "before" (350–451 of 600, 10–24 % repeats, 2.8–4.3 s timeline error) and "after" (600/600, 24–46 ms) figures — their end-to-end harness is not in the repo.
- Refuted for a host that keeps up: "LeRobot's loop … 0.7–1.2 s error per 10 s" (pacing bounds the error to about one frame: mean per-take max 12 ms, worst 35; 49/68 ms with a +0.45 % loop-period error). A 0.7–1.2 s error needs a loop 7–12 % slower than its fps.
- Newer LeRobot samples the same way (local checkout v0.5.1+104 commits and GitHub main: observe → teleop → send → add_frame → paced wait; cameras by `read_latest()`).

## 5. Silent dataset risks, ranked
1. Windows stamp quality and camera pipeline latency unmeasured (G3): decides whether the sampler helps; sets a 60–130 ms image-vs-state offset in every dataset.
2. The train/inference observation mismatch (F1), incl. the two-camera stale tail.
3. Follower lag differing between teleop and policy (F4).
4. Arm labels duplicated, quantised and jitter-coupled (F3), worst for a camera below fps in low light.
5. Camera clock steps and single bad stamps (F5).
6. Spurious pairs after 0.1–0.5 s dropouts (F6).
7. Lost slots leave no filler frame and no per-frame real time (same as a slow LeRobot pass).

## 6. Improvements it proposed, ranked
1. Sample state/action on the slot grid with linear interpolation (≈ 30 lines; `improve_probe.out`). *(The later architect found arm data at the slot instant without interpolation better; see PROPOSAL.md §3.)*
2. Bound the F65 walk-back to one frame, or let inference use the slot rule.
3. Close G3 on real rigs, then a runtime guard that falls back above ≈ 5 ms stamp SD.
4. Detect clock steps in `ClockMap` (stamp vs arrival deltas differ > 20 ms → reset and warn).
5. Reset the camera rate series at gaps ≥ 0.1 s.
6. Measure follower lag under teleop vs policy and align `time_from_start`.
7. A reduced simulator in CI as a second oracle.
8. The decisive experiment: log raw streams, build datasets three ways, train ACT identically, compare offline then task success.

## 7. Native plan (specs B/C)
Real `ClockMap` fed follower-style streams (`native_clockmap_probe.out`): steady 0.07 ms max error; 1000 ppm crystal 0.21 ms; 3 ms USB jitter + 2 ms tail 0.39 ms; an engine stall of 0.3 or 3.0 s changes nothing; a board restart needs the reset on a decreasing `board_us` (0.5 s error without, 1.4 ms with) — the spec's rule is necessary as written; an arm-link stall of 1.0 s gives a 0.5 s error (the `MAX_LAG_S` clamp) and 3.0 s a 3 s error, both detected by the gap rule. The leader mid-point stamp is fine unless the USB driver buffers (CH343/FTDI latency timers; B-BENCH-TELEOPLAG measures). The native plan changes neither F1 nor F3.

## 8. Not verifiable here
Windows MSMF stamp jitter and exposure-to-read latency (G3); `usb_cam` stamping on the Pi; follower response to `time_from_start` 0 vs 50 ms; training impact (the A/B); the original round-5 harness; `decide_due` on a Pi; USB adapter buffering and ESP32 crystal error; QPC across Windows processes.

## 9. Probes
`pytest` of the two sampler test files (72 passed); `record_fsm_smoke.py` in the opi 2.41.2 image (`smoke_opi_2.41.2.log`); `compare.py`, `infer_cmp.py`, `f65_equiv.py`, `f65_debug.py`, `adversarial.py`, `integrity_probe.py`, `armlink_stall_probe.py`, `dark_debug.py`, `fps15_debug.py`, `arm_dup_probe.py`, `stamp_sweep.py`, `perf_probe.py`, `native_clockmap_probe.py`, `improve_probe.py` (all with `.out` beside them); LeRobot read with `git show v0.5.1:` and GitHub main.
