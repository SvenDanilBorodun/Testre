# REVIEW-FINAL-2.41.6: independent end-to-end review of `SPEC-2.41.6.md`

## Verdict

**The spec can be built once a few small text fixes are made.** I found no blocker. The design holds up when I re-derive it from the code:
- **The algorithm is clear enough to build twice.** I wrote my own `observation_at`/`GridSampler` from §3's text alone. On 300 stall takes it made exactly the same decisions as the writer's prototype.
- **Every behavioural claim I re-ran held:** stall behaviour, gap rules, step logic, C5 silence on clean takes, and the identity with inference.
- **Nothing moves the arm differently.**

Four majors make work packages unverifiable or contradict themselves:
- the WP-3c smoke cannot be checked before the merge;
- WP-V's own acceptance commands always fail;
- WP-3b's acceptance 9 cannot be met through the test engine it names;
- WP-0 writes a student's account name into a git-committed file.

All four are small edits to the spec. One self-chosen design detail, the camera key's upper median, is acceptable but not proven best (minor m1).

`git status --porcelain` in the worktree was empty before and after the review (`porcelain_before.txt` and `porcelain_after.txt` in the probe folder, both 0 lines), and no ignored `__pycache__` appeared. All my probes are in `/private/tmp/claude-501/-Users-svenborodun-Desktop-eduboticscode-Testre/1b35773c-86bf-4bdf-b0cc-737fdf101a3a/scratchpad/review-2.41.6/`. Gemini was not consulted: the dispatch did not approve it.

---

## Findings

### Blocker
None.

### Major

**M1. WP-3c acceptance 5 (the two new smoke scenarios) cannot be verified before the merge, but §4 requires every package verified before the merge.**
- **Evidence:** `docker-publish.yml` triggers only on a push to `main`, on `workflow_call` and on `workflow_dispatch`; it never runs on a PR. §8 and R2 accept this ("check docker-publish's smoke-test on the merge commit"), which contradicts §4 ("it merges only when every package passed its verification").
- **A pre-merge path exists, and I ran it:**
  ```
  docker run --rm --platform linux/arm64 -v "$WT":/w:ro --entrypoint bash ghcr.io/svendanilborodun/physical-ai-server-opi:2.41.2 \
    -c 'source /opt/ros/jazzy/setup.bash && source /root/ros2_ws/install/setup.bash && export PYTHONPATH=/w/physical_ai_tools/physical_ai_server:$PYTHONPATH && python3 /w/.github/scripts/record_fsm_smoke.py'
  ```
  The package resolved from the worktree (`PKG /w/physical_ai_tools/...`). All 14 current scenarios passed with the real LeRobot 0.5.1 writer, `SMOKE RESULT: PASS`, in 95 s (`rv_smoke_premerge.out`).
- **Why it matters:** a failing scenario would otherwise first show up on `main` and block the tag.
- **Fix:** add this command to WP-3c's testCommands as the pre-merge proof of acceptance 5 on arm64. Keep amd64 as the post-merge CI check in R2.

**M2. WP-V's acceptance lines 3–4 always fail, even after a correct version bump.**
- **Evidence:** `grep -oE 'return "…"' … | grep -oE '[0-9.]+$'` cannot match, because the matched text ends with `"`. Run on today's tree, the check fails for the current value 2.41.5 (rc=1, empty output). `release.yml` lines 219–221 use `grep -oE '[0-9]+\.[0-9]+\.[0-9]+'` instead.
- **Fix:** copy `release.yml`'s extraction into WP-V's acceptance.

