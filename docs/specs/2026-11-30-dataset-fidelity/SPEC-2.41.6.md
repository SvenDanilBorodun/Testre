# SPEC 2.41.6 — One observation rule for recording and inference, and 4:3 camera tiles

Final implementation spec. Dated 2026-12-01. Architect: Opus 5.5, zero trust. Base: `origin/main` `d8582b10`
(VERSION 2.41.5, **not yet tagged** when written: the newest tag was `v2.41.4` `fd3e0d2c`; since tagged `v2.41.5` at
`d8582b10` and **held, never released**, D10) plus this folder's documentation commits on `docs/dataset-rev4`
(`2bfc5542`). LeRobot 0.5.1 as shipped.

**This file is what the coders build and the verifiers check.** It supersedes `PROPOSAL.md` (every revision) for the
build; `PROPOSAL.md` keeps its stale text (WP-4, the 98 %, the `v2.41.4` cut) unedited, because only this file may be
written now. Owner decisions D1–D9 (`DECISIONS.md`) bind it; where evidence argues with one of them it is in §9, not
in the design. Every finding of `REVIEW-CRITIC-2.md` is folded or declined with a reason (§12).

Abbreviations: `PKG` = `physical_ai_tools/physical_ai_server/physical_ai_server`, `SRV` =
`physical_ai_tools/physical_ai_server`, `RAS` = `robotis_ai_setup`, `MGR` = `physical_ai_tools/physical_ai_manager/src`,
`PLAN` = `docs/specs/2026-11-30-dataset-fidelity`, `SCR` = the probe folder
`/private/tmp/claude-501/-Users-svenborodun-Desktop-eduboticscode-Testre/1b35773c-86bf-4bdf-b0cc-737fdf101a3a/scratchpad/spec-2.41.6/`
(throwaway; the probes' numbers are copied into this file). Labels: **CONFIRMED** (observed; the probe or line is
named), **PLAUSIBLE** (argued or modelled), **ASSUMPTION** (not checked; said so where a coder sees it).

**Revision 2 (2026-12-01, end-to-end review folded).** `REVIEW-FINAL-2.41.6.md` (no blocker, M1–M4, m1–m13) is
folded; every finding was re-checked against the code or re-run first (probes P18–P21, §11). What changed:
- WP-3c has a PRE-merge arm64 smoke command; amd64 stays the post-merge CI check (M1).
- WP-V's checks copy `release.yml`'s own extraction, proven to pass on a correct bump and fail on a wrong one (M2).
- WP-3b acceptance 9 is split into the fake engine (fails closed with `RUN_EDIT_FAILED_DE`) and the real engine
  (`SurgeryError('incompatible', 'record_rule')`) (M3).
- WP-0 starts on a public model, writes no student repo id into git (`sha256(repo_id)[:12]@<rev>`), and uses a
  student's model only after the owner's explicit yes, new owner question Q3 (M4).
- The camera key's bias under a heavy delivery tail is stated, and the `capture take` line now carries each camera's
  `arrival − t` spread so real takes measure it (m1, new non-goal N13).
- No version number in robot or page sentences (m8); the other minors are folded where they apply (§12, last
  table). Rows and sentences this revision changed are not marked; §12 says where each finding landed.

**Revision 3 (2026-12-02, the owner's answers).** `DECISIONS.md` D10–D13 bind it:
- **D10, 2.41.5 is held:** the tag `v2.41.5` exists, its release run was cancelled before any production step, and
  2.41.6 carries Phase 0's safe part to the fleet together with this work (2.41.4 → 2.41.6). R0, R6, R7, the rollback
  table and §13 changed: the hardware test installs over 2.41.4, the rollback target is 2.41.4, the release note gets
  Phase 0's paragraph (WP-5), and new risk 10 says what one release for both costs.
- **D11 (Q1):** the real-rig take check runs on **Windows only**; no Pi take (§5.3, R6, §13 risk 9).
- **D12 (Q2):** WP-3c may merge with `SENSITIVITY.md` reading "not run" (WP-3c acceptance 6).
- **D13 (Q3):** WP-0 may also run on the owner's own model (rung 0) and on a student's model and dataset (rungs 1–2),
  under the unchanged privacy rule (WP-0, N14, X15, §8).

---

## 0. Summary

1. **One rule** (D1): at every decision instant `g`, each source's newest sample at or before `g` —
   `capture_timeline.observation_at(g, …)`. Recording applies it at the slot instants (new `GridSampler`, a
   subclass of today's `SlotSampler` that keeps its slot grid, schedule, catch-up, give-up, integrity and gap
   rules); inference applies it at its tick, which is exactly "each camera's newest delivered frame" once the
   two-camera pair picker is deleted (WP-2). On identical simulated streams with a light delivery tail (exponential,
   mean 3 ms) recording then matches inference within |Δmean| −0.2 to +2.0 ms across generator realisations (today
   +12.8 to +13.3 ms; P2, P20). **With a heavier tail the camera key's median makes recordings slightly fresher than
   inference** (simulated: +4.7 ms at a 10 ms tail, +10.4 ms at 20 ms; today's sampler +19.9 / +31.8 ms on the same
   streams; P20, reviewer `rv_keys.out`). Real tails are unmeasured; every `capture take` line now reports them (WP-3c),
   and N13 says when to revisit the quantile.
2. **The rule is stamped** in every dataset a `grid` session creates (`meta/edubotics_record_rule.json`,
   `{"v":1,"record_rule":"grid"}`); no stamp means `phase` (D9). Resuming across rules is refused in German after
   D14 and D58 and before D4 (D3); Daten edits carry the stamp; merges across rules are refused by a ninth merge
   check `record_rule`.
3. **`grid` is the default** (code and composes), `EDUBOTICS_RECORD_RULE=phase` the one-variable rollback of
   recording (D4); inference has no switch (D5). WP-0's no-rig sensitivity result is recorded before the default
   lands.
4. **Windows camera stamps** come from QPC plus one epoch offset (`capture_clock.capture_clock_ns`, WP-1), taken
   before the resize.
5. **4:3 tiles** on Aufnahme and Inferenz, CSS only, the whole picture shown (WP-6).
6. Nine work packages (WP-0, 1, 2, 3a, 3b, 3c, 6, V, 5), one feature branch, one PR, shipped as **2.41.6** from
   `main` after `v2.41.5` exists (tagged, never released: 2.41.6 carries Phase 0's safe part to the fleet too, D10);
   `release/2.41` is then cut from `v2.41.6` (D6).

---

## 1. Scope and non-goals

**In scope:** WP-0 (sensitivity test, no product code), WP-1 (Windows capture clock), WP-2 (inference observes each
camera's newest frame), WP-3a (`observation_at`, `GridSampler`), WP-3b (the record-rule stamp, its refusal, its Daten
carry and merge check), WP-3c (wiring, the variable, the composes, the smoke), WP-6 (4:3 tiles), WP-V (version
2.41.6), WP-5 (documentation).

**Non-goals of this round, each with the trigger that brings it in scope:**

| # | Not done | Trigger |
|---|---|---|
| N1 | **WP-4**, inference commanding each action like teleop (`time_from_start = 0`) or 100 Hz forward interpolation (D8). Its own safety-reviewed spec (Rule §2, ask-first): redo the servo model with `Drive Mode 4`, add the three discontinuity cases to G-EXEC, weigh LeRobot 0.5.1's `ActionInterpolator`. | The owner starts that spec. |
| N2 | The research conclusion's **de-jittered variant** (D8). | Teachers find the Daten player's stutter from repeated/skipped frames disturbing. |
| N3 | **The rig A/B experiment** (same raw bag → `phase` and `grid` datasets → ACT trained identically → offline and online score). When planned: pre-register sample size and minimum detectable effect; never decide "keep unless lower beyond the interval" on 20 trials (±20 points); G3+ latency is measured with a hardware-synchronised light source, never a filmed display counter (REVIEW-CRITIC Major 5). | WP-0 reads R2 (image age matters, §WP-0), or the owner wants a training-quality claim for `grid`. |
| N4 | **G3+ rig measurements** (Windows stamp granularity with QPC, camera pipeline latency, stamp jitter; the same on a Pi; and, as a later candidate, stamping with Media Foundation's sample time, closer to exposure than QPC after `read()`, reviewer's design table). They no longer gate anything (REVIEW-CRITIC-2 §3): they size the aliasing figure and the A/B's pre-registration. | N3 is planned, or a rig shows misaligned frames. |
| N5 | **Removing `SlotSampler`** (the rollback; two samplers stay, critic m14). Remove it, the variable and the `phase` branch, keeping the reader's "no stamp = `phase`" so old datasets are still refused. | One release after 2.41.6 in which no school needed `EDUBOTICS_RECORD_RULE=phase` (the owner asks the schools), or the A/B decides — whichever first; at the latest with spec C's C5-01 if the native recorder ships `GridSampler` only. |
| N6 | **Pi camera stamps** (usb_cam realtime clock, NTP steps at boot on a board without an RTC; PLAUSIBLE). | G3+ on a Pi shows a step, or a teacher reports misaligned frames on a Pi. |
| N7 | **`ClockMap` backward-step detection** (KNOWN-ISSUES m3). WP-1 removes the Windows source. | As N6. |
| N8 | **LeRobot 0.6.1 / CRF 21 `tune=psnr` / JPEG quality** (the paused port, `docs/plans/2026-11-15-lerobot-061-av1/`). That port must carry BOTH `meta/` stamps through LeRobot ≥ 0.6's writer (it keeps foreign `meta/` files; it drops unknown `info.json` keys). | The port resumes. |
| N9 | **"Fresh-frame observation timing"** (the critic's alternative to D1, §4: decide at both ends at a frame's arrival). | WP-0 reads R2 strongly AND the owner reopens D1. |
| N10 | **A Start-time notice** naming an old dataset before Start (the refusal comes at Start). | Teachers report confusion about the refusal. |
| N11 | **Inferenz page JS** (`ImageGrid.js` keeps its inline `16/9`, overridden in CSS). | A later Inferenz change touches `ImageGrid.js` anyway: then set `layout` to `4/3` and drop the `!important`. |
| N12 | **Arm-data interpolation** of any source, the leader included (D2). | Never in this design. |
| N13 | **Revisiting the camera key's quantile** (the median `d_c` in §3 O3; a p75 halves the simulated bias at a heavy tail, arrival-only removes it but bakes stall-delayed images into the data, reviewer m1). | The `capture take` lines of real rigs (WP-3c's `delay_ms`) show `p90 − p50` of `arrival − t` ≥ 10 ms on a camera: for an exponential tail the simulated bias is about 0.3 × that spread, ≈ +3 ms there (P20). |
| N14 | **Analysing a student's recording or model** in WP-0 (rung 1). | Trigger met 2026-12-02: the owner answered Q3 (b) with yes (D13), so rungs 1–2 are in scope under WP-0's privacy rule; no longer a non-goal. |

---

## 2. Decisions applied, interpretations, and every deviation from the proposal

| Decision | Where it lands |
|---|---|
| D1 identical rule | §3, WP-3a, WP-2 |
| D2 leader = newest reading at or before `g` (unstamped: back-dated inside a burst, today's `_newest_le_backdated`; stamped natively: newest `t ≤ g`) | §3 O2, WP-3a acc. 1 |
| D3 resume across rules refused, one stamp per dataset | WP-3b |
| D4 `grid` default only after WP-0 ran and its result is recorded; `phase` rollback stays | WP-0, WP-3c acc. 6, §6 |
| D5 WP-2 and WP-3 together, no WP-2 switch (approves reversing owner decision C3 and amending R5-1) | one PR, one release; §6 rollback |
| D6 ship 2.41.6 from `main` after 2.41.5; cut `release/2.41` from `v2.41.6` | §6 |
| D7 WP-1 stays; critic re-check done (`REVIEW-CRITIC-2.md`) | WP-1 |
| D8 WP-4 and the de-jittered variant out | N1, N2 |
| D9 no stamp = `phase`; students told why and to choose a new name; the release note tells teachers | §3 S, WP-3b, WP-5 |

**Interpretation (stated so nobody has to guess):** D3's "like D58" includes D58's merge rule — Daten never merges two
datasets of different rules (a ninth merge check), because a merge would create exactly the mixed dataset D3
forbids, and `copy_stamp` has no correct output for mixed sources (critic B1 "which 'like D58' implies"). The
release note says so to teachers.

**Deviations from `PROPOSAL.md` and why:**

| # | Proposal | This spec | Why |
|---|---|---|---|
| X1 | WP-3 one package | WP-3a (rule), WP-3b (stamp), WP-3c (wiring) | B1 widened the files to the Daten engine and React; three verifiable commits |
| X2 | `GridSampler` "decided … or `MARGIN_S` after `g_k`" | `GridSampler(SlotSampler)` inherits `decide_due`: considered from `g + T·(1+HYST)`, given up after `g + T·(1+HYST) + MARGIN_S + CATCHUP_MAX_S` | M1: the literal reading loses slots at 300/320 ms; inheritance makes every take's loss equal today's (P1c) |
| X3 | `step = 1` | `step = max(1, round(rate·T))`, SlotSampler's | m1, P6 |
| X4 | `get_latest_data` returns `camera_topic_msgs` | returns shallow copies of the camera, follower and leader dicts | the sensor thread assigns into the live dicts (and `clear_latest_data()` sets them to None) between the caller's None-check and its use; copies make the observation one decision (reviewer m11) |
| X5 | WP-6 natural-size plumbing, `ImageGridCell` changes, render-count acceptance | CSS only (record.css, inference.css), a headless-Chrome harness, a source fence; no JS file | M5, m7; keeps the open "camera picture freezes" `<img>` lifecycle untouched |
| X6 | WP-0 via `InferenceManager.load_policy`, Δ_age vs Δ_seed | `ChunkEngine.load(dir, 'cpu')`, error against the recorded actions, aligned Δ_next, optional Δ_seed, a model-selection rule with fallbacks, pre-registered reading | M4, P7 |
| X7 | `capture_clock_ns` in `camera_bridge.py` | its own module `gui/app/capture_clock.py` | m6 |
| X8 | "the rule that recorded each episode is stored" | one stamp per dataset, written only for `grid`; absent = `phase` | B1, D9 |
| X9 | no merge rule | ninth merge check `record_rule`; Daten carries the stamp | B1 |
| X10 | acceptance "max (follower t − image t) ≤ 130 ms" under a stall | dropped; replaced by per-take lost-slot equality with `SlotSampler` | the smoke generator puts cameras in their own clock domains, so the bound is not well defined; equality is stronger |
| X11 | — | the `capture take` log line gains `"rule"` | the hardware take check (§5.3) reads it |
| X12 | — | the PR merges only after `v2.41.5` is tagged | VERSION on `main` is 2.41.5 untagged; a merge before the tag would put this work into 2.41.5. Met: `v2.41.5` = `d8582b10` (2026-12-01), held unreleased (D10) |
| X13 | WP-5 documents WP-4, omits WP-0/WP-6/the variable/the stamp | rewritten | M3 |
| X14 | the refusal names the version ("vor Version 2.41.6") | no version number in any robot or page sentence; the release note carries it | reviewer m8: a version in a runtime sentence is a release fact that only one commit can check (a "first release with `grid`" constant cannot be held equal to `VERSION` after the next bump), while „frühere/neue Aufnahmeweise" stays true in every later release; the student gets the why from the sentence, the teacher the version from the note |
| X15 | WP-0 starts on the managed pipeline's models | starts on the public `lerobot/act_aloha_sim_transfer_cube_human`; students' models only after Q3 (approved 2026-12-02, D13: an additional section after the public model) | reviewer M4 (privacy) |

---

## 3. The rule, normatively (WP-3a and WP-3b implement exactly this)

**Items.** A history is `SourceHistory.snapshot()`: a list of `(seq, arrival, t, msg)` in arrival order; `t` is the
`ClockMap`-mapped stamp (non-decreasing per source). Nothing in this section changes `ClockMap`, `SourceHistory`,
`SlotSampler` or `TakeIntegrity`.

**O. `observation_at(g, cams, follower, leader, *, leader_stamped=False) -> dict`** — new, pure, stdlib, in
`PKG/communication/capture_timeline.py`. Returns `{'cams': {name: item | None}, 'fol': item | None, 'lea': item | None}`;
never raises on empty lists; evaluated on whatever snapshot it is given (critic m3: there is no `arrived_by`; the
caller passes the snapshot of its own decision).
- **O1 follower:** the item with the largest `seq` among items with `t ≤ g` (= `_newest_le(follower, g, math.inf)`).
- **O2 leader:** `None` when `leader is None`. Unstamped (`leader_stamped=False`, the OMX): `_newest_le_backdated(leader, g,
  math.inf, SlotSampler.LEADER_BURST_FRAC)` (the returned item carries the back-dated `t`). Stamped (native, spec C
  C5-01): `_newest_le(leader, g, math.inf)`.
- **O3 each camera independently:** `d = _camera_delay(items, g)` = the **upper median** `sorted(xs)[len(xs) // 2]` of
  `xs = [arrival − t for items with t ≤ g][-CAMERA_DELAY_ITEMS:]`, or `0.0` when `len(xs) < CAMERA_DELAY_MIN_ITEMS`;
  `CAMERA_DELAY_ITEMS = 60`, `CAMERA_DELAY_MIN_ITEMS = 5` (new module constants). The camera's key is
  `_camera_key(item, d) = min(arrival, t + d)`. The choice is the item with the largest `seq` among items with key ≤ `g`.
  **Known bias (reviewer m1, P20):** the median `d` under-estimates the delay of frames in a heavy delivery tail, so
  such frames count as "arrived by `g`" a little before they did and a recording is slightly fresher than inference:
  simulated +2.0 ms at an exponential tail of mean 3 ms, +4.7 ms at 10 ms, +10.4 ms at 20 ms (about 0.3 × the
  `p90 − p50` spread of `arrival − t`). Arrival alone removes the bias but records stall-delayed images inference
  never sees (worst 397 ms vs 109 ms, reviewer `rv_keys.out`); the median is kept and measured (WP-3c `delay_ms`,
  N13).
- **O4:** no cross-camera pairing.
- **At inference** `g = now` and every item in a history has arrived, so every key ≤ arrival ≤ now: O3 returns the
  newest delivered frame and O1 the newest follower. That is the identity WP-3a acceptance 9 fences.

**R. `class GridSampler(SlotSampler)`** — new, in the same module.
- `RULE = 'grid'`; `__init__(self, fps, cameras, leader_stamped=False)` calls `super().__init__(fps, cameras)` and
  stores `self.leader_stamped`.
- Defines exactly `__init__`, `_complete`, `_decide` and `RULE`. **Inherits** `decide_due`, `_ingest`, `_cam_rate`,
  `slot_time` and every constant, so: slot `g_k = t0 + k/fps`; a slot is first considered at `now ≥ g + T·(1+HYST)`;
  decided when complete or at `now ≥ g + delay` (`delay = T·(1+HYST) + MARGIN_S`); given up when
  `now − (g + delay) > CATCHUP_MAX_S`; at most `MAX_SLOTS_PER_TICK` per call (M1).
- `_complete(k, now, cams, follower, leader)`: False if any camera has no item or its LAST item's key (with `d` for
  `g`) is ≤ `g` (the last item has the largest arrival and `t`, so its key is the largest); False if the follower or
  (when not `None`) the leader is empty or its last raw `t ≤ g`; else True.
- `_decide(k, now, cams, follower, leader)`: `obs = observation_at(g, …, leader_stamped=self.leader_stamped)`. Per
  camera: `None` → return `None` (lost); if `self._last_item[c]` exists and the choice's `seq` is lower, use the last
  item (never step back). Follower `None`, or leader `None` while `leader is not None` → return `None`. Decision dict:
  exactly SlotSampler's keys (`k, g, r, cams, fol, lea, gaps`; `decide_due` adds `timed_out, late, decided_at,
  lost_before`) with **`r = g`**; per camera `{'item', 'repeat', 'skip', 'locked': False, 'rate', 'step'}` where
  `rate = self._cam_rate(c, g)`, `step = max(1, round(rate·T)) if rate else 1`, `repeat = seq ≤ last_seq`,
  `skip = max(0, seq − last_seq − step) if last_seq else 0`; on a non-repeat `last_seq` and `_last_item` advance.
  `gaps` are computed exactly as SlotSampler computes them (`_max_gap` with the same cursors: `camera:<name>` over the
  camera's `t`, `follower` over `t`, `follower_arrival` over arrival, `leader` over the back-dated `t` — or the raw
  `t` when `leader_stamped`).
- Cost: P13 measured 0.055 ms mean / 0.063 ms p99 per tick (SlotSampler 0.038 / 0.076) on this host.

**V. The variable.** `EDUBOTICS_RECORD_RULE`. `record_rule.rule_from_env(value)`: `'phase'` iff `value` is a `str` and
`value.strip(' \t\r\n\v\f"\'').lower() == 'phase'`; everything else, `None` included, is `'grid'` (D4: the code
default equals the compose default, so a new image under an older compose also records `grid`). The strip set is
the scene-profile table's (`scene_split._PROFILE_STRIP`; critic m11). Read once per START, in the collection branch of
`init_robot_control_parameters_from_user_task` (critic m5).

**S. The stamp** (`PKG/record_rule.py`, new, stdlib only, no package import; loadable by file path like
`scene_provenance.py`):
- `RULES = ('phase', 'grid')`, `ENV_VAR = 'EDUBOTICS_RECORD_RULE'`, `STAMP_RELPATH = 'meta/edubotics_record_rule.json'`,
  `STAMP_VERSION = 1`, `STAMP_MAX_BYTES = 4096`, keys `('v', 'record_rule')`, temp name
  `.edubotics_record_rule.json.tmp` in the dataset ROOT.
- **Bytes:** exactly `{"v":1,"record_rule":"grid"}` (compact, keys in that order). **Only `grid` is ever written**; a
  `phase` session writes nothing, so its dataset holds exactly the files one from 2.41.5 holds.
- `dataset_rule(root)`: `'phase'` (no file), `'grid'`, or `None` (a file that is not a valid stamp: not a regular
  file, a symlink, > 4096 bytes, not JSON, nested too deep, other keys, `v` not the int 1, an unknown rule, or a
  `meta/` whose real path is outside the dataset). Never raises. Same safety rules as `scene_provenance._stamp_bytes`
  and `_write_into_meta` (lstat, `O_NOFOLLOW | O_NONBLOCK`, fstat re-check, bounded read; temp in the root, fsync,
  `os.replace`, directory fsync), re-implemented in this module (no import of `scene_provenance`, whose D58 code stays
  byte-identical).
- `write_stamp(root, rule)`: `rule` must be `'grid'` (ValueError otherwise, nothing written).
- `resume_refused(then, now)`: True only when both are in `RULES` and differ (refuse on proof).
- `copy_stamp_bytes(src, dst) -> bool`; `copy_stamp(srcs, dst) -> bool`: one source → its bytes verbatim, unparsed (a
  later `v` survives); several → all `grid` writes the grid stamp, all `phase` writes nothing, anything else raises
  ValueError (the merge check refuses first).

**German** (`PKG/data_processing/record_texts_de.py`; real umlauts; the quotes „…“ as in D58's sentence; no version
number in any of them, X14):
```python
RESUME_RECORD_RULE_OLD_DE = ('Der Datensatz „{name}“ wurde mit der früheren Aufnahmeweise aufgenommen. Inzwischen '
                             'nimmt der Roboter Kamerabilder und Gelenkwerte so auf, wie ein Modell sie beim '
                             'Ausführen sieht, und alte und neue Episoden dürfen nicht in einem Datensatz gemischt '
                             'werden. Dein Datensatz bleibt erhalten. Wähle einen neuen Aufgabennamen.')
RESUME_RECORD_RULE_NEW_DE = ('Der Datensatz „{name}“ wurde mit der neuen Aufnahmeweise aufgenommen, dieser Roboter '
                             'nimmt zurzeit mit der früheren auf. Alte und neue Episoden dürfen nicht in einem '
                             'Datensatz gemischt werden. Dein Datensatz bleibt erhalten. Wähle einen neuen '
                             'Aufgabennamen.')
RECORD_RULE_STAMP_FAILED_DE = ('Der Datensatz „{name}“ konnte nicht mit seiner Aufnahmeweise gekennzeichnet werden '
                               '– es wurde nichts aufgenommen. Bitte einen neuen Aufgabennamen wählen und den '
                               'freien Speicherplatz prüfen.')
def resume_record_rule_de(name, then, now): ...   # ('phase','grid') → OLD, ('grid','phase') → NEW, else ValueError
def record_rule_stamp_failed_de(name): ...
```
The page shows these verbatim from the robot (the dataset-init error path, `_end_record_with_error`); no JS file
holds a copy.

**Daten words.** `daten/texts_de.MERGE_CHECK_LABELS_DE['record_rule'] = 'Aufnahmeweise'`. Page
(`datenCopy.js merge.check`): `ruleBad: 'Mit der früheren und der neuen Aufnahmeweise aufgenommen – lässt sich nicht
zusammenführen'`, `ruleUnknown: 'Bei einem Datensatz ist nicht lesbar, mit welcher Aufnahmeweise er aufgenommen wurde
– lässt sich nicht zusammenführen'`. None of the five new sentences contains a version number (`\d+\.\d+\.\d+`;
WP-3b acceptance 13).

