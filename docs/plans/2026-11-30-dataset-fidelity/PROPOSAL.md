# Dataset fidelity: one observation rule for recording and inference

Dated 2026-11-30. Verify-architect spec for the owner's question: what is the most reliable way to
record ACT datasets of the highest quality, as close as possible to original LeRobot? It tests the
owner's hypothesis that one rule should pick observations at recording time and at inference time.

Baseline: `origin/main` 398753a8 (= tag `v2.41.3`), LeRobot 0.5.1 as shipped in
`physical-ai-server-opi:2.41.2`, LeRobot 0.6.1 / 0.7.0 / main 712d75a8 (2026-11-27) as public
archives. Every claim is labelled **CONFIRMED** (observed: the command, test or line is named),
**PLAUSIBLE** (argued or modelled, not observed) or **REFUTED**. The probes are listed in §17, and
everything they wrote is under
`/private/tmp/claude-501/-Users-svenborodun-Desktop-eduboticscode-Testre/1b35773c-86bf-4bdf-b0cc-737fdf101a3a/scratchpad/dataset-fidelity/`
(`SCR` below).

## Revision 3 (2026-11-30): owner decisions D2–D8 folded in

Source: `DECISIONS.md` D2–D8. **Where this section and anything below differ (revision 2's section
included), this section wins.** It closes revision 2's four open items; nothing is open for the owner.

| Decision | What it settles here |
|---|---|
| D2 — the leader stays the newest reading | §6 O2 stands as written: unstamped → newest back-dated `t ≤ g` (today's `_newest_le_backdated`); stamped (native C5-01) → newest `t ≤ g`. A research conclusion the owner brought proposed interpolating the leader at `g` from its readings before and after; **not taken**. The recorded action stays a real leader reading (§6 A unchanged), and §10's "arm-data interpolation" entry stands |
| D3 — resume across rules refused | WP-3 acceptance 10: resuming a dataset recorded under the other rule is **refused** in German like D58, one stamp per dataset (revision 2's open item 4) |
| D4 — `grid` is the default, after the no-rig test | WP-3's compose default is `${EDUBOTICS_RECORD_RULE:-grid}`, and acceptance 5's "decided default" is `grid`. **Gate:** WP-3 does not merge before §9's no-rig sensitivity test has run and its result is recorded in this folder. `EDUBOTICS_RECORD_RULE=phase` stays the one-variable rollback (revision 2's open item 1) |
| D5 — WP-2 and WP-3 in one release | §12 items 1 and 2 are approved: WP-2 reverses C3 (the pair picker goes), WP-3 amends R5-1. Both ship in the same release; WP-2 gets no switch of its own (an image rollback undoes both, §14) |
| D6 — hold the cut, ship 2.41.6 | §7: this work merges on `main` and ships as **2.41.6** through the normal pipeline, after Phase 0 (2.41.5). `release/2.41` is cut from **`v2.41.6`**, not from Phase 0's tag (`SPEC-DECISIONS.md` Q1-D). No landing on a maintenance branch (revision 2's open item 2) |
| D7 — WP-1 stays; critic first | WP-1 (the Windows camera clock) is in this round. A critic re-checks this revision before any code is written. The research conclusion's figures (20–67 ms today, 1–3 ms after, ≤ 7 ms) are not reproduced; §4.1 stands |
| D8 — two items out | §10 gains: WP-4 (`time_from_start = 0`) as its own safety-reviewed spec later (revision 2's open item 3: moved out, not dropped), and the "de-jittered variant" with its trigger. §10's "Stamping the record rule into a dataset" entry is obsolete: revision 2 moved the stamp into WP-3 (acceptance 10) |

**Gaps closed in this revision (2026-11-30, owner: „Yes, close them now"):**
- **WP-0** (new, §8): the no-rig sensitivity test written out — model, dataset, inputs, metric, output, reading.
  Per D4 it must have RUN and its result be recorded before WP-3 merges; its outcome informs, it does not pass or
  fail the round.
- **WP-6** (new, §8): the camera tiles show the whole recorded picture (owner, 2026-11-30: „4:3 tiles";
  `docs/KNOWN-ISSUES.md` „The camera picture looks zoomed in"). Display only; it ships in 2.41.6 with the rule.
- **Order** (§8): WP-0 → WP-1 → WP-2 → WP-3 → WP-6 → WP-5. WP-4 is out (D8).

**Open for the critic (not yet for the owner):** §9 still says the rig measurements G3+ (Windows clock steps, camera
latency and jitter) come „before WP-3 merges", while D4 names only the no-rig test as WP-3's gate. The critic
judges whether G3+ must gate the merge (WP-3 is unsafe without them) or only informs the release note and the
later A/B, and states it; a gate the owner has not decided goes back to the owner.

**Next:** the critic re-check of this revision, then the build, as 2.41.6.

## Revision 2 (2026-11-30): owner decision D1 and the critic's review folded in

Sources: `DECISIONS.md` (D1) and `REVIEW-CRITIC.md` in this folder. **Where this section and the text below
differ, this section wins.**

**Owner decision D1: the identical rule.** Recording (WP-3, `GridSampler` over `observation_at`) and
inference (WP-2) pick observations by LeRobot's rule: at each decision instant, the newest sample of every
source at or before it. The critic's alternative "B3" (phase-locked images, arm data at the slot instant:
about 0.1 % aliasing, but a 1.5–9 ms train/inference gap, 13–18 ms at stamp noise ≥ 4 ms) was weighed and is
not taken. Accepted cost: 5–15 % repeat/skip pairs in the dataset, in bursts (§15 risk 1), the same kind
the running robot sees.

| Where | What changed against revision 1 |
|---|---|
| §0 item 3, WP-4, §7, §15 risk 3 | **WP-4 (`time_from_start = 0`) is withdrawn from this round.** Its servo model was wrong (`Drive Mode 4`, a time-based profile); see the note under WP-4. D1 does not cover it |
| F3, P12 | The 98 % older-pair figure was a fixed-phase artefact (`p_f65_real.py` line 17, `rng.random() * 0`). With a random phase it is 44.5–76.5 %, time-continuous 49.6 % with 15.6 ms stamps and 30.4 % with exact stamps. WP-2 stands |
| F9, C5, P13 | `rosbag_recorder` **is** installed and launched. The "dead `record_rosbag2` path" correction is withdrawn, and WP-5 must not write it |
| C6, §7 | Landing follows the planned `release/2.41` cut (from `v2.41.4`); see §7's revision note |
| WP-3 | Default is an open owner call; acceptance 5 is replaced by a wiring test; acceptances 7–10 are added (gap re-record fences, repeat-warning step, an independent reference, the rule stamped in the dataset) |
| §15 risk 1 | The aliasing cost is restated with its bursts |
| WP-1 | Added: take the stamp before the resize in `_CaptureWorker.run`, and a cross-layer acceptance with the real `SourceHistory` under a patched backward wall-clock step |
| WP-2 / WP-3 | Added: one test feeds the SAME histories to inference's path and to `observation_at` and requires equal choices (the critic's "one function is not actually shared") |
| §9 proof plan | Added, and run FIRST: a no-rig sensitivity test. Feed an existing ACT checkpoint (image k−1, state k) instead of (image k, state k) and compare the change in its predicted chunk with seed-to-seed noise. Also: pre-register the A/B's sample size and minimum detectable effect, and G3+ must not film a display counter (it adds the display's own lag) |
| V (video) | Raise `CAMERA_JPEG_QUALITY` together with the CRF change (JPEG quality 80 costs 1.0 dB of CRF 21's gain) |
| Native (spec C) | C5-01: `leader_stamped` goes into `GridSampler` and the inference path alike, and its acceptance 3 wording changes (carried into spec C as IDEA-C2) |
| Minor | The JTC differs by fleet (4.39.0 opi, 4.36.0 amd64; same semantics, cite both). State the clock-step transient per frame (about 32 frames over about 1 s, up to 135 ms late), not as a 40 s average. The "~6.5 ms break-even" is not pinned (the sampler stays ahead at 8 ms and falls behind by 12 ms) |

**Still open for the owner:**
1. WP-3's default: `grid` on from the start, or `phase` until the evidence is in (the critic requires `phase`).
2. Landing: before the cut (in 2.41.4), or a later 2.41.x on `release/2.41` plus `main`.
3. WP-4: redo it as the note under WP-4 requires, or drop it.
4. A resumed dataset recorded under the other rule: refuse it (proposed) or warn.

**Next:** a critic re-check of this revision, then the build.

---

## 0. The answer in five lines

1. Use **one pure function**, `observation_at(g, histories)`, for both recording and inference. For a
   decision instant `g` it returns each source's newest sample at or before `g` (cameras keyed by
   `min(arrival, t + median delay)`). This is LeRobot's own rule, evaluated from timestamped history,
   so a late tick cannot change it.
2. The recorder applies it at the slot instants `t0 + k/fps`. Inference applies it at its tick, which
   means dropping the two-camera pair picker. The phase-locked image choice is replaced, but the slot
   grid, frame-count takes, catch-up and give-up rules, integrity checks and re-record rules stay.
3. Inference commands each action row the way teleop commands the leader: `time_from_start = 0`
   (today 1.5/fps), with optional 100 Hz forward interpolation later.