**M3. WP-3b acceptance 9's last clause cannot be met through the named harness.** The clause says a grid + stampless merge gives `incompatible` with a detail naming `record_rule`.
- **Evidence:** `test_data_editor_v3_gate.py`'s fake engine ignores stamps. `_fake_check_compatible` returns `[(c not in ENGINE.incompatible, c) for c in MERGE_CHECKS]`. Through that fake, the merge is assembled and then `_record_rule().copy_stamp(...)` raises `ValueError` inside `_build`. That becomes `DataEditError(RUN_EDIT_FAILED_DE, code='internal')`, not `incompatible`. D58's own fake-engine test (`test_scene_provenance_daten.py::test_two_scene_cameras_never_make_one_output`) asserts exactly this fail-closed result.
- **Fix:** split the clause.
  - Fake engine: no output is built, and the error is `RUN_EDIT_FAILED_DE`.
  - Real engine (`SRV/test/test_record_rule.py`, which needs av/pyarrow and runs in CI's python-tests): `v3_surgery.assemble` raises `SurgeryError('incompatible', 'record_rule')`.

**M4. WP-0 puts personal data into a committed file and contradicts itself; using a student's dataset is not owner-approved.**
- **Evidence:**
  - Acceptance 1 requires "model repo@revision and dataset repo@revision" in `PLAN/SENSITIVITY.md`, which is force-added to git.
  - A student dataset id is `<student HF account>/<robot>_<task>`, i.e. the student's account name.
  - The same WP says "no token, user name or organisation name is ever written into the report". A verifier must fail one of the two statements.
  - Rung 1 downloads a student's recording, possibly with hands or faces in view, to a developer machine, optionally with the operator's `HF_TOKEN`.
  - Nothing in `DECISIONS.md` approves using student data for engineering analysis.
- **Fix:**
  - Write `sha256(repo_id)[:12]@<40-hex revision>` in the report and keep the clear ids out of git.
  - Have the owner either approve rung 1 explicitly (and run it, if a token is needed) or start at rung 3.
  - Rung 3 very likely works: the public model `lerobot/act_aloha_sim_transfer_cube_human` ships processor JSONs, one camera, 14-dimensional state. Its dataset is v3.0 with 50 episodes × 400 frames at 50 fps (Hub metadata read). The report should note that one frame is 20 ms there and the scene is simulated.

### Minor

- **m1. The camera key's upper median makes recordings slightly fresher than inference when delivery jitter has a heavy tail.** This is simulation, not hardware (`rv_match.out`, `rv_keys.out`). Dataset minus inference, Δmean of follower.e − camera.e:

  | Delivery tail (exponential) | Spec key (median) | p75 key | Arrival-only key |
  |---|---|---|---|
  | 3 ms | +0.9 ms | +0.1 ms | −0.4 ms |
  | 10 ms | +4.5 ms | +2.2 ms | −0.4 ms |
  | 20 ms | +10.8 ms | +4.5 ms | −0.1 ms |
  | 3 ms + a 300 ms stall every 5 s | +0.8 ms (worst 109 ms) | −0.1 ms (worst 112 ms) | −8.4 ms (worst 397 ms) |

  - §0's "within 0.2 ms" holds only for the generator's light 3 ms tail.
  - **Fix:** say so in §0, WP-3a and WP-5.
  - Optionally, add per-camera p50/p90 of `arrival − t` to the `capture take` line inside `_log_take` (WP-3c already owns that file), so every real take measures the tail. Revisit the quantile once those numbers exist.
- **m2. WP-2 leaves a stale docstring.** `camera_ingest_node.py`'s module docstring (lines 31–35: "lets the recorder's camera pairer align the pair … only ever compared camera-to-camera") becomes stale. WP-2 allows only `#` comment lines inside `_image_msg`, and acceptance 6 would fail a docstring fix. **Fix:** allow that docstring paragraph in files.may and in acceptance 6.
- **m3. Two comments in `physical_ai_server.py` become stale:** `# C3 unchanged; no decode` at the cloud tick's `get_latest_data()` call (~line 2960) and `(unchanged, C3/D5)` (~line 1644). No package may touch them. **Fix:** allow those comment lines in WP-3c.
- **m4. WP-0's command names an image that does not exist yet.** It uses `physical-ai-server-opi:2.41.5`, which appears only after `v2.41.5` is tagged, while WP-0 runs first. **Fix:** use any existing 2.41.x tag (2.41.2 is on this host) and record its digest.
- **m5. One of WP-3a acceptance 7's two options cannot be built.** "Parametrise them" needs `_decisions_for_take` edited, but files.may allows only `_run`'s keyword: the six tests call `_decisions_for_take`, not `_run`. **Fix:** name "repeat them in `test_grid_sampler.py` via `tc._run(..., sampler=GridSampler)`" as the way. I re-ran the six tests with my GridSampler patched in: 6 pass, and the clean take fails only on `repeats == 0` (2 repeat/skip pairs, no warning; `rv_gaps.out`).
- **m6. "Extend the module docstring" conflicts with acceptance 12 ("no line changed").** The docstring's "Four pieces:" line becomes false. Separately, acceptance 12's `grep '^-[^-]'` misses a removed blank line. **Fix:** say "insert lines only" and use `git diff --numstat` with deletions == 0.
- **m7. WP-3b acceptance 5's purity rule forbids `from __future__ import annotations`,** which is house style (`scene_provenance.py` has it). **Fix:** allow `__future__`.
- **m8. "2.41.6" is hard-coded in five places:** three robot sentences, `datenCopy.ruleBad` and the release note. If Phase 0 needs a hotfix tagged first, all five are wrong. **Fix:** one version constant per language, checked against `VERSION` in WP-V; or leave the version number out of the robot sentences.
- **m9. The release note closes German quotes with ASCII `"`** („Daten", „Aufnahme", „Inferenz"). Use `“`.
- **m10. R6 is missing two checks that §5.3 says only hardware proves:**
  - the rollback round trip: `.env` line → „Umgebung starten" → `"rule": "phase"`, no stamp → the NEW sentence on the grid dataset's name → remove the line;
  - a check that `meta/edubotics_record_rule.json` exists on disk and, after an upload, on the Hub.
- **m11. X4 copies only the camera dict.** `get_latest_data` still returns the live follower and leader dicts. `clear_latest_data()` can set them to None mid-use, the same race X4 fixes for cameras. **Fix (optional):** copy all three.
- **m12. WP-5 task list:** also amend CLAUDE.md's React Daten bullet "The merge panel's eighth row is the scene camera" (it becomes the ninth row, plus the library field `record_rule`).
- **m13. Ownership gaps.**
  - Q2's fallback ("`DECISIONS.md` records the owner's go") names a file no package owns. Say it is an owner/architect edit outside the packages.
  - Informational, no fix needed: the smoke's `_stalled` generator delivers frames out of order when an arrival falls exactly on the stall's end. Seed 1017 at 300 ms gives one camera step of 8 for both samplers (`rv_step8.out`). It is harmless for `grid_rule_take`, which uses seeds 1001–1003 and passes all its criteria.

---

## Decisions and design choices

| Item | Verdict | Basis |
|---|---|---|
| D1 one rule | **Best** | LeRobot 0.5.1 confirmed in the image: robots read cameras with non-blocking `read_latest()` (so_follower, koch, omx_follower), and `record_loop` takes the observation, then the teleop action, then `add_frame`. My simulation: grid within 0.9–1.6 ms of inference at a light tail, against +13.6 to +35.5 ms for today's SlotSampler (`rv_match.out`). |
| D2 leader newest ≤ g | **Best** | Matches LeRobot's ordering. Interpolation would skew action against state. |
| D3/D9 refuse resume across rules | **Best given the owner's premise** | Mixed datasets are bimodal. The owner confirmed the cost (D9). |
| D4 grid default after WP-0 | **Holds** | WP-0 is information only. Rung 3 likely exists, so Q2 is likely moot. |
| D5 WP-2 + WP-3 together, no WP-2 switch | **Holds** | On WP-2's change alone: today's picker returns a non-newest frame on 45–56 % of calls at random phases (`rv_identity.out`). |
| D6 2.41.6 from main, cut from v2.41.6 | **Holds** | Release trade-off. `release.yml` decides its mode by ancestry (lines 230–261). |
| D7 WP-1 kept | **Acceptable** | QPC plus one epoch offset is sound; it matters most under the `phase` rollback. Long term, a Media Foundation sample time could stamp closer to exposure (G3+). |
| D8 WP-4 and de-jitter out | **Holds** | — |
| `GridSampler(SlotSampler)` overriding `_complete`/`_decide` | **Best for this release** | Keeps the rollback byte-identical. Removing SlotSampler later (N5) means moving `decide_due` and its helpers into GridSampler, a mechanical change that flips acceptance 5. |
| Camera key `min(arrival, t + median)` | **Acceptable; a better variant may exist** | Stall-robust, but biased with heavy tails (m1). Measure the tail, then choose the quantile. |
| `get_latest_data` returns a copy | **Best** | The identity is exact by construction (key ≤ arrival ≤ now): 0 differences in about 125 k random-instant calls on the real Communicator with noise, 15.625 ms quantisation and late callbacks (`rv_identity.out`). Extend the copy to follower and leader (m11). |
| Stamp file only under `grid`, absent = `phase` | **Best** | Keeps `phase` datasets byte-identical to 2.41.5. A separate file avoids breaking D58's strict key set. |
| Refusal order D14 → D58 → rule → D4 | **Best** | CLAUDE.md's D58 bullet prescribes it ("a later resume refusal joins between D58 and D4"). |
| Ninth merge check | **Necessary** | `copy_stamp` has no correct output for mixed sources. The real engine refuses inside `assemble`. |
| WP-3 split 3a/3b/3c | **Best** | No file overlap between them, so they can be built in parallel. |
| WP-0 redesign | **Acceptable after M4** | The load path works (`ChunkEngine.load(dir,'cpu')`; LeRobot falls back from cuda to cpu, as P7's output shows). |
| `capture_clock.py` as its own module | **Best** | Keeps cv2 out of the phone receiver. Static relative imports are already used in both modules, so PyInstaller follows them. |
| WP-6 CSS only with `@supports` | **Best** | I re-ran the writer's harness: 168/168 tiles and 36/36 cells 4:3 and fully visible. The real DOM has `.rec-tile` as direct grid children (CameraTiles returns a fragment). The Inferenz height chain is definite, so `container-type: size` cannot collapse it (read, not rendered). The guard adds little: the Aufnahme page already needs container queries unguarded (`.rec-page{container-type:inline-size}`, `@container rec`), and `system.css` already uses `cqi`. |
| Release and rollback plan | **Acceptable after M1, M2, m10** | Cloud, database, Railway and Modal are untouched (checked by file list). W2 does not fire; W3 deploys with no visible change. |

## Q1 and Q2

- **Q1 — include the real-rig take check before W6: yes.** About 15–20 minutes per platform, inside the episode R6 already records. Read the `capture take` line (`"rule": "grid"`, frames = target, `lost` 0, repeats ≈ skips, `excess_rep` < 2). Also check the stamp file on disk and, on Windows, the `phase` rollback round trip (m10). These catch what no simulation sees: the `.env` → compose → container path, the frozen-exe import, a sampler failing into the latest-frame fallback, and the real delivery tail (m1).
- **Q2 — merge WP-3c if WP-0 finds no model: yes.** No pre-registered reading argues for `phase`, and D4 makes the test informative, not a veto. The question is probably moot: rung 3 has a public candidate (M4). Record the go in `DECISIONS.md`.

## The writer's stated risks
1. **No Hub query for WP-0's model:** a public rung-3 model exists (read from Hub metadata, not loaded). Mitigate with M4.
2. **New smoke scenarios unproven with the real writer:** fully mitigated by M1's pre-merge command (shown to work).
3. **Windows 3.11 frozen build:** R3's installer build proves the bundling; R6 proves the runtime import. The risk is low because both modules already import relatively.
4. **Container units on Pi LAN clients' browsers:** a pre-existing dependency of the Aufnahme page, so no new exposure.
5. **Robots below 2.41.6 ignore the stamp after a rollback:** accepted and documented. Tell teachers with any image rollback; W6 forces the update forward.

## Claims re-derived

**CONFIRMED (observed):**
- LeRobot 0.5.1's camera and record-loop behaviour (read in the opi 2.41.2 image).
- Stall losses per take equal SlotSampler's: 0 at 0/250/300/320 ms, 50 in total at 350 ms, 150 at 400 ms; never more than 2 decisions per call; my GridSampler identical to the writer's prototype on every take (`rv_stall.out`).
- At 300 ms the same 3 takes warn under both samplers; at 250 ms grid adds one take (an "Armdaten verspätet" warning).
- C5 silent on 50/50 clean takes.
- The gap tests: 6/7 pass under grid (`rv_gaps.out`).
- Step logic: step {2} for a 60 Hz camera and the excess-repeat warning appears; forced step 1 silences it (`rv_p6_step.out`).
- The identity with inference (above).
- Today's picker fails WP-2's test.
- WP-1's stamp sites: `camera_bridge.py` lines 255/561/681 and `phone_camera.py` line 95.
- The four exec tests never reach the collection branch.
- `env-forwarding-guard` greps any `EDUBOTICS_*` literal in the package, so `record_rule.py`'s literal satisfies it.
- No training preflight has a `meta/` allowlist.
- The WP-6 layout numbers.
- The 80-test baseline passes on the host.
- WP-5's grep targets exist today.
- The pre-merge smoke path works.
- Grid aliasing on the smoke streams: 5.4 % repeats + 5.4 % skips.

**PLAUSIBLE:** LeRobot ignores the new `meta/` file in training (D58 precedent; the new resume scenario will load it locally); managed-training model repos are public (`create_repo` is called without `private=`; the organisation's default is unknown); Python 3.11's `time.time_ns` has 15.6 ms resolution on Windows; every absolute latency figure (modelled).

**REFUTED:** WP-V's acceptance commands (M2); WP-3b acceptance 9 through the fake engine (M3); §0's 0.2 ms as a general bound (m1).

## What I could not check
- Real rigs (stamp jitter, delivery tail, QPC in the frozen exe), amd64 smoke runs, a real WebView2 and Pi client browsers.
- Rung-1 models on the Hub: I did not query, because it would send the organisation name.
- Whether ACT trains better under either alignment (the A/B, N3).
- One end-to-end cloud training on a stamped dataset. It is cheap if started and cancelled before the first heartbeat, and is the owner's call.