**Test generator G** (used by WP-3a; deterministic, `random.Random(seed)`, 40 s):
- camera at `f` Hz: exposure `e_i = φ + i/f`, `φ ~ U(0, 1/f)`; read return `a_i = max(a_{i−1} + 0.1 ms, e_i + 60 ms +
  N(0, 1.5 ms) + Exp(mean 0.5 ms))`; stamp `s_i = a_i + 1 764 000 000 s` (optional: + N(0, σ), quantised to `q`,
  stepped); arrival `r_i = max(r_{i−1} + 0.1 ms, a_i + 12 ms + Exp(mean 3 ms))`; the msg carries `(name, i, e_i)`;
- follower 100 Hz: `τ_j = φ + j/100`, arrival `max(prev + 0.01 ms, τ_j + 1 ms + Exp(mean 0.5 ms))`, stamp
  `τ_j + 1 764 000 000 − 7.5 s`; leader the same with stamp 0;
- record ticks `now_k = k/30 + N(0, 2 ms)`; inference instants `τ_k = (k−1)/30 + U(0, 1/30)`, **drawn per tick**
  (critic m4); slots and instants before 2 s ignored;
- the measured quantity per decision and camera: `follower.e − camera.e` (content times).
The prototype `SCR/p2_match.py` implements exactly this (P2).

---

## 4. Work packages

### Build order and parallelism

```
WP-0 ─────────────────────────────────────────┐
WP-1  (parallel)                              │
WP-2 ──► WP-3a ──┐                            ├─► WP-3c ─┐
WP-3b (parallel) ┴────────────────────────────┘          ├─► WP-5
WP-6  (parallel)                                          │
WP-V  (parallel) ─────────────────────────────────────────┘
```

- One branch `feat/2.41.6-observation-rule` from `main` at or after the commit `v2.41.5` points to. One commit per
  work package, in the order WP-0, WP-1, WP-2, WP-3a, WP-3b, WP-3c, WP-6, WP-V, WP-5 (parallel packages may be built
  at once on separate worktrees and committed in this order). One PR; it merges only when every package passed its
  verification, CI is green, `PLAN/SENSITIVITY.md` exists (D4) and `v2.41.5` is tagged (X12).
- **"Verified before the merge" means, for the real LeRobot writer, the arm64 run** (reviewer M1): `docker-publish.yml`
  runs only on a push to `main`, `workflow_call` and `workflow_dispatch`, never on a PR (CONFIRMED, its `on:` block), so
  WP-3c acceptance 5 is proven before the merge by WP-3c's pre-merge command (the `-opi` server image with the branch's
  package first on `PYTHONPATH`; P18 ran it on today's tree: 14/14 scenarios, `SMOKE RESULT: PASS`). The amd64 image
  and the same arm64 scenarios in the CI-built image are the post-merge check of R2; a failure there blocks the tag
  (R3), not the merge.
- `PLAN` is tracked in `docs/specs/` since 2026-12-20; while it sat under the gitignored `docs/plans/`, its files were added
  with `git add -f`.

---

### WP-0 — The no-rig sensitivity test (D4; information, never a gate on the result)

- **summary:** Measure, on one existing ACT model and its own dataset, how much feeding the camera pictures one frame
  older (the largest shift this round removes) changes the predicted chunk and its error against the recorded
  actions. Load the model the way Cloud-Inferenz loads it (`chunk_engine.ChunkEngine.load(dir, 'cpu')`), run on CPU
  inside a released server image, write `PLAN/SENSITIVITY.md`. No product code, no training; **a student's data only
  as D13 allows it** (the owner's yes to Q3, 2026-12-02; reviewer M4's privacy rule below binds unchanged).
- **dependsOn:** — · **layers:** none (plan folder; reads `PKG/inference/chunk_engine.py` from the checkout)
- **files.may:** `PLAN/wp0/sensitivity.py` (new), `PLAN/wp0/sensitivity.json` (new, the raw output), `PLAN/SENSITIVITY.md`
  (new)
- **files.mustNot:** every other path (in particular `PKG/**`, `MGR/**`, `RAS/**`, `.github/**`)
- **Privacy rule (reviewer M4, binding for every committed byte):** a repo id outside the `lerobot` namespace is written
  ONLY as `sha256(repo_id)[:12]@<40-hex revision>` (hex of the UTF-8 id), in `SENSITIVITY.md` and `sensitivity.json`
  alike; no token, account, user or organisation name, no clear student repo id, no path that contains one. Clear ids
  may appear only in the operator's terminal. A public `lerobot/…` id may be written in clear (it names no person).
- **Model selection (applied by whoever runs it, in this order; the Hub was NOT queried while writing this spec):**
  - **Rung 3, the default start: `lerobot/act_aloha_sim_transfer_cube_human`** and the dataset its
    `train_config.json` names (else its model card's), at the dataset's `v3.0` tag resolved to a 40-hex commit at run
    time (recorded). ASSUMPTION, reviewer-observed from Hub metadata and not re-checked here (this spec may not query
    the Hub): the model ships `policy_preprocessor.json`/`policy_postprocessor.json`, one camera (`top`), a 14-dim
    state and action (two arms, each with its gripper), and its dataset is `v3.0` with 50 episodes × 400 frames at
    50 fps. Its shape passes `validate_model_dir`'s limits (≤ 4 cameras, ≤ 32 dims, a camera name `[A-Za-z0-9_-]`,
    the four allowed preprocessor steps; CONFIRMED by reading `chunk_engine.py`/`cloud_protocol.py`). The report says
    that **one frame is 20 ms there (33 ms on an EduBotics rig at 30 fps) and the scene is simulated**.
  - **Rung 3b**, only if rung 3 does not load: another public `lerobot/…` ACT model that passes `validate_model_dir`
    and whose dataset is `v3.0` with ≥ 1 camera, ≥ 20 episodes and ≥ 10 of ≥ 102 frames; the first in the Hub's
    download order.
  - **Rung 0 (approved, D13 (a)):** a model the owner names when WP-0 runs, trained on the owner's own OMX
    recording (the same structural rules as rung 1), as an ADDITIONAL section; its ids hashed like any non-`lerobot`
    id. The runner asks the owner for the model's id at run time (never committed in clear); no name → rung 0 is
    skipped and the report says so (rung 1 also covers a real OMX).
  - **Rungs 1–2 (approved, D13 (b))** (never a precondition of WP-0): a model the managed
    pipeline published (namespace `hf_identity.HF_ORG`, read from `RAS/cloud_training_api/app/services/hf_identity.py`
    with `ast`) whose `train_config.json` names `dataset.repo_id` and a 40-hex `dataset.revision`, the dataset `v3.0`,
    `robot_type` `omx_f`, both `observation.images.gripper` and `.scene` (rung 1) or one camera (rung 2), ≥ 20
    episodes of which ≥ 10 have ≥ 102 frames; the most recently modified. Run as an ADDITIONAL section of the report
    under the privacy rule; a token, if needed, is the owner's (`HF_TOKEN`), and the downloaded files are deleted after
    the run.
  - **Nothing loads** (every rung fails) → `SENSITIVITY.md` says **"not run"**, lists every candidate tried (hashed
    ids) with its reason, and WP-3c may merge anyway (Q2 answered yes, D12).
- **Frames:** 10 episodes (the train config's `dataset.episodes` if set, else the first 10 by index with ≥ 102
  frames; the report says which, and that in-distribution frames understate an effect), 20 frames each at
  `k_i = 1 + round(i·(L − 102)/19)`, i = 0…19 (so `k − 1 ≥ 0` and `k + 100 ≤ L − 1`).
- **Inputs per frame:** A = (every camera's image k, state k); B = (every camera's image k−1, state k);
  A′ = (images k+1, state k+1). Images from `LeRobotDataset.__getitem__` (float CHW in [0,1]) →
  `np.round(x·255).astype(np.uint8).transpose(1, 2, 0)`; state = `observation.state`; recorded actions = the episode's
  `action` rows k…k+99.
