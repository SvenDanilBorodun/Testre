# Critic review of PROPOSAL.md (Fable 5.2, effort xhigh, zero trust, 2026-11-30)

Reviewed: `PROPOSAL.md` in this folder (Opus 5.5 architect). Probes: `/private/tmp/claude-501/-Users-svenborodun-Desktop-eduboticscode-Testre/1b35773c-86bf-4bdf-b0cc-737fdf101a3a/scratchpad/dataset-fidelity-critic/probes/` (each `.py` with its `.out`).
Conductor spot-checks after the review: Blocker 1's `Drive Mode 4`, `Profile Velocity 50`, `Profile Acceleration 25` are in `robotis_ai_setup/docker/open_manipulator/overlays/omx_f.ros2_control.xacro` (CONFIRMED); Major 6's `rosbag_recorder` / `service_bag_recorder` is started by `physical_ai_server/launch/physical_ai_server_bringup.launch.py` and `physical_ai_tools/rosbag_recorder/` exists (CONFIRMED).

## 1. Verdict

**Sound with fixes; WP-4's analysis is not sound and must be redone before any sign-off.**
- WP-1 (clock) and WP-2 (drop the pair picker): sound. One WP-2 figure is wrong (the 98 %); the conclusion holds.
- WP-3 (grid recorder): defensible, but its cost is understated, a unique-frame alternative ("B3") was not weighed, and its fences are incomplete.
- WP-4 (`time_from_start = 0`): rests on a misread servo profile; its numbers and its safety sentence do not hold.
- The landing plan contradicts the owner-approved branch plan.
- The owner's "same rule" hypothesis survives as **"the same observation distribution at both ends"**. The gap is real and structural (about half a frame of image age). Whether it matters for ACT is unproven, and closing it needs neither the literal same function nor giving up unique frames.

## 2. Findings, most severe first

### Blocker 1 — WP-4's servo model is wrong, and with it the safety argument (CONFIRMED)
- `omx_f.ros2_control.xacro` sets `Drive Mode 4` on all six follower servos. Bit 2 (0x04) is the **time-based** profile (XL430-W250 e-manual): `Profile Velocity 50` = a 50 ms span, `Profile Acceleration 25` = a 25 ms acceleration time.
- The proposal (§2, `p_execution.py`) read it as velocity-based (1.20 rad/s, 9.36 rad/s²) and capped the demos at 0.5 / 0.9 rad/s to fit. It also omits the JTC's one-period look-ahead (`command_next_`, sampled at `traj_time_ + update_period_`).
- §15 risk 3 ("the servo's own profile bounds it either way") is false: a time-based profile has no velocity bound, and the XL430 arm joints have no current limit.
- Re-run (`c_execution.py`), follower vs recorded states, rms:

  | Servo model | Today (1.5/fps) | Direct (`tfs 0`) |
  |---|---|---|
  | Architect's model plus the look-ahead | 23–52 mrad | 4–7 mrad |
  | Time-based 50/25 ms, same demo speeds | 23–43 mrad | 0.3–3.7 mrad |

  The direction holds; the magnitudes do not.
- Step response to a 0.5 rad action jump:

  | Path | Peak speed demanded | Time to 90 % |
  |---|---|---|
  | Today | 4.4 rad/s | ≈ 250 ms |
  | Direct | 9–15 rad/s | 60–80 ms |
  | Architect's model, either path | 1.2 rad/s | ≈ 460–505 ms |

- G-EXEC replays smooth demonstrations only, so it never exercises a policy's first row far from the pose, a blend step at chunk adoption, or the first row after a hold.
- **Required:** redo the model with Drive Mode 4 and state the real step response; add those three discontinuity cases to G-EXEC; add a safety lens to WP-4; decide whether forward interpolation must ship with WP-4; put the corrected facts in front of the owner.

### Major 2 — the landing plan cannot reach the WSL product after the branch cut (CONFIRMED)
- `SPEC-DECISIONS.md` Q3 and Q-C1, `PLAN.md`, spec C's C4-00: `release/2.41` is cut from `v2.41.4`; afterwards a tag on `main` builds no client (W4, W5, W5b skipped). §7 lands every package on "`main` → next tag".
- **Required:** name the branch(es) per package (before the cut, or on both `release/2.41` and `main`); say that WP-4's JTC half and the three compose edits exist only for the WSL product; say that WP-3 is a behaviour change on a maintenance branch (an owner call); anything not merged before the cut is unshippable as written.

### Major 3 — WP-3's aliasing cost is understated, and a cheaper option was not weighed (CONFIRMED in simulation; the alternative PLAUSIBLE)
- Excess repeat + skip by stamp noise (own world model, spec-exact `GridSampler` vs the real `SlotSampler`; `c_rules.py`, `c_sweep.py`, `c_rules2.py`):

  | Stamp noise SD | Today's sampler | Proposal's grid rule |
  |---|---|---|
  | 0 ms | 0.06 % | 5.1 % |
  | 2 ms | 0.07 % | 6.7 % |
  | 4 ms | 0.33 % | 9.3 % |
  | 6 ms | 2.4 % | 12.3 % |
  | 8 ms | 12.4 % | 15.0 % |

  With 15.6 ms stamps the grid rule aliases 8.3 %, with a 12 ms transport tail 11.4 %, with pairwise delivery bursts 20–79 %.
