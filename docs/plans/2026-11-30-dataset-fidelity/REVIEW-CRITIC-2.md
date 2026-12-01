# Critic review of PROPOSAL.md revision 3 (rev-3 critic, Opus 5.5, zero trust, 2026-12-01)

Probes and outputs: `/private/tmp/claude-501/-Users-svenborodun-Desktop-eduboticscode-Testre/1b35773c-86bf-4bdf-b0cc-737fdf101a3a/scratchpad/critic-rev3-opus/` (`sim/*.py` with `*.out`, `css/*.html`).

`git status --porcelain` was empty before and after in both `docs-fold-1130` and `phase0-safe`. I edited nothing in either.

## 1. Verdict

1. **The direction holds.** I built my own world model on the real `capture_timeline.py` and the real `_pick_synced_camera_msgs`.
   - The grid rule matches inference within |Δmean| 0.5–4.2 ms (W1 0.7–4.7) in all 12 scenarios.
   - Today's recorder misses inference by +13 to +37 ms, and by +24 to +63 ms through the pair picker.
   - ALOHA (ACT's own collection code) and LeRobot main use the same "newest at the instant" rule (both fetched).
2. **WP-3 cannot be built as written (Blocker).** Acceptance 10, the rule stamp and refusal, needs `data_manager.py`, which WP-3 lists as must-not-touch. No file in the package carries the stamp through a Daten edit. What a dataset without a stamp means is not defined.
3. **WP-3's give-up threshold is ambiguous.** The literal reading loses slots in 300–320 ms stalls (3/50 and 48/50 takes). Today's sampler loses none there. This breaks a CLAUDE.md invariant and makes the smoke's "no lost slot" check fragile.
4. **Several fences and texts are wrong or missing.**
   - Revision 2 promised fences that never reached the work packages.
   - WP-5 still documents WP-4 and leaves out WP-0, WP-6, the new variable and the stamp.
   - WP-0 does not run on CPU as written.
   - WP-6's browser acceptances have no harness, and its render-count acceptance tests nothing.
5. **G3+ should not gate WP-3's merge.** D4 is right; §9's sentence needs fixing. This needs no new owner decision. D1–D8 each hold on the evidence. D3 needs one owner confirmation about its consequence (see B1).

## 2. Findings

### Blocker

**B1. WP-3 acceptance 10 (the rule stamp and D3's refusal) is unbuildable inside WP-3's own file limits, and its meaning is undefined.**

Evidence (CONFIRMED by reading):
- D58's resume and create rule, which WP-3 is told to copy, lives in `data_manager.py::check_lerobot_dataset`: `scene_provenance.resume_refused`, then `write_stamp` after `_create_dataset`.
- WP-3's files.mustNot lists `PKG/data_processing/data_manager.py`.
- WP-3's files.may also lacks `scene_provenance.py` (or a sibling module), `record_texts_de.py` (the German sentence) and `data_editor_v3.py`.
- `data_editor_v3.py::_build` copies only the scene-camera stamp (`_scene_provenance().copy_stamp(...)`) into the output that `v3_surgery.assemble` builds through `LeRobotDatasetMetadata.create`. Every Daten delete, split, merge or „Beide behalten" would therefore drop a new `meta/` stamp.
- `v3_surgery.check_compatible` has exactly eight merge checks, mirrored in `daten/contract.py`, `datenContract.js` and `mergeChecks.js`.
- `hub_sync._local_ops` uploads every `meta/` file. A stamp, once written, travels to the Hub; a dropped one silently disappears there too.

Why it matters:
- The builder either breaks files.mustNot, or ships a stamp that a Daten edit erases.
- If "no file" means `phase` (D58's "no file means legacy" pattern), an edited grid dataset is then falsely refused on its next Start.
- In that same reading, every dataset recorded before 2.41.6 can no longer be continued under `grid`. The proposal never says so.
- If "no file" means "unknown", D3 protects nothing for old datasets.

Smallest fix:
1. Widen WP-3's files.may, or split this into its own package:
   - `data_manager.py` (the create and resume branches only);
   - a stdlib provenance module (`scene_provenance.py` or a sibling);
   - `record_texts_de.py`;
   - `data_editor_v3.py::_build`;
   - `v3_surgery.check_compatible`, plus the contract and page mirrors if merges across rules are refused (which "like D58" implies);
   - a test that counts zero LeRobot constructor calls, in the pattern of `test_data_manager_scene_provenance.py`.
2. Spell out the rest:
   - the stamp file's name, and "one stamp per dataset" (acceptance 10 says "each episode");
   - absent stamp = `phase` (my recommendation);
   - the refusal order D14 → D58 → rule → D4;
   - Daten edits carry the stamp, and merges across rules are refused.
3. Raise WP-3's layers and lenses (Daten engine; React if the merge row is added).
4. **Owner:** confirm D3's consequence: after 2.41.6 no dataset recorded earlier can be continued under its old name.

### Major

**M1. The grid's give-up threshold is under-specified, and the literal reading regresses the stall invariant.** CONFIRMED by simulation.
- §6 R says slots are decided "MARGIN_S after g_k", with "CATCHUP_MAX_S … unchanged".
- `SlotSampler` measures give-up from `g + delay`, where `delay = T·(1+HYST) + MARGIN_S` (`capture_timeline.py::SlotSampler.__init__`, `decide_due`).
- `sim/run_stall_loss2.py` uses the smoke's own stream generators (extracted by AST) and counts in-take lost slots over 50 takes:

  | Stall | `SlotSampler` | Grid, give-up from g+MARGIN | Grid, give-up from `SlotSampler.delay` |
  |---|---|---|---|
  | 300 ms | 0/50 | 3/50 | 0/50 |
  | 320 ms | 0/50 | 48/50 | 0/50 |
  | 350 ms | 50/50 | 50/50 | 3/50 |

- The literal reading breaks "a stall up to ~0.30 s loses nothing" (CLAUDE.md), and acceptance 6 then hinges on one seed.
- **Fix:**
  - Pin GridSampler's give-up base to `T·(1+HYST)+MARGIN_S`.
  - Add to acceptance 4: "300 ms and 320 ms stalls lose no in-take slot over 50 takes of the smoke generator".

**M2. Fences promised in revision 2 are not in the work packages** (Q1). The build agent reads the work packages, not revision 2's change table.
- WP-1 has neither "stamp before the resize in `_CaptureWorker.run`" nor the cross-layer acceptance with a real `SourceHistory` under a patched backward step (critic minor 13).
- No acceptance feeds the same histories to the inference path (`Communicator.get_latest_data`) and to `observation_at(now)` (critic minor 11). This is the only fence on the word "identical". By §6 I it is an easy equality test.
- §9's body still has 20 trials per cell with no minimum detectable effect, and still films a display counter (critic Major 5).
- **Fix:** WP-1 acceptances 5–6. WP-3 acceptance 11, using the stub loader of `test_communicator_source_counters.py`. Correct §9 or mark it as post-2.41.6.

**M3. Stale WP-4 text still drives WP-5, §9 and §14** (Q2: D5 and D8 contradicted).
- WP-5:
  - lists WP-4 in dependsOn;
  - asks to document "inference execution" and add G-EXEC;
  - omits WP-0 and WP-6;
  - omits `EDUBOTICS_RECORD_RULE` (the env-var section), the rule stamp and D3's refusal;
  - does not close the camera-zoom item in KNOWN-ISSUES;
  - does not rewrite rig gate A-R7 (it expects about 0 repeats, but grid yields 3–9 %) or G3's "SD ≤ 4 ms" acceptance.
- §14 says "All four are independent". That contradicts D5 (an image rollback undoes WP-2 and WP-3 together) and WP-3's dependency on WP-2.
- §9 still says "before WP-3 and WP-4 merge" and "WP-2, WP-3, WP-4 behind their variables", although WP-2 has no variable. Its A/B design still has execution arms.
- §6 E, §7's table, §11 and §0 item 3 still state WP-4.
- **Fix:** rewrite WP-5's dependsOn and task list, and remove WP-4 from §6 E, §7, §9, §11 and §14.

**M4. WP-0 does not run as written, and its metric cannot answer its own question** (Q3).
- **The CPU load path fails.** CONFIRMED in `physical-ai-server-opi:2.41.2`: `DeviceProcessorStep(device="cuda")` raises `AssertionError` on CPU.
  - LeRobot 0.5.1 `policies/act/processor_act.py` saves `DeviceProcessorStep(device=config.device)` (read).
  - `InferenceManager.load_policy` calls `make_pre_post_processors` without overrides.
  - So "loading exactly as InferenceManager.load_policy does" fails for a GPU-trained model (PLAUSIBLE that the saved JSON names `cuda`).
  - `chunk_engine.ChunkEngine.load(model_dir, 'cpu')` passes `preprocessor_overrides={'device_processor': {'device': device}}`, and it is the production (Cloud-Inferenz) path.
- **The metric has no ground truth.** Δ_age against Δ_seed compares a bias with variance; neither says whether predictions get worse.
- **Δ_next as defined compares rows that are not aligned.** Chunk k and chunk k+1 refer to timesteps one frame apart.
- **The gate can block the release.** The second seed is an ask-first training, there is no fallback if no qualifying model exists, and "a result that surprises the owner" is undefined.
- **Fix:**
  - Load with `ChunkEngine.load(dir,'cpu')` and call `.chunk(images_uint8_rgb, state, 100)`.
  - Make the primary metric Δ_err(A) = |π(A) − a[k..k+99]| and Δ_err(B), against the recorded action rows. Their difference bounds the most that grid recording can gain.
  - Align Δ_next (row i+1 against row i), and make Δ_seed optional.
  - Name a fallback model, and pre-register the reading threshold.
  - Allow either server image (the arm64 one runs natively on the build Mac; amd64 under emulation is slow).

**M5. WP-6's acceptances cannot be checked, and a simpler design exists** (Q4).
- Acceptances 1, 2 and 4 need "Chromium with the real `record.css`". No Playwright or harness is in the repository or CI (`git ls-files | grep -i playwright` is empty).
- Acceptance 3 is vacuous: `renderCount.test.jsx` mocks `image_topic_list: []`, so no stream ever loads.
- My headless-Chrome probe (`css/current.html`, `css/proposed.html`) loads the real `record.css` with the tile structure at 6 stage sizes × 3 views:

  | | Share of the picture visible | Tile shape |
  |---|---|---|
  | Today | 24–98 % | follows the window |
  | CSS-only override | 100 % in all 30 layouts | 4:3 within 0.001, inside its grid area |

- The CSS-only override needs no `ImageGridCell` change and no natural-size callback:
  - `.rec-tiles{container-type:size}`;
  - tile `width:min(cell-w, cell-h·4/3); aspect-ratio:4/3; place-self:center`.
- The corner marks keep framing the picture.
- **Fix:**
  - Implement WP-6 in CSS only, with `object-fit: contain` inside the 4:3 box so any other aspect still shows whole.
  - Drop the `onload` and natural-size plumbing. It also touches the `<img>` stream lifecycle that the open "camera picture freezes" item concerns.
  - Name a harness script as the acceptance tool.
  - Replace acceptance 3 with a test that fires `load` events, or drop it.

### Minor

- **m1.** §6 R says "`step = 1`". Acceptance 8 says `round(rate/fps)`, and `SlotSampler._decide` already computes `max(1, round(f_c·T))`. Fix §6 R.
- **m2.** WP-2's failing-test text still cites 98.4 %. The real picker gives 71.9 % at 16.5 ms apart and 52.6 % with 15.625 ms stamps on a random phase (`sim/picker.out`). The test still fails today, so only the text is wrong.
- **m3.** `observation_at` has no `arrived_by` parameter. Leader back-dating depends on which successors have arrived. Acceptances 1 and 6 must evaluate it on the decision's own snapshot.
- **m4.** WP-3 acceptance 2 (seeds 0–7, threshold 5 ms) has sampling noise near the threshold.
  - One fixed tick phase per seed gave Δmean −4.7 ms (seeds 2000+, `keys6.out`).
  - A fresh phase per tick gave +1.0 ms (`rules24.out`).
  - Fix: draw the inference phase per tick.
- **m5.** `RAS/tests/test_data_manager_scene_provenance.py::TheNodeInjectsTheProvider` execs `init_robot_control_parameters_from_user_task` with a namespace holding only `SlotSampler` and `TakeIntegrity`. A module-level helper or an `os` read outside the collection branch breaks it. Add the file to files.may, or keep the read inside the branch.
- **m6.** WP-1:
  - `phone_camera.py` would import `camera_bridge` (and with it cv2 and `win_camera`); put `capture_clock_ns` in a small module listed in files.may.
  - Acceptance 2's AST rule must exempt the offset line taken at import time.
  - `test_phone_camera.py::test_default_capture_ns_uses_host_clock` will fail. It is covered by files.may.
- **m7.** WP-6's files.may contains `ImageGridCell.js`, while its mustNot says "every stream URL builder", and `ImageGridCell.js` builds the URL. Say "the URL line must not change".
- **m8.** Stale text:
  - §16 C6 still says the cut is from `v2.41.4`;
  - §2's last row says `origin/main = v2.41.3` (it is v2.41.4 plus docs);
  - WP-3's summary sends the reader to "§9's no-rig test", which is WP-0 in §8;
  - D7 says the research figures were "not reproduced"; they are reproduced in range below.
- **m9.** Rollback is a hand edit of an unmanaged `.env` line on each PC and Pi. Under `phase`, resuming grid datasets is then refused. Document both in KNOWN-ISSUES.
- **m10.** "`slot_sampler_take` … run with `phase`": the smoke builds `SlotSampler` directly and reads no variable. Say so.
- **m11.** Reuse the scene-profile value table's strip set for the new variable, and fence it with a lockstep test.
- **m12.** `camera_ingest_node.py`'s comment (C4) stays stale although the arm image is rebuilt for 2.41.6 anyway.
- **m13.** The four-site bump to 2.41.6 has no work package.
- **m14.** Long-term maintenance: two samplers stay forever. Add a sunset trigger for `SlotSampler` to §10 (for example, one release after the A/B, or one release without a rollback).

## 3. Question 5: must G3+ gate WP-3's merge?

**No. D4 is right; fix §9's sentence. No owner decision is needed.**
- **Not unsafe.** WP-3 moves no arm, touches no Rule §2 path, and changes only which samples enter a dataset.
- **Not unsound.** In my model the grid's match with inference is robust across everything G3+ would measure:
  - stamp noise from 0 to 8 ms: W1 1.0–3.3 ms;
  - 15.6 ms stamp quantisation: 1.6–2.3 ms;
  - a −0.2 s clock step: 4.7 ms;
  - 15–30 Hz cameras: 0.7–2.7 ms.
- Today's rule (13–37 ms, up to +63 ms through the picker) and B3 (up to 23 ms) degrade with noise; the grid does not.
- C5 stays silent on grid takes: 0 of 144 warned (`sim/c5.out`).
- No G3+ outcome can flip D1 or D4 under the owner's stated criteria. G3+ sets the size of the aliasing quoted in the release note, WP-1's urgency, and the A/B's pre-registration.
- **What should gate:** a cheap real-rig check inside the normal pre-W6 hardware test. Record one take on a Windows rig and one on a Pi, and read the `capture take` line (frames = target, lost = 0, plausible repeats and skips). This catches integration bugs that no simulation sees.

## 4. Each decision and design choice, judged

| Item | Verdict | Evidence | Better alternative / owner needed |
|---|---|---|---|
| **D1** identical rule | **Holds as best** | Grid W1 0.7–4.7 ms against B3 2.3–22.8 and today 13–63 (`rules24.out`). ALOHA `robot_utils.ImageRecorder` keeps the latest frame only and `get_images()` returns it at call time (fetched). LeRobot main `record_loop` observes, reads teleop, sends, `add_frame`, with no camera timestamps (fetched). Cost: grid aliasing 2.9–8.7 % repeats plus equal skips, against ≤ 0.12 % for B3 and today with clean stamps | B3 wins on aliasing only while stamp noise is low, and loses robustness. A "fresh-frame observation timing" at both ends could save ~T/2 of staleness, but it is non-standard and needs fractional row alignment. Trigger: WP-0 shows strong image-age sensitivity. Owner already decided |
| **D2** leader newest at or before g | **Holds** | Grid label age 6.3–6.9 ms mean; interpolation removes about 5 ms (the research claim is CONFIRMED arithmetically). The follower is equally old (newest t ≤ g), so action−state stays consistent; interpolating the leader alone would skew it. ALOHA and LeRobot record a real reading | None worth it |
| **D3** refuse resume across rules | **Holds in principle, incomplete** | Mixed datasets are bimodal: recording means 66.5 vs 84.6 ms (S vs G). Refusing is cheap; see B1 for the gaps | **Owner:** confirm that pre-2.41.6 datasets can no longer be continued |
| **D4** `grid` default after WP-0 | **Holds** | Robust across noise; LeRobot and ALOHA convention. WP-0 informs and cannot flip it, but needs the fixes in M4 and a fallback so it cannot block the release | — |
| **D5** WP-2 and WP-3 together, no WP-2 switch | **Holds** | WP-2 alone improves old phase-trained models on two-camera rigs: mismatch +24.4 → +13.0 ms (good stamps), +63.2 → +19.4 ms (15.6 ms stamps). One-camera rigs are unaffected (the picker returns the latest frame) | — |
| **D6** 2.41.6 from main, cut from v2.41.6 | **Holds** (release trade-off) | Phase 0's diff touches no WP file. Its new `release.yml` mode treats a commit on main as `maintenance=false`, a normal release | — |
| **D7** WP-1 kept | **Holds** | Under grid the gain is small: ~0.8 ms W1 at 15.6 ms stamps, aliasing 6.7 → 4.3 %, clock-step transients removed. Under a `phase` rollback the gain is large (19 → 26 ms). QPC plus a fixed offset is the best feasible clock | — |
| **D8** WP-4 out; no de-jittered variant | **Holds** | `Drive Mode 4`, `Profile Velocity 50`, `Profile Acceleration 25` CONFIRMED in `omx_f.ros2_control.xacro` | — |
| Camera key `min(arrival, t+d)` | **Holds as best** | Worst per-frame state−image: arrival key 390 ms in a stall; `t+d` 299 ms after a −0.2 s step; `t` alone +19 ms Δmean at 8 ms noise; `min` 106–117 ms (`keys6.out`) | — |
| Slot grid with frame-count takes | **Holds** | Proven by today's design. Needs M1's give-up fix | — |
| Rollback variable | **Holds** | Cheap partial rollback; m9 and m11 apply | — |
| Rule stamp | **Holds with B1's fixes** | — | Owner confirmation (see D3) |
| WP-0's method | **Needs revision** | M4 | Ground-truth metric; no training needed |
| WP-6's approach (4:3, owner) | **Holds; simpler implementation exists** | M5 Chrome probe | CSS only |
| Research claims | **Reproduced in range** (model-dependent) | Today 13–37 ms (1 cam) and 24–63 ms (2 cams with picker) against "20–67"; after 0.5–3.2 ms (4.2 with a clock step) against "1–3"; noisy ≤ 3.3 ms against "≤ 7"; leader about 5 ms. All are PLAUSIBLE: the latencies are modelled | — |

## 5. Claims re-derived

- **CONFIRMED:**
  - WP-1's stamp sites: `camera_bridge.py` lines 255, 561 and 681, and `phone_camera.py` line 95 (sed).
  - GUI built with Python 3.11 (`release-installer.yml`); `timeBeginPeriod(1)` at `camera_bridge.py` line 1014.
  - `get_latest_data` goes through the picker; its callers are at `physical_ai_server.py` lines 2295, 2590 and 2960.
  - Every name WP-2 deletes appears inside `physical_ai_tools` only in `communicator.py`, so acceptance 3 is reachable.
  - The single construction site is `init_robot_control_parameters_from_user_task` (line 1664).
  - Gaps are computed inside `SlotSampler._decide`; `TakeIntegrity` uses `step` and `rate`.
  - The smoke's `slot_sampler_take` exists, with a 300 ms stall and 300 frames.
  - All three composes forward `- KEY=${…}` on `physical_ai_server`, and the opi compose and its twin are byte-equal.
  - The D58 stamp machinery lives where B1 says.
  - `ImageGrid` cells are 16/9, both `ImageGridCell` image classes use `object-cover`, and `.rec-tile::after` draws the corner marks.
  - `renderCount.test.jsx` loads no stream.
  - `DeviceProcessorStep('cuda')` asserts on CPU (image), and `ChunkEngine.load` overrides the device.
  - The named tests pass today: 80 passed across the two sampler test files and the communicator test.
- **CONFIRMED in my simulation (real code):**
  - arm labels duplicated 16.67 % at 25 Hz and 49.98 % at 15 Hz today, 0 % under grid;
  - WP-3's failing-test baseline: +13.0 ms against the proposal's +14.0;
  - C5 silent on grid takes;
  - M1's losses.
- **REFUTED:**
  - WP-2's "98.4 %" (52.6 %);
  - WP-3 as buildable within its own files.may (B1);
  - WP-0 as runnable via `InferenceManager.load_policy` on CPU.
- **PLAUSIBLE:** every absolute latency figure, which rests on modelled pipeline and transport delays.

## 6. What I could not check

- **Hub availability of a qualifying WP-0 model.** Asking would send the organisation name to an outside service, which my brief forbids.
- **Real Windows and Pi stamp granularity, jitter and bursts (G3+).**
- **Training outcome** (whether matched or tighter alignment trains better ACT): only the A/B can decide.
- **Chromium versions:** the Pi kiosk browser's support for container query units (WebView2 and current Chrome support them), and how Chromium fires `load` on an MJPEG `<img>`.
- **WP-6 on the Inferenz page:** the `ImageGrid` cell layout was not probed.
- **B3:** reused from the previous critic's `scratch/critic/cw.py` (same `capture_timeline.py`, sha256 `5b312e65…`), not rewritten.