- **How:** `ChunkEngine.load(model_dir, 'cpu')`, then `chunk(images_by_camera_name, state_float32, chunk_size)` (P7:
  this loads a cuda-stamped preprocessor on CPU, deterministically; `make_pre_post_processors` without overrides —
  `InferenceManager.load_policy`'s call shape — raises `ValueError … device_processor … 'cuda'`). `chunk_engine.py`
  and `cloud_protocol.py` are imported from the CHECKOUT as top-level modules (P7's way). Command (arm64 runs natively
  on the build Mac; WP-0 runs FIRST, before `v2.41.5`'s images exist, so use any existing `2.41.x` server image —
  `physical-ai-server-opi:2.41.2` is on the build host — and record its digest with `docker image inspect --format
  '{{index .RepoDigests 0}}' <image>`; every 2.41.x carries LeRobot 0.5.1; reviewer m4):
  ```
  IMG=ghcr.io/svendanilborodun/physical-ai-server-opi:2.41.2
  docker run --rm --platform linux/arm64 -v "$PWD":/w:ro -v "$PWD/docs/specs/2026-11-30-dataset-fidelity":/out \
    -v "$HOME/.cache/huggingface":/root/.cache/huggingface \
    -e HF_HUB_DISABLE_TELEMETRY=1 -e WP0_IMAGE="$IMG" --entrypoint /bin/bash "$IMG" \
    -c 'python3 /w/docs/specs/2026-11-30-dataset-fidelity/wp0/sensitivity.py --out /out'
  ```
  (`-e HF_TOKEN` only for a rung-0/1/2 run (D13) whose model or dataset is not public; the token is the owner's and
  is never printed or written.) The script writes `/out/wp0/sensitivity.json`
  and a draft `/out/SENSITIVITY.md` (statistics, selection, the reading computed from the pre-registered rules,
  hashed ids); the runner reviews and commits both.
- **Metrics** (per frame; over ALL action dimensions — the default model has two arms and two grippers, so no
  "arm vs gripper" split is assumed; the per-dimension values go into the JSON; row sets R15 = rows 0…14 (EduBotics'
  `n_action_steps`: `training_handler.py` passes `--policy.n_action_steps=15`), R50 = rows 0…49 (Cloud-Inferenz executes
  at most `ACTIONS_PER_CHUNK_MAX` 50), R100 = all rows of `chunk_size`):
  - `err_A = mean |π(A)[r] − a[k+r]|` over the row set; `err_B` likewise; `gain = err_B − err_A` (the most `grid`
    recording can gain on this model: B stands for inference's older image relative to a `phase`-recorded state);
  - `Δ_age = mean |π(A) − π(B)|`;
  - `Δ_next = mean |π(A′)[r] − π(A)[r+1]|` over r = 0…(rows−2) — ALIGNED, same timesteps (critic M4);
  - optional `Δ_seed = mean |π₁(A) − π₂(A)|` only if a second model on the same dataset revision with the same config
    and another seed already exists (never trained for this).
  Reported: median and p95 of `err_A`, `err_B`, `Δ_age`, `Δ_next` per row set; the mean `gain` with a 95 %
  cluster-bootstrap CI over episodes (10 000 resamples, `numpy.random.default_rng(0)`).
- **Pre-registered reading (information only):**
  - **R1 "no measurable effect"**: the R15 `gain` CI contains 0, or |mean gain| < 0.1 × median `err_A`;
  - **R2 "image age matters for this model"**: the CI excludes 0 AND mean gain ≥ 0.1 × median `err_A` → N3 (the A/B) is
    worth its training cost after 2.41.6;
  - **R3 "small against the chunk's own motion"**: median `Δ_age` < median `Δ_next`.
  Under every reading WP-3c merges with `grid` (D4): `grid` makes training match inference whatever the
  sensitivity, so no result argues for `phase` (REVIEW-CRITIC-2 §3, §4).
- **acceptance:**
  1. `PLAN/SENSITIVITY.md` names: date; image tag and digest; model and dataset as `<id>@<40-hex revision>` under the
     privacy rule (clear only for `lerobot/…`), or "not run" with every candidate (hashed) and reason; the rung used
     and why; the dataset's fps and the length of one frame in ms (20 ms for the default) and whether the scene is
     simulated; episodes and `k` lists; the statistics table; which of R1/R2 and whether R3; the runtime.
  2. `PLAN/wp0/sensitivity.json` holds the per-frame raw values; a second run with the same revisions reproduces every
     number within 1e-5 (P7: two calls on the same input are bit-equal).
  3. `sensitivity.py` calls `ChunkEngine.load(…, 'cpu')`, never `make_pre_post_processors` itself, and starts no
     training (grep).
  4. `git diff --stat` of the commit lists only files.may.
  5. **No student data in git:** `git grep -n -E '"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9._-]+"' -- docs/specs/2026-11-30-dataset-fidelity/SENSITIVITY.md docs/specs/2026-11-30-dataset-fidelity/wp0/`
     finds no repo id other than `lerobot/…` ones, and the committed files name no Hugging Face account; the verifier
     reads both files whole.
- **failing test:** none (no product behaviour). P7 proves the load path and determinism on a cuda-stamped model.
- **testCommands:** the docker command above; `python3 -m py_compile docs/specs/2026-11-30-dataset-fidelity/wp0/sensitivity.py`
- **risk:** low (no product code; runs CPU minutes: P7 measured 140–350 ms per chunk, so 600 chunks ≈ 1.5–3.5 min)
  · **lenses:** `["combined"]`

---

### WP-1 — Windows camera stamps from one monotonic high-resolution clock

- **summary:** Add `RAS/gui/app/capture_clock.py` with `capture_clock_ns()` = `time.perf_counter_ns() +
  _EPOCH_OFFSET_NS`, the offset `time.time_ns() − time.perf_counter_ns()` taken once at import (QPC on Windows; never
  steps; still ≈ unix-epoch ns on the wire). Use it at every capture-stamp site of the camera bridge and the phone
  receiver, and take `_CaptureWorker.run`'s stamp right after a successful `cap.read()`, BEFORE the crop/resize. The
  wire format, the ingest node and every receiver stay unchanged; freshness gates keep `time.monotonic()`.
- **dependsOn:** — · **layers:** 2 (Windows GUI; reaches PCs through W5's `.exe`)
- **files.may:** `RAS/gui/app/capture_clock.py` (new); `RAS/gui/app/camera_bridge.py` (the import and the three stamp
  sites `_CaptureWorker.run`, `_SceneCaptureWorker.run`, `_SceneCaptureWorker._note`'s state-slot `put`; nothing else);
  `RAS/gui/app/phone_camera.py` (the import, `LatestFrameSlot.set`'s default and the two comments that name
  `time.time_ns()`); `RAS/tests/test_capture_clock.py` (new); `RAS/tests/test_phone_camera.py` (only
  `test_default_capture_ns_uses_host_clock`, rewritten to the new contract — it compares with `time.time_ns()` and
  breaks, critic m6)
- **files.mustNot:** `RAS/docker/open_manipulator/camera_ingest_node.py`, both `scene_split.py` twins,
  `RAS/gui/app/win_camera.py`, `RAS/gui/build.spec`, `PKG/**`, every other test file
- **acceptance:**
  1. `capture_clock.py` imports only `time`; it contains exactly one `time.time_ns()` call, at module level, in the
     assignment of `_EPOCH_OFFSET_NS`; `capture_clock_ns()` returns an `int`.
  2. With `capture_clock.time.perf_counter_ns` patched to advance 33 333 333 ns per call and `time.time_ns` patched to
     step back 0.2 s after import and to be quantised to 15 625 000 ns: 300 consecutive `capture_clock_ns()` values
     strictly increase and every difference equals the patched `perf_counter_ns` difference exactly.
  3. Unpatched, right after import: `abs(capture_clock_ns() − time.time_ns()) < 50_000_000` (epoch-aligned; this
     fences the wire's "≈ unix-epoch ns", unfenced until now).
  4. AST: `camera_bridge.py` and `phone_camera.py` contain no `time.time_ns` and no `time.perf_counter_ns`; capture
     stamps are calls of `capture_clock_ns` — exactly three in `camera_bridge.py` (inside `_CaptureWorker.run`,
     `_SceneCaptureWorker.run` and `_SceneCaptureWorker._note`), exactly one in `phone_camera.py`
     (`LatestFrameSlot.set`).
  5. AST order (critic m13 of round 1): in `_CaptureWorker.run`'s loop body the `capture_clock_ns()` call follows the
     `cap.read()` and precedes `crop_to_target_aspect` / `cv2.resize`.
  6. **Cross-layer** (critic minor 13): 300 frames at 30 Hz stamped through `capture_clock_ns()` under acceptance 2's
     patched clocks, arrival = true capture + 20 ms, appended into the REAL `capture_timeline.SourceHistory` (loaded by
     path from `PKG`): every consecutive mapped `t` difference is within 1 ms of 1/30 s and every `t` advances. The
     same frames stamped from the patched `time.time_ns()` fail both (P9: 184.4 ms max deviation, 6 frames not
     advancing; with the capture clock 0.0 ms, 0).
  7. `test_camera_bridge_d21.py`, `test_camera_bridge.py`, `test_scene_capture_worker.py` and the rest of
     `test_phone_camera.py` pass unedited.
  8. `LatestFrameSlot().set(b'x')` stores the value `capture_clock.capture_clock_ns()` returns (patched in the test);
     `fresh_within` still reads `time.monotonic()`.
  9. **Delivery:** `camera_bridge.py` and `phone_camera.py` import the module statically and relatively
     (`from . import capture_clock` or `from .capture_clock import capture_clock_ns`), which PyInstaller's analysis
     follows without a `build.spec` change (ASSUMPTION until W5 builds; proven by the hardware test's running `.exe`).
- **failing tests:** `RAS/tests/test_capture_clock.py::test_a_backward_wall_clock_step_never_moves_a_stamp_back`
  (ImportError today: no module), `::test_every_capture_stamp_site_uses_the_capture_clock` (fails today on
  `camera_bridge.py` lines 255, 561, 681 and `phone_camera.py` line 95, CONFIRMED by grep),
  `::test_the_stamp_reaches_the_recorder_without_a_step` (acceptance 6; fails today per P9).
- **testCommands:** `cd robotis_ai_setup && python -m unittest discover -s tests -p "test_capture_clock.py" -v`;
  `… -p "test_phone_camera.py"`; `… -p "test_camera_bridge*.py"`; `… -p "test_scene_capture*.py"`; then
  `python -m unittest discover -s tests`
- **risk:** medium (one layer; a new file shipped by the installer) · **lenses:** `["correctness", "regression", "delivery"]`

---

### WP-2 — Inference observes each camera's newest frame (the pair picker goes)

- **summary:** `Communicator.get_latest_data()` takes one snapshot of each dict first —
  `cams = dict(self.camera_topic_msgs)` (each camera's newest delivered message), `fol = dict(self.follower_topic_msgs)`,
  `lea = dict(self.leader_topic_msgs)` (reviewer m11: `clear_latest_data()` can set the live dicts to None between a
  caller's None-check and its use) — and applies today's None contract to the snapshots, instead of calling
  `_pick_synced_camera_msgs()`. Delete `_pick_synced_camera_msgs`, `_CAMERA_SYNC_SLOP_NS`, `_CAMERA_SYNC_HISTORY`,
  `_camera_recent_msgs` (its init, its append in `_camera_callback_body`, its clears in `clear_latest_data` and
  `cleanup`) and the F65/F66 comments about them. Local inference, the cloud tick and the record tick's non-take phases
  all pick this up. Fix the two stale texts in `camera_ingest_node.py` (critic m12, reviewer m2): the comment in
  `_image_msg` and the module docstring's paragraph that begins „capture_unix_nanos becomes the published
  header.stamp" — `capture_ns` is the host's capture time; the recorder maps it onto its own clock
  (`capture_timeline.ClockMap`) to place each frame where it was captured; nothing pairs the cameras by it.
- **dependsOn:** — · **layers:** 5, 8 (server package, COPY-wholesale); 3 (text only)
- **files.may:** `PKG/communication/communicator.py`; `SRV/test/test_inference_observation_rule.py` (new);
  `RAS/docker/open_manipulator/camera_ingest_node.py` (the comment lines inside `_image_msg` and the module-docstring
  paragraph beginning „capture_unix_nanos becomes the published header.stamp" only)
- **files.mustNot:** `PKG/communication/capture_timeline.py`, `PKG/physical_ai_server.py`, `PKG/inference/**`,
  `PKG/data_processing/**`, every other file
- **acceptance:**
  1. With the stub loader of `SRV/test/test_communicator_source_counters.py` (import it, or copy its
     `_install_stubs`/`_load`), mode `inference`: two cameras at 30 Hz whose stamps are 16.5 ms apart with seeded
     N(0, 2 ms) jitter, 200 frames each, and a 100 Hz follower, delivered through `_camera_callback` /
     `_follower_callback` in arrival order, 20 seeds: after EVERY delivery, `get_latest_data()[0][name] is` the message
     that camera delivered last, for both cameras. The same with stamps quantised to 15.625 ms (a random grid phase
     per seed), and in mode `collection` with a leader.
  2. None of the returned dicts is the live dict (`camera_topic_msgs`, `follower_topic_msgs`, `leader_topic_msgs`);
     each holds the same objects; a `clear_latest_data()` after the call leaves the returned dicts' values unchanged.
  3. `git grep -n "_pick_synced_camera_msgs\|_CAMERA_SYNC_\|_camera_recent_msgs" -- physical_ai_tools robotis_ai_setup/docker`
     is empty.
  4. The None contract stays: a camera None → `(None, None, None)`; a follower None → `(cams, None, None)`;
     collection with a leader None → `(cams, followers, None)`.
  5. `test_communicator_source_counters.py`, `test_record_slot_tick.py`, `test_inference_preflight_contract.py`,
     `test_cloud_inference_node.py` pass unedited (the last needs `aiohttp`/`cryptography`: CI, or the server image).
  6. `camera_ingest_node.py`'s code is unchanged: `ast.dump(ast.parse(src))` is equal before and after once the module
     docstring (the first statement) is removed (`ast` drops comments; a docstring paragraph and comment-only change
     passes, any code change fails), and `git diff` touches only the docstring paragraph and `_image_msg`'s comments.
- **failing test:** `SRV/test/test_inference_observation_rule.py::test_get_latest_data_gives_each_cameras_newest_frame`.
  Today the real picker returns an older frame on **72.1 %** of calls at 16.5 ms apart and **48.9 %** with 15.625 ms
  stamps (P5, the real `Communicator` through the stub loader, 21 220 calls each; the critic's own harness 71.9 % /
  52.6 %). The proposal's "98.4 %" was a fixed-phase artefact (critic m2).
- **testCommands:** `cd physical_ai_tools/physical_ai_server && python -m pytest test/test_inference_observation_rule.py
  test/test_communicator_source_counters.py test/test_record_slot_tick.py test/test_inference_preflight_contract.py
  test/test_cloud_inference_node.py -q -p no:cacheprovider`; then `python -m pytest test/ -q -n auto --dist loadfile`
- **risk:** high (changes what every policy sees at inference; reverses owner decision C3, approved by D5) ·
  **lenses:** `["correctness", "delivery", "regression"]`

---

### WP-3a — `observation_at` and `GridSampler` (the rule, not yet wired)

- **summary:** Add §3 O and R to `PKG/communication/capture_timeline.py` as new symbols only (`CAMERA_DELAY_ITEMS`,
  `CAMERA_DELAY_MIN_ITEMS`, `_camera_delay`, `_camera_key`, `observation_at`, `GridSampler`) and describe them in the
  module docstring by INSERTED lines (two more bullets after the four, plus `observation_at`'s known heavy-tail bias,
  §3 O3); the one existing line that may change is the docstring's
  `Stdlib only, so every rule here is testable without ROS. Four pieces:` (its count). Nothing builds a `GridSampler` yet.
- **dependsOn:** WP-2 (acceptance 9 compares with WP-2's `get_latest_data`) · **layers:** 5
- **files.may:** `PKG/communication/capture_timeline.py` (insertions, plus that one docstring line);
  `SRV/test/test_grid_sampler.py` (new); `SRV/test/test_capture_timeline.py` (only: the helpers `_run` and
  `_decisions_for_take` each gain a keyword `sampler=ct.SlotSampler`, `_decisions_for_take` passing it to `_run`, which
  uses it instead of the hard-coded `ct.SlotSampler(fps, names)`; no existing test changes)
- **files.mustNot:** every other file; inside `capture_timeline.py` no other existing line changes (`ClockMap`,
  `SourceHistory`, `SlotSampler`, `TakeIntegrity`, the helpers, the constants)
- **acceptance** (tests in `test_grid_sampler.py` unless named):
  1. **Independent reference** (critic round 1 Major 4; generator G, two cameras 30 / 29.97 Hz, seeds 0–7, 40 s): for
     every decision, the chosen camera items, follower and leader equal a reference written in the TEST from §3's text
     (camera: upper median of `arrival − t` over the last 60 items with `t ≤ g`, 0 below 5, key `min(arrival, t + d)`,
     largest `seq` with key ≤ `g`; follower: largest `seq` with `t ≤ g`; leader: the existing helper
     `capture_timeline._newest_le_backdated(snapshot, g, math.inf, 0.25)`), evaluated on the snapshot that tick passed
     to `decide_due` (critic m3). The only allowed difference: when the reference's camera `seq` is lower than the
     previously chosen one, the expected item is the previously chosen one. P12: 9 477 decisions, 0 mismatches.
  2. **Matches inference** (generator G, two cameras 30 / 29.97 Hz, seeds 0–7, 40 s): recorded vs inference
     distributions of `follower.e − camera.e` have |Δmean| ≤ 5 ms and W1 ≤ 5 ms (W1 = mean absolute difference of 400
     quantiles). P2: Δmean −0.2 ms, W1 0.8 ms; `SlotSampler` on the same input +13.3 ms / 13.3 ms. Margin: another
     realisation of the same model (a different order of random draws) gave +2.0 ms (P20) and the reviewer's +0.9 to
     +1.6 ms, so the 5 ms bound has ≥ 3 ms of headroom at G's 3 ms tail. The bound is NOT claimed for heavier tails
     (§3 O3, N13).
  3. **A slow camera duplicates no arm label**: one camera at 25 Hz, 30 fps, seeds 0–3, 40 s: no two consecutive
     decisions share a follower `seq` or a leader `seq`. P2: 0.00 % (`SlotSampler` 16.64 %).
  4. **Stall (critic M1):** the smoke's own generators (`_camera_events`, `_joint_events`, `_stalled`, extracted by
     `ast` from `.github/scripts/record_fsm_smoke.py`), driven like `slot_sampler_take` (ticks `k/30 + |N(0, 2 ms)|`,
     one tick at the stall's end, take 1.0–11.0 s), seeds 1001–1050: for stalls of **300 ms and 320 ms no take loses
     an in-take slot and every take has 300 frames**; for stalls of 250, 300, 320, 350 and 400 ms every take's
     in-take lost count EQUALS `SlotSampler`'s on the same take; no `decide_due` call returns more than
     `MAX_SLOTS_PER_TICK`. P1/P1c: losses 0, 0, 0, 50, 150 in total for both, 0 takes differing. (Informational,
     reviewer m13: `_stalled` can deliver a frame out of order when its arrival falls exactly on the stall's end — seed
     1017 at 300 ms gives one camera counter step of 8 for BOTH samplers; this acceptance judges lost slots, not steps,
     and `grid_rule_take`'s step check uses seeds 1001–1003, where it does not occur.)
  5. **Structure:** an AST test finds in `class GridSampler` exactly the functions `__init__`, `_complete`, `_decide`
     and the assignment `RULE = 'grid'`; `GridSampler.decide_due is SlotSampler.decide_due`.
  6. **Shape:** every decision has exactly SlotSampler's keys; every camera entry exactly `item, repeat, skip, locked,
     rate, step`; `d['r'] == d['g']`.
  7. **Gap re-record under `grid`** (critic round 1 Major 4): `test_capture_timeline.py`'s
     `test_a_camera_gap_of_0_3s_makes_a_redo_and_0_2s_does_not`, `test_a_source_that_dies_before_the_end_shows_an_open_gap`,
     `test_a_real_leader_dropout_counts_and_a_server_stall_does_not`, `test_gaps_are_clipped_to_the_take_start`,
     `test_lost_slots_warn_in_german` and `test_excess_repeats_warn_only_beyond_the_cameras_honest_rate` are REPEATED in
     `test_grid_sampler.py` (`import test_capture_timeline as tc`; the same assertions on
     `tc._decisions_for_take(..., sampler=GridSampler)` and `tc._integrity`; reviewer m5) and pass; the clean take under
     `grid` (`tc._decisions_for_take(sampler=GridSampler)`, 240 frames): lost 0, `repeats == skips` for the camera,
     `gap_source() is None`, `warning_de(3) == ''`. P10 and the reviewer's `rv_gaps.out`: all six pass; the clean take
     gives 1–2 repeat/skip pairs, no warning.
  8. **Step (critic m1):** a 60 Hz camera that pauses 50 ms every 0.3 s, 30 fps, 10 s: every decision has `step == 2`
     and the real `TakeIntegrity` warns (excess repeats); the same decisions with `step` forced to 1 do not warn; a
     clean 60 Hz camera does not warn. P6: 33 excess repeats → warning; forced 1 → 233 skips net them, no warning.
  9. **The identity (critic M2 / round 1 minor 11):** with WP-2's Communicator (stub loader) and WP-2 acceptance 1's
     stream, after EVERY delivery `observation_at(clock_now, *comm.history_snapshots())` returns, per camera, the item
     whose `msg is comm.get_latest_data()[0][name]`, and the follower item whose `msg is comm.follower_topic_msgs[name]`.
     P5: 0 differences in 42 440 calls.
  10. **C5 silent on clean takes:** 50 takes of the smoke generator without a stall: `TakeIntegrity.warning_de(1) == ''`
      for every take (P1b: 50 of 50).
  11. `observation_at` with `leader=None` → `'lea': None`; an empty history → that entry `None`; it never raises.
  12. `git diff --numstat <base> -- physical_ai_tools/physical_ai_server/physical_ai_server/communication/capture_timeline.py`
      shows at most ONE deleted line, and `git diff -U0 <base> -- <same file> | grep '^-' | grep -v '^---'` prints
      nothing or exactly `-Stdlib only, so every rule here is testable without ROS. Four pieces:` (reviewer m6:
      `--numstat` also counts a removed blank line). `ClockMap`/`SourceHistory`, which spec C's C5-01 will hash, stay
      byte-equal.
- **failing tests:** `test_grid_sampler.py::test_every_decision_is_the_observation_at_its_slot_instant` (AttributeError:
  no `GridSampler`), `::test_recording_matches_inference_image_age` (with today's `SlotSampler`: +13.3 ms, P2),
  `::test_a_slow_camera_never_duplicates_arm_labels` (`SlotSampler`: 16.64 %, P2).
- **testCommands:** `cd physical_ai_tools/physical_ai_server && python -m pytest test/test_grid_sampler.py
  test/test_capture_timeline.py test/test_record_slot_tick.py test/test_communicator_source_counters.py -q -p no:cacheprovider`;
  then the full server suite
- **risk:** high (the rule every new dataset is recorded with once WP-3c lands; the stall invariant; ships
  COPY-wholesale) · **lenses:** `["correctness", "delivery", "regression"]`

---

### WP-3b — The record-rule stamp: written, refused, carried, merge-checked (critic B1)

- **summary:** Add `PKG/record_rule.py` (§3 V and S). `DataManager.check_lerobot_dataset` stamps a dataset a `grid`
  session creates (after the D58 stamp, before `_write_create_record`) and refuses resuming a dataset of the other
  rule in German (after D14 and D58, before LeRobot opens anything and before D4). The live rule is the injected
  attribute `DataManager._record_rule` (read with `getattr(self, '_record_rule', None)`; `None` or anything outside
  `RULES` = unknown: nothing stamped, nothing refused, one English stderr line — D58's pattern). Daten edits carry the
  stamp (`data_editor_v3._build`); a ninth merge check `record_rule` refuses merges across rules, mirrored in the
  contract, the label table, the library entry and the page.
- **dependsOn:** — · **layers:** 5 (recorder, Daten engine, sidecar library), 6 (React merge panel); the Daten wire
  contract
- **files.may:**
  - `PKG/record_rule.py` (new)
  - `PKG/data_processing/data_manager.py`: a loader `_record_rule()` beside `_scene_provenance()` (package import,
    else by file path), `_live_record_rule()`, the refusal block in `check_lerobot_dataset`'s `if exists:` branch
    directly after D58's block and before `LeRobotDatasetWrapper(...)`, the stamp block in the create branch directly
    after D58's stamp block and before `self._write_create_record()`; nothing else
  - `PKG/data_processing/record_texts_de.py`: the three constants and two builders of §3
  - `PKG/data_processing/data_editor_v3.py`: a loader `_record_rule()` beside `_scene_provenance()`; in `_build` one
    call `_record_rule().copy_stamp([s.root for s in sources], out)` after the scene `copy_stamp`; the docstring
  - `PKG/data_processing/v3_surgery.py`: `MERGE_CHECKS` gains `'record_rule'` last; a loader; in `check_compatible`
    `rules = [record_rule.dataset_rule(s.root) for s in sources] if len(sources) > 1 else []` and the ninth pair
    `(None not in rules and len(set(rules)) <= 1, 'record_rule')`; the docstring
  - `PKG/daten/contract.py`: `MERGE_CHECKS` gains `'record_rule'` last
  - `PKG/daten/texts_de.py`: `MERGE_CHECK_LABELS_DE['record_rule'] = 'Aufnahmeweise'`
  - `PKG/daten/library.py`: `from physical_ai_server import record_rule`; `_static_entry` gains
    `'record_rule': record_rule.dataset_rule(path)`
  - `MGR/features/editDataset/datenContract.js`: `MERGE_CHECKS` gains `'record_rule'` last
  - `MGR/features/editDataset/model/mergeChecks.js`: the ninth row (below); the "eight" comments
  - `MGR/features/editDataset/datenCopy.js`: `merge.check.ruleBad`, `merge.check.ruleUnknown`
  - tests (new): `SRV/test/test_record_rule.py`, `RAS/tests/test_data_manager_record_rule.py`,
    `RAS/tests/test_record_rule_daten.py`, `RAS/tests/test_record_rule_lockstep.py`; new cases in
    `MGR/features/editDataset/__tests__/model.test.js`
  - existing tests, ONLY where they pin the eight ids or the entry's key set (the literal grows by `'record_rule'`, a
    variable named `EIGHT` may be renamed; no other assertion changes): `SRV/test/test_scene_provenance.py` (the
    `MERGE_CHECKS` tuple), `SRV/test/test_daten_library.py` (`test_an_ok_entry_carries_the_contract_fields`' key set),
    `RAS/tests/test_scene_provenance_daten.py` (`EIGHT`), `RAS/tests/test_data_editor_v3_gate.py` (its `MERGE_CHECKS`),
    `MGR/features/editDataset/__tests__/model.test.js` (the pinned contract array)
- **files.mustNot:** `PKG/scene_provenance.py` (D58 byte-identical), `PKG/communication/**`, `PKG/physical_ai_server.py`,
  `PKG/data_processing/hub_sync.py`, `PKG/data_processing/dataset_sync.py`, the composes, every other file
- **Page row (normative):** after the `scene_camera` row,
  ```js
  const rules = sel.map((e) => (e.record_rule === undefined ? 'phase' : e.record_rule));
  const rulesKnown = rules.every((r) => r === 'phase' || r === 'grid');
  const ruleOk = rulesKnown && same(rules);
  if (!ruleOk) checks.push({ id: 'record_rule', ok: false, text: rulesKnown ? C.ruleBad : C.ruleUnknown });
  ```
  (shown only when it fails, the `version` row's pattern: every 2.41.6 dataset is `grid`, so a passing row would be
  noise).
- **acceptance:**
  1. **Stamp bytes:** `write_stamp(root, 'grid')` leaves exactly `b'{"v":1,"record_rule":"grid"}'` at
     `meta/edubotics_record_rule.json` and no `.edubotics_record_rule.json.tmp`; `write_stamp(root, 'phase')` and any
     other value raise ValueError and write nothing.
  2. **Reader:** no file → `'phase'`; the grid stamp → `'grid'`; `None` for each of: another key, a missing key,
     `v` 2, `v` `"1"`, `v` `true`, rule `"slot"`, non-JSON, 4097 bytes, a 4 KB nested array (RecursionError), a symlink
     to a valid stamp, a directory and a FIFO at the path, `meta/` symlinked outside the dataset. It never raises.
  3. `resume_refused`: True for (`phase`,`grid`) and (`grid`,`phase`); False for equal pairs and whenever either is
     `None` or unknown.
  4. `copy_stamp`: one source → bytes verbatim (also `{"v": 2, "record_rule": "future"}\n`); two `grid` → the grid
     stamp; two stampless → nothing; `grid` + stampless → ValueError, nothing written.
  5. **Module purity:** `record_rule.py` imports only `__future__` (`from __future__ import annotations`, house style
     as in `scene_provenance.py`; reviewer m7), `json`, `os`, `pathlib`, `stat` (AST) and no package module.
  6. **Resume refusal** (`RAS/tests/test_data_manager_record_rule.py`, deps-free on the stubs of
     `test_data_manager_record_fsm.py`, counting `LeRobotDatasetWrapper.__init__`, `LeRobotDatasetWrapper.resume`,
     `LeRobotDataset.resume`, `LeRobotDatasetMetadata.__init__` as `test_data_manager_scene_provenance.py` does):
     an existing complete stampless dataset + `_record_rule = 'grid'` → `check_lerobot_dataset` False, all four counts
     0, `_last_warning_message == resume_record_rule_de(name, 'phase', 'grid')`, every file under the dataset unchanged
     (sha256 before = after); a grid-stamped dataset + `'phase'` → refused with the NEW sentence; equal rules →
     resumes as today; `_record_rule` absent, `None` or `'slot'` → not judged, resumes.
  7. **Order:** a dataset failing both D58 and the rule → D58's sentence; a dataset failing the rule and D4 (another
     fps) → the rule's sentence with zero LeRobot calls; D14's lease/hub path still runs first (the existing D14 and
     D58 tests pass unedited).
  8. **Create:** `_record_rule = 'grid'` + no dataset → the stamp exists when `_write_create_record` is called (a
     patched recorder of the call order) and before the first `add_frame`; `'phase'` or `None` → no stamp file, the
     created file set equals today's; `write_stamp` raising → False with `record_rule_stamp_failed_de(name)`, the folder
     stays, and a second Start re-creates it through the incomplete-copy path and stamps it.
  9. **Daten carry and the merge refusal, in two engines** (reviewer M3; CONFIRMED by reading: the fake engine's
     `_fake_check_compatible` returns `[(c not in ENGINE.incompatible, c) for c in MERGE_CHECKS]` and ignores stamps):
     - (a) **fake engine** (`RAS/tests/test_record_rule_daten.py`, through `test_data_editor_v3_gate.py`'s engine,
       deps-free): a delete and a split of a grid dataset produce outputs holding the stamp bytes verbatim (a later
       `v` too); a merge of two grid datasets → the grid stamp; of two stampless → none; a merge of a grid and a
       stampless dataset is assembled by the fake, then `copy_stamp` raises inside `_build`, so it FAILS CLOSED:
       `DataEditError` whose text is `texts_de.RUN_EDIT_FAILED_DE`, no output directory, no `.tmp_edit` left (D58's
       `test_two_scene_cameras_never_make_one_output` asserts exactly this for the scene stamp);
     - (b) **real engine** (`SRV/test/test_record_rule.py`, with the `engine` fixture of `SRV/test/test_scene_provenance.py`
       — import it or copy it; it `importorskip`s `av`/`pyarrow`, which CI's python-tests installs): two built
       datasets, one with the grid stamp, `sys.modules['lerobot']` set to None: `v3_surgery.assemble` raises
       `SurgeryError` with `(code, detail) == ('incompatible', 'record_rule')` and leaves no output (the pattern of
       `test_assemble_refuses_two_different_scene_cameras_before_lerobot`).
  10. **Merge check:** `check_compatible` returns nine pairs in `MERGE_CHECKS` order; with one source `record_rule` is
      True whatever the stamp; with two it is True iff both rules are readable and equal. `MERGE_CHECKS` is equal in
      `v3_surgery.py`, `daten/contract.py`, `datenContract.js` (the existing `test_daten_contract_lockstep.py` and the
      updated `test_scene_provenance_daten.py`); `MERGE_CHECK_LABELS_DE` keys equal the contract
      (`test_daten_texts_de.py`, unedited).
  11. **Library:** every local entry has `record_rule` ∈ {`'phase'`, `'grid'`, `None`}.
  12. **Page:** two `phase`, two `grid`, or `phase` + an entry without the field → no `record_rule` row; `grid` +
      `phase`, or `grid` + an entry without the field → `{id: 'record_rule', ok: false, text: COPY.merge.check.ruleBad}`
      and the merge button disabled (`go(...)`); `null` → `ruleUnknown`; `CHECK_IDS` has nine ids.
  13. **German** (`test_record_rule_lockstep.py`): the three constants and both builders' outputs pass the lint
      predicate of `test_record_texts_de.py`'s `TRANSLITERATIONS`, are pinned verbatim, and `git grep -n "Inzwischen
      nimmt der Roboter" -- physical_ai_tools/physical_ai_manager` is empty (the page shows the robot's text). None of
      the five new sentences (the three robot constants, `ruleBad`, `ruleUnknown`) matches `\d+\.\d+\.\d+` (X14,
      reviewer m8). The strip set of `record_rule` equals `scene_split._PROFILE_STRIP` (both read by `ast`), and
      `rule_from_env` maps the table of WP-3c acceptance 1.
  14. `test_daten_sidecar_no_ros.py` and `daten_smoke.py`'s merge checks stay green (nine checks, both sources
      stampless).
- **failing tests:** `SRV/test/test_record_rule.py` (ImportError today), `RAS/tests/test_data_manager_record_rule.py::TheResumeRule::test_a_stampless_dataset_is_not_continued_under_grid`
  (today the wrapper is constructed and the dataset resumed), `RAS/tests/test_record_rule_daten.py::test_a_merge_across_rules_makes_no_output`
  (today the fake merge is built and swapped in), `SRV/test/test_record_rule.py::test_assemble_refuses_two_record_rules_before_lerobot`
  (today eight checks: `assemble` goes on to import LeRobot), the new `model.test.js` cases.
- **testCommands:** server: `python -m pytest test/test_record_rule.py test/test_scene_provenance.py test/test_daten_library.py
  test/test_record_texts_de.py test/test_v3_surgery_compat_verify.py test/test_v3_surgery_layout.py -q -p no:cacheprovider`
  (the last three need `av`/`pyarrow`/LeRobot: CI or the server image); setup: `cd robotis_ai_setup && for t in
  test_data_manager_record_rule test_record_rule_daten test_record_rule_lockstep test_scene_provenance_daten
  test_data_editor_v3_gate test_daten_contract_lockstep test_daten_texts_de test_data_manager_scene_provenance
  test_daten_sidecar_no_ros; do python -m unittest discover -s tests -p "$t.py" || exit 1; done`; page:
  `cd physical_ai_tools/physical_ai_manager && npm test && npx eslint --ext .js,.jsx --max-warnings 0 src/`
- **risk:** high (the Daten wire contract in two languages, more than one layer, the recorder's resume path) ·
  **lenses:** `["correctness", "delivery", "regression"]`

---

### WP-3c — Wire the rule: the construction site, the variable, the composes, the smoke (D4 default)

- **summary:** In the collection branch of `init_robot_control_parameters_from_user_task`, read the variable, build the
  sampler, inject the rule into the DataManager; name the rule in the `capture take` log line; forward the variable on
  `physical_ai_server` in the three composes with default `grid`; add two smoke scenarios with the real LeRobot writer.
  Merges only after WP-0's `SENSITIVITY.md` exists.
- **Construction (normative):**
  ```python
  # with the other per-START resets (they run in every mode):
  self._record_rule_in_force = None
  ...
  if self.operation_mode == 'collection' and self._record_fps > 0:
      cameras = list(self.communicator.camera_topic_msgs.keys())
      rule = record_rule.rule_from_env(os.environ.get(record_rule.ENV_VAR))
      self._slot_sampler = (GridSampler if rule == 'grid' else SlotSampler)(self._record_fps, cameras)
      self._take_integrity = TakeIntegrity(cameras, self._record_fps)
      self.data_manager._record_rule = rule
      self._record_rule_in_force = rule
  ```
  The new names (`record_rule`, `GridSampler`, `os`) appear only inside that branch: four tests exec this function from
  the AST with `{'SlotSampler': None, 'TakeIntegrity': None}` in modes other than collection and must pass unedited
  (critic m5).
- **`_log_take` (normative)** — two facts after `lost_total`, builtins only (`test_record_slot_tick.py` execs this
  method with a namespace that holds no module of this package), the second in its OWN `try` so a missing statistic
  never costs the line (reviewer m1):
  ```python
  facts['rule'] = getattr(self, '_record_rule_in_force', None)
  try:
      delays = {}
      for name, items in self.communicator.history_snapshots()[0].items():
          xs = sorted(it[1] - it[2] for it in items)          # arrival − t of the camera's ring (≤ 64 frames)
          if len(xs) >= 5:
              delays[name] = {'p50': round(1000 * xs[len(xs) // 2], 1),
                              'p90': round(1000 * xs[min(len(xs) - 1, int(0.9 * len(xs)))], 1),
                              'n': len(xs)}
      facts['delay_ms'] = delays
  except Exception:  # noqa: BLE001 — a missing statistic never costs the log line
      pass
  ```
  The ring holds the take's last ≈ 2 s at 30 Hz; `p50` is the same upper median `_camera_delay` uses. Real takes thus
  measure the delivery tail that decides the camera key's bias (§3 O3, N13).
- **Two stale comments** (reviewer m3; comment text only): `# The inference timer stays in the default group
  (unchanged, C3/D5).` in `init_robot_control_parameters_from_user_task` → `(unchanged)`; `# C3 unchanged; no decode`
  at the cloud tick's `get_latest_data()` call (`_cloud_inference_tick_body`) → `# each camera's newest frame; no
  decode`.
- **Compose line** (after `EDUBOTICS_ARM_TRIM` in `physical_ai_server`'s `environment:` list of each file, the comment
  naming no other `EDUBOTICS_*` name):
  ```yaml
      # The record rule (2.41.6): `grid` picks every recorded frame by LeRobot's rule, the
      # rule inference uses; `phase` is the round-5 slot sampler, the one-variable rollback of
      # recording. Read by physical_ai_server.py through record_rule.py.
      - EDUBOTICS_RECORD_RULE=${EDUBOTICS_RECORD_RULE:-grid}
  ```
- **Smoke** (`.github/scripts/record_fsm_smoke.py`): `Session(..., record_rule=None)` sets `self.dm._record_rule` before
  its `check_lerobot_dataset` when given. Two scenarios, registered after `slot_sampler_take`:
  - `grid_rule_take(attempt)`: `slot_sampler_take`'s streams, stall (6.0–6.3 s), loop and real-time encoder pacing,
    with `capture_timeline.GridSampler(FPS, list(cams))` and `Session(..., record_rule='grid')`. For each recorded
    decision the scenario computes the expected follower counter (the item with the largest `seq` and `t ≤ g` in the
    follower snapshot passed to that `decide_due`) and the expected leader counter
    (`capture_timeline._newest_le_backdated(leader_snapshot, g, math.inf, GridSampler.LEADER_BURST_FRAC)`). Pass:
    completed, recorded == 300, on disk 300 frames and 1 episode, `integrity.lost == 0`, every frame's follower and
    leader counters equal the expectation, every camera counter step ∈ {0, 1, 2},
    `integrity.excess_repeats(c) < capture_timeline.EXCESS_REPEAT_WARN_MIN` for both cameras, and
    `meta/edubotics_record_rule.json` reads exactly `b'{"v":1,"record_rule":"grid"}'`.
  - `record_rule_resume_refused(attempt)`: a `grid` session records one 2 s episode and finishes; LeRobot's own
    `LeRobotDataset(repo_id, root=…)` loads it (1 episode); a fresh DataManager on the same name with
    `_record_rule = 'phase'`: `check_lerobot_dataset` False, `_last_warning_message ==
    record_texts_de.resume_record_rule_de(name, 'grid', 'phase')`, `dataset_sync.meta_digest(root)` and the sha256 of
    every file under `data/` and `videos/` unchanged; a DataManager with `'grid'` then resumes it (True).
  - `slot_sampler_take` stays: it builds `SlotSampler` directly and reads no variable (critic m10).
- **dependsOn:** WP-0, WP-3a, WP-3b · **layers:** 4 (compose `environment:` lists), 5 (node), the CI smoke script
- **files.may:** `PKG/physical_ai_server.py` (the `capture_timeline` import line + `from physical_ai_server import
  record_rule` + the collection branch, the resets and the timer comment in
  `init_robot_control_parameters_from_user_task` + the two facts in `_log_take` + the comment on the cloud tick's
  `get_latest_data()` line); `RAS/docker/docker-compose.yml`, `RAS/docker/docker-compose.opi.yml`,
  `RAS/pi_agent/docker/docker-compose.opi.yml` (the comment and the line, the opi pair byte-equal);
  `.github/scripts/record_fsm_smoke.py` (`Session`'s keyword, the two scenarios, their registration in `main()`, the
  module docstring); `SRV/test/test_record_rule_wiring.py` (new)
- **files.mustNot:** `RAS/docker/docker-compose.gpu.yml`, `.github/workflows/**`, `.github/scripts/compose_env_parity.py`,
  `PKG/communication/**`, `PKG/data_processing/**`, `PKG/record_rule.py`; and these four tests, which must pass
  unedited: `SRV/test/test_cloud_inference_node.py`, `SRV/test/test_studio_camera_profile.py`,
  `SRV/test/test_timer_manager_replace.py`, `RAS/tests/test_data_manager_scene_provenance.py`
- **acceptance:**
  1. **Wiring** (`test_record_rule_wiring.py`): the function is exec'd from the AST with the REAL `SlotSampler`,
     `GridSampler`, `TakeIntegrity` and `record_rule`, an `os` stub whose `environ` is the case's environment, fake
     DataManager/TimerManager, mode `collection`, fps 30. For `EDUBOTICS_RECORD_RULE` unset, `''`, `'grid'`, `'GRID'`,
     `' "grid" '`, `'phases'`, `'off'`, `'0'`: `type(node._slot_sampler) is GridSampler`; for `'phase'`, `'Phase'`,
     `' "phase"\n'`, `"'phase'"`: `type(node._slot_sampler) is SlotSampler` (never `isinstance`: a `GridSampler` IS a
     `SlotSampler`); in every case `node.data_manager._record_rule == node._record_rule_in_force ==` the rule. In mode
     `inference` no sampler is built and the DataManager has no `_record_rule`.
  2. **Compose fence** (`test_record_rule_wiring.py`, the pattern of `test_arrival_trim.py`'s compose test): in all
     three composes `EDUBOTICS_RECORD_RULE=${EDUBOTICS_RECORD_RULE:-grid}` is in `physical_ai_server`'s `environment`
     and the name is on no other service; `cmp RAS/docker/docker-compose.opi.yml RAS/pi_agent/docker/docker-compose.opi.yml`
     equal; CI's `env-forwarding-guard` (it finds the literal in `record_rule.py`), `compose-env-parity`,
     `compose-validate`, `pi-compose-twin-guard` green.
  3. The four exec tests named in files.mustNot pass unedited.
  4. The `capture take ep=…` line carries `"rule": "grid"` or `"phase"` and `"delay_ms"` (`test_record_slot_tick.py`'s
     existing assertion on that line passes unedited — its fake communicator's empty ring gives `"delay_ms": {}`). A new
     test in `test_record_rule_wiring.py` execs `_log_take` the way `test_record_slot_tick.py` does: a camera ring whose
     `arrival − t` are 1, 2, …, 20 ms gives `delay_ms['scene'] == {'p50': 11.0, 'p90': 19.0, 'n': 20}`; a ring of 4
     items gives no entry; a communicator without `history_snapshots` still logs the line, without `delay_ms`.
  5. **Smoke, in two steps (reviewer M1):** (a) **before the merge**, the pre-merge command below — the `-opi` server
     image with the branch's package first on `PYTHONPATH` — prints `[OK] grid_rule_take`, `[OK]
     record_rule_resume_refused` and `SMOKE RESULT: PASS` (P18 ran it on today's tree: the package resolved from the
     checkout, 14/14 scenarios OK in about 95 s); (b) **after the merge**, docker-publish's `smoke-test` passes the same
     in the CI-built amd64 and opi images (R2). The pre-merge run uses the image's ROS, interfaces and LeRobot 0.5.1
     with the branch's Python package; this release changes nothing outside that package that the smoke imports.
     (c) `slot_sampler_take` (the `phase` sampler, built directly) is unchanged and still passes in both.
  6. **D4 gate:** the commit that adds `PLAN/SENSITIVITY.md` is an ancestor of this package's commit; a
     `SENSITIVITY.md` reading "not run" with its reasons satisfies it (the owner's go under Q2 is recorded: D12,
     2026-12-02; reviewer m13).
  6a. The `physical_ai_server.py` diff touches only the regions files.may names (verifier reads the hunks).
  7. `record_rule.rule_from_env(None) == 'grid'`: an image under an older compose records `grid` too.
- **failing tests:** `test_record_rule_wiring.py::test_each_value_builds_its_sampler` (today every row builds
  `SlotSampler`), `::test_the_rollback_key_is_forwarded_to_physical_ai_server` (today absent in all three composes).
- **testCommands:** `cd physical_ai_tools/physical_ai_server && python -m pytest test/test_record_rule_wiring.py
  test/test_record_slot_tick.py test/test_cloud_inference_node.py test/test_studio_camera_profile.py
  test/test_timer_manager_replace.py -q -p no:cacheprovider` (needs `pyyaml`, `aiohttp`, `cryptography`: CI, or the
  server image); `cd robotis_ai_setup && python -m unittest discover -s tests -p "test_data_manager_scene_provenance.py"`
  and `-p "test_compose_env_parity.py"`; `cmp robotis_ai_setup/docker/docker-compose.opi.yml
  robotis_ai_setup/pi_agent/docker/docker-compose.opi.yml`; the compose `config` commands of CLAUDE.md „Lint /
  validate"; **the pre-merge smoke (acceptance 5 (a)), from the branch checkout's root:**
  ```
  docker run --rm --platform linux/arm64 -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD":/w:ro --entrypoint bash \
    ghcr.io/svendanilborodun/physical-ai-server-opi:2.41.2 \
    -c 'source /opt/ros/jazzy/setup.bash && source /root/ros2_ws/install/setup.bash \
        && export PYTHONPATH=/w/physical_ai_tools/physical_ai_server:$PYTHONPATH \
        && python3 -c "import physical_ai_server.communication.capture_timeline as c; print(\"PKG\", c.__file__)" \
        && python3 /w/.github/scripts/record_fsm_smoke.py'
  ```
  (the `PKG` line must name `/w/physical_ai_tools/…`; any existing `physical-ai-server-opi:2.41.x` image works); then
  CI after the merge (`python-tests`, the compose jobs, `docker-publish.yml::smoke-test`)
- **risk:** high (compose `environment:` lists, more than one layer, the default for every dataset, a CI smoke
  script) · **lenses:** `["correctness", "delivery", "regression"]`

---

### WP-6 — The camera tiles show the whole recorded picture, 4:3 (CSS only)

- **summary:** Append to `MGR/components/Record/record.css` (after `.rec-tile-fallback`) and to
  `MGR/components/sucher-pages/inference.css` the rules below. No JavaScript changes: the `<img>` stream lifecycle and
  its URL (the open "camera picture freezes" item) are untouched (critic M5, m7).
  ```css
  /* record.css — WP-6 (2.41.6): a camera tile is the largest 4:3 box that fits its grid cell, centred,
   * and shows the whole picture. Without container units (an old browser) the tiles stay as before. */
  @supports (width: 1cqh) {
    .rec-tiles { container-type: size; --rec-cols: 2; --rec-rows: 1; }
    .rec-tiles.v-both { --rec-rows: 2; }
    .rec-tiles.one-cam { --rec-cols: 1; }
    .rec-tile:not(.rec-t3d) {
      place-self: center;
      width: min(calc((100cqw - (var(--rec-cols) - 1) * 12px) / var(--rec-cols)),
                 calc((100cqh - (var(--rec-rows) - 1) * 12px) / var(--rec-rows) * 4 / 3));
      height: auto;
      aspect-ratio: 4 / 3;
    }
  }
  .rec-tile-fill img { object-fit: contain; }

  /* inference.css — WP-6: each Inferenz cell is the largest 4:3 box its slot allows, the picture whole.
   * `!important` only on aspect-ratio: it must beat the inline 16/9 ImageGrid.js sets (non-goal N11). */
  @supports (width: 1cqh) {
    :root[data-ui='sucher'] .su-inf__grid { container-type: size; }
    :root[data-ui='sucher'] .su-inf__grid .su-cell { width: min(100%, 100cqh * 4 / 3); aspect-ratio: 4 / 3 !important; }
  }
  :root[data-ui='sucher'] .su-cell__img { object-fit: contain; }
  ```
  `12px` is `.rec-tiles`' `gap`. `.rec-tile-fill img` (0,1,1) beats Tailwind's `.object-cover` (0,1,0) in any order.
  The `@supports` guard adds little (the Aufnahme page already needs container queries unguarded:
  `.rec-page { container-type: inline-size }` and `@container rec`, reviewer's design table) and stays because it is
  free.
  The corner marks (`.rec-tile::after`) now frame the picture. Every camera today records 640 × 480, so the 4:3 box
  equals the picture; another aspect (a phone) shows whole with bars.
- **dependsOn:** — · **layers:** 6 (React; reaches robots through the manager image, W4)
- **files.may:** `MGR/components/Record/record.css`, `MGR/components/sucher-pages/inference.css`,
  `MGR/components/__tests__/cameraTileAspect.test.js` (new), `PLAN/wp6/tile_harness.py` (new)
- **files.mustNot:** every `.js`/`.jsx` under `MGR` except the new test (in particular `ImageGridCell.js`,
  `ImageGrid.js`, `Record/CameraTiles.jsx`, `Workshop/CameraFeedOverlay.jsx`, `Home/RobotHero.jsx`), `daten.css`,
  `index.css`, the nginx configs, anything outside `MGR` and `PLAN/wp6/`
- **The harness** (`PLAN/wp6/tile_harness.py`, stdlib Python + Chrome ≥ 105 at `$CHROME`, default
  `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`): reads the CHECKOUT's `record.css` and
  `inference.css` (or a base commit's with `--css-from <sha>` via `git show`), builds per case one `<iframe>` holding
  the components' DOM skeleton (Aufnahme: `RecordPage`'s `.rec-page > .rec-main > header 71 px > .rec-grid >
  .rec-left > .rec-stage > .rec-stage-bar + .rec-tiles.v-<view>[.one-cam] > .rec-tile > .rec-tile-fill > bare cell >
  img.absolute.inset-0.w-full.h-full.object-cover`, footer with an 80 px bar and an optional 80 px `.rec-banner`,
  `.rec-right`; Inferenz: `.su-inf__grid` padding 14/18/18 > `ImageGrid`'s flex row of three cells 3:7:3 with the
  `.su-cell` box carrying an INLINE `aspect-ratio: 16/9` and `img.su-cell__img.object-cover`; the handful of Tailwind
  classes written out), renders them with `--headless=new --dump-dom`, and measures every camera tile/cell: box, aspect,
  inside its grid area, computed `object-fit`, the visible share of its picture (clipped by tile and area), the share
  of the tile the picture covers, and the 3D tile's box. Cases: Aufnahme 7 page sizes (1920×1040, 1536×820, 1366×700,
  1093×550, 900×700, 760×900, 600×800, each minus an 88 px rail) × views `cams`/`both` × one/two cameras × banner
  off/on × a 640×480 and a 640×360 picture = 112 cases, 168 tiles; Inferenz 6 grid sizes (1400×700, 1100×560, 900×460,
  700×520, 560×600, 1300×300) × one/two cameras × both pictures = 24 cases, 36 cells. Exit 0 only when acceptance 1
  holds. The prototype is `SCR/p8_tiles.py` (P8).
- **acceptance:**
  1. `python3 docs/specs/2026-11-30-dataset-fidelity/wp6/tile_harness.py` exits 0: every camera tile and cell is 4:3
     within 1 px (`|w/h − 4/3|·h ≤ 1`), lies inside its grid area (±0.5 px), has computed `object-fit: contain`, shows
     100.0 % of its picture; a 640×480 picture covers ≥ 99.9 % of its tile; every 3D tile's box equals its box under
     `--css-from <base>`. P8: with these rules 168/168 tiles and 36/36 cells pass, 56/56 3D tiles unchanged; today 0/168
     tiles are 4:3 (visible share 10.7–93.6 %), Inferenz shows 75 % of a 4:3 picture and on a 1300×300 grid the centre
     cell overflows its area (53 % visible).
  2. **Source fence** (vitest, CI): `cameraTileAspect.test.js` reads both files and asserts, whitespace-normalised, each
     rule above inside `@supports (width: 1cqh)`, `object-fit: contain` on `.rec-tile-fill img` and on `.su-cell__img`,
     and that the `12px` of the width formula equals `.rec-tiles`' `gap`.
  3. **Delivery:** `npm run build` (placeholder `REACT_APP_*` as in CI), then
     `grep -c '\.rec-tile:not(\.rec-t3d){width:min(' build/static/css/*.css` ≥ 1,
     `grep -c '\.su-inf__grid \.su-cell{width:min(100%,133.333cqh);aspect-ratio:4/3!important}' build/static/css/*.css` ≥ 1,
     `grep -c '@supports (width:1cqh)' build/static/css/*.css` ≥ 1 (P16: all present in a scratch build; lightningcss
     keeps them with low targets too, P11).
  4. `npm test` (the whole suite) and `npx eslint --ext .js,.jsx --max-warnings 0 src/` green (P15: 350 files, 6 020
     passed + 2 expected fail with these rules applied).
  5. `git diff --stat` lists no `.js`/`.jsx` file but the new test. (`renderCount.test.jsx` is NOT an acceptance: it
     loads no stream, critic M5; it stays green as a regression check.)
- **failing test:** `MGR/components/__tests__/cameraTileAspect.test.js` (no such rule today); the harness exits
  non-zero on today's CSS (P8 "today").
- **testCommands:** `cd physical_ai_tools/physical_ai_manager && npm test && npx eslint --ext .js,.jsx --max-warnings 0 src/`;
  `python3 docs/specs/2026-11-30-dataset-fidelity/wp6/tile_harness.py`; the build + grep of acceptance 3
- **risk:** medium (display only, one layer; a stylesheet shipped through the manager image and Chromium
  container-query support) · **lenses:** `["correctness", "regression", "delivery"]`

---

### WP-V — Version 2.41.6 (critic m13)

- **summary:** Bump the four in-tree version sites to 2.41.6 in one commit; nothing else.
- **dependsOn:** — · **layers:** release metadata
- **files.may:** `VERSION`; `RAS/installer/robotis_ai_setup.iss` (the `AppVersion=` line only); `RAS/gui/app/constants.py`
  (the fallback `return "2.41.5"` only); `RAS/pi_agent/constants.py` (the fallback `return "2.41.5"` only)
- **files.mustNot:** every other file (no `ROOTFS_VERSION` bump: nothing under `wsl_rootfs/` changes)
- **acceptance:** `release.yml` `version-preflight`'s OWN extractions (its lines that set `ISS_VERSION`,
  `GUI_LITERAL`, `PI_LITERAL`; reviewer M2 — the first revision's `grep -oE '[0-9.]+$'` could never match, because the
  matched text ends in `"`), run from the repository root under bash; it prints `OK all four = 2.41.6` and exits 0:
  ```bash
  bash -c '
  V=2.41.6; fail=0
  FILE="$(tr -d "[:space:]" < VERSION)"
  ISS="$(grep -E "^AppVersion=" robotis_ai_setup/installer/robotis_ai_setup.iss | head -1 | cut -d= -f2 | tr -d "[:space:]")"
  GUI="$(grep -oE "return \"[0-9]+\.[0-9]+\.[0-9]+\"" robotis_ai_setup/gui/app/constants.py | head -1 | grep -oE "[0-9]+\.[0-9]+\.[0-9]+" || true)"
  PI="$(grep -oE "return \"[0-9]+\.[0-9]+\.[0-9]+\"" robotis_ai_setup/pi_agent/constants.py | head -1 | grep -oE "[0-9]+\.[0-9]+\.[0-9]+" || true)"
  for p in "VERSION:$FILE" "iss:$ISS" "gui:$GUI" "pi:$PI"; do [ "${p#*:}" = "$V" ] || { echo "MISMATCH ${p%%:*}=${p#*:}"; fail=1; }; done
  [ "$fail" = 0 ] && echo "OK all four = $V"; exit $fail'
  ```
  and `git diff --stat` lists exactly these four files, one line each. Proven both ways (P19, the same logic on copies
  of the four files): today's tree with `V=2.41.5` → OK, rc 0; today's tree with `V=2.41.6` → four MISMATCH lines,
  rc 1; a correct bump → OK, rc 0; a bump that forgot `pi_agent/constants.py` → `MISMATCH pi=2.41.5`, rc 1.
- **failing test:** the check above fails today (four MISMATCH lines, P19).
- **testCommands:** the check above; `cd robotis_ai_setup && python -m unittest discover -s tests -p "test_deploy_approval_gate.py"`
- **risk:** low · **lenses:** `["combined"]`

---

### WP-5 — Documentation (always last)

- **summary:** Fold the new invariants into `CLAUDE.md` (present tense, symbols not line numbers), correct every
  sentence this round makes false, write the dated narrative and the German teacher release note into
  `docs/CLAUDE-CHANGELOG.md`, and update `docs/KNOWN-ISSUES.md`.
- **dependsOn:** WP-0, WP-1, WP-2, WP-3a, WP-3b, WP-3c, WP-6, WP-V (each as merged) · **layers:** docs
- **files.may:** `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md`
- **files.mustNot:** everything else (the plan files of other features included: their stale notes are listed in §10
  for the owner)
- **Tasks — `CLAUDE.md`:**
  1. The header's fold list: „… and release 2.41.6's one observation rule (`observation_at`, `GridSampler`, the
     record-rule stamp, inference without camera pairing, the Windows capture clock, the 4:3 camera tiles) folded in
     from its spec (2026-12-xx)".
  2. „Native camera capture bridge": `capture_ns` is `capture_clock.capture_clock_ns()` — QPC
     (`time.perf_counter_ns`) plus one epoch offset taken at import, unix-epoch-aligned and never stepping — taken right
     after `cap.read()`, before the crop/resize; the phone receiver uses the same clock.
  3. „`EDUBOTICS_*` env vars reach a container …": 2.41.6 added `EDUBOTICS_RECORD_RULE` (default `grid`) on
     `physical_ai_server` in the student, the opi and the twin compose; the code default is also `grid`.
  4. „Recording FSM": replace the C3 sentence („Only INFERENCE still pairs cameras …") by: inference observes each
     camera's newest delivered frame (`Communicator.get_latest_data()` returns a snapshot of `camera_topic_msgs`; the
     pair picker is gone, owner decision D5 reversing C3), which is `observation_at(now)` of the same histories
     (`test_grid_sampler.py`).
  5. „Every dataset frame is a decided slot": keep the shared machinery (histories, `ClockMap`, the slot grid, the
     schedule, catch-up and give-up, take by frame count, `TakeIntegrity`, the gap rule); state the rule in force:
     **`GridSampler` (default)** — §3 O/R in prose, `r = g`, a camera slower than the fps repeats its frame but never
     an arm label, repeat/skip pairs at the fps (≈ 3–9 % with clean stamps, in bursts; C5 nets them; the same kind
     inference sees); **`SlotSampler` (`EDUBOTICS_RECORD_RULE=phase`, the rollback)** — today's paragraph on `G + φ + h`,
     the phase lock, `R`. Correct „the convention LeRobot's `read_latest()` and inference share" (critic C1): under
     `grid` the state and action are taken at the slot instant and the image is the newest delivered by then, the
     convention of LeRobot's `record_loop` and of our inference; under `phase` the arm is taken at the image's own time
     `R`, which inference never does. The stall sentence (≈ 0.30 s loses nothing; 320 ms one slot in 7 of 50 takes on
     the full build) holds for both: same schedule. The `capture take` line names the rule and each camera's
     `arrival − t` spread (`delay_ms`). State the camera key's known bias honestly (§3 O3): with a heavy delivery tail a
     `grid` recording is slightly fresher than inference (simulated +4.7 ms at a 10 ms exponential tail, +10.4 ms at
     20 ms; about 0.3 × the `p90 − p50` spread `delay_ms` reports), the quantile to revisit by N13's trigger.
  6. After the D58 bullet, a new bullet **„A dataset names its record rule, and a resume never mixes two"**: the module,
     the stamp file and bytes, absent = `phase`, only `grid` written, the live rule injected per START, the order D14 →
     D58 → rule → D4, the two German sentences, Daten's carry in `_build`, the ninth merge check, the library field,
     and the rollback consequences of §6.
  7. Daten 2.0 „Dataset edits are ONE lossless engine": nine compatibility checks (… `scene_camera`, `record_rule`);
     `_build` copies both stamps.
  8. React „The Aufnahme page …" and the Inferenz bullet: the camera tiles and the Inferenz cells are the largest 4:3
     box of their cell and show the whole picture (`record.css`, `inference.css`, CSS only, inside
     `@supports (width: 1cqh)`).
  9. „Deploy-workflow hardening invariants" → docker-publish's smoke list: add `grid_rule_take` and
     `record_rule_resume_refused`.
  10. React „The Daten tab (Daten 2.0) …" → „The merge panel's eighth row is the scene camera": the ninth row is the
      record rule (`record_rule`, shown only when it fails; an entry without the field reads `phase`), and every local
      library entry carries `record_rule` (reviewer m12).
- **Tasks — `docs/KNOWN-ISSUES.md`:**
  1. The camera-zoom item: **closed in 2.41.6** (4:3 boxes + contain, CSS only; measured by the harness); keep its
     tower-preview, camera-dependent and camera-controls sub-bullets (still true); add that the Inferenz centre cell
     used to overflow a short wide grid (P8).
  2. C3 („inference still sees stale camera pairs"): closed in 2.41.6 (D5).
  3. Rig gate G3: rewrite — it no longer gates the phase lock's precondition (`grid` is robust to 0–8 ms stamp noise,
     REVIEW-CRITIC-2 §3); it measures QPC stamp jitter and pipeline latency to size the aliasing figure and N3's
     pre-registration; its owner acceptance „SD ≤ 4 ms" applies only under `phase`.
  4. Rig gate A-R7: rewrite the expectation for `grid` — a 30 Hz camera at 30 fps shows repeat/skip PAIRS (≈ 3–9 %
     each with clean stamps, in bursts), excess repeats ≈ 0, no C5 warning; a 25 Hz camera ≈ 16.7 % repeats, 0 skips,
     the amber banner, and NO duplicated arm label; the line reads `"rule": "grid"`. Under `phase` today's expectation.
  5. m3 (clock steps): the Windows source is removed by WP-1; the Pi source stays (N6).
  6. A new 2.41.6 entry: what is unproven (§8), the accepted aliasing (D1), the image age in training up by about T/2
     by design, the camera key's heavy-tail bias with N13's trigger, WP-0's reading (a link to `PLAN/SENSITIVITY.md`;
     its default model is a simulated ALOHA policy at 50 fps, so it informs, it does not measure an EduBotics rig),
     N1–N14 with triggers, the transition residual (a robot
     still on ≤ 2.41.5 can append `phase` episodes to a `grid` dataset it downloads, and its Daten edits drop the
     stamp, until it updates), and the rollback notes (critic m9): the variable is a hand edit of an unmanaged `.env`
     line; under `phase` a `grid` dataset cannot be resumed; never roll a robot's image back below 2.41.6 once `grid`
     datasets exist without telling students to start new datasets.
  7. Spec B/C pointer: `capture_timeline.py` is no longer byte-equal to spec B revision 4's base; `ClockMap` and
     `SourceHistory` are (§10 C11).
- **Tasks — `docs/CLAUDE-CHANGELOG.md`:** a dated entry: the question, D1–D9, the three reviews, the probes' numbers of
  this spec (§11), what shipped, and the **teacher release note** (German, below) as the text the owner pastes into the
  GitHub release `v2.41.6` (it ends with Phase 0's paragraph, because 2.41.5 never reached the schools, D10):
  > **EduBotics 2.41.6 – was sich für Ihre Klasse ändert**
  >
  > **Aufnahme wie beim Ausführen.** Der Roboter nimmt Kamerabilder und Gelenkwerte jetzt nach derselben Regel auf,
  > nach der ein trainiertes Modell sie beim Ausführen sieht (der Regel von LeRobot). Aufnahme und Ausführung passen
  > dadurch zeitlich genauer zusammen.
  >
  > **Bitte beachten: Alte Datensätze werden nicht weitergeführt.** Ein Datensatz, der vor Version 2.41.6 aufgenommen
  > wurde, lässt sich nicht unter demselben Aufgabennamen weiter aufnehmen. Wer es versucht, bekommt eine Meldung und
  > wählt einen neuen Aufgabennamen. Alte und neue Datensätze lassen sich im Tab „Daten“ auch nicht zusammenführen.
  > Die alten Datensätze bleiben erhalten: Sie können weiter angesehen, hochgeladen und trainiert werden, und schon
  > trainierte Modelle funktionieren weiter.
  >
  > **Kleine Wiederholungen sind gewollt.** In neuen Aufnahmen wiederholt sich ab und zu ein Kamerabild, und ein
  > anderes wird übersprungen (einige Prozent der Bilder). Genau so sieht das Modell die Bilder beim Ausführen; der
  > Roboter warnt deshalb nicht davor.
  >
  > **Das ganze Kamerabild.** Die Seiten „Aufnahme“ und „Inferenz“ zeigen jetzt das ganze aufgenommene Bild im
  > Format 4:3 statt eines vergrößerten Ausschnitts.
  >
  > **Sicherere Einrichtung unter Windows.** Die Einrichtung löscht die Festplatte der Roboter-Umgebung (WSL) nicht
  > mehr ohne Rückfrage. Findet sie eine Festplatte, die einem anderen Windows-Konto gehört oder nicht sicher frei ist, oder eine
  > eingetragene Umgebung ohne ihre Festplatte, bricht sie mit einer Erklärung ab, statt etwas zu löschen; dann hilft
  > die IT.
- **acceptance:**
  1. `git grep -n -F -e 'read_latest()` and inference share' -e 'has the same convention and so does inference' -e 'Only INFERENCE still pairs' -- CLAUDE.md docs/KNOWN-ISSUES.md`
     is empty (single quotes: the backtick is literal).
  2. Every symbol the new text names exists (`git grep -n` each: `observation_at`, `GridSampler`, `record_rule`,
     `capture_clock_ns`, `EDUBOTICS_RECORD_RULE`, `RESUME_RECORD_RULE_OLD_DE`, `record_rule_resume_refused`,
     `grid_rule_take`, `edubotics_record_rule.json`).
  3. No line number cited for code in the new `CLAUDE.md` text; no „WP-4" outside a non-goal.
  4. The release note is German with real umlauts (no `ae|oe|ue|ss` transliteration of an umlaut word) and closes
     every „ with “ (U+201C), never an ASCII `"` (reviewer m9; `grep -n '„[^“]*"'` over the note's lines is empty).
  5. The CLAUDE.md text names no student or organisation repo id (WP-0's privacy rule extends to every doc).
- **failing test:** none (documents) · **testCommands:** the greps above; CI's full run
- **risk:** low · **lenses:** `["combined"]`

---

## 5. Proof plan

### 5.1 What CI proves (per package)

| Job | Proves |
|---|---|
| `ci.yml::python-tests` | WP-1 (`RAS/tests`), WP-2/3a/3b/3c server pytest with CI's pins (`pyyaml`, `av`, `pyarrow`, `aiohttp`, `cryptography`), WP-3b deps-free DataManager and Daten tests, every lockstep (Daten contract, labels, value table, compose fence), the four exec tests unedited |
| `ci.yml::react-tests`, `react-lint` | WP-3b merge row, WP-6 source fence, the whole suite |
| `env-forwarding-guard`, `compose-env-parity`, `compose-validate`, `pi-compose-twin-guard` | WP-3c's variable on the right service of every target, the twin byte-equal |
| `german-strings-lint` | no transliteration on `[WARNUNG]`/`[FEHLER]` lines (the new sentences are not such lines; their lint is `test_record_texts_de.py` / `test_record_rule_lockstep.py`) |
| `docker-publish.yml::smoke-test` (amd64 + opi server images; AFTER the merge — it never runs on a PR; the same scenarios run BEFORE the merge on arm64 by WP-3c's pre-merge command) | `record_fsm_smoke.py`: `slot_sampler_take` (phase, unchanged), `grid_rule_take` and `record_rule_resume_refused` with the REAL LeRobot 0.5.1 writer; `daten_smoke.py` with nine merge checks; `image_source_parity.sh` (the new `record_rule.py` and the changed `capture_timeline.py`/`communicator.py` ship COPY-wholesale; `camera_ingest_node.py`'s sha256) |
| `release-installer.yml` (W5) | the `.exe` builds with `capture_clock.py` |

### 5.2 What this machine proved while writing (§11 for the commands)

- The rule against inference, the stall schedule, the step, the gap rules, the identity with the real Communicator,
  the C5 silence — on the real `capture_timeline.py` (sha256 `5b312e65…`) with a prototype written from §3
  (P1, P1b, P1c, P2, P5, P6, P10, P12, P13).
- The picker's real failure rate on the real `Communicator` (P5).
- WP-1's clock effect through the real `ClockMap` (P9).
- WP-0's load path, determinism and CPU cost in `physical-ai-server-opi:2.41.2` (P7).
- WP-6's layout in headless Chrome 158 with the real stylesheets, the React suite with the CSS applied, the built
  bundle carrying the rules (P8, P11, P15, P16).
- Baselines: 377 passed / 13 skipped (no `av`) on the host for the sampler, communicator, provenance and text tests;
  580 passed / 0 skipped for twelve server test files inside the opi image with the worktree's package (P14); the
  setup unittests of §11 P15 green.

### 5.3 What only hardware proves — the pre-W6 hardware test (§6 step R6)

- WP-1 in the frozen Python 3.11 GUI on a real PC (QPC, the static import bundled).
- The `.env` → compose → container path of the variable (default and rollback).
- The 4:3 tiles in a real WebView2 at 100 % and 125 %, and in a Pi student's browser.
- **The stamp on a real disk and on the Hub** (reviewer m10): after a `grid` take the dataset folder holds
  `meta/edubotics_record_rule.json`, and after its upload the Hub copy's `meta/` lists it.
- **The rollback round trip on a real PC** (reviewer m10): the `.env` line → „Umgebung starten" → `"rule": "phase"`,
  no stamp, the NEW sentence on the `grid` dataset's name → the line removed → `"rule": "grid"` again.
- **The real-rig take check, on Windows only (owner, D11; no Pi take)** — one take on a Windows rig, reading the
  `capture take` line: `"rule": "grid"`, `frames` = round(episode s · fps), `lost` 0, per camera `rep` ≈ `skip`,
  `excess_rep` < 2, the `delay_ms` spread per camera recorded into `docs/KNOWN-ISSUES.md` (N13's trigger), no C5 warning
  on the page. It is needed on Windows (REVIEW-CRITIC-2 §3 and REVIEW-FINAL m1/Q1): only there do WP-1's clock and the
  frozen `.exe`'s import of `capture_clock.py` exist, and it catches what no simulation sees, e.g. a sampler failing
  into the latest-frame fallback (the log then shows „slot sampler failed"), and measures the real delivery tail. The
  Pi's real V4L2 stamps under `grid` are proven only by the arm64 smokes (WP-3c pre-merge, R2), not on hardware
  (accepted, D11; §13 risk 9).
- G3+, the A/B and training quality: not this release (N3, N4).

---

## 6. Release runbook for 2.41.6

Every step marked (owner) is an owner action (CLAUDE.md „When to ask the user": pushes, tags, workflow dispatches, W6).

- **R0 Preconditions.** `v2.41.5` is tagged (`d8582b10`, 2026-12-01) and **not released** (D10: its release run was
  cancelled on 2026-12-02 before any production step; no 2.41.5 images, installer, tarball or advertisement exist, and
  the fleet runs 2.41.4). The feature branch contains the commit `v2.41.5` points to (`git merge-base --is-ancestor
  v2.41.5 HEAD`), so 2.41.6 carries Phase 0's safe part to the fleet too.
- **R1 The PR.** Every work package verified — WP-3c's smoke by its PRE-merge arm64 command (reviewer M1); CI's 27
  jobs green on the PR head; `PLAN/SENSITIVITY.md` present (D4); WP-V's check prints `OK all four = 2.41.6`.
- **R2 Merge (owner).** A merge to `main` deploys only the teacher web (W3: `physical_ai_manager/` changed; no visible
  change there: the changed CSS and the Daten merge row are student pages). W2 does not fire (no change under
  `cloud_training_api/`); W1 never fires on a merge; W4 builds `:latest` (no robot pulls it). No migration, no Railway
  variable, no Modal deploy, no secret. Check docker-publish's `smoke-test` on the merge commit: `SMOKE RESULT: PASS`
  in both server images, the two new scenarios listed PASS. This is the amd64 proof (and a second arm64 proof, in
  the CI-built image); a failure here blocks the tag, and the fix is a new PR.
- **R3 Pre-tag checks on the exact commit `C` to tag** (`C` = the merge commit, or a later docs-only commit on `main`):
  CI green on `C`; docker-publish green on `C`; `release-installer.yml` dispatched by the owner with
  `version_tag = v2.41.5` succeeded on `C`'s `main` (the only `.iss` compile check, CLAUDE.md „Deploy"; dispatched from
  `main` it uploads nothing and the tag only names the build, so the held tag serves); WP-V's check
  prints `OK all four = 2.41.6` on `C` (it is `release.yml`'s own extraction, so `version-preflight` will agree);
  `git merge-base --is-ancestor C origin/main` (normal mode).
- **R4 Tag (owner):** `git tag v2.41.6 C && git push origin v2.41.6`.
- **R5 What `release.yml` does:** `version-preflight` (tag = VERSION = the three literals; „Release mode:
  maintenance=false"; the release channel checks) → `supabase` (W1; nothing new to apply) ∥ `trainer-image` →
  `trainer-image-var` → `cloud-api` (W2 at the tag; `/health` commit gate) → `teacher-web` (W3) → `docker` (W4: eight
  images `:2.41.6`/`:2.41`, smoke-test as R2) → `installer` (W5: the `.exe` with WP-1 and the new composes) →
  `pi-agent-tarball` (W5b: the twin compose `cmp`-checked) → `next-step` (nothing advertised).
- **R6 Hardware test of the tag's assets (owner), before W6:**
  - *Windows* (install over **2.41.4**, the fleet's version (D10), as the same admin): **Phase 0's safe part rides
    along** — Setup's log shows „Import übersprungen" (no `ROOTFS_VERSION` bump), and the student's datasets and the
    calibration are still there after the upgrade; install the same `.exe` a second time → „Import übersprungen" again
    (CLAUDE.md's install-twice rule). The multi-account spikes (S0) stay not run (owner, 2026-12-01). Then: the GUI
    shows „Version 2.41.6"; the `2.41.6` images pull; arm
    scan; „Umgebung starten". Aufnahme in „Kameras" and „Beides", maximised and at 125 %: each camera tile is 4:3 and
    shows the same field as the Startseite's camera view. Record one 10 s episode (omx_full, two cameras) and read
    `wsl -d EduBotics -- docker logs physical_ai_server 2>&1 | grep "capture take"` (§5.3, D11). The new dataset
    resumes under its own name on a second Start; a Start under the name of a dataset recorded before 2.41.6 shows
    `RESUME_RECORD_RULE_OLD_DE` and changes nothing. Daten: delete one episode of the new dataset, Start again under
    its name → it resumes (the stamp was carried); select one old and one new dataset to merge → the row „Mit der
    früheren und der neuen Aufnahmeweise aufgenommen …" and the button disabled. The stamp on disk:
    `wsl -d EduBotics -- docker exec physical_ai_server sh -c 'ls /root/.cache/huggingface/lerobot/*/*/meta/edubotics_record_rule.json'`
    lists the new dataset (the output names the student's account: read it, do not paste it into any file); after its
    upload, the dataset's `meta/` folder on huggingface.co shows `edubotics_record_rule.json`. **The rollback round
    trip** (reviewer m10): add `EDUBOTICS_RECORD_RULE=phase` to `%LOCALAPPDATA%\EduBotics\.env`, „Umgebung
    starten", record one take under a NEW name → the `capture take` line reads `"rule": "phase"` and that dataset has
    no stamp; a Start under the `grid` dataset's name shows `RESUME_RECORD_RULE_NEW_DE`; remove the line, „Umgebung
    starten", one take → `"rule": "grid"`. Inferenz: the cells are 4:3 and whole; one cloud run with an existing model
    behaves. Roboter Studio in the simulator (regression).
  - *Orange Pi* (W6 requires the tarball tested on a Pi): the agent updates to 2.41.6, pulls the `-opi` images,
    „Umgebung starten"; the Aufnahme tiles in a student's browser; one episode (no take check on the Pi, D11); the
    Inferenz page. Whether the Pi step runs at all before W6 stays the owner's call, as in earlier releases.
- **R7 Release note (owner):** paste WP-5's German text (with Phase 0's paragraph, D10) into the description of the
  GitHub release `v2.41.6` in the release channel; send it to the teachers.
- **R8 W6 (owner):** Actions → `publish-gui-version` → from `main`, `version = 2.41.6`, the two tested SHA-256.
- **R9 Cut `release/2.41` (owner), D6:**
  ```
  git fetch origin --tags
  git branch release/2.41 v2.41.6
  git push origin release/2.41
  git merge-base --is-ancestor v2.41.6 origin/release/2.41 && echo cut-ok
  ```
  (optionally protect the branch). From then on a WSL-product fix is a PR into `release/2.41`; a 2.41.x tag there
  reports „Release mode: maintenance=true" (spec A step 11); spec C's C4-00 starts (`A-BRANCH-CUT` = `v2.41.6`).

### Rollback (consistent with D5)

| What | How | Consequence |
|---|---|---|
| Before W6 | Do not run W6. | Nothing reached the fleet. |
| Recording only (per rig) | Add `EDUBOTICS_RECORD_RULE=phase` to the `.env` (Windows `%LOCALAPPDATA%\EduBotics\.env`, Pi `/etc/edubotics/.env`; an unmanaged line, kept verbatim by both config generators), then „Umgebung starten" (Windows) / restart the robot tier (Pi). Remove the line to go back. | `SlotSampler` records; new datasets carry no stamp (`phase`); a `grid` dataset cannot be resumed under `phase` (the NEW sentence) — start a new name. Inference keeps WP-2 (no switch, D5). |
| Everything | W6 again with `2.41.4` (stops further updates; 2.41.5 has no release assets to advertise, D10); per PC install the 2.41.4 `.exe` AND pin `EDUBOTICS_IMAGE_TAG=2.41.4`, or pin nothing (CLAUDE.md's two-step rule); per Pi the 2.41.4 tarball. | WP-1, WP-2, WP-3 and WP-6 go back together, **and so does Phase 0's safe part**: the 2.41.4 importer can delete a WSL disk again in the multi-account case Phase 0 fixes. Prefer the per-rig `phase` switch for a recording problem. A 2.41.4 robot neither reads nor keeps the record-rule stamp: it appends `phase` episodes to a `grid` dataset and its Daten edits drop the stamp (the dataset then reads `phase`). After such a rollback students start new datasets. |
| The 4:3 tiles or the clock alone | Only with the image/installer rollback above (display-only / clock-only; no separate switch). | — |

---

## 7. Invariants this change must not break, and their fences

| Invariant | Fence |
|---|---|
| A take ends by frame count; lost slots counted and warned (C5) | `test_record_slot_tick.py`; smoke `slot_sampler_take` + `grid_rule_take` |
| A slot is decided once; ≤ `MAX_SLOTS_PER_TICK`; catch-up and give-up from `g + delay` | `test_capture_timeline.py` (phase); WP-3a acc. 4 and 5 (grid: behaviour and structural inheritance) |
| A stall up to ≈ 0.30 s loses nothing | WP-3a acc. 4 (smoke generator); the real-build figure is CLAUDE.md's (unfenced on hardware) |
| Leader back-dating inside a delivery burst | `test_capture_timeline.py::test_leader_burst_is_back_dated`; WP-3a acc. 1 |
| Source-gap re-record; leader gap only without a follower-delivery pause | the gap tests × both samplers (WP-3a acc. 7) |
| Camera wire `>BIQ`; `capture_ns` ≈ unix-epoch ns | `test_camera_bridge.py` (struct); WP-1 acc. 3 (epoch alignment, new — was unfenced) |
| D58: the scene stamp, its resume refusal, its merge check | its tests unedited; WP-3b acc. 7 (order) |
| D14 first, D4 last at a resume | WP-3b acc. 7 |
| Daten edits lossless and verified | `daten_smoke.py` (CI); the engine changes only by one stamp copy and one check |
| The Daten contract equal in Python and JS | `test_daten_contract_lockstep.py`, `test_scene_provenance_daten.py`, `test_record_rule_lockstep.py` |
| Cloud-Inferenz hold / stall / end, the ceilings, the rail | untouched modules; `test_cloud_schedule.py`, `test_cloud_inference_node.py` |
| Rule §3: image == repo | `image_source_parity.sh` (COPY-wholesale; `record_rule.py` new, rides it) |
| Every read `EDUBOTICS_*` forwarded on the right service of every target | `env-forwarding-guard`, `compose-env-parity`, WP-3c acc. 2 |
| The opi compose and its twin byte-equal | `pi-compose-twin-guard` |
| No private LeRobot symbol on the recording path (Rule §5) | `test_data_manager_record_fsm.py`'s AST fence (unchanged; nothing new names one) |
| The construction site is exec'd by four tests with a minimal namespace | the four tests unedited (WP-3c files.mustNot) |
| German UI, real umlauts | `test_record_texts_de.py`, `test_daten_texts_de.py`, `test_record_rule_lockstep.py` |
| `ClockMap`, `SourceHistory`, `SlotSampler`, `TakeIntegrity` unchanged | WP-3a acc. 12 (diff); spec C's C5-01 will hash the first two |
| The camera `<img>` stream lifecycle and URL | no JS change (WP-6 files.mustNot); `ImageGridCell.test.js` unedited. Otherwise **unfenced** |
| The recorded action is the teleop command, never a follower clamp | **unfenced for the OMX** (unchanged by this round) |

**Ask-first items this work touches** (CLAUDE.md „When to ask the user"):
- `git push`, the tag `v2.41.6`, the `release/2.41` branch, the `release-installer.yml` dispatch, W6 — owner actions in
  §6, not pre-approved; the coders push nothing.
- Editing CI/CD: only the smoke script `.github/scripts/record_fsm_smoke.py` (a scenario, as `PROPOSAL.md`'s WP-3 named
  it, approved with WP-3 by D4/D5). No `.github/workflows/*` file changes. If a verifier judges a smoke-script
  scenario to be "CI/CD config", the owner confirms at the PR.
- Student data (not a CLAUDE.md ask-first item, but a privacy decision, reviewer M4): WP-0 uses a student's model or
  dataset only after the owner's yes to Q3; no student or organisation repo id reaches a committed file.
- Safety-critical paths: none touched (no torque, motion, guard or Rule §2 constant). WP-2 changes what a policy sees
  at inference — the reversal of owner decision C3, approved by D5.
- A new env var on compose lists: high-risk, not ask-first (no rename).

---

## 8. What this machine cannot prove

- **Windows:** QPC in the frozen Python 3.11 GUI, the static import bundled by PyInstaller, the variable's way through
  the GUI's `.env` (hardware test R6). The WP-1 tests patch the clocks on macOS/Linux.
- **The real writer:** `grid_rule_take` and `record_rule_resume_refused` run only in CI's server images (amd64 + opi).
  This host has `physical-ai-server-opi:2.41.2` locally (used for P7 and P14), not a 2.41.6 build.
- **This host's Python** (conda 3.13, numpy 2.4.6) lacks `pyyaml`, `aiohttp`, `cryptography`, `av`, `pyarrow`: the
  compose fence, `test_cloud_inference_node.py`, the Daten tests and `v3_surgery` tests need CI or the server image
  (P14 ran twelve server files in the image: 580 passed). numpy 1.26.4 in the images vs 2.x here does not matter for
  the stdlib `capture_timeline.py` and `record_rule.py`.
- **amd64:** every amd64 image and smoke run is CI's.
- **`pwsh`** is absent: the installer tests skip here (WP-V changes only `AppVersion`).
- **Browsers:** container query units on every school device (a Pi's LAN clients; the `@supports` fallback keeps
  today's tiles), and a real WebView2 at 125 %.
- **Hardware:** the real-rig take check, G3+, the A/B, training quality.
- **WP-0's model:** whether the public default (`lerobot/act_aloha_sim_transfer_cube_human`) loads through `ChunkEngine.load` — the reviewer read its Hub metadata; this spec may not query the Hub. Rungs 0–2 are approved (D13) and found at run time.

---

## 9. Owner questions — answered 2026-12-02

Q1 → **D11** (the take check on Windows only, no Pi take), Q2 → **D12** (yes), Q3 → **D13** ((a) and (b) yes).
The rows keep the questions and the evidence as they were asked.

| # | Question | Recommendation | Evidence |
|---|---|---|---|
| Q1 | (Open since 2026-12-01.) Does 2.41.6's pre-W6 hardware test include the real-rig take check (one take on a Windows rig, one on a Pi, reading the `capture take` line, §5.3)? | **Yes** (this spec and the end-to-end reviewer agree). About 15–20 minutes per platform, inside the episode R6 already records; on Windows add the stamp-on-disk check and the `phase` rollback round trip (reviewer m10). | REVIEW-CRITIC-2 §3: G3+ need not gate, but a cheap integration check should. REVIEW-FINAL Q1: it catches what no simulation sees — the `.env` → compose → container path, the frozen `.exe`'s import of `capture_clock.py`, a sampler failing into the latest-frame fallback („slot sampler failed" in the log) — and its `delay_ms` numbers are the first real measurement of the delivery tail that decides the camera key's bias (§3 O3, N13). |
| Q2 | If WP-0 finds no loadable public model (rungs 3 and 3b; rungs 1–2 only under Q3), may WP-3c merge with `SENSITIVITY.md` reading "not run" and its reasons? | **Yes** (this spec and the end-to-end reviewer agree). Record the go in `DECISIONS.md` (an owner/architect edit outside every work package). | D4's intent is that the test informs; REVIEW-CRITIC-2 §4: "WP-0 informs and cannot flip it"; the pre-registered readings R1–R3 have no outcome that argues for `phase`. REVIEW-FINAL: probably moot — the default public model very likely loads (its Hub metadata: processor JSONs, one camera, 14 dims, a v3.0 dataset of 50 × 400 frames; reviewer-observed, not re-checked here). Without a yes the release could wait on Hub availability. |
| Q3 | (New, reviewer M4.) May WP-0 ALSO run on (a) a model the owner trained on the owner's own OMX recording, and/or (b) a student's model and dataset from the organisation namespace (rungs 1–2)? WP-0 does not depend on the answer: it runs on the public model either way. | **(a) yes if such a model exists** (the closest to an EduBotics rig at 30 fps, no third person's data); **(b) no for 2.41.6** — the public model suffices for an information-only result; revisit with consent for N3 (the A/B), where a dataset recorded for the purpose is the right input anyway. | REVIEW-FINAL M4: a student dataset id is `<student HF account>/<robot>_<task>`, so the id is the student's account name; rung 1 downloads a student's recording (hands or faces may be in view) to a developer machine, possibly with the operator's token; nothing in `DECISIONS.md` approves using student data for engineering analysis. Even with (b) approved, the privacy rule of WP-0 keeps every non-`lerobot` id hashed (`sha256(repo_id)[:12]@<rev>`) and the downloads are deleted after the run. Benefit of (a)/(b): a real OMX at 30 fps (one frame 33 ms) instead of a simulated ALOHA at 50 fps (20 ms). |

No evidence found that any of D1–D9 is wrong or not the best long-term choice. One interpretation is applied without
a question (§2): D3's "like D58" includes refusing merges across rules; the release note tells teachers.

---

## 10. Code-truth corrections (documents vs. code)

| # | Document says | Code / evidence | Fixed by |
|---|---|---|---|
| C1 | `CLAUDE.md` („Every dataset frame is a decided slot") and KNOWN-ISSUES G3: the image-time convention is "the convention LeRobot's `read_latest()` and inference share" | inference reads the arm at its tick (`get_latest_data` → latest follower message), not at the image's time `R` (`physical_ai_server.py::_inference_timer_callback`, `_cloud_inference_tick_body`) | WP-5 |
| C2 | `camera_ingest_node.py::_image_msg` comment AND the module docstring's paragraph „capture_unix_nanos becomes the published header.stamp …“: `capture_ns` lets the recorder's camera pairer „align the pair“ and is „only ever compared camera-to-camera“ and „regularized … at dataset save“ | since round 5 it feeds `ClockMap` and chooses every recorded frame (`communicator.py::_camera_callback_body` → `SourceHistory.append`); after WP-2 nothing pairs cameras | WP-2 (both texts; reviewer m2) |
| C3 | KNOWN-ISSUES camera-zoom: "the Inferenz page cuts the top and bottom eighth always" | true, and additionally the 16:9 centre cell overflows a short wide grid (1300×300: 53 % visible, P8) | WP-5 |
| C4 | `PROPOSAL.md` WP-2: 98.4 % older pairs with quantised stamps | 48.9 % (P5) / 52.6 % (critic); 72.1 % / 71.9 % at 16.5 ms apart | this spec |
| C5 | `PROPOSAL.md` §6 R: `step = 1` | `SlotSampler._decide`: `max(1, round(f_c·T))`; step 1 silences C5 for a camera ≥ 2× fps (P6) | this spec |
| C6 | `PROPOSAL.md` WP-0: load "exactly as `InferenceManager.load_policy` does" on CPU | raises `ValueError` on a cuda-stamped preprocessor; `ChunkEngine.load(dir,'cpu')` works (P7) | this spec |
| C7 | `PROPOSAL.md` §2 last row / C6, §16: `origin/main` = `v2.41.3`; the cut from `v2.41.4` | `v2.41.4` = `fd3e0d2c` is the newest tag; `main` is at VERSION 2.41.5, untagged; the cut is from `v2.41.6` (D6) | this spec |
| C8 | `DECISIONS.md` D7: the research figures were "not reproduced" | REVIEW-CRITIC-2 §4: reproduced in range, model-dependent (PLAUSIBLE) | noted; DECISIONS.md not edited |
| C9 | `CLAUDE.md` „Native camera capture bridge": the bridge stamps the capture | `_CaptureWorker.run` stamps after `crop_to_target_aspect` + `cv2.resize` (`camera_bridge.py` line 255 follows the resize) | WP-1, WP-5 |
| C10 | KNOWN-ISSUES G3: acceptance "SD ≤ 4 ms" stated as a property the recording needs | a precondition of the `phase` lock only; `grid`'s match stays 1.0–3.3 ms W1 from 0 to 8 ms noise (REVIEW-CRITIC-2 §3) | WP-5 |
| C11 | Spec B revision 4 header: "`capture_timeline.py` byte-identical" since its base | after WP-3a the file grows; `ClockMap` and `SourceHistory` stay byte-identical, which is what spec B/C depend on | WP-5 note; spec B not edited |
| C12 | `physical_ai_server.py`: `# C3 unchanged; no decode` at the cloud tick's `get_latest_data()` call and `(unchanged, C3/D5)` on the inference timer's group | after WP-2 inference observes each camera's newest frame; C3 is reversed (D5) | WP-3c (comment text; reviewer m3) |
| C13 | REVIEW-TIMING §4: the two `shutdown_*` smoke scenarios fail in `physical-ai-server-opi:2.41.2` (version skew) | true for the image's own package; with the checkout's package first on `PYTHONPATH` all 14 scenarios pass (P18), which is what makes WP-3c's pre-merge smoke possible | this spec (WP-3c) |

---

## 11. Probes run (command → observation)

All under `SCR` unless named; `WT` = this worktree. `git status --porcelain` in `WT` was empty before (saved as
`SCR/baseline_porcelain.txt`) and after; the main checkout's was empty too (`node_modules` is ignored).

| # | Command | Observation |
|---|---|---|
| P0 | `git rev-parse HEAD origin/main; cat VERSION; git for-each-ref refs/tags` (`git tag --list` was blocked by the read-only guard) | HEAD `2bfc5542`, `origin/main` `d8582b10`, VERSION 2.41.5; tags up to `v2.41.4` `fd3e0d2c`; no `v2.41.5`; no `release/2.41` |
| P1 | `python3 p1_stall.py` (real `SlotSampler` vs the spec prototype `proto_grid.GridSampler`, the smoke's generators extracted by `ast`, 50 takes per row) | in-take lost slots, takes ≠ 300 frames: 250 ms 0/0 both; 300 ms 0/0 both; 320 ms 0/0 both; 350 ms 50/50 both; max 2 decisions per tick |
| P1b | the same, clean and 300 ms, warnings | clean: 50/50 takes warn-free for both; 300 ms: the same 3 takes warn „Armdaten … verspätet" for both |
| P1c | per-take comparison, stalls 250–400 ms | 0 of 50 takes differ in lost count at every stall length (totals 0, 0, 0, 50, 150) |
| P2 | `python3 p2_match.py` (generator G, seeds 0–7, 40 s; Δmean / W1, recording vs inference) | 2 cams 30/29.97 Hz: SlotSampler +13.3 / 13.3 ms, Grid −0.2 / 0.8 ms; 2 cams, stamps quantised 15.625 ms: SlotSampler +19.0 / 19.0, Grid +0.8 / 1.0; 1 cam, stamp noise SD 8 ms: SlotSampler +36.6 / 36.7, Grid +1.5 / 2.0; 1 cam 25 Hz (seeds 0–3): SlotSampler +22.9 / 22.8 with 16.64 % duplicated arm labels, Grid +1.5 / 1.5 with 0.00 %; 1 cam, clock step −0.2 s (seeds 0–3): SlotSampler +29.9 / 30.1, Grid −0.9 / 9.1 |
| P5 | `python3 p5_equality.py` (the real `Communicator` via `test_communicator_source_counters.py`'s stub loader, 20 seeds) | today's `get_latest_data` returns a non-newest camera frame on 15 309 / 21 220 calls (72.1 %) at 16.5 ms apart, 10 381 / 21 220 (48.9 %) with 15.625 ms stamps; `observation_at(now)` ≠ newest delivered on 0 of 42 440 calls |
| P6 | `python3 p6_step.py` | 60 Hz camera paused 50 ms / 0.3 s: step {2}, 33 repeats, 0 skips, excess 33 → warns; step forced 1: 233 skips, excess 0 → silent; clean 60 Hz: silent |
| P7 | `docker run … physical-ai-server-opi:2.41.2 … python3 /probe/p7_wp0_load.py` (random-init LeRobot 0.5.1 ACT, two 640×480 cameras, preprocessor saved with `device: cuda`) | `make_pre_post_processors` without overrides: `ValueError … device_processor … 'cuda'`; `ChunkEngine.load(dir,'cpu')`: loads, `chunk` → (100, 6) float32, 140–350 ms, two calls bit-equal |
| P8 | `python3 p8_tiles.py today|proposed` (headless Chrome 158, the real `record.css`/`inference.css`, 112 + 24 cases) | today: 0/168 tiles 4:3, visible 10.7–93.6 %; Inferenz 75 % visible, 4 cells outside the area; with §WP-6's rules: 168/168 and 36/36 cells 4:3, inside, 100.0 % visible, a 4:3 picture filling 100 %; 56/56 3D tiles unchanged |
| P9 | `python3 p9_clock.py` (real `SourceHistory`/`ClockMap`) | wall-clock stamps with a −0.2 s step and 15.625 ms quantisation: max \|Δt − 33.3 ms\| 184.4 ms, 6 frames not advancing; QPC + offset: 0.0 ms, 0 |
| P10 | `python3 p10_gaps.py` (the existing gap tests with the prototype substituted into `_run`) | SlotSampler 7/7 pass; GridSampler 6/7 pass, the clean-take test fails only on `repeats == 0` (grid: 1–2 repeat/skip pairs, no gap, no warning) |
| P11 | `node p11_lcss.mjs` (the main checkout's `lightningcss`) | the `@supports (width:1cqh)` blocks, `cq*` units and `aspect-ratio` survive minification, also with chrome-87-era targets |
| P12 | `python3 p12_ref.py` | 9 477 grid decisions vs an independent reference on the same snapshots: 0 mismatches, 0 never-step-back substitutions |
| P13 | `python3 p13_perf.py` | `decide_due` per tick: SlotSampler 0.038 ms mean / 0.076 p99; GridSampler 0.055 / 0.063 |
| P14 | `docker run … -e PYTHONPATH=/w/physical_ai_tools/physical_ai_server … pytest` on twelve server test files with the worktree's package inside the opi image | 580 passed, 0 skipped |
| P15 | host baselines: `pytest test_capture_timeline test_record_slot_tick test_communicator_source_counters` → 80 passed; plus `test_scene_provenance test_record_texts_de` → 377 passed / 13 skipped (`av`); setup unittests `test_data_manager_scene_provenance` 13, `test_daten_contract_lockstep` 9, `test_scene_profile_value_table` 5, `test_camera_bridge_d21` 7, `test_phone_camera` 32, `test_record_r5_lockstep` 4, `test_compose_env_parity` 27, `test_hf_token_compose` 15 (1 skip), `test_scene_provenance_daten`, `test_daten_texts_de`, `test_scene_provenance_lockstep` OK; vitest on a scratch copy of the manager with WP-6's CSS applied: 350 files, 6 020 passed, 2 expected fail | all green |
| P16 | `npx vite build` of that scratch copy with placeholder env, then `grep` of `build/static/css` | `@supports (width:1cqh){.rec-tiles{…container-type:size}`, `.rec-tile:not(.rec-t3d){width:min(…);aspect-ratio:4/3;…}`, `.su-inf__grid .su-cell{width:min(100%,133.333cqh);aspect-ratio:4/3!important}`, both `object-fit:contain` rules present |
| P18 | the reviewer's pre-merge command, re-run: `docker run … physical-ai-server-opi:2.41.2 … export PYTHONPATH=/w/physical_ai_tools/physical_ai_server:$PYTHONPATH … record_fsm_smoke.py` (`SCR/p18_smoke_premerge.out`) | `PKG /w/physical_ai_tools/…/capture_timeline.py` (the checkout's package); 14 of 14 scenarios `[OK]`, `slot_sampler_take` 300/300 included; `SMOKE RESULT: PASS`, exit 0 |
| P19 | WP-V's check on copies of the four version files (`SCR/p19_version/`, `p19_version.out`) and the spec's exact code block (`p19_spec_block.sh`, `p19_spec_block.out`) | the first revision's `grep -oE '[0-9.]+$'` returns nothing (rc 1) even for today's correct 2.41.5; `release.yml`'s extraction: today + `V=2.41.5` OK; today + `V=2.41.6` four MISMATCH, rc 1; a correct bump OK, rc 0; a bump missing `pi_agent/constants.py` → `MISMATCH pi=2.41.5`, rc 1 |
| P20 | `python3 p20_tail.py` (generator G with the delivery tail Exp(τ), 2 cams, seeds 0–7) | Δmean / W1 recording vs inference: τ 3 ms SlotSampler +12.8 / 12.7, Grid +2.0 / 2.0; τ 10 ms +19.9 / 19.9 vs +4.7 / 4.6; τ 20 ms +31.8 / 31.7 vs +10.4 / 10.3; the rings' median `p90 − p50` of `arrival − t`: 5.0, 16.8, 34.6 ms (bias ≈ 0.3 × spread) |
| P21 | `python3` on `camera_ingest_node.py`: `ast.dump` with the module docstring removed, before vs after an edit (`p21_astcheck.out`) | a docstring-paragraph edit and a comment edit keep it equal; a code edit (`msg.format`) changes it — WP-2 acceptance 6 works as a mechanical check |
| P17 | reads: `capture_timeline.py` (sha256 `5b312e65…`), `communicator.py` (picker, callbacks, `get_latest_data`, `history_snapshots`), `physical_ai_server.py` (`init_robot_control_parameters_from_user_task`, `_decide_due_slots`, `_record_decided_slots`, `_log_take`, the dataset-init error path), `data_manager.py::check_lerobot_dataset`, `scene_provenance.py`, `record_texts_de.py`, `data_editor_v3.py::_build`, `v3_surgery.check_compatible`, `daten/contract.py`, `daten/library.py::_static_entry`, `mergeChecks.js`, `datenCopy.js`, `chunk_engine.py`, `camera_bridge.py`, `phone_camera.py`, `camera_ingest_node.py`, `ImageGrid.js`, `ImageGridCell.js`, `record.css`, `inference.css`, `CameraTiles.jsx`, `RecordStage.jsx`, the composes, `record_fsm_smoke.py`, `release.yml`, `ci.yml` (`env-forwarding-guard`), `build.spec`, the four exec tests | the facts this spec cites; every test that pins the eight merge checks or the library key set (WP-3b files.may) |

---

## 12. Traceability: every review finding → where it is addressed

**REVIEW-CRITIC-2 (rev-3 critic):**

| Finding | Where |
|---|---|
| B1 stamp unbuildable inside WP-3, meaning undefined | WP-3b (files incl. `data_manager.py` create/resume, `record_rule.py`, `record_texts_de.py`, `data_editor_v3._build`, `v3_surgery.check_compatible`, contract/JS/page mirrors, a zero-LeRobot-call test); §3 S (name, one stamp per dataset, absent = `phase`); WP-3b acc. 7 (order D14 → D58 → rule → D4); WP-3b acc. 9–12 (Daten carry, merge refusal); layers/lenses raised (high, triad); owner confirmation = D9 |
| M1 give-up threshold | §3 R (inherited `decide_due`); WP-3a acc. 4 (300/320 ms over 50 takes; per-take equality 250–400 ms), acc. 5 (structural) |
| M2 missing fences | WP-1 acc. 5 (stamp before resize), acc. 6 (real `SourceHistory` under a backward step); WP-3a acc. 9 (the identity with `get_latest_data`); §9-of-proposal A/B and G3+ marked post-2.41.6 (N3, N4) |
| M3 stale WP-4 text | WP-5 rewritten (no WP-4, adds WP-0/WP-6, the variable, the stamp, the zoom item, A-R7, G3); §6 rollback consistent with D5; WP-4 only as N1 |
| M4 WP-0 does not run / metric | WP-0: `ChunkEngine.load(dir,'cpu')` + `.chunk`, error vs recorded actions, aligned Δ_next, optional Δ_seed, rungs 1–4, pre-registered R1–R3, either image; P7 |
| M5 WP-6 acceptances / simpler design | WP-6 CSS only, `object-fit: contain`, harness, source fence, render-count dropped; Inferenz probed (P8) |
| m1 step | §3 R, WP-3a acc. 8 |
| m2 98.4 % | WP-2 failing-test text (72.1 / 48.9 %, P5) |
| m3 `arrived_by` | §3 O ("evaluated on the snapshot it is given"); WP-3a acc. 1 |
| m4 seed noise near 5 ms | generator G draws the inference phase per tick; P2 −0.2 ms |
| m5 the exec test's namespace | WP-3c construction inside the branch; the four tests in files.mustNot |
| m6 WP-1 module, AST exemption, phone test | `capture_clock.py`; WP-1 acc. 1, 4; `test_phone_camera.py` in files.may |
| m7 `ImageGridCell` URL | no JS change at all (WP-6 files.mustNot) |
| m8 stale text | this spec supersedes `PROPOSAL.md`; corrections C7, C8 (§10) |
| m9 rollback is a hand edit; `phase` refuses `grid` resumes | §6 rollback; WP-5 KNOWN-ISSUES task 6 |
| m10 `slot_sampler_take` reads no variable | WP-3c smoke note |
| m11 strip set + lockstep | §3 V; WP-3b acc. 13 (`test_record_rule_lockstep.py`) |
| m12 stale ingest comment | WP-2 (comment lines only) |
| m13 version bump | WP-V |
| m14 sunset trigger | N5 |
| §3 G3+ must not gate; a cheap take check | N4; §5.3; Q1 |
| §4 D1–D9 table, "fresh-frame observation timing", "WP-0's method", "WP-6 simpler" | D1–D9 applied (§2); N9; WP-0; WP-6 |
| §6 "could not check": Hub model, G3+, training, Chromium versions, the Inferenz layout, B3 | WP-0 rungs + Q2; N4; N3; `@supports` fallback + §8; P8 (Inferenz probed); B3 not taken (D1) |

**REVIEW-CRITIC (round 1), carried:** Blocker 1 (WP-4 model) → N1; Major 2 (landing) → D6, §6; Major 3 (B3, aliasing
bursts) → D1, WP-5 KNOWN-ISSUES; Major 4 (gap tests, wiring, step, independent reference) → WP-3a acc. 1, 7, 8; WP-3c
acc. 1; Major 5 (A/B design) → N3; Major 6 (rosbag claim) → not written anywhere; Major 7 (default before evidence)
→ D4 + WP-0; minors 8 → C4, 9 → not needed (no JTC change), 10 → WP-5 KNOWN-ISSUES (the clock-step transient per
frame), 11 → WP-3a acc. 9, 12 → spec C IDEA-C2 already carries `leader_stamped` (§3 O2), 13 → WP-1 acc. 5–6, 14 →
not used, 15 → N1 (ask-first).

**REVIEW-FINAL-2.41.6 (end-to-end review, revision 2):**

| Finding | Re-checked | Where |
|---|---|---|
| M1 smoke not verifiable before the merge | CONFIRMED: `docker-publish.yml`'s `on:` has `push` (main), `workflow_call`, `workflow_dispatch`, no PR; the reviewer's command re-run passes (P18) | §4 build-order note; WP-3c acceptance 5 (a)/(b) and its pre-merge command; R1, R2; §5.1 |
| M2 WP-V's checks always fail | CONFIRMED (P19) | WP-V acceptance = `release.yml`'s extraction, run on good and bad bumps; R3 |
| M3 acceptance 9 vs the fake engine | CONFIRMED by reading `_fake_check_compatible` and D58's `test_two_scene_cameras_never_make_one_output` | WP-3b acceptance 9 (a) fake: `RUN_EDIT_FAILED_DE`, no output; (b) real: `SurgeryError('incompatible', 'record_rule')` in `SRV/test/test_record_rule.py`; failing tests renamed |
| M4 student account name in git; student data unapproved | CONFIRMED by reading (a student repo id carries the account; `docs/plans` files are force-added) | WP-0 privacy rule and acceptance 5; rung 3 (`lerobot/act_aloha_sim_transfer_cube_human`) the default with the 20 ms / simulated note; rungs 1–2 only under Q3; Q3; X15; §7 |
| m1 camera-key bias under heavy tails | CONFIRMED (P20: +4.7 / +10.4 ms at 10 / 20 ms tails) | §0 item 1, §3 O3, WP-3a acceptance 2, WP-5 tasks, `delay_ms` in `_log_take` (WP-3c), N13, §13 risk 9, Q1 |
| m2 stale ingest docstring | CONFIRMED (the paragraph „capture_unix_nanos becomes …“) | WP-2 summary, files.may, acceptance 6 (AST check, P21); C2 |
| m3 two stale `C3` comments in the node | CONFIRMED (`init_robot_control_parameters_from_user_task`, the cloud tick) | WP-3c (comment text), acceptance 6a; C12 |
| m4 WP-0 names an image that does not exist yet | CONFIRMED (no `v2.41.5` tag) | WP-0 command: an existing 2.41.x image, digest recorded |
| m5 "parametrise them" not buildable | CONFIRMED (the six tests call `_decisions_for_take`) | WP-3a files.may (`_decisions_for_take` gains the pass-through keyword too) and acceptance 7 (repeat via `tc._decisions_for_take(..., sampler=GridSampler)`) |
| m6 docstring vs "no line changed"; blank-line blind spot | CONFIRMED | WP-3a summary/files.may (one docstring line may change), acceptance 12 (`--numstat`) |
| m7 purity forbids `__future__` | CONFIRMED (`scene_provenance.py` has it) | WP-3b acceptance 5 |
| m8 "2.41.6" in five places | CONFIRMED | X14: no version number in robot or page sentences (acceptance 13 forbids a `\d+\.\d+\.\d+`); the release note keeps the number. Chosen over a version constant: a "first release with `grid`" constant can be checked against `VERSION` only at one commit |
| m9 ASCII closing quotes in the note | CONFIRMED | WP-5 release note and acceptance 4 |
| m10 R6 lacks the rollback round trip and the stamp checks | — (a gap in the runbook) | §5.3, R6 |
| m11 follower/leader live dicts | CONFIRMED by reading `get_latest_data` | X4, WP-2 summary and acceptance 2 |
| m12 CLAUDE.md's "eighth row" bullet | CONFIRMED | WP-5 CLAUDE.md task 10 |
| m13 `DECISIONS.md` owner; the `_stalled` step-8 note | step 8 not re-run (reviewer's `rv_step8.out`; both samplers alike) | WP-3c acceptance 6; WP-3a acceptance 4 note |
| Q1, Q2 | — | §9 with the reviewer's recommendation and evidence; Q3 new |
| Design table: `@supports` adds little | CONFIRMED (`.rec-page { container-type: inline-size }`, `@container rec` in `record.css`) | WP-6 note (kept: free) |

**Declined or narrowed, with the reason:**
- M4's "name a fallback model": a rule with rungs instead of a name, because this spec may not query the Hub; Q2
  covers the case where no rung yields a model.
- M5's "replace acceptance 3 with a test that fires `load` events": dropped instead — a CSS-only change has no
  load-time behaviour to test.
- Proposal acceptance 4's "≤ 130 ms" bound: dropped (X10).
- REVIEW-FINAL: nothing declined. Narrowed: m1's "revisit the quantile" is a non-goal with a measured trigger (N13), not
  a change now, because the real tail is unmeasured and the median's alternatives each cost something (p75 still biased,
  arrival-only records stall-delayed images); m10's Hub check is a look at the dataset's `meta/` on huggingface.co, not a
  scripted query.

---

## 13. Open risks

1. **Aliasing in `grid` datasets** (D1, accepted): ≈ 3–9 % repeat/skip pairs with clean stamps, more with noisy
   stamps, in bursts (round-1 critic: the worst second 53–73 %); C5 nets them, so no warning. The Daten player
   stutters a little (N2's trigger).
2. **Image age in training rises by about T/2** (66 → 84 ms in the model) — intended: it now equals inference.
   Whether ACT trains better on matched or on tighter alignment is unproven (N3).
3. **Old datasets cannot be continued or merged with new ones** (D3, D9): students start new datasets; teachers are
   told (WP-5's note).
4. **The transition window:** a robot still on ≤ 2.41.4 (offline, a failed update; 2.41.5 never shipped, D10) appends `phase` episodes to a
   `grid` dataset it downloads and drops the stamp on a Daten edit; W6's forced update closes the window.
5. **An image rollback below 2.41.6** has the same effect (§6).
6. **Browsers without container query units** keep today's zoomed tiles (the `@supports` fallback); every current
   Chromium (WebView2 included) has them (ASSUMPTION for the Pi's LAN clients).
7. **WP-0 may find no model** (merge allowed, D12); its default model is a simulated ALOHA policy at 50 fps, so its
   reading informs about ACT's sensitivity in general; rungs 0–2 (D13) add a real OMX when such a model is found.
8. **Two samplers to maintain** until N5's trigger.
9. **The camera key's heavy-tail bias** (reviewer m1, §3 O3): a `grid` recording is slightly fresher than inference
   when deliveries have a heavy tail (simulated +4.7 / +10.4 ms at 10 / 20 ms tails); real tails are unmeasured until
   the first `delay_ms` numbers (Windows only, D11: the Pi's tail stays unmeasured); N13 says when to change the
   quantile.
10. **One release carries two changes** (D10): Phase 0's safe part, never run on real Windows (owner decision
    2026-12-01, `docs/KNOWN-ISSUES.md`), and this work. A problem in either one is rolled back by the same image and
    installer rollback, which takes the other back too; only a recording-rule problem has its own per-rig switch
    (`EDUBOTICS_RECORD_RULE=phase`). R6's upgrade check over 2.41.4 is the only hardware proof of Phase 0 before W6.