- It comes in bursts: the worst 1-second window holds 53–73 % aliased frames; 10–35 % of 1-second windows hold ≥ 20 %.
- G3 (the real jitter) is open, so the cost cannot be sized here.
- **"B3", not weighed:** keep the phase lock, shift its window so the image is at or before the slot instant, take arm data at the slot instant.

  | | Today | Proposal (grid) | B3 |
  |---|---|---|---|
  | Aliasing, good stamps | 0.06–0.33 % | 5–9 % | 0.06–0.12 % |
  | Mismatch vs inference (W1), good stamps | 17–22 ms | 0.6–4.7 ms | 1.5–9 ms |
  | Mismatch at stamp noise ≥ 4 ms | 27–37 ms | 2–3 ms | 13–18 ms |
  | Duplicated arm labels (25 / 15 Hz camera) | 16.6 % / 50 % | 0 % | 0 % |

  B3 is a 40-line probe subclass, run only in the critic's world, not against the 72 sampler tests. It refutes §5 (C)'s reason for rejection.
- **Required:** evaluate B3 in the proposal's own harness and as a third arm of the A/B; state aliasing as a function of the measured G3 jitter, with its burst structure.

### Major 4 — WP-3's fences are incomplete (CONFIRMED by reading and probe)
- The gap re-record is unfenced: `gaps` is computed inside `SlotSampler._decide` and `GridSampler` must re-implement it; every gap test runs through `SlotSampler` (`test_capture_timeline.py` 766–813); the smoke's `source_gap_redo` injects `note_take_gap` directly.
- The rollback switch is unfenced: acceptance 5 is vacuous (`test_capture_timeline.py` builds `SlotSampler` directly; `test_record_slot_tick.py` stubs the sampler); nothing tests that `EDUBOTICS_RECORD_RULE=phase` builds a `SlotSampler` at the construction site.
- `step = 1` blinds the excess-repeat warning for a camera at ≥ 2× fps (real `TakeIntegrity`, `c_rules3.py`: 24–59 repeated slots in 300, no warning; `step = 2`: four of six takes warn). The fps is student-settable.
- Acceptance 1 is tautological (compares `GridSampler` with the function it calls).
- **Required:** named failing tests for gap → re-do under grid (camera gap; leader dropout vs server stall; open gap); a wiring test for the value table; `step = max(1, round(rate / fps))`.

### Major 5 — the A/B and G-EXEC cannot decide (argued)
- Twenty trials per cell gives a 95 % interval of ≈ ±20 points, so "keep unless lower beyond the interval" defaults to keep; which seed runs online is unspecified; the offline "no worse" rule has no noise floor.
- G-EXEC's ≤ 10 mrad bar has no sampling instant (100 Hz joint states alone give ±2.5–5 mrad at 0.5–1 rad/s); the replay carries no object load; the predicted values come from the refuted model.
- G3+ item 2 is confounded: a filmed millisecond counter includes the display's own lag.
- **Required:** pre-registered sample sizes and a minimum detectable effect; a relative criterion among {ramp, direct, 100 Hz reference} on one rig and session; a defined sampling instant for G-EXEC.

### Major 6 — WP-5 would write a false correction into the docs (CONFIRMED)
- F9 and C5 say `rosbag_recorder` is not installed in `physical-ai-server-opi:2.41.2`. It is: `ros2 pkg executables rosbag_recorder` answers `service_bag_recorder`, and the bringup launch starts it (lines 48–50, 107); also present in amd64 2.38.0. The architect's `ros2 pkg list` evidently ran without the workspace sourced.
- **Required:** drop the claim from F9, C5 and WP-5. The manual `ros2 bag record` for the A/B is unaffected.

### Major 7 — WP-3 ships default-on before its own evidence (CONFIRMED by reading)
- The compose default is `${EDUBOTICS_RECORD_RULE:-grid}` while the A/B runs "after WP-2, WP-3 and WP-4 exist"; WP-2 has no switch; a resumed dataset mixes two image-age relations (~18 ms) with no record of which rule wrote which episode.
- **Required:** ship `phase` as the default (dormant) until the evidence is in; record the rule in the dataset now (it cannot be backfilled).