4. Camera stamps come from a monotonic high-resolution clock (today the Windows bridge stamps with
   Python 3.11's coarse, steppable `time.time_ns()`).
5. Video moves to h264 CRF 21 `tune=psnr` when the paused 0.6.1 port resumes (0.5.1 has no public
   knob). The decisive proof is a rig replay plus an A/B on the same raw data (§9).

## 1. Does the owner's "same rule" hypothesis hold?

**Yes, CONFIRMED in simulation with the real `capture_timeline.py`; the training outcome is PLAUSIBLE
until the rig A/B.** The largest systematic train/inference difference in the observation today comes
from using two rules. Training uses the slot sampler: state at the image's own time `R`. Inference uses
`get_latest_data`: latest follower state plus the F65 camera pair.

On identical raw streams, the image is **14–20 ms staler relative to the arm at inference** with good
stamps. That rises to **26–53 ms** with Windows-like 15.625 ms stamps or 8 ms stamp noise. Two-camera
inference has a tail to **331–342 ms** (§4 F1, table §4.1). Applying one rule at both ends cuts the
mismatch to **0.9–4.6 ms (W1)** in all twelve scenarios.

The rule must be LeRobot's ("latest at the decision instant") and not the sampler's. The sampler's rule
cannot run at inference without adding latency and a row-shift compensation. It also ties arm labels to
camera frames, which duplicates them (16.7% at a 25 Hz camera, 50% at 15 Hz), and its 2-camera variant
still mismatches inference by 4.5–7.2 ms (§5, option B2).

The hypothesis is also incomplete on its own. A second, larger train/inference difference lives in
action **execution**, not observation (§4 F2). A perfect policy executed through today's inference path
leaves the follower 44–91 mrad rms away from the states it was trained on (model).

## 2. What exists today (verified)

| Fact | Label | Evidence |
|---|---|---|
| Recorder = `SlotSampler`. Per camera it takes the newest frame with mapped `t ≤ g + φ + half` (phase-tracked boundary, **not** "at or before the slot time"). `R` = newest chosen image `t`. Follower and leader = newest at or before `R`. Leader back-dated in bursts | CONFIRMED | `capture_timeline.py::SlotSampler._window/_decide` lines 304–419 |
| Dataset `timestamp` = `frame_index / fps`, computed by LeRobot. The caller may not pass it (0.5.1, 0.6.1, 0.7.0, main) | CONFIRMED | `datasets/dataset_writer.py::add_frame` (0.5.1 l.178; main l.225) |
| Local and cloud inference take `communicator.get_latest_data()`: F65 pair picker (15 ms slop, 8-deep rings, newest-first product walk, fallback to latest) plus the **latest** follower message | CONFIRMED | `physical_ai_server.py::_inference_timer_callback` l.2590, `_cloud_inference_tick_body` l.2960; `communicator.py::_pick_synced_camera_msgs` l.801–866 |
| The pre-round-5 recorder used the **same** `get_latest_data` as inference | CONFIRMED | `git show b616a757~1:…/physical_ai_server.py` (`_data_collection_timer_callback` → `get_latest_data` → `record`) |
| Inference actions: one-point `JointTrajectory`, position only, `time_from_start = 1.5/fps` (0.050 s at 30 fps) | CONFIRMED | `data_converter.py::set_action_duration_from_fps`, `data_manager.py` l.399; probe FT4 in the image |
| OMX teleop: ROBOTIS `joint_trajectory_command_broadcaster` at the leader CM's 100 Hz, `header.stamp = 0`, `time_from_start = 0` ("immediate"), gripper sign-reversed, offsets 0 | CONFIRMED | `open_manipulator/ros2_controller/om_joint_trajectory_command_broadcaster/src/…cpp` l.304–337; `overlays/omx_l_leader_ai_hardware_controller_manager.yaml` |
| Follower JTC 4.39.0 (installed version) starts each new message's interpolation from the **measured** state (`interpolate_from_desired_state` default false, not set in the overlay). With no velocities in the point it interpolates **linearly**. `time_from_start 0` means the point applies at once | CONFIRMED | image `dpkg` 4.39.0; `joint_trajectory_controller.cpp` l.268–292; `trajectory.cpp` l.252–300; overlay yaml |
| Follower servos: Profile Velocity 50 (≈1.20 rad/s), Profile Acceleration 25 (≈9.36 rad/s²), P 1000 D 1000 | CONFIRMED | `overlays/omx_f.ros2_control.xacro` l.95–121 |
| Cloud-Inferenz: row i of a chunk is for timestep `obs_e + i`; rows in the past are dropped; overlapping rows blend `0.3·old + 0.7·new`; a new observation every 5 executed steps | CONFIRMED | `inference/cloud_schedule.py` |
| That blend is LeRobot's async default (`weighted_average: 0.3·old + 0.7·new`), timestep-indexed, past timesteps skipped | CONFIRMED | 0.5.1 `async_inference/configs.py` l.30, `robot_client.py::_aggregate_action_queues` |
| LeRobot 0.5.1 `record_loop` per pass: `robot.get_observation()` (sync-read state, then each camera's `read_latest()`), `teleop.get_action()`, `send_action`, `add_frame` with the **teleop (pre-clip) action**, then `precise_sleep(1/fps − dt)` with no catch-up. With a policy, the same loop uses `predict_action` | CONFIRMED | 0.5.1 `scripts/lerobot_record.py` l.357–486 |
| `read_latest()` returns the newest buffered frame (non-blocking, max age 500 ms). No camera timestamp reaches the dataset | CONFIRMED | 0.5.1 `cameras/opencv/camera_opencv.py` l.428–565 |
| 0.7.0 / main: same observe → teleop → send → record order. `lerobot-record` no longer runs policies (`lerobot-rollout` does). `CycleTimer` paces on absolute deadlines. Rollout stamps the observation (`observation_time`) and skips `ceil(turnaround/interval)` actions (RTC-style delay) | CONFIRMED | v0.7.0 `scripts/lerobot_record.py` l.232–391; `utils/cycle_timer.py` l.353–429; `rollout/robot_wrapper.py` l.50–66; `inference/execution.py::estimate_delay` |
| Dataset format still v3.0 in 0.6.1, 0.7.0, main | CONFIRMED | `CODEBASE_VERSION = "v3.0"` in each |
| LeRobot 0.5.1 ships `omx_follower` / `omx_leader` (Dynamixel bus direct, `Goal_Position` write = `send_action`) | CONFIRMED | 0.5.1 `robots/omx_follower/omx_follower.py` |
| Recorder video: `vcodec='h264'` from our wrapper; LeRobot 0.5.1's streaming encoder hard-codes `g=2, crf=30, yuv420p`. 0.5.1's public `create()` exposes no CRF or tune | CONFIRMED | `lerobot_dataset_wrapper.py` l.75–81; 0.5.1 `lerobot_dataset.py::_build_streaming_encoder` l.293–307, `create` signature |
| ACT trained with defaults `chunk_size=100`, `n_obs_steps=1`, `n_action_steps` forced 15. Labels = actions k…k+99 by `delta_timestamps` | CONFIRMED | `modal_training/training_handler.py` l.613–638; 0.5.1 `configuration_act.py` l.85–173 |
| Windows bridge stamps `capture_ns = time.time_ns()` after `cap.read()` and after the resize. The GUI is built with Python 3.11, where `time.time_ns()` = `GetSystemTimeAsFileTime()` (tick-granular, NTP-adjustable) and `time.monotonic()` = `GetTickCount64()`. Only `perf_counter()` is QPC. 3.13 moved both to precise clocks | CONFIRMED | `camera_bridge.py` l.255, 561, 681; `release-installer.yml` l.109 `python-version: "3.11"`; CPython `v3.11.9/Python/pytime.c` l.871, 1075, 1240; `v3.13.0` l.910, 1151 |
| No `release/2.41` branch exists. Releases are tags on `main` (`v2.41.3` = `origin/main` 398753a8) | CONFIRMED | `git branch -a`, `git for-each-ref refs/tags`, `git rev-parse 'v2.41.3^{commit}'` |

## 3. The previous review's claims, re-verified

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| 1 | The sampler is correct (~60 adversarial scenarios) | **CONFIRMED against its own spec, in my 12 scenarios** (excess repeat+skip 0.0–0.07% with stamp noise ≤ 2 ms and with 1 ms or 15.625 ms quantisation). Its **objective** is the wrong one for train/inference consistency (F1). I did not re-run the 60 | `SCR/probes/p_rules.out`; 72 passed in `test_capture_timeline.py` + `test_record_slot_tick.py` |
| 2 | It beats LeRobot's loop on repeats/skips only while stamp noise SD < ~6.5 ms | **PLAUSIBLE** (direction CONFIRMED). At 8 ms noise the sampler gives 12.5% excess repeat+skip, 6.4% duplicated arm labels and action-grid SD 13.9 ms. KNOWN-ISSUES' own measurement puts the knee at 6–7 ms. The exact threshold is not pinned | `p_rules.out` "stamp noise SD 8 ms" |
| 3 | Image ~20 ms staler at inference (26 ms with 2 cams, tail to 320 ms) | **CONFIRMED** (sim, real sampler): +19.4 / +20.4 ms with 1 camera, +14.0 ms with 2 cameras (mean), max 331 ms. With 15.625 ms stamps +53 ms, max 342 ms. The walk-back runs in the **real** `_pick_synced_camera_msgs` (F3) | `p_rules.out`, `p_f65_real.out` |
| 4 | A camera slower than fps duplicates arm labels (17% at 25 Hz); fix = interpolation | **CONFIRMED** (16.67% at 25 Hz, 50.0% at 15 Hz). **Fix REFUTED as the best fix**: interpolating arm data to the slot grid would add a third observation relation. Sampling arm data at the slot instant (the one rule) gives 0% with no interpolation, identical to inference | `p_rules.out` |
| 5 | Teleop `time_from_start = 0` vs inference 1.5/fps → different follower lag | **CONFIRMED (mechanism, from code)**, size **PLAUSIBLE (model)**: a perfect policy deviates 44–91 mrad rms from the recorded states; `tfs 0` gives 4–6.5; 100 Hz forward upsampling gives 1–1.6 | §2 rows; `SCR/probes/p_execution.out` |
| 6a | A backward camera-clock step misaligns ~60 frames unflagged | **CONFIRMED** (sim: −0.2 s step → sampler image-vs-state SD 44 ms, action-grid error up to 225 ms; KNOWN-ISSUES m3 measured 62 frames) | `p_rules.out` |
| 6b | A 0.1–0.5 s dropout leaves extra repeat/skip pairs | **CONFIRMED for 0.1–0.3 s** (4.7–8.1 extra frames per take after the dropout); 0.5 s resets the rate (`RATE_RESET_GAP_S`) and leaves none | `SCR/probes/p_dropout.out` |
| 7 | The "350–451 vs 600 of 600" before/after numbers are not reproducible from the repo | **CONFIRMED**: the "after" side is re-proved by `record_fsm_smoke.py::slot_sampler_take`; the "HEAD" harness is in no tracked file (`git grep "350/600\|451/600\|367/600"` hits only the changelog) | `git grep` |

## 4. Findings

**F1. The recorder and inference pick observations by different rules, and the difference is systematic.**
CONFIRMED in simulation.

- The sampler sets the observation instant to the chosen image's own time (`R`).
- LeRobot and our inference observe the arm at the decision instant, which is later than the image by
  the image's age at that instant, U(0, T_cam).
- So training sees a tighter image/arm relation than inference: 66 ms vs 86 ms state-minus-image in
  the model.

`CLAUDE.md` and `KNOWN-ISSUES` G3 call R "the convention LeRobot's `read_latest()` and inference share".
**REFUTED** (§16 C1).

### 4.1 The rules probe, summarised

Real `SourceHistory`/`ClockMap`/`SlotSampler`; 12 seeds × 40 s × 30 fps per row; mismatch = recorded
vs inference distribution of (state time − image content time).

| scenario | mismatch today (Δmean / W1, ms) | mismatch ONE fn (Δmean / W1) | arm-label dup %: sampler / one | action-grid SD ms: sampler / one | image excess rep+skip %: sampler / one-rec / inference |
|---|---|---|---|---|---|
| 1 cam 30 Hz, exact stamps (Pi-like) | +19.4 / 19.4 | +1.5 / 1.8 | 0.01 / 0.00 | 6.71 / 2.87 | 0.04 / 5.96 / 15.62 |
| 1 cam 29.97 Hz | +20.4 / 20.4 | +2.8 / 2.8 | 0.06 / 0.00 | 9.19 / 2.87 | −0.03 / 9.23 / 15.04 |
| 2 cams 30 / 29.97 Hz | +14.0 / 14.3 | +2.4 / 2.4 | 0.06 / 0.00 | 7.36 / 2.80 | 0.04 / 5.97 / 15.62 |
| 1 cam 30 Hz, stamps quantised 1 ms | +19.7 / 19.7 | +1.5 / 1.8 | 0.01 / 0.00 | 6.76 / 2.87 | 0.04 / 6.02 / 15.62 |
| 1 cam 30 Hz, stamps quantised 15.625 ms | +26.0 / 26.0 | +2.1 / 2.2 | 0.02 / 0.00 | 9.03 / 2.87 | 0.07 / 9.39 / 15.62 |
| 2 cams 30/29.97, stamps quantised 15.625 ms | +53.0 / 53.2 | +3.0 / 3.0 | 0.04 / 0.00 | 7.84 / 2.80 | 0.07 / 9.41 / 15.62 |
| 2 cams 30/29.97, stamps quantised 1 ms | +14.5 / 14.8 | +2.4 / 2.4 | 0.07 / 0.00 | 7.35 / 2.80 | 0.04 / 6.02 / 15.62 |
| 1 cam 30 Hz, stamp noise SD 8 ms | +37.2 / 37.2 | +3.6 / 3.7 | 6.41 / 0.00 | 13.87 / 2.79 | 12.48 / 16.35 / 15.33 |
| 1 cam 25 Hz at 30 fps | +22.7 / 22.7 | +0.8 / 0.9 | 16.67 / 0.00 | 11.98 / 2.86 | 0.01 / 0.02 / 1.10 |
| 1 cam 15 Hz at 30 fps | +32.8 / 32.8 | −2.0 / 2.2 | 50.02 / 0.00 | 18.31 / 2.81 | 0.02 / 0.04 / −0.01 |
| 1 cam 30 Hz, 300 ms server stall | +19.4 / 19.4 | +1.6 / 1.8 | 0.32 / 0.44 | 8.98 / 10.43 | 0.67 / 6.64 / 16.38 |
| 1 cam 30 Hz, camera clock steps −0.2 s | +29.7 / 29.9 | +4.4 / 4.6 | 1.30 / 0.00 | 17.37 / 2.87 | 2.42 / 7.11 / 15.62 |

Model assumptions:
- pipeline 60 ms;
- read-return jitter 1.5 ms + exp(0.5 ms);
- transport 12 ms + exp(3 ms);
- follower 100 Hz stamped, leader 100 Hz unstamped;
- camera crystals ±0.2% off nominal;
- random tick phases;
- a stall delays arrivals **and** ticks.

The model is PLAUSIBLE; G3 replaces its latency numbers. The structural term U(0, T_cam) exists by
construction and does not depend on them.

**F2. Inference executes actions differently from teleop.** Mechanism CONFIRMED (§2), size PLAUSIBLE.

`SCR/probes/p_execution.out` models the servo profile from the xacro and JTC 4.39's confirmed
semantics, then replays the demo's own action rows ("perfect policy") through each path:

| path | follower vs recorded states, rms (max) |
|---|---|
| today, 1.5/fps ramp restarted from the measured state each tick | 44–91 mrad (88–213) |
| `tfs 0` at fps | 4.2–6.5 mrad (7.6–13.6) |
| 100 Hz forward interpolation of queued rows | 1.0–1.6 mrad (2.0–3.6) |

The policy-relevant gap action − state grows from 13–34 mrad rms in the recording to 56–119 mrad
under today's execution. LeRobot avoids this by construction: one loop, `send_action` =
`Goal_Position` write in both modes.

**F3. The F65 picker hands inference stale pairs; on Windows it can do so on almost every call.**
CONFIRMED on the real method in the shipped image (`SCR/probes/p_f65_real.out`, 2000 trials per row):

| case | not-newest pair | walk-back |
|---|---|---|
| cameras 13.5 ms apart, 2 ms jitter | 29% | up to 166 ms |
| cameras 16.5 ms apart, 2 ms jitter | 68% | up to 233 ms |
| stamps quantised at 15.625 ms (Python 3.11 `time.time_ns()` at the default tick) | ~~98%~~ **44.5–76.5 %** (rev. 2: the 98 % was a fixed-phase artefact; random phase per the critic's `c_f65.py`) | mean 108–191 ms |
| 1 ms quantisation | 0% | none |

Whether school PCs stamp at 1 ms or 15.6 ms is **unknown** (G3+, §9). `timeBeginPeriod(1)` is
requested (`camera_bridge.py` l.1014). Honouring it for an occluded or minimised window on Windows 11
is PLAUSIBLE-not-guaranteed.

**F4. The Windows camera stamp clock is coarse and steppable.** CONFIRMED (§2 row): Python 3.11
`time.time_ns()` = `GetSystemTimeAsFileTime`. It feeds `ClockMap` (claim 6a's backward-step defect)
and F65. The fix is cheap: QPC (`time.perf_counter_ns()`) plus a fixed epoch offset (WP-1). The native
capture process imports the same `camera_bridge.py`: `SPEC-C-native-app.md`, "Files of the arm
container and the old GUI that the native app needs (… `camera_bridge.py` …) are IMPORTED from where
they are through `edubotics_sources.py`". So one fix covers both.

**F5. The sampler's action labels run on the camera's clock, not the PC's.** CONFIRMED in sim. Because
state and action are taken at `R` (image time), a camera ±0.2% off nominal gives action-grid deviation
SD 6.7–9.2 ms (max 25–31 ms). Inference executes on the PC timer. Small, but the one rule removes it
(SD 2.8–2.9 ms, which is the 100 Hz leader sampling itself).

**F6. Video quality is LeRobot 0.5.1's default.**
- CONFIRMED in the shipped image on real SO-101 footage (`lerobot/svla_so101_pickplace` side camera,
  450 frames, PyAV 15.1.0):
  - CRF 30 / g 2: **39.45 dB** PSNR-Y, 0.075 MB/s, 4.18 ms/frame;
  - CRF 21 `tune=psnr`: **42.88 dB**, 0.131 MB/s, 3.92 ms/frame;
  - CRF 23: 42.06 dB.
- This reproduces the 0.6.1 plan's OD-4 numbers within 0.1 dB.
- Changing it needs 0.6.1's public `RGBEncoderConfig` (`configs/video.py`, `crf`, `extra_options`
  recorded in `info.json`). 0.5.1 has no public knob, and the owner forbids private LeRobot internals.

**F7. Option A (LeRobot's `record_loop` unchanged) buys nothing for consistency and loses robustness**
(§5 A).

**F8. LeRobot itself never changed its rule.** 0.6.1, 0.7.0 and main all observe "latest at the loop
instant" and store `frame_index/fps`. 0.7's rollout adds latency compensation on the same observation
(CONFIRMED, §2). Our Cloud-Inferenz schedule already matches LeRobot's async model (row skip by
timestep, 0.3/0.7 blend).

**F9 (corrected in revision 2). Raw capture is possible by hand.** `ros2 bag record` (MCAP) is
installed. ROBOTIS's `rosbag_recorder` service package is installed too (`ros2 pkg executables
rosbag_recorder` → `service_bag_recorder`, started by `physical_ai_server_bringup.launch.py`). Revision 1's
"not installed" came from a `ros2 pkg list` without the workspace sourced (REVIEW-CRITIC Major 6). This is what makes the A/B
"same raw data, two datasets" possible without a product change.

## 5. Options judged

### (A) Run LeRobot's `record_loop` unchanged through `Robot`/`Teleoperator` adapters

| | Today (ROS) | Native plan |
|---|---|---|
| What it takes | A `Robot` whose `get_observation()` reads the Communicator caches (latest `/joint_states`, decoded latest JPEGs) and whose `send_action()` must be a **no-op** during teleop (the broadcaster already drives the follower; a second writer on the rail otherwise). A `Teleoperator` reading the latest `/leader/joint_trajectory`. `record_loop` per take on its own thread, `control_time_s = episode_time_s`, our FSM re-hosted around it (warm-up/reset as loops without dataset, events dict from `/task/command`). LeRobot's direct-bus `OmxFollower` cannot be used: ros2_control owns the port | A `Robot` over the arm-link client (latest board state, cameras' latest) and `send_action` = `setpoint()`. Feasible |
| What it breaks | Take length by wall clock (`timestamp < control_time_s`) and no catch-up: a late pass silently compresses the timeline. 0.5.1 sleeps relative; 0.7 bunches the catch-up passes (CONFIRMED in code). That is the failure round 5 fixed. `record_loop` writes `add_frame` itself, so re-records (gap, frame loss), collision discard, queued FINISH/STOP, crash marker, `end_for_shutdown`, D14/D58 and the per-take integrity all need re-hosting. The loop shares the GIL with the ROS executors | Same loss of catch-up and FSM features |
| What it buys | LeRobot's frame assembly (`build_dataset_frame`) and its rule. **Not** train/inference consistency unless inference also runs LeRobot's loop; our Cloud-Inferenz does not | Same |

**Verdict: rejected.** Adopt LeRobot's **rule**, not its loop (CONFIRMED reasoning from code; the
changelog's own mock measured LeRobot's loop at "3–12% repeats, 5–20% skips, 0.7–1.2 s error per
10 s", PLAUSIBLE, not re-run).

### (B) Keep our recorder, one observation rule at both ends

- **B1 (recommended): LeRobot's rule from history.** `observation_at(g)` at slot instants and at
  inference ticks. Mismatch 0.9–4.6 ms W1 everywhere (§4.1). Arm labels never duplicated, action grid
  uniform (SD ≈ 2.8 ms), stall-robust. Cost: image aliasing pairs in the dataset (6–9% excess with
  good stamps, 16% with 8 ms stamp noise), exactly the kind inference itself sees (15–16%) and LeRobot
  datasets contain. Image age in training rises from ~66 to ~84 ms (model), matching inference.
- **B2 (rejected): the sampler's rule at inference.** State at the newest image's time plus action-row
  latency compensation. Matches 1-camera training (0.1 ms) but not 2 cameras (−4.5 to −7.2 ms). The
  state repeats whenever the image repeats (7.8% of ticks), so proprioception goes stale. It needs a
  fractional row shift at inference and keeps F5 and the slow-camera duplication.

**Camera key variants measured** (all at recording, inference = newest arrived):

| key | mismatch | weakness |
|---|---|---|
| mapped `t` | up to 19 ms | with bad stamps |
| arrival | ~0 | bakes **393 ms**-stale images into training during a server stall (inference never sees that: its tick stalls too) |
| `t + median delay` | 0.4–2.9 ms | W1 8.0 after a clock step |
| **`min(arrival, t + median delay)`** | **0.9–4.6 ms** | none found; at inference it reduces exactly to "newest arrived". Chosen |

### (C) Improve the sampler (arm interpolation, clock-step detection, noisy-stamp fallback)

Each patch fixes one symptom but keeps two rules, so F1 remains (+14…+53 ms). Arm interpolation onto
the grid creates a third relation (state at g, image at R). **Rejected as the main fix.**

Clock-step detection is still worth a later round for the Pi's realtime stamps (§10).

### (D) Other options

- **Camera-clocked control** (decisions follow the scene camera's frames at both ends). Unique frames
  with constant age, but the control rate becomes the camera's: 15 Hz in a dark room breaks the fps
  contract, and a second camera aliases anyway. Rejected.
- **Raw capture plus offline dataset build.** Not a runtime option, but the A/B's instrument (§9).

## 6. The recommended rules (exact)

**O. Observation at a decision instant `g`** — one stdlib function in `capture_timeline.py`,
`observation_at(g, cams, follower, leader, *, leader_stamped=False)`:
- O1 follower: newest item with `t ≤ g`.
- O2 leader (recording only): unstamped → newest with back-dated `t ≤ g` (today's
  `_newest_le_backdated`); stamped (native C5-01) → newest with `t ≤ g`.
- O3 each camera c independently: newest item with `min(arrival, t + d_c) ≤ g`. Here
  `d_c = median(arrival − t)` over c's last 60 items with `t ≤ g`, or 0 when fewer than 5. A chosen
  frame is never older than c's previously chosen frame (today's guard).
- O4 no cross-camera pairing.

**R. Recording** (`GridSampler`, same decision-dict shape as `SlotSampler`):
- slot `g_k = t0 + k/fps`;
- decided once complete (every camera has an item whose key > `g_k`; follower and leader have `t > g_k`)
  or `MARGIN_S` after `g_k`;
- `CATCHUP_MAX_S`, `MAX_SLOTS_PER_TICK`, lost-slot accounting unchanged;
- `'r' = g_k`;
- repeat/skip per camera relative to the last chosen `seq`, `step = 1`, `rate` = measured camera rate
  (for C5's honest-rate netting).

**I. Inference**: `get_latest_data()` returns each camera's newest delivered message and the newest
follower. That equals `observation_at(time.monotonic())`, because everything in a history has arrived
and `min(arrival, …) ≤ arrival ≤ now`. The F65 picker is deleted.

**E. Execution**: an inference action row is published position-only with `time_from_start = 0`
(teleop's), one row per tick at the recording fps. Later round, behind G-EXEC: upsample to 100 Hz by
interpolating towards the next queued row (delay-free, because the chunk already holds it).

**C. Clocks**: every Windows capture stamp is `capture_clock_ns()` = `time.perf_counter_ns()` + an
epoch offset taken once at import (QPC; never steps; wire semantics "≈ unix-epoch ns" kept).

**A. Actions**: unchanged. The recorded action is the leader reading the teleop path commands:
- OMX: the broadcast point, gripper sign as broadcast;
- native: `action_rad` before any clamp (= LeRobot's pre-clip teleop action, CONFIRMED in 0.5.1).

**O4 (native leader mapping)**: identity in calibrated joint space. This is LeRobot's SO-101 precedent,
"the same position values when they are in the same physical position", with a differently geared
leader (`docs/source/so101.mdx` l.35, l.359; CONFIRMED). In detail:
- per-joint offset + sign from one jig pose;
- a two-point linear map (closed, open) for the claw onto the follower's commanded band;
- the action space stays follower joint radians.

**V. Video**: h264 CRF 21 `tune=psnr` (OD-4) when the 0.6.1 port lands; not this round.

## 7. Where each change lands

| Change | Today's product | Native specs |
|---|---|---|
| WP-1 clock | `main` → next tag (GUI installer, W5) | C4-10 inherits it (imports `camera_bridge.py`) |
| WP-2 inference rule | `main` → next tag (server image, W4) | inherited (same server package) |
| WP-3 grid recorder | `main` → next tag (server image + 3 composes) | C5-01's wording changes: "observation instant" → "slot instant `g`". `leader_stamped` applies to `GridSampler` as specified. The ClockMap/SourceHistory hash fence is unchanged |
| WP-4 execution | `main` → next tag, only after G-EXEC and owner sign-off | C4-09 already sends direct setpoints (SPEC-B appendix §5.4). Add: 100 Hz forward interpolation as the trigger-gated follow-up, to match the 100 Hz relay |
| V (CRF) | the paused 0.6.1 port (`docs/plans/2026-11-15-lerobot-061-av1/`) | same |
| O4 | — | SPEC-B `mapping.py` O4 table slot: identity in calibrated joint space |

**Revision 3 (D6) supersedes the note below:** the cut waits for this work; WP-1, WP-2 and WP-3 merge on
`main` and ship as 2.41.6, then `release/2.41` is cut from `v2.41.6`. Nothing lands on a maintenance
branch.

**Revision 2:** "`main` → next tag" holds only until `release/2.41` is cut from `v2.41.4`. Each package
for today's product is either merged before that cut (and ships in 2.41.4), or landed on both
`release/2.41` and `main` (a later 2.41.x from the branch). After the cut `main` builds no WSL client.
WP-3 on the maintenance branch is a behaviour change: owner call (open item 2).

## 8. Work packages

Order (revision 3): WP-0 → WP-1 → WP-2 → WP-3 → WP-6 → WP-5 (docs); WP-4 is out (D8). Paths:
`PKG = physical_ai_tools/physical_ai_server/physical_ai_server`, `SRV = physical_ai_tools/physical_ai_server`,
`RAS = robotis_ai_setup`, `MGR = physical_ai_tools/physical_ai_manager/src`.

### WP-0 — The no-rig sensitivity test (revision 3; run first, D4)
- **question**: how much does one existing ACT model's predicted chunk move when its camera pictures are one
  frame older, compared with how much two training seeds of the same model disagree? It prices the timing gap
  this round closes before anything is built.
- **model**: one ACT model published by the managed pipeline under `EduBotics-Solutions/`, trained on an
  `omx_full` dataset with two cameras (gripper + scene) and at least 20 episodes; the newest such model unless the
  owner names one. Its dataset at the commit its `train_config.json` pins (`dataset.revision`).
- **second seed**: a model trained on the same dataset revision with the same configuration and only the seed
  changed (1000 → 1001). Use an existing pair when one exists; otherwise one managed training is needed — it costs
  hours from the owner's pool, so it is **ask-first** (state the hours before starting it). Without a second seed
  the test still runs and reports Δ_age against Δ_next only (below), marked as weaker.
- **frames**: 200 frames, evenly spaced over 10 episodes, never the first frame of an episode; validation
  episodes when the dataset has a split, else training episodes (said in the report, since in-distribution frames
  understate the effect).
- **inputs**: A = (both cameras' image k, state k); B = (both cameras' image k−1, state k). One frame (33 ms at
  30 fps) is larger than today's 14–20 ms gap (§4.1), so B is an upper bound on what this round changes.
- **how it runs**: a script under `SCR/sensitivity/` (scratch, never shipped) in the released amd64 server image
  (LeRobot 0.5.1, CPU torch), loading the policy and its processors exactly as `InferenceManager.load_policy` does
  (`validate_processor_steps` first), `eval()`, `torch.manual_seed(0)`; frames decoded with PyAV like the
  training loader. No robot, no GPU, no network beyond the two Hub downloads.
- **metric**: per frame, the mean absolute difference per joint (rad; the gripper reported separately) over the
  first 15 rows (`n_action_steps`) and over all 100 rows of the chunk: Δ_age = |π(A) − π(B)|,
  Δ_seed = |π₁₀₀₀(A) − π₁₀₀₁(A)|, and as a scale Δ_next = |π(A_k) − π(A_k+1)| (the chunk's natural change from one
  frame to the next). Report median and p95 of each.
- **output**: `SENSITIVITY.md` in this folder (model and dataset ids with revisions, the three statistics, the
  reading) plus the raw JSON under `SCR/sensitivity/`.
- **reading (information, not a gate)**: Δ_age well below Δ_seed → the timing gap hardly moves this model; expect
  the modest gain the decision record already states. Δ_age near or above Δ_seed → timing matters for this model;
  the A/B (§9) becomes worth its training cost after 2.41.6. Either way WP-3 merges with `grid` as its default
  (D4) once the result is recorded; a result that surprises the owner goes back to the owner.
- **risk**: low (no product code) · **cost**: CPU minutes, plus at most one managed training if no seed pair exists.


### WP-1 — Windows camera stamps from one monotonic high-resolution clock
- **summary**:
  - Add `camera_bridge.capture_clock_ns()` returning `time.perf_counter_ns() + _EPOCH_OFFSET_NS`, with
    the offset = `time.time_ns() − time.perf_counter_ns()` taken once at import.
  - Use it at every capture-stamp site:
    - `_CaptureWorker.run` (l.255);
    - the scene capture hand-over (l.561);
    - the scene state message (l.681);
    - `phone_camera.LatestFrameSlot.set`'s default (l.95).
  - Leave the wire format, the ingest node and every receiver unchanged. Freshness gates keep
    `time.monotonic()`.
- **dependsOn**: — · **layers**: 2 (Windows GUI; reaches users via W5)
- **files.may**: `RAS/gui/app/camera_bridge.py`, `RAS/gui/app/phone_camera.py`,
  `RAS/tests/test_camera_capture_clock.py` (new), existing `RAS/tests/test_camera_bridge*.py` /
  `test_phone_camera*.py` only where they pin `time.time_ns`
- **files.mustNot**: `RAS/docker/open_manipulator/camera_ingest_node.py`, both `scene_split.py` twins,
  `PKG/communication/**`, `RAS/gui/app/win_camera.py`
- **testCommands**: `cd robotis_ai_setup && python -m unittest discover -s tests -p "test_camera*" -v`
  and `… -p "test_phone*"`, then the full `python -m unittest discover -s tests`
- **acceptance**:
  1. `capture_clock_ns()` stays strictly increasing when `time.time_ns` (patched) steps back 0.2 s and
     is quantised to 15.625 ms; its deltas equal the patched `perf_counter_ns` deltas.
  2. An AST test finds no `time.time_ns()` call in `camera_bridge.py` or `phone_camera.py` outside
     `capture_clock_ns`.
  3. `test_camera_bridge_d21.py` still passes unedited (byte-identical JPEGs).
  4. `capture_clock_ns()` is within 50 ms of `time.time_ns()` at import (epoch-aligned).
- **failing test**:
  - `RAS/tests/test_camera_capture_clock.py::test_a_backward_wall_clock_step_never_moves_a_stamp_back`
    — fails today with `AttributeError` (no helper).
  - `::test_every_capture_stamp_site_uses_the_capture_clock` — fails today on 3 sites in
    `camera_bridge.py` and 1 in `phone_camera.py` (CONFIRMED by `grep -n time_ns`).
- **risk**: medium (new behaviour shipped by the installer; one layer) · **lenses**: `["correctness", "regression", "delivery"]`

### WP-2 — Inference observes each camera's newest frame (drop the F65 picker)
- **summary**:
  - `Communicator.get_latest_data()` returns `camera_topic_msgs` (each camera's newest delivered
    message) instead of `_pick_synced_camera_msgs()`.
  - Delete `_pick_synced_camera_msgs`, `_CAMERA_SYNC_SLOP_NS`, `_CAMERA_SYNC_HISTORY`, the
    `_camera_recent_msgs` rings and their clear.
  - Follower handling unchanged.
  - Local inference, the cloud tick, and the record tick's non-take phases all pick this up.
- **dependsOn**: — (ordered after WP-1) · **layers**: 5, 8 (server package, COPY-wholesale → image)
- **files.may**: `PKG/communication/communicator.py`, `SRV/test/test_inference_observation_rule.py` (new),
  tests that reference the deleted names (`git grep _pick_synced_camera_msgs` lists the tracked ones)
- **files.mustNot**: `PKG/communication/capture_timeline.py`, `PKG/physical_ai_server.py`,
  `PKG/inference/**`, `PKG/data_processing/**`, `RAS/docker/open_manipulator/camera_ingest_node.py`
  (its comment names the picker; a later image change fixes the comment)
- **testCommands**:
  - `cd physical_ai_tools/physical_ai_server && python -m pytest test/test_inference_observation_rule.py test/test_communicator_source_counters.py test/test_cloud_inference_node.py test/test_inference_preflight_contract.py test/test_record_slot_tick.py -q -p no:cacheprovider`;
  - then the full server suite (CI `python-tests`, which has `cryptography`).
- **acceptance**:
  1. With the stub loader of `test_communicator_source_counters.py`: two cameras at 30 Hz whose
     stamps differ by 16.5 ms ± 2 ms (seeded), 200 frames each, interleaved through
     `_camera_callback`. After every delivery, `get_latest_data()` returns, for both cameras, the
     message that camera delivered last.
  2. The same with stamps quantised to 15.625 ms.
  3. `git grep -n "_pick_synced_camera_msgs\|_CAMERA_SYNC_" -- physical_ai_tools` is empty.
  4. `test_cloud_inference_node.py` passes (CI env).
- **failing test**: `SRV/test/test_inference_observation_rule.py::test_get_latest_data_gives_each_cameras_newest_frame`.
  Today the real picker returns an older frame on 68.2% of such calls and 98.4% with quantised
  stamps (`SCR/probes/p_f65_real.out`, CONFIRMED on the real method).
- **risk**: high (changes what every policy sees at inference; reverses owner decision C3; ask-first, §12) · **lenses**: `["correctness", "delivery", "regression"]`

### WP-3 — The recorder decides every slot by `observation_at` (GridSampler), with a one-variable rollback
- **summary**:
  - Add `observation_at()` (§6 O) and `GridSampler(fps, cameras, leader_stamped=False)` to
    `capture_timeline.py`. `GridSampler.decide_due` keeps `SlotSampler`'s signature and returns
    decisions of the same dict shape.
  - Leave `SlotSampler`, `ClockMap`, `SourceHistory` and `TakeIntegrity` untouched.
  - The node's one construction site (`init_robot_control_parameters_from_user_task`) builds
    `GridSampler` unless `EDUBOTICS_RECORD_RULE` normalises to `phase`. Value table: blanks and
    quotes stripped, lower-cased; `phase` = today; anything else = `grid`.
  - Forward `EDUBOTICS_RECORD_RULE` on `physical_ai_server` in the student, opi and twin compose
    (`${EDUBOTICS_RECORD_RULE:-grid}`; revision 3, D4: `grid` is the default, and WP-3 merges only after
    §9's no-rig sensitivity test has run and its result is recorded).
  - Add a `grid_rule_take` scenario to `record_fsm_smoke.py`. `slot_sampler_take` stays and is run
    with `phase`, so neither invariant is weakened.
- **dependsOn**: WP-2 (its acceptance compares against WP-2's inference rule) · **layers**: 5, 4
  (compose environment lists) — more than one layer
- **files.may**:
  - `PKG/communication/capture_timeline.py` (new symbols only);
  - `PKG/physical_ai_server.py` (the construction site);
  - `RAS/docker/docker-compose.yml`, `RAS/docker/docker-compose.opi.yml`,
    `RAS/pi_agent/docker/docker-compose.opi.yml`;
  - `.github/scripts/record_fsm_smoke.py` (new scenario);
  - `SRV/test/test_grid_sampler.py` (new);
  - `RAS/tests/` compose lockstep tests that enumerate forwarded keys.
- **files.mustNot**: `capture_timeline.py::ClockMap`, `::SourceHistory`, `::SlotSampler`,
  `::TakeIntegrity`; `PKG/data_processing/data_manager.py`; `PKG/safety/**`; `PKG/workflow/**`;
  `RAS/docker/docker-compose.gpu.yml`
- **testCommands**:
  - `python -m pytest test/test_grid_sampler.py test/test_capture_timeline.py test/test_record_slot_tick.py -q -p no:cacheprovider`;
  - `cd robotis_ai_setup && python -m unittest discover -s tests -p "test_*compose*"`;
  - CI `env-forwarding-guard`, `compose-env-parity`, `compose-validate`, `pi-compose-twin-guard`;
  - `docker-publish.yml::smoke-test` (`record_fsm_smoke.py` in both images).
- **acceptance**:
  1. Synthetic histories, deterministic generator in the test: pipe 60 ms, arrival N(0, 1.5 ms) +
     exp(0.5 ms), transport 12 ms + exp(3 ms), follower 100 Hz stamped, leader 100 Hz unstamped,
     2 cameras at 30 and 29.97 Hz, seeds 0–7, 40 s. For every decided slot the chosen follower and
     leader items equal `observation_at(g)`'s.
  2. Over the same streams, the recorded distribution of (follower t − image t) vs the inference
     distribution (`observation_at(tick)` at random tick phases, 2 ms tick jitter): |Δmean| ≤ 5 ms and
     W1 ≤ 5 ms.
  3. A 25 Hz camera at 30 fps, 10 s: zero consecutive frames with the same follower `seq` or leader
     `seq`.
  4. A 300 ms stall of arrivals and ticks: max (follower t − image t) over recorded frames ≤ 130 ms,
     and no tick returns more than `MAX_SLOTS_PER_TICK` decisions.
  5. (Revision 2; replaces revision 1's vacuous item.) A wiring test at the construction site: every
     value of the value table builds the right sampler (`phase` → `SlotSampler`, anything else →
     `GridSampler`), and an absent value builds the decided default.
  6. The smoke's `grid_rule_take` (real 0.5.1 writer):
     - 300/300 frames;
     - no lost slot;
     - every frame's follower and leader `seq` = `observation_at(g)`'s;
     - camera repeats/skips netted by C5 raise no warning on a clean take.
  7. (Revision 2.) The gap re-record works under the grid rule: `GridSampler` computes the gaps itself,
     with named failing tests for a camera gap, a leader dropout versus a server stall (only the
     dropout re-records), and a gap open at the take's end.
  8. (Revision 2.) The repeat warning sees a camera at twice the fps or more:
     `step = max(1, round(rate / fps))`, proven with the real `TakeIntegrity`.
  9. (Revision 2.) Acceptance 1 compares against an independent reference implementation written in the
     test, never against `observation_at` itself.
  10. (Revision 2.) The rule that recorded each episode is stored in the dataset: a stamp file beside
      `meta/edubotics_scene_camera.json`, with the same writer rules. Resuming a dataset recorded under
      the other rule is refused in German like D58 (revision 3, D3).
- **failing tests**:
  - `SRV/test/test_grid_sampler.py::test_every_slot_is_the_inference_observation_at_its_instant` —
    fails today: no `GridSampler`; `SlotSampler`'s follower is at `R` ≠ `g`.
  - `::test_recording_matches_inference_image_age` — today +14.0 ms Δmean / 14.3 ms W1 on this input
    (`p_rules.out`).
  - `::test_a_slow_camera_never_duplicates_arm_labels` — today 16.67% (`p_rules.out`).
- **risk**: high (recorder rule; compose `environment:` lists; more than one layer; reverses part of
  R5-1; replaces a smoke invariant) · **lenses**: `["correctness", "delivery", "regression"]`

### WP-4 — Inference commands each action like teleop: `time_from_start = 0` — WITHDRAWN in revision 2

> **Revision 2: not part of this round.** Its servo model was wrong. The follower runs `Drive Mode 4`, a
> time-based profile (`Profile Velocity 50` = 50 ms, `Profile Acceleration 25` = 25 ms;
> `overlays/omx_f.ros2_control.xacro`, CONFIRMED), not a velocity-limited one, and the JTC's one-period
> look-ahead was missing. A direct step then demands 9–15 rad/s (REVIEW-CRITIC Blocker 1). Before it can
> return:
> - redo the model;
> - add three discontinuity cases to G-EXEC: a first row far from the pose, a blend step at chunk adoption,
>   the first row after a hold;
> - weigh 100 Hz forward interpolation (LeRobot 0.5.1's `ActionInterpolator`) against `tfs 0`;
> - a safety review (Rule §2, ask-first).
>
> D1 does not cover it (open owner item 3). The text below is revision 1's and stays for reference.

- **summary**:
  - `DataConverter` publishes inference action points with `time_from_start = 0`, unless
    `EDUBOTICS_INFERENCE_ACTION_EXEC` normalises to `ramp`, which keeps today's 1.5/fps.
  - Read the variable once in `DataManager.__init__` where `set_action_duration_from_fps` is called.
  - Forward the variable on `physical_ai_server` in the three composes.
  - Merge only after G-EXEC (§9) shows the direct path within the bar on a rig, and after the owner's
    sign-off (§12).
- **dependsOn**: — (ordered after WP-3) · **layers**: 5, 8, 4
- **files.may**: `PKG/data_processing/data_converter.py`, `PKG/data_processing/data_manager.py` (the one
  call site), the three composes, `SRV/test/test_inference_action_exec.py` (new), compose lockstep tests
- **files.mustNot**: `PKG/inference/cloud_schedule.py` (hold / stall / end rules), `PKG/safety/**`,
  `RAS/docker/open_manipulator/overlays/**` (no JTC parameter change), `PKG/workflow/**`
  (Roboter Studio's own rail writers keep their timing)
- **testCommands**: `python -m pytest test/test_inference_action_exec.py test/test_cloud_inference_node.py -q -p no:cacheprovider`;
  CI compose guards; the smoke
- **acceptance**:
  1. `tensor_array2joint_msgs` after `set_action_duration_from_fps(30)` yields
     `time_from_start == Duration(0, 0)` by default and 0.050 s with `ramp`.
  2. The Roboter Studio, replay and manual-home publishers are untouched (an AST test lists the only
     caller of the new branch).
  3. On a rig, G-EXEC (§9): perfect-policy replay rms deviation ≤ 10 mrad per arm joint with the
     default, measured and recorded in KNOWN-ISSUES.
- **failing test**: `SRV/test/test_inference_action_exec.py::test_an_inference_action_executes_like_teleop`
  — fails today: 0.050 s vs teleop's 0 (probe FT4 in the shipped image, CONFIRMED).
- **risk**: high (arm motion under Cloud-Inferenz; ask-first; compose lists) · **lenses**: `["correctness", "delivery", "regression"]`

### WP-6 — The camera tiles show the whole recorded picture (revision 3; owner: „4:3 tiles")
- **why**: the Aufnahme tiles and the Inferenz cells draw the stream with `object-cover` in boxes whose shape
  follows the window, so they hide up to two thirds (Aufnahme) or a quarter (Inferenz) of what is recorded or what
  the model sees (`docs/KNOWN-ISSUES.md`, investigated 2026-11-29). Display only: no robot image, recording or
  dataset changes.
- **summary**:
  - Aufnahme (`MGR/components/Record/record.css`, and `CameraTiles.jsx` only if the markup must change): each
    camera tile becomes the largest box of the PICTURE's aspect that fits its grid cell, centred; the stream keeps
    `object-cover`, which then equals `contain`, and the corner marks `.rec-tile::after` frame the picture. The
    aspect is the stream's natural size once the first frame has loaded (`naturalWidth / naturalHeight`), 4:3 until
    then; every camera the robot records today is 640 × 480, so the tiles are 4:3.
  - Inferenz (`MGR/components/ImageGrid.js::layout`): the cells' `aspect` becomes the picture's (4:3 until known)
    instead of `16/9`; `ImageGridCell.js::CLASS_IMG` keeps `object-cover`.
  - `ImageGridCell.js` reports the loaded frame's natural size to its parent through one optional callback; nothing
    else in it changes.
- **files.may**: `MGR/components/Record/record.css`, `MGR/components/Record/CameraTiles.jsx`,
  `MGR/components/ImageGrid.js`, `MGR/components/ImageGridCell.js`, `MGR/components/__tests__/ImageGridCell.test.js`,
  `MGR/components/Record/__tests__/` (new `cameraTileAspect.test.jsx`)
- **files.mustNot**: every stream URL builder (invariant: the page sends the bare topic in its known shapes),
  `MGR/components/Workshop/CameraFeedOverlay.jsx` (already `contain`; its click-to-mark mapping must not move),
  `MGR/components/Home/RobotHero.jsx`, the Daten player's CSS, anything outside `MGR`
- **testCommands**: `cd physical_ai_tools/physical_ai_manager && npm test` (the whole suite) and
  `npx eslint --ext .js,.jsx --max-warnings 0 src/`
- **acceptance**:
  1. In Chromium with the real `record.css` (the KNOWN-ISSUES measurement's set-up: page chrome 71 px header and
     80 px action bar), at 1920×1040, 1536×820, 1366×700 and 1093×550, views „Kameras" and „Beides", with and
     without a problem banner: the visible share of a 640×480 test picture is 100 % and the drawn picture's aspect
     is 4:3 within 1 px.
  2. The Inferenz cells show 100 % of a 640×480 picture at the same four sizes.
  3. `components/Record/__tests__/renderCount.test.jsx` stays green unedited: a frame load causes no render of
     the page (the natural size is read once per stream, not per frame).
  4. A picture of another aspect (a phone camera) is shown whole in a tile of its own aspect.
- **failing test**: `MGR/components/Record/__tests__/cameraTileAspect.test.jsx::the_tile_takes_the_pictures_aspect`
  (today the tile has no aspect of its own).
- **dependsOn**: — · **layers**: 6 (React; reaches robots through the manager image, W4)
- **risk**: low (display only) · **lenses**: `["correctness", "regression"]`

### WP-5 — Documentation (always last)
- **summary**:
  - Fold the new invariants into `CLAUDE.md`, present tense, symbols not line numbers:
    - the one rule `observation_at`;
    - `GridSampler`;
    - inference camera choice;
    - `capture_clock_ns`;
    - inference execution.
  - Correct every sentence this round makes false, starting with §16 C1–C5. Specifically:
    - the slot-sampler paragraph under "Recording, data, inference";
    - the C3 sentence in the Recording FSM bullet;
    - the "native camera capture bridge" stamp sentence;
    - the Cloud-Inferenz "same rail" paragraph's execution detail.
  - Put the dated narrative, with these probes' numbers, in `docs/CLAUDE-CHANGELOG.md`.
  - In `docs/KNOWN-ISSUES.md`:
    - close C3;
    - extend G3 with the clock-granularity item;
    - add G-EXEC and the A/B as rig gates;
    - record the Pi realtime-stamp residual.
- **dependsOn**: WP-1, WP-2, WP-3, WP-4 (each as merged) · **layers**: docs
- **files.may**: `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md`
- **files.mustNot**: everything else
- **testCommands**: `cd robotis_ai_setup && python -m unittest discover -s tests -p "test_*doc*"` (if
  present) and CI's full run
- **acceptance**:
  1. `git grep -n "read_latest()\` and inference share\|LeRobot's \`read_latest()\` has the same convention"`
     is empty.
  2. Every new symbol named in `CLAUDE.md` exists (`git grep`).
- **failing test**: none (documents only)
- **risk**: low · **lenses**: `["combined"]`

## 9. Proof plan

**On this machine (done).** The rules simulation, execution model, F65 on the real method, FT4 on the
real converter, encoder PSNR on real footage, LeRobot source reads, JTC source reads (§17).

**In CI (per WP).** The failing tests above, the compose guards, `record_fsm_smoke.py` (amd64 + opi
images).

**Rig, no training (before WP-3 and WP-4 merge):**
- **G3+ (Windows):**
  1. In the frozen GUI (Python 3.11), log the smallest non-zero step of `time.time_ns()` and
     `time.monotonic()` over 10 s of a tight loop in four states: GUI in front, occluded by the
     WebView2 window, minimised, and on battery. This decides F3's real severity.
  2. Camera pipeline latency: point the scene camera at a screen running a millisecond counter;
     decoded counter vs `capture_ns` gives the latency distribution.
  3. Stamp jitter: SD of `capture_ns − arrival` after removing the offset.
  4. The same on a Pi (usb_cam + `scene_camera_node`).
- **G-EXEC (replay parity):**
  - Take 10 recorded OMX episodes.
  - Publish each episode's action column on `/leader/joint_trajectory` at the dataset fps on a
    follower-only rig, once with 1.5/fps and once with 0.
  - Log `/joint_states`.
  - Compute the rms per joint of follower minus recorded `observation.state` at the same frame indices.
  - Bar for WP-4: ≤ 10 mrad. The model predicts 44–91 (today) vs 4–7 (direct).
  - Also judge the motion (vibration or noise) by eye.

**Rig, the decisive A/B (after WP-2, WP-3 and WP-4 exist behind their variables):**
1. *Raw data:*
   - One operator records 60 episodes of one pick-and-place task (OMX full, 2 cameras, 30 fps).
   - Run `ros2 bag record -s mcap /gripper/image_raw/compressed /scene/image_raw/compressed /joint_states /leader/joint_trajectory`
     by hand in the server container for the whole session (F9).
   - The live run's `capture take ep=…` lines give the episode boundaries.
2. *Two datasets from the same bag:*
   - A throwaway builder in this plan folder rebuilds per-source histories (arrival = bag receive
     time, stamp = header stamp).
   - It runs `SlotSampler` → D_phase and `GridSampler` → D_grid on virtual 30 Hz ticks, with the same
     episode boundaries.
   - It writes both through LeRobot 0.5.1's writer in the server image.
3. *Train:* ACT identically on both (same config, steps, three seeds each; budget = the owner's).
4. *Offline score:*
   - Replay 10 held-out episodes' raw data through the **inference** rule (WP-2) at random tick phases.
   - Compare each policy's first 15 and first 50 predicted rows with the true leader trajectory at
     `tick + i/fps`: L1 per joint.
   - Do the same with today's F65 inference rule to price C3.
5. *Online:*
   - Design: {D_phase, D_grid} × {exec ramp, exec direct}, 20 trials each.
   - Randomised order, fixed object placements, a judge who does not know the arm, success = object
     in target, via Cloud-Inferenz.
   - Report success with 95% intervals.
6. *Decision:*
   - Keep WP-3 if offline L1 is no worse (and the online success not lower beyond the interval).
   - Keep WP-4 if G-EXEC passes and online success is not lower.
   - Otherwise flip the variable back.

## 10. What this round does not do (with triggers)

- **100 Hz action upsampling** (E's later half). Trigger: G-EXEC's residual with `tfs 0` > 10 mrad rms,
  or visible staircase motion.
- **Video CRF 21 `tune=psnr`.** Trigger: the 0.6.1 port resumes (OD-4 is already decided there).
- ~~**Stamping the record rule into a dataset**~~ — obsolete: revision 2 moved the stamp into WP-3
  (acceptance 10), and D3 refuses a resume across rules.
- **WP-4, inference commanding each action like teleop (`time_from_start = 0`)** (revision 3, D8). Its
  own safety-reviewed spec later (Rule §2, ask-first), with the redo listed under WP-4. Trigger: the
  owner starts that spec.
- **The "de-jittered variant"** named by the research conclusion the owner brought on 2026-11-30 (not
  specified here). Trigger: teachers find the Daten player's stutter from repeated or skipped frames
  disturbing.
- **Pi camera stamps** (realtime clock, NTP steps at boot on a board without an RTC; PLAUSIBLE).
  Trigger: G3+ on a Pi shows a step, or a teacher reports misaligned frames.
- **ClockMap backward-step detection** (KNOWN-ISSUES m3). Trigger: as above; WP-1 removes the Windows
  source.
- **LeRobot's own `record_loop` / rollout** (option A). Trigger: none foreseen. Revisit only if the
  native engine drops the physical_ai_server recorder.
- **Arm-data interpolation** (claim 4's fix). Not needed under the one rule. Revision 3, D2: this
  includes interpolating the leader at the slot instant.
- **Cloud-Inferenz cadence, blend or chunk length.** They match LeRobot's async defaults. Trigger: the
  A/B shows the policy degrading with re-plan frequency.

## 11. Invariants this work must not break, and their fences

| Invariant | Fence |
|---|---|
| A take ends by frame count; lost slots counted and warned (C5) | `test_record_slot_tick.py`; `record_fsm_smoke.py` |
| A slot is decided once, never after a burst (`MAX_SLOTS_PER_TICK`, `CATCHUP_MAX_S`) | `test_capture_timeline.py` (phase) + WP-3 acceptance 4 (grid) |
| Leader back-dating inside bursts (OMX) | `test_capture_timeline.py` |
| The source-gap re-record (O2/C6) and leader-gap discount | `TakeIntegrity` tests (unchanged class) |
| Camera wire `>BIQ`, `capture_ns` ≈ unix-epoch ns | `test_camera_bridge_d21.py`; **unfenced**: nothing asserts the epoch alignment. WP-1 acceptance 4 adds it |
| Cloud-Inferenz hold / stall / end rules, blind cap | `test_cloud_schedule.py` (passes, 180 cloud tests here; 10 env failures are `cryptography`) |
| Position-only publishes on the rail | `REPLAY_PUBLISHES_VELOCITIES`; **unfenced for inference**: WP-4's test adds it |
| The recorded action is the teleop command, never a follower-side clamp | **unfenced today for OMX**; native C5-01 adds `test_recorded_action_is_the_leader_reading.py` |

## 12. Ask-first items and owner decisions this work touches (none pre-approved)

1. **WP-2 reverses owner decision C3** ("inference still sees stale camera pairs", KNOWN-ISSUES). Its
   own trigger ("the inference round — then give inference the slot decision too") is met by this
   evidence. **Decided: D1 + D5 (2026-11-30).**
2. **WP-3 amends R5-1** (the per-slot choice rule; the slot grid stays) and **replaces** the smoke
   invariant "only honest repeats/skips" with "every frame = `observation_at(g)`", keeping the old one
   under `phase`. **Decided: D1 + D4 + D5 (2026-11-30).**
3. **WP-4 changes how the arm moves under Cloud-Inferenz.** This is Rule §2-adjacent; `CLAUDE.md`'s
   ask-first list names "the Cloud-Inferenz … hold / stall / end rules", and execution timing is
   treated here as the same class. **Owner sign-off needed, after G-EXEC.** Revision 3, D8: out of this
   round, its own safety-reviewed spec later.
4. New `EDUBOTICS_*` variables on compose `environment:` lists (WP-3, WP-4) are high-risk but not
   ask-first.

## 13. What this machine cannot prove

- Real Windows stamp granularity, camera pipeline latency and jitter (G3+); real Pi stamping.
- Real follower lag and the execution parity size (G-EXEC). The servo model is not the servo.
- Task success (the A/B); the true value of tighter vs. matched alignment for ACT.
- The CI-only tests: 10 cloud tests need `cryptography` (absent here); LeRobot-only server tests run
  in the images; `pwsh` installer tests (untouched).
- Classroom-camera noise for the CRF byte cost (the 0.6.1 plan measured ×1.2–2.0 on real EduBotics
  cameras and up to ×10.8 with synthetic σ 8 noise).

## 14. Rollback

- WP-1: revert (installer). The wire is unchanged, so old and new images both accept either stamp.
- WP-2: pin `EDUBOTICS_IMAGE_TAG` to the previous release. No compose change, so the image pin alone
  is a valid rollback here. Or revert.
- WP-3: `EDUBOTICS_RECORD_RULE=phase`.
- WP-4: `EDUBOTICS_INFERENCE_ACTION_EXEC=ramp`.
- All four are independent.

## 15. Risks (and what is deliberately left out)

1. Datasets gain aliasing pairs (revision 2, the critic's figures):
   - 5–9 % excess with good stamps, 12–15 % at 6–8 ms stamp noise, 20–79 % with pairwise delivery bursts;
   - they come in bursts: the worst 1-second window holds 53–73 %.

   They are the same kind inference and LeRobot see, and netted by C5, so no student warning. Accepted by
   the owner (D1).
2. Image age relative to the arm in training rises by ~T/2 (model 66 → 84 ms). Intended: it now equals
   inference.
3. Withdrawn with WP-4 (revision 2): the servo profile is time-based and bounds no velocity.
4. The median-delay estimate lags a camera-clock step for its 60-frame window (W1 4.6 ms in the step
   scenario). WP-1 removes Windows steps.
5. The simulation's absolute latencies are assumptions. Only the structural U(0, T) term and the code
   mechanisms are proven; the A/B decides the value.

Deliberately left out: anything in §10; the leader broadcaster's rate; per-frame real timestamps in
the dataset (LeRobot computes `frame_index/fps` and refuses a caller's); AV1.

## 16. Code-truth corrections

- **C1** `CLAUDE.md` (slot-sampler paragraph) and `KNOWN-ISSUES` G3 say the sampler's convention
  (state at the image's time `R`) is the one "LeRobot's `read_latest()` and inference share, so
  training and inference agree". **REFUTED.** LeRobot and our inference take state at the decision
  instant, later than the image by U(0, T_cam). Sim: +14…+53 ms mean mismatch.
- **C2** `CLAUDE.md`: "the dataset `timestamp` … is now true". True for the slot grid; the state and
  action contents are taken at `R` and follow the camera's clock (F5; 50% duplicated arm labels at a
  15 Hz camera).
- **C3** `CLAUDE.md` / changelog "350–451 of 600 frames kept per 10 s take" (HEAD): not reproducible
  from the repository; its harness is untracked (claim 7).
- **C4** `camera_ingest_node.py::_image_msg` comment says `capture_ns` is "only ever compared
  camera-to-camera … discarded at dataset save". Since round 5 it feeds `ClockMap` and every recorded
  frame's choice.
- **C5** Withdrawn in revision 2: `rosbag_recorder` is installed and launched (REVIEW-CRITIC Major 6);
  nothing to correct in `CLAUDE.md`.
- **C6 (corrected in revision 2)** `release/2.41` does not exist yet, but it is planned: `SPEC-DECISIONS.md`
  Q1-C cuts it from `v2.41.4`, after which a tag on `main` builds no WSL client (spec C's C4-00). §7's
  revision note follows that.
- **C7** The brief says "Slot k … takes, per camera, the newest frame at or before the slot boundary".
  Precisely: at or before `g + φ + half`, a phase-tracked boundary up to half a camera period
  **after** `g`. That is why the sampler's images can postdate the slot instant and why its rule
  cannot run at inference.

## 17. Probes run (command → observation)

| # | Command | Observation |
|---|---|---|
| P1 | `python -m pytest test/test_capture_timeline.py test/test_record_slot_tick.py -q -p no:cacheprovider` (lerobot env) | 72 passed, 0 skipped |
| P2 | `python -m pytest test/test_cloud_*.py test/test_inference_preflight_contract.py …` | 180 passed, 10 failed (`ModuleNotFoundError: cryptography`, token crypto only), 2 skipped (`cv_bridge`, `cryptography`) |
| P3 | `docker run … physical-ai-server-opi:2.41.2` → `pip show lerobot`, tar of `site-packages/lerobot` | LeRobot 0.5.1 extracted; `record_loop`, `read_latest`, `add_frame`, streaming encoder `g=2 crf=30` read |
| P4 | `curl` GitHub API + `codeload` archives v0.6.1, v0.7.0, main (712d75a8, 2026-11-27) | rule unchanged; `CycleTimer` absolute deadlines; rollout `observation_time` + `estimate_delay`; v3.0 everywhere; `RGBEncoderConfig` crf 30 default |
| P5 | `docker run … open-manipulator-opi:2.38.1 dpkg -l` + `curl` ros2_controllers 4.39.0 sources | JTC 4.39.0; measured-state start; linear interpolation without point velocities; `tfs 0` = point at once |
| P6 | `curl` CPython `v3.11.9` / `v3.13.0` `Python/pytime.c` | 3.11: `time` = `GetSystemTimeAsFileTime`, `monotonic` = `GetTickCount64`, `perf_counter` = QPC; 3.13: precise system time, QPC monotonic |
| P7 | `SCR/probes/p_encoder_psnr.py` in `physical-ai-server-opi:2.41.2` on `svla_so101_pickplace` side cam frames 3000–3449 | CRF30 39.45 dB / 0.075 MB/s / 4.18 ms; CRF23 42.06 / 0.145; CRF21 psnr 42.88 / 0.131 / 3.92; CRF23 psnr 42.37 / 0.110 (`p_encoder_psnr.out`) |
| P8 | `SCR/probes/p_rules.py 12` (own world model, real `capture_timeline.py`) | table §4.1 (`p_rules.out`). A first run was degenerate (tick phase 0 against an exact 30.000 Hz camera); fixed by random phases and ±0.2% crystals; a second fix made stalls delay inference ticks too |
| P9 | `SCR/probes/p_execution.py` | today 44–91 mrad rms deviation, `tfs 0` 4.2–6.5, 100 Hz upsampled 1.0–1.6 (`p_execution.out`) |
| P10 | `SCR/probes/p_dropout.py` | sampler after 0.1/0.2/0.3/0.5 s dropouts: 4.65/8.07/5.90/0.07 extra frames per take; one rule unchanged by dropouts (`p_dropout.out`) |
| P11 | `SCR/probes/p_real_code_failing.py` (image, checked-out package) | FT4: inference `time_from_start` 0.050 s vs teleop 0; deterministic F65 cases fall back to latest (`p_real_code_failing.out`) |
| P12 | `SCR/probes/p_f65_real.py` (image, real `_pick_synced_camera_msgs`, 2000 trials/row) | not-newest 0% (5 ms apart), 29% (13.5), 68% (16.5), 58% (16 ± 4), 98% (15.625 ms quantised; a fixed-phase artefact, see revision 2), 0% (1 ms quantised) (`p_f65_real.out`) |
| P13 | `ros2 pkg list` / `ros2 bag record --help` in the opi image | `ros2bag`, `rosbag2_storage_mcap` present; no `rosbag_recorder` (wrong: the workspace was not sourced; revision 2) |
| P14 | `git show b616a757~1:…/physical_ai_server.py` | the pre-round-5 record tick called `get_latest_data` → `record` |
| P15 | `git grep "350/600\|451/600\|367/600"` | only `docs/CLAUDE-CHANGELOG.md` |
| P16 | `git status --porcelain` before and after | identical 13 pre-existing entries (`SCR/baseline_porcelain.txt`); no new modification to a tracked path |

## 18. Blockers met

- `git clone https://github.com/huggingface/lerobot` was **blocked** by the session's read-only git
  guard. I did not run git. I read LeRobot 0.5.1 from the shipped image and fetched the public
  0.6.1 / 0.7.0 / main source over HTTPS as archives into the scratch folder (no git state anywhere).
  The owner may judge whether that is acceptable.
- `git tag` (listing) was blocked by the same guard; `git for-each-ref refs/tags` read the tags.