### Minor
8. **F3's "98 %" is a harness artefact (CONFIRMED):** `p_f65_real.py` line 17 has `rng.random() * 0` (one fixed phase against the 15.625 ms grid). Randomised: 44.5 % / 76.5 %; time-continuous 49.6 % (quantised stamps) / 30.4 % (exact) (`c_f65.py`). WP-2 stands.
9. **The JTC version differs by fleet (CONFIRMED):** opi 2.38.1 has 4.39.0, amd64 2.34.0 has 4.36.0; measured-state start and linear interpolation are the same in both. Cite both.
10. **The clock-step transient is hidden by a 40 s average:** after a −0.2 s step the grid rule records ≈ 32 frames over ≈ 1 s with images that arrived up to 135 ms after their slot instant. State it per frame.
11. **"One function" is not actually shared:** inference returns the cache and the recorder calls `observation_at`. Add one test comparing both on the same histories.
12. **Native amendments under-listed:** C5-01's `leader_stamped` must go into both samplers, and its acceptance 3 wording changes.
13. **WP-1 additions:** take the stamp before the resize in `_CaptureWorker.run`; a cross-layer acceptance with the real `SourceHistory` under a patched backward wall-clock step.
14. **Claim 2's "~6.5 ms" not reproduced:** the sampler stays ahead on aliasing at 8 ms and falls behind by 12 ms.
15. **The upsampling follow-up is Rule §2 territory** (it publishes values the policy never output): ask-first.

## 3. Headline numbers

| Number | Result |
|---|---|
| 14–20 ms staleness at inference | Reproduced: +19.6 ms (1 camera), +11.7 (2 cameras), +26.4 (15.6 ms stamps). Structural |
| Reduced to 0.9–4.6 ms | Reproduced: 0.6–4.7 ms |
| Pair picker 29 % / 68 % | Reproduced on the real method: 29.6 % / 69.7 % |
| Pair picker 98 % | Refuted (fixed-phase artefact; ≈ 50 %) |
| Arm labels duplicated 16.7 % / 50 % | Reproduced: 16.64 % / 50.02 % |
| 39.45 → 42.88 dB, 1.75× bytes | Reproduced exactly (second window 1.73×; with σ 3 noise 2.15×) |
| 44–91 → 4–6.5 mrad | Not reproduced (wrong profile type, look-ahead missing); direction holds |
| Aliasing 6–9 %, 16 % at 8 ms | Reproduced as means (4.6–9.3 %, 15–19 %); burst structure not reported |
| `rosbag_recorder` absent | Refuted |

## 4. Add or drop

**Add:**
- A no-rig sensitivity test before any rig work: feed an existing ACT checkpoint (image k−1, state k) instead of (image k, state k) and compare the change in its predicted chunk with seed-to-seed noise. Sizes WP-3's upside in an hour.
- The image-domain gap: training frames are h264 CRF 30 (39.3 dB vs reference); Cloud-Inferenz sends the JPEG as is (46.4 dB). JPEG quality 80 also costs 1.0 dB of CRF 21's gain (41.81 vs 42.83 dB): raise `CAMERA_JPEG_QUALITY` together with the CRF change (`c_jpeg_chain.py`).
- LeRobot precedents: LeRobot 0.5.1 already has an `ActionInterpolator` in its record loop, and original LeRobot teleoperates at the dataset fps through the same `send_action`. Execution parity "like LeRobot" therefore means 100 Hz forward interpolation, not `tfs 0`.

**Drop:** the "servo bounds it" sentence, the 44–91 figures, the 98 %, F9/C5, acceptance 5.

**Could not decide here:** Windows clock granularity on school PCs; real delivery jitter; whether the Dynamixel firmware re-plans on an unchanged goal write (0.3 → 3.7 mrad rests on that alone); whether original-LeRobot datasets really carry this aliasing (the owner's own recording shows 0.7 % exact duplicates to ≈ 5 % near-duplicates during motion; AV1 makes it inconclusive).

## 5. Probes run

| Probe | Observation |
|---|---|
| `c_execution.py` | Time-based profile; today 23–43 mrad, direct 0.3–3.7; step response as in Blocker 1 |
| `cw.py` + `c_rules.py`, `c_rules4.py`, `c_sweep.py` | Real `SlotSampler` vs spec-exact `GridSampler` vs B3, 17 scenarios and two jitter sweeps |
| `c_rules2.py`, `c_rules3.py` | Bursts 20–79 %; clock-step transient; `step = 1` silences C5 |
| `c_f65.py` | Real `_pick_synced_camera_msgs` extracted by AST; 98 % is the fixed-phase artefact |
| `c_psnr.py`, `c_jpeg_chain.py` (opi 2.41.2 image) | PSNR reproduced; JPEG stage measured |
| `docker run … dpkg -l` on both arm images | JTC 4.39.0 (opi), 4.36.0 (amd64) |
| `curl` of ros2_controllers 4.36.0 / 4.39.0 and CPython 3.11.9 / 3.13.0 | Architect's copies byte-equal to upstream; JTC semantics and the 3.11 clocks confirmed |
| `docker run …` in the opi 2.41.2 image | LeRobot 0.5.1 `read_latest`, `record_loop`, encoder `crf=30`, blend 0.3/0.7 confirmed; `rosbag_recorder` installed |
| `pytest test/test_capture_timeline.py test/test_record_slot_tick.py` | 72 passed |

`git status --porcelain` identical to the architect's baseline (13 pre-existing entries); only git-ignored `__pycache__` may have been refreshed.
