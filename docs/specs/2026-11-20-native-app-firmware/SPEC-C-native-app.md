# SPEC C — The native app (PLAN Phases 4–7)

Date 2026-11-25; revision 4 on 2026-11-28/29; **current revision 11 of 2026-12-12** (the owner's leader, board and
wrist-camera decisions; the revision blocks below, revision 11's after revision 10's). Architect C. Base `main` @ `c34c142e` (revisions 1–3:
`66382d27`). Proposed build branch `feat/native-c-app`, cut from `main` once `release/2.41` is cut from `v2.41.9`
(C4-00's gate `A-BRANCH-CUT`; not created by me). Decisions file: `PLAN.md` (the owner-agreed plan) + `VERIFICATION.md` §7
(owner answers Q0–Q32). They override `FINDINGS.md`, `BRIEF.md`, the research reports and `CLAUDE.md`;
the CODE overrides all of them (§10).

**Revision 7 (2026-12-02/06, final zero-trust verification; report `VERIFY-C-2026-12-02.md` in this folder).** Every
decision binding this spec was re-judged and every claim re-checked against the code at `7822a590` (release 2.41.6)
and against spec B's revision 7 (`docs/spec-b-verify@35e37d53`), with probes run on real rclpy (7.1.13, 7.1.11, and the
Windows base's 7.1.4 scheduler), on rosbridge 2.4.2 / web_video_server 2.1.1 driven by the app's own roslib, on the
real `arm_check`, `capture_timeline` and `cloud_schedule` modules, and against primary Microsoft, CPython, OpenJDK,
WebKit and pywebview sources. Three blockers were fixed: C4-11's admission bounds refused EVERY real arm check (the
stored mount is absolute; the droop limit is a warning, D42); C6-03 forbade the two runner files that must change on
Windows; and — through spec B's seam S1 — C4-09 would have dropped every row of a model recorded below 10 fps. Spec C is
brought up to 2.41.6 (`GridSampler`, the record-rule stamp and its refusal order, the ninth merge check, inference
without pairing, `capture_clock.py`, 4:3 tiles) and to spec B's revision 7 (the arm link clamps setpoints like today's
driver and sends a rest frame instead of dropping a row; HELLO_ACK `features`; `I_SETPOINT` carries the slope). The
seven owner questions this revision raised (§12.3, OQ-C1 … OQ-C7) were **answered on 2026-12-06**, each as recommended
(`SPEC-DECISIONS.md`, „Final verification answers (owner, 2026-12-06)"), together with IDEA-C1 (ADOPTED with its five
conditions, proven by C4-04) and an optional one-day C# WebView2 host spike before C4-12; those folds carry „revision 7,
owner answers 2026-12-06". **No owner question of this spec is open.** Every edit carries „revision 7" where it stands;
the report lists them by file and section.

**Revision 8 (2026-12-07, verification against release 2.41.9, `VERIFY-BC-2026-12-07.md`).** Spec C's content stopped at 2.41.6; it is brought to
the cut `v2.41.9` (`f005474c`). Releases 2.41.7–2.41.9 read every camera picture through ONE URL builder
(`utils/mjpegStream.js::videoStreamUrl`) and a fetch-based reader (`useMjpegStream`) and publish the calibration
preview RELIABLE: the MJPEG source keeps two INTENTIONAL entries instead of four, and C4-06 / C4-07 gain the reader and
relay rules that reader depends on (findings 6, 7); C4-12's host opens 2.41.8's Kamera-Tafel PDF link from the
installed stage (`open_bundled`, finding 8); Appendix 2 T12/T22/T25 and C4-11's inventory describe the Kamera-Tafel on
the table (2.41.8, step `handheld_skip_spot`, finding 9); §10 item 53, K29, §5, IDEA-C3 and the decisions file record
the camera fixes as shipped from `main` (finding 11); C7-06 re-roots `test_streamed_pictures_reliable.py` and Appendix
3 gains two rows (finding 12); RC-15's test path is corrected (finding 13); C7-03 and C4-13 gain the reader's two
platform checks (finding 14); two statements about spec B follow its 2026-12-06 seam fold (finding 15). No owner
decision changed. **Finding 10 (R18's reading; confirmed by the owner on 2026-12-07):** a board restart during a
Cloud-Inferenz run ends the run (C4-09, §7's Cloud-Inferenz row).

**Revision 9 (2026-12-11, after round 1; `SPEC-DECISIONS.md` „Round 1", `DECISIONS-R1.md`, `DECISIONS-R1-OPEN.md`).**
**C4-00 is merged** (PR #98, `9579b6b4`, deployed by W2 on 2026-12-11 after the owner's approval: `/health` reports
`version` 3.0.0, `/version` still advertises 2.41.9): `main` is cloud-only at `VERSION` 3.0.0 (tags `v3.0.N`), and
Appendix 5's C4-00 gains an „As built and merged" paragraph — the legacy-client contract is the union of every tag
`v2.41.0`…`v2.41.9` with sha256-pinned fixtures (owner D7); Dependabot keeps the teacher web's Docker directory on
`main` (D8) and holds the frozen GUI and Pi folders at limit 0 with an ignore-all (D9); `docker-publish.yml` refuses a
dispatch on `main` (D10a); the release-channel check runs only when clients are built (D10b, which replaces the
package's „(d) still runs"); a maintenance release refuses a VERSION whose major is ≥ 3, on `main` and in
`release/2.41`'s own `release.yml` (review CI-7; PR #97, `b2dfa5e5`, the branch's first own commit); W6 refuses any
version whose major is not 2 (decision 5's second barrier); Dependabot never proposes `supabase/setup-cli`'s next major
(decision 2: v3 installs the CLI from npm with floating dependencies beside the production database credentials);
`docs/deploy/DEPLOY.md` §2b runs the two Modal-inference parity tests before any `modal deploy inference_app.py` from
`main` (decision 19). **Version numbers (owner, 2026-12-10):** 2.x is the WSL product, 3.0.x the cloud-only bridge on
`main`; the first native version stays open until C7-01 — 4.0.0 is the recommendation, the owner decides later.
**W6's 2.x guard (C4-00's fourth commit) is taken over by C7-01** — here the code and this spec differed: the
guard's comment says „until spec C's C7-01 replaces this workflow", while §10's seam (3) and the files.mustNot of
C7-01, C7-02 and C7-06 keep W6 untouched, because W6 advertises only the WSL product and C7-02's
`publish-native-version.yml` advertises the native app. Revision 9 reconciles them: C7-01 gains exactly W6's guard
step and its test — the check stays (every major but 2 is refused), its comment and message name W6's permanent
scope instead of an end date, and a test proves that `main`'s first native VERSION is refused — and nothing else of
W6; that widening of C7-01's CI edit is the owner's to approve with its `OWNER-CI-EDIT` gate (§7). **C4-0R is built** (`41d44ded`, PR #106):
its acceptance (1) reads „exact under `EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE=1`" (owner D5). Decided for the packages
ahead: C4-06's MJPEG source sends at most `max_fps` parts a second per stream (default 15, URL 1–30), latest wins, by
the rule „≥ 1/max_fps − T/2", its third INTENTIONAL entry (OD-CAM-5, Appendix 1 A7); C4-01's proof job must RUN
`test_chunk_engine_parity.py` (decision 19); C4-09's bridge treats a `boot` before its first sample as an attach, never
as a restart (spec B's client now delivers the first session's `boot` too, review AL-12), sends every TRAJ through spec
B's motion epoch (spec B §8.12: a newer motion command ends a rail message `superseded`, which has no code and no
sentence) and shows codes 74 `arm_spec_missing` and 126 `traj_aborted` with spec B's sentences. The camera decisions
OD-CAM-1…4, 6, 7 go to the data-pipeline review (five reviewers, owner 2026-12-10). No other owner decision changed.

**Revision 10 (2026-12-11, the data-pipeline review: `DATA-PIPELINE-REVIEW-SUMMARY.md`, the five reports
`VERIFY-DATA-A-cameras.md` … `VERIFY-DATA-E-robot.md`, `DATA-PIPELINE-IMPLEMENTATION-PLAN.md`; the owner took every
recommendation the same day, `DECISIONS-R1.md`; `SPEC-DECISIONS.md` „Revision 10").** The review found no blocker;
two of its twelve majors are this plan's (reviewer A's MA-3: no C4-10b in this spec; reviewer E's D3: B14's 0.30 rad
handover at `Acceleration` 254). Folded, with the owner decision named at each place:
**N1** — new **C4-10b** (cameras bound to their Media Foundation link, never an OpenCV index; a time-based reopen after
3 s; the camera's own JPEG passed through after a frame check; read split from derivation; the ingest without its 5 s
idle cut and with every payload checked; a German „zu dunkel" warning; the re-encode quality a parameter, which
C5-00 sets to 95 together with CRF 21, per OD-CAM-7) and **C4-10c** (OD-CAM-3's raw
Media Foundation reader behind the same capture-process interface, with a constant frame rate and 50 Hz anti-flicker
per OD-CAM-4; OpenCV stays the default until the camera spikes pass); the wire stamp stays the after-read QPC
(reviewer A's p7), the MF sample time a logged diagnostic. **N2** — spec B's B14 gains C1 (the handover bound follows
TELEOP's register), C2 (the leader's speed in PREPARE) and C3 (a pluggable relay clock); C5-02 waits for a still
leader and retries at most twice. **N3** — new **C5-00**: the native recorder on LeRobot 0.6.1 at h264 CRF 21
`tune=psnr` `preset=veryfast` (the paused port's WP1 + WP3, rebased), training and inference on 0.5.1, a CI fence
(0.5.1 trains a 0.6.1-written fixture; the API's preflight accepts it), before C5-01's first recording; **Rule §5 is
amended by the owner** and its CLAUDE.md sentence lands with C5-00's code; OD-CAM-7's q95 comes in the same commit
(C5-00 sets C4-10b's `CAPTURE_JPEG_QUALITY`), so a revert takes both back.
**N4** — new **C6-01b**: one rail message per move and `stop('path')` on „Stopp" (reviewer E's D2 fix (b)); the fleet's
F2 (every chunk after the first starts at the previous goal, t = 0) changes the fixture C4-0R records. **N5** — C5-01:
a per-frame timing column in V1 datasets from the first. **N6** — C5-00: a resumed dataset keeps its own encoder
profile, no new refusal. **OD-B1** — C5-01 proves the fleet's per-episode checkpoint (F1) on the native stack. **N7** —
O10 decided, its scope answered by the owner as M5 = (a): the collision stop covers every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7) —
programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides — through the board's PROGRAM scope (which every rail message enters), switched on only after X11
shows 0 false trips on all of them (180 legs); a trip there is an arm fault (C5-03, C6-01); SETPOINT stays out. **N8** — F-11 as spike S12 measured it (Appendix 4 B2); Windows
device names refused by `dataset_paths.confine` (spike S9, C5-05); exact decode goldens instead of R21's ±1 (C4-05,
reviewer D's Q19 and MINOR-3); OD-CAM-2's upload rule with the re-encode off the timer thread (C5-07); OD-CAM-6
accepted (C5-00). **F9** (owner, 2026-12-11, a Rule §2 sign-off without a measurement gate: „Drive the arm during inference exactly
as during recording.") — C5-07's exception for the OMX is dropped: every profile's inference rail message is
`[row_e @ 0, row_{e+1} @ 1/fps]` through `next_row()` unless the builder proves another form closer to teleop (the
owner's clause), the fleet's in 2.41.10 (in progress on `fix/dpr-motion-joins`); MD12 no longer covers inference motion;
reviewer D's OD-D1 is closed. **From round 2's builders** (spec B revision 10): B17 names another failing test, X7's resolution
note and leg split, B05's run pipe on two names — C6-02 records both. **Spikes:** run 2 passed all eight GitHub
records (S7, S8, S9, S10, S11, S12, S13a, S16; PR #108, not merged when this was written); the school-PC runs are the
owner's. The review's measure-first items stay open with their triggers (§5). The implementation plan lists C4-10b
in round 2; its dependency on C4-10 (the capture process it changes) places it after C4-10 here, before C4-11 and
C5-01's wrist camera.

**Revision 11 (2026-12-12, the owner's decisions on the V1 leader (O4), the boards and the wrist camera (O5):
`DECISIONS-R1.md` „Owner answers 2026-12-12 (evening)", `LEADER-DESIGN-O4.md` revision 3, `SPEC-DECISIONS.md`
„Owner decisions 2026-12-12 (leader, boards, wrist camera)"; spec B §17).** O4 is decided: the leader's servos are
Feetech STS3215 used only as position sensors, torque off forever — ST3215-C001 on all six joints (owner, the same
night: „note down for the leader only C001 servos"; a 7.4 V part, CONFIRMED by Feetech's page, PLAUSIBLY 1:345 and
Model 777, so its feel is LEADER-FEEL's risk; nothing in this spec depends on the variant) —, two springs carry its weight, it is zeroed on the follower's jig pose and mapped by the
identity (nothing stored per kit), it has its own 6 V 2 A supply on a barrel plug into its own Bus Servo Adapter
(A), and there is no stand-in second V1. **No calibration step:** a read-only „Leader prüfen“ with the leader in its
printed holder (spec B's fingerprint and one sample — `teleop_prepare()`'s reads, no motion, nothing written —, the
mapped pose against HOME within 0.05 rad per joint, `LEADER-DESIGN-O4.md` §6.6). O5's camera is the Innomaker
U20CAM 720p; its mount is the owner's design. Changed: §3.1's O4 row (the „Leader prüfen“ check instead of a
calibration step; no package of this spec builds it yet) and O5 row (the camera named); §4.1's gate row (`O4` = the
built leader past its benches; `O5` = the U20CAM mounted; `O5-geometry` = its geometry in the arm model, the
owner's statement as before). Appendix 5: C4-10 and C4-10b (`O5` names the camera), C5-01 (`O4` needs the built
leader; the map is the identity, so no leader field in the dataset stamp), C5-02 (the 218 remedy names the leader's
own supply; spec B's new `voltage` fingerprint code; the holder keeps the sync glide short), C5-09 (the leader's look
differs from a V1; the V1's pictures stand in until its CAD exists). The tower-kit appendix's O5 note names the
camera. Owner R6 (a V1 without a leader is an ordinary kit, the leader an add-on) is unchanged; no other package
changed.

**Status: revision 4 (2026-11-28/29) — both review rounds are folded in (§14).** `REVIEW-C.md` and
`REVIEW-C2.md` left 32 fixes (3 blockers, 21 majors, 8 minor bundles; `FIXES.md`); the owner answered
the ones that needed him on 2026-11-28 (`SPEC-DECISIONS.md` R6–R15). Every fix is in this revision —
§14 has one row per fix id, my own findings, the deviations, the one owner question it raised, and (§14.4)
what one independent check of the folded text found and what spec B's FINAL seam terms changed. The
owner then answered the two points this revision had left for him (2026-11-29, `SPEC-DECISIONS.md` R17
and R18; §14.5): the arm check lies in one calibration folder per Windows account and the kit uses
the newest admitted one of any account, and every board latch during a cloud run ends it. **No owner
question is open.** Base of
this revision: `main` @ `c34c142e` (release 2.41.2 plus the shutdown fix of PR #70). The spec has 44
work packages: C4-01b is merged into C4-01 (owner R13), C4-05c is new (F-1).

**Release numbers, as they now are** (`SPEC-DECISIONS.md` Q1-A, Q1-B): 2.41.1 was the arm check's
stillness fix, 2.41.2 the tower-camera probe fix, each shipped alone. **Phase 0 (spec A) is 2.41.3,
and `release/2.41` is cut from `v2.41.3`**; `A-BRANCH-CUT` and `A-WP-A8` mean that tag. Since revision
4 every number in this spec and its appendices is written as it is — nothing has to be "read as"
another.

**Cut point amended 2026-12-07 (owner: „Yes proceed“ to the cut from `v2.41.9`, `SPEC-DECISIONS.md` Q1-E; for the cut it replaces every release-number note below):** after 2.41.6, three more releases shipped from `main`: 2.41.7 (the black live picture fix, tagged but never released), 2.41.8 (the Kamera-Tafel resting on the table, with 2.41.7's fix) and 2.41.9 (the security round and the camera stream reader). **`release/2.41` is cut from `v2.41.9`** (`f005474c`), on 2026-12-07. Wherever a note below names the cut, the cut tag or something recorded from that tag (`A-BRANCH-CUT`, C4-00's legacy-client recording, spec C's reference image), read `v2.41.9`; what it says 2.41.5 and 2.41.6 contain stays true. WP-A8 is in `v2.41.9` too.

**Release numbers, final (2026-11-30, owner: „2.41.5 after the other release“ and „Hold the cut, ship 2.41.6“, `SPEC-DECISIONS.md` Q1-D; for reading this file it replaces every older release-number note below):** 2.41.1 was the arm check's stillness fix, 2.41.2 the tower-camera probe fix, 2.41.3 the skippable arm check, 2.41.4 the Kamera-Tafel hand lens step, each shipped alone. **Phase 0 (spec A) is 2.41.5.** The dataset-timing change (`docs/specs/2026-11-30-dataset-fidelity/`, D6) ships from `main` as **2.41.6**, and **`release/2.41` is cut from `v2.41.6`**. Wherever the text below names a number for Phase 0's release or tag, read 2.41.5; wherever it names the cut, the cut tag or something recorded from that tag (`A-BRANCH-CUT`, C4-00's legacy-client recording, the transcripts' reference image), read 2.41.6; wherever it names the release before Phase 0, read 2.41.4. WP-A8 ships in 2.41.5 and so is in `v2.41.6`.

**Release numbers amended a third time 2026-11-29 (owner: „do a new release“, `SPEC-DECISIONS.md` Q1-C):** the skippable arm check (the camera measured alone) shipped alone as **2.41.3** (PR #72); Phase 0 ships as **2.41.4**, and `release/2.41` is cut from `v2.41.4`. In the notes and text below, read every „2.41.3“ that names Phase 0's release, its tag or the cut as „2.41.4“, and every release they name before Phase 0 as „2.41.3“. Release 2.41.3 also added the camera-only record for a skipped arm check (`workflow/autocal/camera_only.py`, PR #72); spec C's tower-kit inventory (C4-11, Appendix 2) must carry it like every other kit piece — revision 4 named it as in flight; the next revision folds it.

**Timing override (owner, 2026-11-25).** PLAN §8 wanted this spec written after spec B's Phase-1
results. It is written now. So every decision that depends on a spec-B result has a DEFAULT (the
expected result), an ALTERNATIVE (if it fails) and an `externalGates` entry on the affected packages
(§3.1). No number that spec B will measure is invented here; such numbers are named as gates.

**Claim labels.** CONFIRMED = I observed it (§11 lists command and observation: P1–P32 on
2026-11-25, P33–P55 for revision 4). PLAUSIBLE = argued from code or a document, or read in a primary
source by a reviewer's agent (`scratch/review-C2/research-agent-report.md` has the URLs) and not
re-observed by me. ASSUMPTION = taken as given, a named gate proves it.
Nothing in this spec ran on Windows, on an iPad or on a robot.

**Revision 2 (2026-11-25, after the owner's answers).** `SPEC-DECISIONS.md` (same folder) records the
owner's and the conductor's answers to §12.3 and the seam points settled with spec B; where it and
this spec differ, it wins. Folded in here: Q-C1 … Q-C12, spec B's Q-B2, Q-B3 and Q-B4, spec B
§8.1–§8.8 as revised (the heartbeat, `traj`, the clock mapping, the moved paths, the pilot firmware
artefact, the leader's limp provisioning) and spec A's WP-A8. §13 lists every change of this
revision. The spec now has 44 work packages (revision 1 had 42; my first returned index said 41, a
miscount).

**Revision 3 (2026-11-25, final round).** Owner Q-C13 = (b): `main` gets a CLOUD-ONLY release mode
instead of a refusal (C4-00 rewritten; C7-01 replaces the mode by the native one). Spec B settled
the four open seam points (SPEC-B §8.6, §8.9–§8.11): the fixture's shape is confirmed; `heartbeat()`
and `setpoint()` never block; SETPOINT has no stream watchdog, so C4-09 has no idle mode switch, and
a `setpoint_lost` latch ENDS a cloud run (conductor's decision); `firmware.pin` is `none` or a build
number and spec B's `fwcheck` is the one check. §13 lists these changes after revision 2's.

**Revision 6 (2026-12-02, motion design).** The owner answered „Yes" to folding the staged motion plan of
`docs/specs/2026-12-02-smooth-motion/RESEARCH.md` (revision 2, with the critic's `REVIEW-CRITIC.md`;
`SPEC-DECISIONS.md` MD1–MD14). For this spec: the V1's Cloud-Inferenz rail message carries the next row — the cloud
tick reads it through a new public `cloud_schedule.Schedule.next_row()`, never through `queue` (critic M8 d), and
on every profile — revision 10, the owner's F9 (2026-12-11): „Drive the arm during inference exactly as during
recording." — so the OMX sends the same two points, in the fleet from 2.41.10 (C5-07) — and the arm bridge maps a 2-point message to
ONE `setpoint(q = p₀, v_ff = (p₁ − p₀)/(t₁ − t₀), span = t₁ − t₀)` and a 1-point message to a rest frame
`setpoint(p₀)` (C4-09). The board interpolates between the rows (spec B); Rule §2's Cloud-Inferenz sentence gains that
(Appendix 3). The executor stamp on datasets is deferred with its rule (C5-01, MD9). Changed here: §2, §3.1, §3.2
R-5, §4.2 (C5-07's title), §5, §6, §7, §12.2 M3; Appendix 5 (C4-09, C5-01, C5-07); Appendix 3 (the Rule §2 rows, a
thirteenth unfenced invariant — the servo dynamics the tower guard does not model — and the rewrite plan). `Acceleration` 254 and the tracker are spec B's and wait for hardware gate X1; nothing in this spec
changes when they come (the board's configuration, not the engine's).

**Appendices (part of the spec):**

| File | Holds |
|---|---|
| `SPEC-C-appendix-compat-runtime.md` (Appendix 1) | The compatibility runtime; R1–R22 each with its implementation and differential test; reference numbers measured on real rclpy and real rosbridge; the rosbridge subset's contract; characterisation transcripts |
| `SPEC-C-appendix-tower-kit.md` (Appendix 2) | Every tower-kit piece (release 2.41.0 as amended by 2.41.1 and 2.41.2): today's home, native home, carrying package, tests |
| `SPEC-C-appendix-invariants.md` (Appendix 3) | Every CLAUDE.md invariant kept / changed / retired with its owner decision; unfenced invariants; the CLAUDE.md rewrite plan per section |
| `SPEC-C-appendix-system-api.md` (Appendix 4) | Process tree, who owns every child, how a session ends, trust zones, the station's paths, the `/api/system` contract route by route, every named React change (RC-1 … RC-15), kit state, settings and policy |
| `SPEC-C-appendix-wp-phase4-5.md` (Appendix 5) | Work packages C4-0R, C4-00 … C5-10 in full (C4-05c among them) |
| `SPEC-C-appendix-wp-phase6-7.md` (Appendix 6) | Work packages C6-01 … C7-11 in full |

---

## 1. Scope

**In:** PLAN §6 Phases 4–7 and §8 row C. Engine step 1 (compatibility runtime, messages built from
the IDL, the arm-link client in place of the arm container, the rosbridge subset behind a session,
the capture process with the tower split and the wrist camera, the whole 2.41.0 tower kit, the System
page on the Pi agent's contract, the host with supervision) → recording, Daten and
Cloud-Inferenz on the V1 (profile flags, the teleop gates, the recorded action, the cross-robot
refusal, the Windows portability layer, the token in memory) → Roboter Studio and the sandbox →
product (two installers, signing hook, updater, N / N−1, the iPad screen mode, the cloud-host build,
the upload-first notice for schools that still have the old product — owner Q-C3: NO data import —,
removal of the OMX and the WSL stack, engine step 2).

**Out (spec B's):** everything below the seam — the board protocol, the firmware, provisioning, the
arm-link process and its client library, the soft board and bus simulator, every bench and Windows
spike. **Out (spec A's):** today's WSL installer, 2.41.5 (Phase 0, shipped inside 2.41.6), cutting `release/2.41`
from `v2.41.9`.

**The cut inside "the engine".** PLAN §1 draws one engine box. This spec builds it as two processes,
a **station** (HTTP front, `/api/system`, sessions, the owner of every other process; always up) and
a **robot tier** (today's node on the runtime, rosbridge subset, arm bridge, capture ingest, and —
since revision 4 — the owner of the Daten sidecar; up only between „Umgebung starten" and „Stoppen").
The capture process is the station's child for the whole app session (setup needs the cameras before
the environment starts). Reasons, each from the code (Appendix 4 B1): a node crash is healed by a respawn without a
page reload today; a fresh node process per start is what gives every "per boot" invariant; the System
page must work with the robot tier down. The host still supervises ONE child (the station), as PLAN
§2.5 says.

## 2. Architecture in one page

```
native/                                   (spec B: protocol/ firmware/ armlink/ devboard/ bench/ spikes/)
  engine/
    edubotics_idl/        parser + class builder for .msg/.srv text                          C4-03
    compat_ros/           shim packages NAMED rclpy, std_msgs, …, physical_ai_interfaces     C4-03, C4-04
    edubotics_runtime/    the rclpy-shaped runtime (Appendix 1)                              C4-04
    edubotics_proc/       how every process is started and talked to: spawn_child, channel,
                          jobs, net (exclusive listeners), win_timing — stdlib only          C4-04 … C4-06
    edubotics_robot/      robot tier: bootstrap, control, sidecar, rosbridge, mjpeg,
                          internal_http, capture_ingest, kit_state, orderly_end, texts_de,
                          arm_bridge/                                                        C4-05 … C5-04
    edubotics_station/    station: front, zones, session, ports, static, proxy, system_api,
                          settings, kit_state, policy, supervisor, robot_env, protokoll,
                          arm_fallback, robot_login, pairing, firmware_job,
                          legacy_product (read-only notice, no import)                       C4-07 … C7-05
    edubotics_sources.py  the table of repo paths the native packages import from            C4-05
  capture/edubotics_capture/     the capture process                                         C4-10
  host/edubotics_host/           app_window, webview2_com, machine, host, session,
                                 external_links, updater, close guard, selftest              C4-12, C7-01, C7-02
  sandbox/edubotics_sandbox/     broker, AppContainer + Job backend, win_acl                 C6-03
  packaging/                     locks (engine, capture, host, test), python.pin,
                                 vcruntime.pin, build.ps1, launcher, installer, sign.ps1,
                                 parity                                                      C4-01, C4-12, C7-01
  ci/                            README (measured run times) and results/ only; the proof
                                 workflow itself is .github/workflows/native-proof.yml,
                                 on main from C4-01 (owner R13)                              C4-01
  tests/                         pytest; differential/, characterisation/, e2e/, fixtures/
                                 (fixtures/rail_messages_v1.json + tools/make_rail_fixture.py:
                                  spec B's driver-parity input)                              C4-0R
```

The engine's LOGIC stays where it is: `physical_ai_tools/physical_ai_server/physical_ai_server/` runs
unchanged on the runtime. Files of the arm container and the old GUI that the native app needs
(`feetech_arm_node.py`'s decisions, `feetech_geometry.py`, `scene_split.py`, `camera_ingest_node.py`,
`activation_agent.py`'s pure functions, `camera_bridge.py`, `win_camera.py`, the runner tree) are
IMPORTED from where they are through `edubotics_sources.py` until C7-06 moves them with `git mv`. No
third copy of a twin is ever made.

Data flow of one recording frame: capture process → `>BIQ` over loopback TCP with a preamble secret →
`NativeCameraIngest` → bus topic → sensor node → `Communicator` history → the record rule's sampler (2.41.6:
`GridSampler`, `observation_at` at each slot instant; `SlotSampler` is today's product's `phase` rollback, which the
native app does not carry — OQ-C3, revision 7, owner answers 2026-12-06); arm link →
`on_follower` / `on_leader` → `/joint_states` and `/leader/action` on the bus, each stamped with
the sample's own time on the engine's monotonic clock (SPEC-B §8.7) → the same histories.
One command: node → `/leader/joint_trajectory` on the bus → `arm_bridge/rail.py` → the message
unchanged into `traj(joint_names, points, …)`, in the thread that sent it, which hears whether it arrived; after an interruption none
does until the next activation (2026-12-25, `D-20261225-an-interrupted-motion-is-over`); or, during inference, its first point and — when it has a
second (the V1's next row, revision 6) — the slope to it, mapped by joint name, into ONE `setpoint(q, v_ff, span)`. One browser message: WebView2 → station (cookie, Host, Origin) → relay
→ rosbridge subset → bus. One camera view: the page's stream reader (`useMjpegStream`, a `fetch`; revision 8) →
station → relay → the robot tier's MJPEG source,
which serves the bus topic `<topic>/compressed`. One Daten request: page → station → relay with the
internal header → the Daten sidecar on its reported loopback port.

Order of the processes: at app start the host starts the station, which reports its bound port and
starts the capture process (idle). „Umgebung starten": arm link → robot tier (which starts the
sidecar and reports its ports) → the capture bridge. „Stoppen": robot tier (the recorder finalizes) →
capture bridge → arm link (Appendix 4 B1).

## 3. Spec B: what this spec depends on, and what it requires

### 3.1 Results this spec waits for (`bDependencies`)

| Result (spec B) | Default assumption | If it fails | Gated packages |
|---|---|---|---|
| Arm-link client API and dev IPC (B14), soft board (B08) | SPEC-B §8.2–§8.11 as its revision 4 states them (the seam terms of `scratch/fold-seam.md`, FINAL 2026-11-28; §12.2 M21–M30 lists what revision 4 changed for C) | only `arm_bridge/link_adapter.py` changes; `link_iface.py` is C's | C4-09, C5-01 … C5-04, C6-01 |
| Seam freeze: protocol 1, IPC 1 (B18) | append-only afterwards | regenerate; N / N−1 rule applies | C7-01, C7-02 |
| S1–S5, S-J (sandbox) — **revision 7: spec B's S1–S5 rows do NOT contain F-26's additions** (its S4 runs `code_rpc` over named pipes outside any container; its S1 decided „loopback reachable → accepted" and its S3 „nesting with UI limits fails → no UI limits on the student job", both different from C6-03; spec B folded this on 2026-12-06 (SB2): its S1–S5 are spike results, its B05 pipe SDDL is `D:P` like C6-02's, and C6-02/C6-03 decide the product; revision 8): C proves its additions itself in C6-02 / C6-03's Windows matrix, C6-03's rule wins for the product (the seam item for spec B is folded, SB2). The additions: the container reads its runtime in a PER-USER layout only after a package-SID grant; the data pipe in the container's named-object namespace with the SDDL of C6-02; what the memory limit does to CPython and to the JVM; the Job's UI limits; `asyncio.run()` and `socket.socketpair()` inside a container; an LPAC variant recorded in S5 | AppContainer + Job + named pipes pass as a standard user, in both install layouts | confirm the failure, then the owner decides O11 (Blockly only, WASM, …): C6-02 … C6-04 are replaced, never silently weakened; on ONE PC where the broker's self-test fails, text programs are refused there and Blockly works (C6-03) | C6-02, C6-03, C6-04, C7-01 (JDK) |
| S7 (stack imports and records), S8 (size) | the curated cp313 lock works on the ONE interpreter base of `python.pin` (python-build-standalone ≥ 3.13.18 for signed and unsigned builds alike — owner R10 as amended by OQ-C1; revision 7, owner answers 2026-12-06) with the VC++ runtime shipped app-locally; **CONFIRMED only that the pins RESOLVE and that every named pin has a cp313 `win_amd64` wheel** (P15, P35) | a missing wheel → another version inside LeRobot's range; python-build-standalone's layout breaks DLL loading → a finding for the owner (python.org's embeddable build has no 3.13 Windows release after 3.13.17, so it is no fallback). Revision 10: run 2 passed on GitHub; S7 runs AGAIN with C5-00's engine lock (LeRobot 0.6.1) before C5-00 merges (`B-S7-061`) | C4-01, C5-00, C7-01 |
| S16 (camera capture through Media Foundation) — **revision 3's default is REFUTED at the source**: `opencv-python-headless` is built with `-DWITH_MSMF=OFF` | the capture process has its own site directory with the FULL `opencv-python` at the WSL GUI's pin (5.0.0.93 today); the engine keeps the headless wheel; S16 CONFIRMS that MSMF captures there as a standard user | a finding for the owner; `EDUBOTICS_CAMERA_BACKEND=dshow` stays the diagnostic rollback it is today, never a silent fallback. Revision 10: run 2 passed on GitHub; reviewer A's camera checks HC-1 … HC-10 join S16's harness as spec B's `S-CAM` rows (school-PC part) — they confirm C4-10b and decide C4-10c's default (HC-1, HC-2, HC-4, HC-5, HC-8) | C4-10, C4-10b, C4-10c |
| S10 (Daten with a concurrent reader), S9 (paths) — **revision 10: both passed in run 2; run 1's S9 found `confine` accepting `<dataset>\NUL` and `\CON`, fixed in `c8386b6d` (C5-05 keeps it)** — **S10 must run with real-time protection ON and a FOREIGN process holding one mp4 and one parquet open, for at least 200 swaps** (GitHub's Windows image has Defender's real-time scanning disabled, so a plain CI pass cannot see the problem) | on Windows a dataset is swapped by generation directories and an atomically replaced pointer file — no directory rename (NTFS refuses one while any file inside is open) | the two-step swap with our own readers quiesced and a bounded retry, its residual written down (an owner information) | C5-05 (+ a `SCHOOL-PC` row with the school's scanner) |
| S11 (timer jitter) | `time.sleep` as the only pacing wait (already a high-resolution waitable timer on CPython 3.13) + `timeBeginPeriod(1)` and the throttling opt-out PER PROCESS (robot tier, capture) meets the bar spec B records — revision 7: the opt-out sets BOTH `PROCESS_POWER_THROTTLING_EXECUTION_SPEED` and `…_IGNORE_TIMER_RESOLUTION` with state 0, because Windows classifies DESCENDANTS of a window-owning process by that window's visibility (minimised or occluded → Low QoS; Microsoft, „Quality of Service", CONFIRMED), and the robot tier, capture and arm link descend from the host window (C4-04) | a dedicated deadline thread per periodic lane and a raised priority class, behind `runtime/timer.py::_wait_until` | C4-04, C5-01 (+ a `SCHOOL-PC` measurement with the window minimised and on battery) |
| S11's cross-process check (`B-S11-XPROC`): two processes' `time.monotonic_ns()` are one clock on Windows (SPEC-B §8.4, B04) | one system-wide clock (CONFIRMED on macOS by spec B's probe; QPC on Windows PLAUSIBLE) | `arm_bridge/clock_offset.py` estimates the offset per connection with an IPC round-trip bracket and adds it before the mapping; the estimate's bound joins the teleop-lag record | C5-01 |
| S12 (a second Windows account) — **extended (F-11): another account binds `0.0.0.0:P` and `[::]:P`, before and after the station; a second bind of `127.0.0.1:P` by the same and by another account, with and without `SO_REUSEADDR`** | 401, no data; our exclusive `127.0.0.1:P` listener cannot be taken or shadowed, and the host only ever navigates to the IP literal and the reported port. **Revision 10 (run 2 passed; owner N8):** wildcard binds `0.0.0.0:P` and `[::]:P` DO succeed beside it on Windows, but nobody can take `127.0.0.1:P` and a foreign wildcard listener receives none of its requests; `localhost` tries `::1` first, where a foreign `[::]:P` listener receives the connection — hence the IPv4 literal (Appendix 4 B2) | fix in `zones.py` / `net.py` before anything else ships | C4-07 (C4-06's `listen_exclusive` is proven on its own Windows leg; revision 7: the index never listed `B-S12` on C4-06) |
| S13 (CH343 without admin, no reset on open) | both ports open for a standard user | (a) driver policy → an IT-sheet line; (b) reset on open → the event `boot` already forces a new activation (C4-09) | C4-09, C7-01 |
| ~~S14 (WSL export)~~ | dropped by spec B after owner Q-C3 (no data import) | — | none |
| Standard-user harness (`native/spikes/windows/run_as_standard_user.ps1`, B04) | reused | C writes `native/ci/run_as_standard_user.ps1` | C4-01, C5-08, C6-04 |
| Link-loss bench (B4) | the board stops and holds after about 1 s; teleop `LOST` | only C's sentences and waits change | C5-02 |
| Stall-smoothness bench | a far goal is executed as is (owner Q10, kept on 2026-12-02 while spec B's tracker is off, MD6) | the owner decides; nothing in C changes (the recorder's clocks no longer depend on it) | none (was C5-01) |
| The motion gates G-EXEC-V1 (spec B appendix proofs §2.1; revision 6): X1 (servo planner) first, then X8, X4, X11, X12; X7 on today's product | the board interpolates each row at `Acceleration` 50, `BP_TRACKER` off (MD1, MD3) | X1's rule moves `Acceleration` to 254 in TELEOP/SETPOINT or switches the tracker on (owner sign-off, MD5/MD6): a board configuration — nothing in C changes; the two-point message and C4-09's mapping stay. Revision 7 (spec B revision 7, seam S1): whatever X1 decides, the arm link clamps a setpoint like today's driver and sends a row whose slope the board would refuse as a rest frame — C judges no slope | none |
| Teleop-lag bench, O8; its bar is set against the OMX teleop-lag baseline, which still exists | relay in the arm link; leader samples stamped by the arm link; revision 10 (owner N2): the handover bound follows TELEOP's register (spec B B14 C1), PREPARE reports the leader's speed (C2, used by C5-02), and X12 measures the timer- and the STATE-clocked relay side by side (C3, BC-4) | owner's fallback: leader on the HAT's bus → `/leader/action` from the board's state frame, its stamp through the follower's mapping | C5-01, C5-02 |
| Collision bench (B6) + O10 | scope = teleop and recording (the board's compiled `{TELEOP}`); **revision 10, O10 decided (owner N7; scope M5 = (a)):** PROGRAM — every rail message, so every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7): programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides — joins the compiled scope in the first build after X11 shows 0 false trips on all of them (180 legs); SETPOINT stays off | a trip outside TELEOP is an arm fault (the owner ends in German, the next motion refused `latched` until activation), never the CollisionModal | C5-03, C6-01 |
| O4 (leader mapping) | spec B's `mapping.py` delivers `action_rad`; opaque to the engine. Revision 11: decided (owner, 2026-12-12, `LEADER-DESIGN-O4.md`) — the identity in calibrated joint space, both arms zeroed on the follower's jig, nothing stored per kit | ~~a calibration step on the System page~~ **no calibration step (owner, 2026-12-12):** a read-only „Leader prüfen“ on the System page with the leader in its printed holder (the fingerprint and one sample, no motion, nothing written; the mapped pose against HOME within 0.05 rad per joint; a leader that fails is re-provisioned by EduBotics) — not yet in a package of this spec | C5-01, C5-09 |
| O5 (wrist camera), RG-H1 / O7 (HOME) | role `gripper`, 640 × 480; HOME as today. Revision 11: the camera is the Innomaker U20CAM 720p (owner, 2026-12-12), its mount the owner's design; spec B's procurement rule (appendix proofs §4.2, S-CAM-1) still applies to it | guard-model or contract change = ask-first, not pre-approved | C5-01, C5-04 |
| The update path `firmware_update` (B10) | as SPEC-B §8.3; spec B's final rule: the board accepts an update only with torque mask 0 in every state (a held arm, an idle HOLD included, is refused `dfu_state`), so the station always calls `torque_off()` first | no update UI in the first release | C7-02 (`B-FIRMWARE-UPDATE`) |
| The pilot firmware artefact (`B-FIRMWARE-ARTIFACT`): the first image made with `sign_release.sh --channel pilot` and its committed `native/firmware/releases/<build_number>/SIGNED-MANIFEST.json` (SPEC-B §8.1). In spec B's final plan this is its release gate **`PILOT-FW-1`**: it cannot exist before B18 AND the owner's answer to spec B's release gate `OWNER-FW-CI`; until then a kit is set up with spec B's reproducible `prod` build flashed by esptool | one owner-signed `prod` image; the binary is a release asset in the public release channel (`hat-a-fw-b<n>` / `edubotics-hat_a-prod-b<n>.bin`, uploaded by the owner), not in the repository; `firmware.pin` is `none` or the build number, the URL is derived, spec B's `fwcheck.verify_signed_image` is the one check (SPEC-B §8.11); C's allowlist is generated from the manifest | until it exists a development build embeds no firmware (`firmware.pin` = `none`, `firmware_embedded: false`) and a TAGGED native build is refused | C7-01, C7-02 |
| The leader is provisioned limp (`Max_Torque_Limit = 0`, owner Q-B2) and checked before every PREPARE (SPEC-B §8.4) | a leader that is not limp is refused with `leader_fingerprint` (`fp_code` 209 `max_torque` or 218 `torque_limit_ram`) or `leader_torqued`, each with spec B's German sentence | — (C shows the sentence and never writes the leader) | C4-09 (System page rows), C5-02 (activation, leader-enable) |

**The reverse dependency.** Spec B's B13 waits for ONE file of this spec:
`native/tests/fixtures/rail_messages_v1.json` (SPEC-B §8.6). It is delivered by C4-0R, the first
package, which has no dependency and no gate.

### 3.2 Interface requirements on spec B (what the engine needs from the arm link)

Derived from the node's consumers, not from spec B's text. R-n marks a requirement; "met" refers to
SPEC-B §8 as revised on 2026-11-25, after the seam points were settled, and — where a row says
"revision 4" — to the terms spec B published for its revision 4 on 2026-11-28 (§12.2, M21–M33;
nothing is open).

1. **R-1 State stream.** Follower position, velocity, signed load fraction, per-servo status, torque
   mask, mode / command source, latch mask, board time (64-bit µs) and PC arrival (monotonic ns), in
   order, no duplicates, at the rate spec B measures; nothing lost across an engine stall of 2 s
   (`SOURCE_STOPPED_S`). *Met* (`on_follower`). Since spec B's revision 4: every sample carries
   `boot_id` (a board restart is visible in the data, which is what resets the clock mapping), and a
   read in which a servo did not answer is never delivered — the engine sees a gap, never a frozen
   angle (the arm link counts it as `partial_samples`). Revision 7: „nothing lost across 2 s" holds at the arm link's
   boundary; on the engine side it needs C5-01's 256-deep subscriptions for the engine-stamped sources (the runtime
   keeps only the newest `depth` messages of a blocked subscription, Appendix 1 R9a; today's `SENSOR_QOS_DEPTH` 32 is
   0.32 s at 100 Hz), and a stall longer than a history ring's span (≈ 2.1 s of camera, 2.56 s of joints) is a real
   loss, as today.
2. **R-2 The recorded action.** For every relayed leader sample: the mapped reading BEFORE any clamp
   and its PC arrival time, delivered also when the sent goal was clamped. *Met* (`on_leader.action_rad`).
3. **R-3 Monotonic time comparable across processes.** `arrival_mono_ns` and the engine's
   `time.monotonic_ns()` are one clock. *Stated by spec B now* (§8.4); proven on Windows by spike
   S11's bracket test (gate `B-S11-XPROC`), fenced on every CI leg by C5-01's two-process test.
4. **R-4 Trajectory with today's semantics.** A message of n points with the points' own
   `time_from_start` (the first is usually > 0) replaces what runs. *Met* (§8.6):
   `traj(joint_names, points, …)` accepts exactly what the driver's `_trajectory_cb` accepts; the
   proof input is C's fixture (C4-0R).
5. **R-5 Setpoints** for inference, one per tick, never buffered beyond one row. *Met* (`mode('setpoint')`,
   `setpoint`). Revision 6 (owner MD1/MD2): a setpoint carries the next row's slope — `setpoint(q, v_ff, span_s)`,
   the board interpolating `q + v_ff·min(age, span)` from the frame's arrival stamp; the one-argument call stays a
   rest frame (SPEC-B §8.3). **Revision 7 (spec B revision 7, CONFIRMED in its §8.3, B13 and protocol §3.8):** the
   signature is `setpoint(q_rad, v_ff=None, span_s=0)` in rad, rad/s and s; `I_SETPOINT` carries the slope
   (`v_ff f64[6]`, `span_us u32`); the arm link clamps `q` and its successor exactly like today's driver
   (`_write_targets`) and sends a row whose slope the board would refuse (R1, R2, R4, non-finite — e.g. a model
   recorded below 10 fps, whose span exceeds 100 ms) as a rest frame at the clamped `q`, counted `sp_slope_dropped`; a
   row is never dropped. So C4-09 judges no slope and clamps nothing (seam item S1).
6. **R-6 Torque** on with `Goal = Present` seeding, off always; a refusal carries a code and the
   German sentence. *Met* (`energise`, `torque_off`, `Result.sentence_de`). The boot energise's retry
   is the ENGINE's (C4-09, F-18): retryable `read`, `read_after_energise`, `not_probed`, `busy` three
   times 1.0 s apart; physical `edge`, `wrongway` shown at once; once more whenever the board's probe
   heals.
7. **R-7 Teleop is a state** the engine can read and must be able to trust for every gate; start
   needs a fresh snapshot for planning; it never resumes by itself. *Met* (`teleop_prepare`,
   `teleop_on`, `on_teleop_state`).
8. **R-8 Events** for every stop the board decides (collision, tracking stop, runaway torque-off,
   link loss, firmware restart, trajectory refused / done), each with a code and sentence. *Met in
   kind* (`on_event`, latches, `clear_latch`); the exact code list is spec B's appendix. Spec B's
   final rule: EVERY latch set in TELEOP or SETPOINT (`collision`, `tracking_stop`, `runaway`,
   `servo_torque_lost`, `bus_fault`, `stop_key`) ends that mode in the same cycle — HOLD, later
   setpoints refused `latched`, in teleop `on_teleop_state(LOST, <that code>)` — so C ends a cloud
   run and shows teleop as lost for each of them, not only for the three revision 3 knew (C4-09,
   C5-02).
9. **R-9 Discovery verdicts** for the System page: follower found / not provisioned / unconverted,
   leader found / absent / lost, port busy, a silent port, app too old, firmware too old. *Met*
   (`on_link_state`, `firmware_info`). **A missing leader is a verdict, not an error** (owner R6):
   `follower='ok', leader='absent'`, code `leader_absent`; `leader_ok` / `leader_lost` follow a leader
   that is plugged in or pulled later; `teleop_prepare()` and `teleop_on()` answer `leader_absent`.
10. **R-10 A fake for tests** behind the same client API on Linux, macOS and Windows. *Met on POSIX*
    (soft board through `cc`); on Windows C uses its own `fake_link.py`.
11. **R-11 One starter, one client.** The station starts the process; the robot tier is the client;
    with the robot tier down the STATION is the one client of a short-lived arm-link process of its
    own — for discovery, and to switch the torque off when the tier is dead or hung at „Stoppen"
    (owner R7). *Met* by spec B's revision 4 — the arm link waits `IPC_HELLO_WAIT_S` = 120 s for
    the client's first hello (final value), so the robot tier connects before it imports the node
    (C4-09) —: ONE pre-connected duplex pipe per arm-link process,
    created by the station and handed to both children (no name, no listener, no authkey); a new
    client needs a new arm-link process and a new pair, so the arm link and the robot tier restart as
    a pair.
12. **R-12 The heartbeat rule must not trip on the node's legitimate blocking.** The default callback
    group blocks for seconds by design (R1–R3). *Settled* (§8.5): a 20 Hz timer in its own
    MutuallyExclusive group on the main executor, sent only while `_sensor_alive_mono` is younger
    than 0.25 s; the board's watchdog is 1.0 s. C fences its thread budget (C4-09).
13. **R-13 Source stamps.** Follower samples carry `board_us` and the arm link's `arrival_mono_ns`,
    leader samples `request_mono_ns` and `arrival_mono_ns`. *Settled* (§8.7): the unchanged `ClockMap`
    fed those two follower numbers; the leader's mid-point used directly.
14. **R-14 `heartbeat()` must not block its caller.** A call that can wait for the arm-link process
    (a full pipe, a reply) would hold the heartbeat group's only callback. *Met* (SPEC-B §8.9):
    `heartbeat()` and `setpoint()` never block and never raise — one latest-wins slot each, a writer
    thread owns the pipe, `True` = handed over, `False` = the arm link is gone (code 69
    `armlink_gone`); request methods wait at most 2.0 s. C's adapter adds no drop layer.
15. **R-15 SETPOINT mode must survive Cloud-Inferenz's legitimate holds.** The cloud tick may send
    nothing for up to 15 s (`stall_end_s`). *Settled, not as I proposed* (SPEC-B §8.10): SETPOINT has
    NO stream watchdog; it holds its last goal through any gap while heartbeats arrive and latches
    `setpoint_lost` 1.0 s after they stop. So C4-09 stays in `setpoint` for the whole run, and a
    `setpoint_lost` latch ENDS the run through the node's one `_end_inference` with a German sentence
    (conductor's decision, confirmed by the owner 2026-11-25). Revision 4: so does every other latch
    the board sets during a run (R-8), with that code's sentence — **confirmed by the owner on
    2026-11-29, R18** (`setpoint_lost`, `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`,
    `bus_fault`, `stop_key`, `idle_torque_off`).
16. **R-16 Stops the board decides without the engine are states the engine can read.** *Met* by spec
    B's revision 4, each a latch in STATE's `latch_mask` that C clears only inside a student's
    activation: `RESTART_HOLD` (the board restarted and adopted a held arm) and `STOP_KEY` (the HAT's
    BOOT key: stop and hold, owner R4; refused `stop_key_held` while it is pressed) are cleared ONLY
    by `clear_latch`; `IDLE_TORQUE_OFF` (revision 9: 300 s after the later of the last heartbeat and the
    last successful ENERGISE — owner D1 — while a servo is believed torqued
    or last read torqued: torque off, owner R5 — the arm is limp when the app comes back, and the
    engine does not energise it by itself), `RUNAWAY` and `SERVO_TORQUE_LOST` clear on the next
    successful `energise()` or by `clear_latch`; `COLLISION` is C5-03's. `clear_latch` has ten keys
    (final): `collision`, `link_lost`, `teleop_lost`, `setpoint_lost`, `tracking_stop`, `runaway`,
    `servo_torque_lost`, `restart_hold`, `stop_key`, `idle_torque_off`; `bus_fault` clears itself.
17. **R-17 A firmware update is a long, streamed call**, outside the 2.0 s request timeout and never
    on the heartbeat group. *Met* (`firmware_update` with `FW_UPDATE_TIMEOUT_S` = 120 s, a progress
    callback, an update-only session, the arm link's own confirm; precondition torque mask 0 in
    every state, else `dfu_state`).

## 4. Work packages

### 4.1 Test command and gate ids

| Id | Command (from the repo root unless a `cd` is shown) |
|---|---|
| T-NATIVE | `python -m pytest native/tests -q -p no:cacheprovider` (+ the paths a package names); interpreter = Python 3.13 with `native/packaging/requirements-engine.*.lock` and `requirements-test.lock` installed (on a workstation: `bash native/packaging/make_dev_venv.sh`, C4-01 — the one command behind every "a venv with LeRobot 0.5.1" of this spec); the dependency-free subset also runs as `cd robotis_ai_setup && python -m unittest discover -s tests -p "test_depsfree_native_suite.py"` |
| T-SERVER | `cd physical_ai_tools/physical_ai_server && python -m pytest test/ -q -n auto --dist loadfile -p no:cacheprovider` |
| T-DEPSFREE | `cd robotis_ai_setup && python -m unittest discover -s tests` (or `-p "<file>"`) |
| T-CLOUD | `cd robotis_ai_setup/cloud_training_api && SUPABASE_URL=http://ci.test SUPABASE_SERVICE_ROLE_KEY=ci_test MODAL_TOKEN_ID=ci_test MODAL_TOKEN_SECRET=ci_test EDUBOTICS_HF_TOKEN_KEY=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA= python -m unittest discover -s app/tests` |
| T-REACT | `cd physical_ai_tools/physical_ai_manager && npm test` (the whole suite) |
| T-ESLINT | `cd physical_ai_tools/physical_ai_manager && npx eslint --ext .js,.jsx --max-warnings 0 src/` |
| T-DIFF | `bash native/tests/differential/record_reference.sh --check` (needs Docker; pulls the pinned reference image) then `python -m pytest native/tests/test_differential.py -q` |
| T-WIN | the `native-windows` leg of `.github/workflows/native-proof.yml`, which is on `main` from C4-01 (owner R13) and is written ONCE: three jobs (`changes`, `native-linux`, `native-windows`), no job added later — later packages add tests under `native/tests` and extend scripts. A T-WIN run is the run of the package's pull request (`ci.yml` calls the workflow; the Windows leg runs when the pull request touches `native/**` or `physical_ai_tools/physical_ai_server/**`, R13's two paths and nothing more; the Linux leg runs for every pull request), or — before a pull request exists — a push of the package head to `spike/c-<package>-<yyyymmdd>-<n>` (the workflow's own trigger; both legs), or a `workflow_dispatch`. Spike pushes are made by the build session (owner pre-approved; no merge, tag or deploy); the run's summary is copied to `native/ci/results/<package>/`. Budget: Linux leg about 30 runner-minutes on every pull request, Windows leg about 50 (billed 2×) where it runs — estimates until C4-01 has measured three runs; what later packages add to the two legs is listed in C4-01; timeouts 60 and 90 minutes |

| Gate id | Meaning |
|---|---|
| `A-BRANCH-CUT`, `A-WP-A8`, `A-RELEASE-241-GREEN` | spec A: 2.41.5 (Phase 0) tagged and shipped inside 2.41.6, and `release/2.41` cut from `v2.41.9` (Q1-D, dataset D10, amended by Q1-E: cut on 2026-12-07); WP-A8 (CI on `release/**`, the maintenance mode of `release.yml`) shipped in 2.41.5 and so is in `v2.41.6` and `v2.41.9` (CONFIRMED: `release.yml`'s `mode` step is in each of these tags) (revision 1 called this `A-Q3-PIPELINE`); a 2.41.x tag there builds without `main` |
| `B-…` | the spec-B results of §3.1 (`B-S1` … `B-S13`, `B-S16`, `B-SJ`, `B-S11-XPROC`, `B-ARMLINK-API`, `B-SOFTBOARD`, `B-PROTOCOL-FREEZE`, `B-STDUSER-HARNESS`, `B-BENCH-LINKLOSS`, `B-BENCH-TELEOPLAG`, `B-BENCH-COLLISION`, `B-FIRMWARE-ARTIFACT` — which in spec B's final plan is its release gate `PILOT-FW-1` —, `B-FIRMWARE-UPDATE`). `B-S14` and `B-BENCH-STALL` gate nothing any more |
| `OWNER-FW-CI` | spec B's release gate (asked when B18 merges): the owner's answer to "a `native-firmware` job in `ci.yml` before the first pilot firmware?"; `sign_release.sh --channel pilot` refuses until it is recorded, so `B-FIRMWARE-ARTIFACT` cannot exist before it |
| `O4`, `O5`, `O5-geometry`, `O7/RG-H1`, `O10`, `O11` | PLAN §4 open points (revision 10: O10 decided by the owner, N7 — PROGRAM after X11). Revision 11 (owner, 2026-12-12): O4's design is decided, so `O4` now means the built leader of `LEADER-DESIGN-O4.md` past its benches (LEADER-LIMP, LEADER-BALANCE, LEADER-FEEL, LEADER-STAY, LEADER-MAP, LEADER-SEAM, VR1/VR3 on ids 11–16; spec B appendix proofs §2); `O5` means the Innomaker U20CAM 720p mounted on the owner's mount; `O5-geometry` keeps its meaning — the owner states that the mounted camera stays inside box 5 of `V1_LINK_BOXES` or approves new boxes (its geometry in the arm model) |
| `Q19-GOLDENS`, `F1-MAIN`, `B-S7-061` (revision 10) | the cloud v3.0.1 package's decode fixtures and golden hashes on `main` (reviewer D's Q19); the fleet's per-episode checkpoint F1 on `main` (2.41.10, written there first); spec B's S7 re-run on GitHub's Windows image with C5-00's 0.6.1 engine lock |
| `OWNER-SIGNOFF-*` | a Rule §2 sign-off the owner gave in principle, conditional on its bench (PLAN §2.4): `BOOT`, `TELEOP-GATES`, `COLLISION`, `REST-POSE`, `SANDBOX` |
| `OWNER-CI-EDIT`, `OWNER-MERGE-CLOUD`, `OWNER-UPDATE-KEY`, `OWNER-INNO-LICENCE`, `OWNER-POLICY`, `OWNER-RAILWAY-SERVICE`, `OWNER-RENDER-TOOL`, `OWNER-GO-REMOVAL` | owner decisions or actions of §7 and §12.3. `OWNER-CI-EDIT` now stands only on C5-00 (revision 10: the fence's one step), C7-01, C7-02, C7-04 and C7-06: the proof workflow of C4-01 and the Dependabot file are pre-approved (R13, R15) — and it is needed again for ANY later edit of `native-proof.yml` (a new job, a wider path filter, a split into shards): no package makes one except C5-00's one fence step (revision 10, approved in substance by the owner's N3). `OWNER-POLICY`: the owner agrees, before C7-03 is built, to what the per-machine installer's optional task writes on a school PC — the `LanMode` policy value and the scoped firewall rule (R12 decided the rule's shape; the gate is his go for shipping an installer that can open a port). `OWNER-UPDATE-KEY`: he generates the main AND the backup Ed25519 pair offline and hands over both public keys (Q-C4, R11). `OWNER-INNO-LICENCE`: Inno Setup's licence terms are read and the result recorded before the first installer is handed out (R11). `OWNER-RAILWAY-SERVICE`: he creates the new service (Q-C9). `OWNER-GO-REMOVAL` carries Q-C12 (`pi_agent/` on `main`). Gone: `OWNER-CI-REASK` (answered by R13), and since revision 1 `OWNER-INSTALLER-TECH` (Q-C2 decided), `OWNER-IMPORT-SCOPE` (Q-C3 decided), `OWNER-LICENCE-REVIEW` (Q-C10: a condition of non-pilot distribution, not of a package) |
| `PROOF-RUN` (revision 3: `SPIKE-RUN`) | a T-WIN run of the package head: its pull request's run, a spike-branch push or a dispatch |
| `RIG-V1-HAT`, `SCHOOL-PC`, `SCHOOL-LAN`, `IPAD` | needs the converted V1 with the HAT and the tower kit; a locked-down school PC with a standard account — its ONE record sheet is `docs/NATIVE-SCHOOL-PC.md` (C4-13): per PC the Windows edition, the Smart App Control and application-control state recorded BEFORE the install (owner R10), WebView2, the self-test on a clean image without the VC++ redistributable, the tower camera on the capture site's OpenCV, the school network's HTTPS reach of the cloud API, Supabase, `huggingface.co` and the Modal edge through the school's proxy and filters with any TLS-inspection certificate noted (E2E-09, KNOWN-ISSUES CI-2), the tick jitter minimised and on battery, a dataset swap under the school's scanner, the sandbox self-test, and the heartbeat soak against a bar the owner writes down first; a school network (incl. a check from another VLAN, C7-03); an iPad 9 and a USB-C iPad |
| `TRIAL-PASSED` | record → train → Cloud-Inferenz on the V1, judged by the owner at the gate. There is NO measured OMX train-and-run baseline (owner, spec B's Q-B4: skipped); this amends PLAN §5's "Pass bars" for this gate. The protocol and what is recorded: `docs/NATIVE-TRIAL.md` (C5-10) |

### 4.2 Index (full text in Appendices 5 and 6)

Proof column: **M** this macOS host can prove it; **L** today's `python-tests` (directly, or through
the bridge test); **W** a Windows proof run; **R** rig; **S** school PC; **I** iPad; **O** owner
sign-off or action.

| Id | Title | dependsOn | externalGates | risk | Proof |
|---|---|---|---|---|---|
| C4-0R | The rail-message fixture that spec B's driver-parity test reads | — | — (it is B13's gate) | medium | M, L |
| C4-00 | `main` stops building the WSL product; a tag on `main` is a cloud-only release (owner Q-C1, Q-C13 = b); the 2.41.x client-contract fence; Dependabot for two branches | — | `A-BRANCH-CUT`, `A-WP-A8`, `OWNER-MERGE-CLOUD` | high | M, L, O |
| C4-01 | Native Python stack: hash locks, the interpreter pin (one base since OQ-C1), the proof workflow ON `main` (R13), server suite green on it | C4-00 | `B-S7`, `B-S8`, `B-STDUSER-HARNESS`, `PROOF-RUN` | high | W, L (+M for the shape tests) |
| C4-02 | Remove what the owner removed | C4-01 | — | high | M, L |
| C4-03 | Messages built from the IDL text at import | C4-02 | — | medium | M, L |
| C4-04 | The compatibility runtime and its differential proof | C4-03 | `B-S11`, `PROOF-RUN` | high | M (Docker), L, W |
| C4-05 | The robot tier boots: today's node on the runtime; how every process is spawned | C4-04 | `PROOF-RUN`, `Q19-GOLDENS` | high | M (a venv with LeRobot 0.5.1), L, W |
| C4-05b | The recorder and Daten smokes on the native stack (Linux leg) | C4-05 | `PROOF-RUN` | medium | M (a venv with LeRobot 0.5.1), L |
| C4-05c | The Daten sidecar under the robot tier (new, F-1) | C4-05 | `PROOF-RUN` | high | M, L, W |
| C4-06 | The rosbridge subset (contract: rosbridge 2.4.2; no call time limit, R14) and the MJPEG source | C4-05 | `PROOF-RUN` | high | M (Docker), L, W |
| C4-07 | The station front: zones, sessions, the reported port, static files, proxies; the engine's network trust (the Windows certificate store and the school's proxy, built as P17 right after it: E2E-09) | C4-05c, C4-06 | `B-S12`, `PROOF-RUN` | high | M, L, W |
| C4-08a | The station's `/api/system`, kit and user state, policy, ownership of every child; one calibration folder per Windows account (R17) | C4-07 | `PROOF-RUN`, `SCHOOL-PC` (the two-account ACL probe) | high | M, L, W, S |
| C4-08b | React: station mode (RC-1 … RC-6) | C4-08a | — | high | M |
| C4-09 | The arm bridge (heartbeat, rail, stamps, thread budget, the boot energise; a kit without a leader; a lost link ends a cloud run; the station's short-lived client) | C4-0R, C4-05, C4-08a | `B-ARMLINK-API`, `B-SOFTBOARD`, `OWNER-SIGNOFF-BOOT`, `RIG-V1-HAT`, `B-S13` | high | M (fake + soft board), R, O |
| C4-10 | The capture process (whole app session, its own OpenCV) and its ingest | C4-08a | `B-S16`, `PROOF-RUN`, `O5`, `SCHOOL-PC` | high | M (fakes), W, S |
| C4-10b | Capture fidelity on OpenCV: cameras by device link, a 3 s reopen, the camera's own JPEG with a frame check, read split from derivation, the ingest fixes, „zu dunkel", the quality parameter (revision 10, N1) | C4-10 | `PROOF-RUN`, `SCHOOL-PC`, `O5` | high | M (fakes), W, S |
| C4-10c | **Conditional** (owner Q7, 2026-12-15): built only if a camera row of session B or the pilot fails under OpenCV-MSMF. The raw Media Foundation reader behind the same interface; constant frame rate and 50 Hz; OpenCV the default until the camera spikes pass (revision 10, OD-CAM-3/4) | C4-10b | `PROOF-RUN`, `SCHOOL-PC` | high | M (fakes), W, S |
| C4-11 | The tower kit is whole: inventory gate; the newest admitted arm check or camera-only record of any account chosen at start (R17; OQ-C4: a skip acts kit-wide) | C4-09, C4-10, C4-10b | `RIG-V1-HAT` | high | M, R |
| C4-12 | The host (its channel, its failure modes, the host lock); the Phase 4 end-to-end run | C4-08b, C4-11 | `PROOF-RUN`, `SCHOOL-PC`, `RIG-V1-HAT` | high | W, M (logic + Playwright), S, R |
| C4-12c | The window in a process of its own: a crash in the glue costs the window, not the lesson (2026-12-25) | C4-12, C5-04 | `PROOF-RUN`, `SCHOOL-PC` | high | W, M |
| C4-13 | Phase 4 documentation | C4-12 | — | low | M |
| C5-00 | The native recorder on LeRobot 0.6.1 (CRF 21 `tune=psnr` `veryfast`); a resume keeps its dataset's profile; the cross-version fence; Rule §5 as amended, with its convergence trigger (revision 10, N3/N6; E2E-21) | C4-05b | `B-S7-061`, `OWNER-CI-EDIT`, `PROOF-RUN` | high | M, L, W |
| C5-01 | The V1 records: flags, wrist camera, recorded action, source-stamped arm data; the timing column and the per-episode checkpoint (revision 10) | C4-11, C5-00 | `F1-MAIN`, `B-BENCH-TELEOPLAG`, `B-S11-XPROC`, `B-S11`, `O4`, `O5-geometry`, `B-S13` | high | M (sim), R |
| C5-02 | Teleop is a state: `home → sync → teleop`, gates, link loss, a kit without a leader (R6), the leader's limp check shown, the read-only „Leader prüfen“ (O4 Q3, E2E-20); RC-13, RC-15 | C5-01 | `B-BENCH-LINKLOSS`, `OWNER-SIGNOFF-TELEOP-GATES`, `RIG-V1-HAT` | high | M (sim), R, O |
| C5-03 | The collision stop's engine half (and its refused recovery glide); a trip outside TELEOP is an arm fault (revision 10, N7) | C5-02 | `B-BENCH-COLLISION`, `O10` (decided), `OWNER-SIGNOFF-COLLISION` | high | M (sim), R, O |
| C5-04 | The orderly end: rest pose (below the contract block, outside the hash: R9, OQ-C6), then torque off; the end with a dead robot tier (R7) | C5-02 | `O7/RG-H1`, `OWNER-SIGNOFF-REST-POSE`, `RIG-V1-HAT` | high | M (planner proof), R, O |
| C5-05 | Daten and the recorder on Windows: portability layer, generation directories | C4-11 | `B-S10`, `B-S9`, `PROOF-RUN`, `SCHOOL-PC` | high | M (POSIX unchanged), W, S |
| C5-06 | The Hugging Face token lives in memory | C5-05 | — | high | M, W |
| C5-07 | A model from another robot is refused; the V1's cloud tick sends the next row (revision 6) | C5-01 | `OWNER-MERGE-CLOUD` | high | M, L |
| C5-08 | Recorder and Daten smokes on Windows as a standard user | C4-05b, C5-05, C5-06 | `B-STDUSER-HARNESS`, `PROOF-RUN` | medium | W |
| C5-09 | V1 pictures (RC-9) | C5-01 | `O4`, `OWNER-RENDER-TOOL` | low | M |
| C5-10 | Phase 5 documentation and the trial protocol (the bar is the owner's judgement) | C5-08 | — | low | M |
| C6-01 | Roboter Studio and the manual modes on the arm bridge | C5-02 | `B-ARMLINK-API`, `RIG-V1-HAT` | high | M (sim), R |
| C6-01b | One rail message per move and `stop('path')` on „Stopp" (revision 10, N4) | C6-01 | `B-ARMLINK-API`, `RIG-V1-HAT` | high | M (sim), R |
| C6-02 | The code RPC over named pipes on Windows (the container's pipe namespace) | C6-01 | `B-S4`, `PROOF-RUN` | high | M (POSIX), W |
| C6-03 | The Windows sandbox: broker, AppContainer, Job, JDK; its self-test and the per-PC fallback | C6-02 | `B-S1`, `B-S2`, `B-S3`, `B-S5`, `B-SJ`, `O11`, `OWNER-SIGNOFF-SANDBOX`, `PROOF-RUN`, `SCHOOL-PC` | high | W, S, O |
| C6-04 | Rule §2's four conditions re-proven; code smoke on Windows | C6-03 | `B-STDUSER-HARNESS`, `OWNER-SIGNOFF-SANDBOX`, `PROOF-RUN` | high | W, O |
| C6-05 | Phase 6 documentation | C6-04 | — | low | M |
| C7-01 | Packaging: one build, versioned directories, two installers, the VC++ runtime, signing hook and the pilot's preconditions (R10), parity gate, the embedded pilot firmware | C4-12, C4-12c, C4-13, C5-03, C5-04, C5-07, C5-08, C6-04, C6-01b | `OWNER-INNO-LICENCE`, `B-PROTOCOL-FREEZE`, `B-S7`, `B-S8`, `B-SJ`, `B-FIRMWARE-ARTIFACT`, `OWNER-FW-CI`, `OWNER-CI-EDIT`, `SCHOOL-PC` | high | W, S, O |
| C7-02 | Update channel (a manifest signed whole, two keys, R11), N / N−1, firmware updates and their screen (RC-14); the `stable` / `pilot` rings: a channel per PC (E2E-04) | C7-01 | `OWNER-MERGE-CLOUD`, `OWNER-CI-EDIT`, `OWNER-UPDATE-KEY`, `B-FIRMWARE-UPDATE`, `B-FIRMWARE-ARTIFACT`, `OWNER-FW-CI`, `SCHOOL-PC` | high | M (cloud, logic), W, S, O |
| C7-03 | **Conditional** (owner Q7, 2026-12-15): after the pilot, only if a school asks for iPad screens. iPad as the station's screen: the lan zone (pairing; the PC keeps the upkeep, R12) | C7-01 | `IPAD`, `SCHOOL-LAN`, `OWNER-POLICY` | high | M (logic), I, O |
| C7-04 | **Conditional** (owner Q7, 2026-12-15): after the pilot, only if a school asks for iPad screens. The cloud-host build (RC-12) | C4-08b | `OWNER-CI-EDIT`, `OWNER-RAILWAY-SERVICE`, `IPAD` | medium | M, I, O |
| C7-05 | The old product is still on this PC: the upload-first notice (no data import) | C7-01 | `SCHOOL-PC` | high | M, S |
| C7-06 | Remove the WSL stack from `main` (whole-file moves; spec B's path readers carried) | C5-10, C7-02, C7-05 | `TRIAL-PASSED`, `OWNER-GO-REMOVAL` (with Q-C12), `A-RELEASE-241-GREEN`, `OWNER-CI-EDIT` | high | M, L, W, O |
| C7-07 | Remove the OMX from the engine and the student build | C7-06 | `TRIAL-PASSED`, `OWNER-GO-REMOVAL` | high | M, L |
| C7-08 | Engine step 2a: honest imports | C7-07 | — | high | M, L, W |
| C7-09 | Engine step 2b: the lane table | C7-08 | — | high | M, L, W |
| C7-10 | Engine step 2c: the node file by function | C7-09 | — | high | M, L |
| C7-11 | Documentation: CLAUDE.md rewritten | C7-10 | — | medium | M |

Lenses: every `high` package gets `correctness, delivery, regression`; `medium` the lenses its
appendix entry names; `low` gets `combined`.

**The first native release is built from everything it needs (F-4).** The build workflow follows
`dependsOn`, the phase gates are prose — so the index itself must make C7-01 (the first installer)
depend on the window host (C4-12, and through it C4-08b), the collision recovery (C5-03) and the
orderly end (C5-04), and on the package that creates the per-PC sheet it writes into (C4-13). The
rule, checked at SPEC time by a script over this table and the two work-package appendices
(`scratch/fold-C/probes/p02_index_closure.py`; §11 P46) and held since 2026-12-15 by
`robotis_ai_setup/tests/test_spec_c_index.py` (all four parts, 2026-12-20): every package
is an ancestor of C7-01, or is
on the list below; no `dependsOn` names an unknown id; there is no cycle; each appendix states the
same `dependsOn` as the index.

**Not ancestors of C7-01, by rule:** C4-10c (conditional, owner Q7, 2026-12-15: a camera row of session B or the pilot fails under OpenCV-MSMF; `robotis_ai_setup/tests/test_spec_c_index.py` holds the index's closure and these cuts); C5-10 and C6-05 (phase documentation; C5-10 is a
dependency of C7-06 instead, because it holds the trial protocol); C5-09 (the V1 pictures: a named
release condition in `docs/deploy/NATIVE-RELEASE.md`, gated on the owner's render tool); C7-02, C7-03,
C7-04, C7-05, C7-06, C7-07, C7-08, C7-09, C7-10 and C7-11 (they build on the first installer or come
after it).


**Phase exit gates (PLAN §6), mapped.** Phase 4: C4-12's Playwright run (CI half) + the same sequence
on the rig (`RIG-V1-HAT`), with a kit that has no leader (every V1 today, owner R6). Phase 5: C5-08 (smokes) + `TRIAL-PASSED` (the owner's judgement, no OMX
number). Phase 6: C6-04 + `OWNER-SIGNOFF-SANDBOX`. Phase 7: C7-01's install as a standard user on a
clean Windows 11 (`SCHOOL-PC`); C7-03's checklist (`IPAD`) only if C7-03 is built (conditional, owner Q7, 2026-12-15).

**The removal order (hard requirement).** C7-06 and C7-07 run only after `TRIAL-PASSED` and
`OWNER-GO-REMOVAL`, after the upload-first notice and the switch guide have shipped (C7-05), the
update channel exists (C7-02) and the iPad screen mode is in (C7-03, which the owner put into the
first release), and after `release/2.41` is proven able to build and release without `main`
(`A-RELEASE-241-GREEN`). Today's fleet is kept working by fences that exist BEFORE anything is
deleted — and, since revision 4, before the cloud changes at all: spec A's WP-A8 (the branch has its
own CI and release path), C4-00 (a tag on `main` builds no client at all; the client jobs open only
for `client_build == 'true'`), **`test_legacy_client_contract.py`, which lands with C4-00** and is
recorded from the `v2.41.9` tag (Q1-E) (request AND response shapes of the cloud routes a 2.41.x client
uses, one Cloud-Inferenz exchange, the 2.41.x page's Supabase columns — F-9), and C7-02's test that
the old `/version` keys are byte-identical. The released `2.41.x` images are never cleaned from the
registries while `release/2.41` lives (C7-06). Nothing of the old
product on a school PC is read, copied or deleted by the native app (C7-05, C7-01).

## 5. What this round does not do (and the trigger that brings it in)

| Not done | Trigger |
|---|---|
| A typed engine API instead of the rosbridge subset | owner decision after C7-10 (PLAN §2.5 "a typed interface later") |
| Removing `/huggingface/control` entirely (only its `download` mode goes) | `test_wire_inventory.py` shows no caller after C4-02 → step 2 |
| ~~A faster on-screen stop (`stop('path')` on „Stopp")~~ | built in C6-01b (revision 10, owner N4: one rail message per move and a path stop) |
| Catching callback exceptions instead of exit → respawn | owner decision; it changes crash behaviour (Appendix 1 A3) |
| Changing the tower guard's arm model, `V1_LINK_BOXES`, any `TOWER_*` constant for the wrist camera | O5 delivers a camera that leaves box 5 → ask-first |
| Touch fixes for the iPad (O2) | the checklist of C7-03 → the owner picks |
| The iPad remote app, Bluetooth | PLAN tracks beside the phases; O1 |
| A V1 engine on the Orange Pi; any Pi change | never (PLAN §2.3: frozen) |
| MSI packaging | a pilot school's IT requires it (Q-C2, decided by the conductor: Inno Setup for both channels) |
| ANY import from the WSL product: datasets, the arm check, settings (`wsl --export`, `tar` over `wsl.exe`, reading `\\wsl$`) | never by this plan (owner Q-C3: no copy, upload first); the owner reverses it |
| An installer page that shows the upload-first notice | pilot feedback says the System page and the guide are not seen |
| Carrying `EDUBOTICS_REQUIRE_ACTIVATION=0` into the native app | never (owner Q-C6) |
| The GPL licence review (x264 inside PyAV, the JDK) | before any NON-pilot distribution (owner Q-C10): an open release condition in `docs/KNOWN-ISSUES.md` and `docs/deploy/NATIVE-RELEASE.md`, not a package |
| A measured OMX train-and-run baseline | never (owner, spec B's Q-B4: skipped); the trial's bar is his judgement |
| The executor stamp in a V1 dataset (motion parameters only, never the firmware build; a resume across stamps refused like D3/D58; a TENTH Daten merge check — 2.41.6's `record_rule` is the ninth, so MD9's „ninth" is a count that moved, not a change of the decision; plus `firmware_info().features` bit 0 and the effective `tracker_scale_pct`, spec B's seam S3) — revision 6, owner MD9 | a V1 dataset can exist (a leader ships, O4/R6): then C5-01 carries it (Appendix 5) |
| A teachers' limit control (`config_tighten('tracker_scale_pct', 20–100)`, spec B revision 7, its owner question O-V5) — revision 7 | `BP_TRACKER` is switched on (MD6) — O-V5 was answered on 2026-12-06 (as specified: one value for all joints, effective only with the tracker on, from the next mode entry); then the System page shows it ONLY while `firmware_info().features` bit 0 is set (with the bit clear the board accepts the key and it has no effect) |
| A camera stream that recovers from a HUNG `cap.read()` (today's workers already reopen after 10 failed reads, C4-10; revision 10: C4-10b adds a 3 s silence reopen by device link and C4-10c the Media Foundation reader's own timeout — a read that never returns stays the station's restart) and a camera transport other than an HTTP/1.1 MJPEG stream (one WebSocket of frames; revision 8) | IDEA-C3's investigation (§15) |
| ~~The two-point rail message on the OMX~~ | **decided 2026-12-11 (owner F9, a Rule §2 sign-off without a measurement gate):** the OMX sends the same two points as the V1 (C5-07; the fleet in 2.41.10); reviewer D's OD-D1 is closed and question 17's H-D1 only checks the result |
| **Revision 10 — the review's measure-first items** (owner 2026-12-11: measure, then decide) | each its own trigger: **OD-B2** (keep a slot backlog instead of giving slots up after 0.25 s; C5-01 acceptance (4) keeps the give-up) — the `capture take` lines of one real lesson per platform (reviewer B's H3) show stalls of 0.5 s or more more than rarely; **OD-B5** (Daten edits that keep untouched files byte-identical) — one Daten delete on a test repository re-uploads more than 50 % of the dataset's bytes (H4); **OD-D3** (adopt a pre-hold chunk) — question 17's H-D2 shows a p90 round trip above 500 ms; **OD-D4** (local CPU inference „Auf diesem PC" for ACT) — a school PC runs a chunk fast enough in H-D4 (174–260 ms on an M5), then a product decision; **OD-D6** (a hedged request) — H-D2 shows stalls longer than 2 s; **C D1** (GPUs ranked by cost per step) — after the ten production training logs are read (reviewer C's check 1; how they are read is the owner's open Q6); **C D3 / D4** (photometric augmentation; bf16) — their paid A/Bs (about $1–5) |
| The served, tighten-only `ready.limits.upload_jpeg_max_bytes` and the bytes sent in the bye stats (OD-CAM-2's server half) — revision 10 | a school's uplink needs a tighter cap than C5-07's 96 000 bytes; it is a protocol key and a Modal deploy (ask-first) |
| SETPOINT (Cloud-Inferenz) in the collision scope — revision 10 | the owner asks after PROGRAM has run without a false trip (O10's second half) |
| The WSL product's Daten tab (LeRobot 0.5.1) opening a V1 dataset the native recorder wrote with 0.6.1 — revision 10 (reviewer C's §8 item 7: untested) | a student opens a V1 dataset in a 2.41.x Daten tab; then a 2.41.x Daten smoke on C5-00's fixture decides |
| A fixed delay of inference targets to close the train = run gap | X3 shows a gap that matters, with real numbers (owner MD11: no fixed delay closes it) |
| A cloud-only release AFTER C7-01 (a `main` tag that skips the native build) | the owner asks for it; C7-01 removes the `cloud-only` value on purpose so one mode exists at a time |
| Skipping the release-channel check for a cloud-only tag (it uploads nothing, the check still runs) | the check blocks a cloud release that had nothing to do with the channel |
| Making `docker-publish.yml` and `release-installer.yml` refuse a hand dispatch on `main` | someone dispatches one on `main`; until then the runbook forbids it |
| Deleting the ROS node class inside the moved V1 driver file, or extracting its decisions into a new module | spec B freezes its vectors as checked-in data and drops its AST readers of that file |
| A reserved executor worker or a priority for the heartbeat | never as long as spec B's rule holds that a starved heartbeat must stop the arm |
| Windows code signing beyond the hook | the legal entity exists (PLAN §2.2) |
| A persisted erasure queue, the student export button, other open cloud work | unrelated; `docs/KNOWN-ISSUES.md` |
| Removing the OMX entries from the fixture contract block | never without re-checking every kit (it changes `contract_hash()`) |
| A C# window in place of our own (the window is Win32 with WebView2 through COM since 2026-12-25, `docs/decisions/D-20261225-window-through-com.md`; pywebview was never built in) | a second crash inside `native/host/edubotics_host/webview2_com.py` is seen in the field (`host.log`), OR the window needs something `ctypes` cannot do. The nine calls in `host.py`'s docstring are all the rest of the host knows of its window |
| Setting the session cookie through WebView2's cookie manager instead of the one-time key in a URL | the one-time key is seen in a place it must not be; then `/__session` becomes the fallback |
| A separate desktop for student programs (a window a program creates is visible today) | the owner asks for it after reading the sandbox sign-off's residual (C6-04) |
| A per-tab secret on top of the lan session's client-address rule | a school network puts iPads and the PC behind one address (NAT), where the address proves nothing |
| TLS on the lan zone | owner reverses Q23 |
| Smaller updates (a runtime pack keyed by the lock's hash + an app pack per release) | after the pilot; the versioned directories of C7-01 are the layout it needs |
| Running the differential suite on a schedule against the reference image | the owner approves a scheduled trigger (R13 pre-approves pull requests, pushes and dispatch only) |
| Torque-off or any other action by the app on an arm it finds torqued at APP START | never without a student's „Stoppen" (the board's own 5-minute rule covers the abandoned arm, owner R5) |
| A reproduced 5.0 s call cut-off in the rosbridge subset | never by this plan (owner R14); the owner reverses it |
| Reading the board's last 10 s of state (`ArmLinkClient.read_state_ring()`, optional in spec B's revision 4; it holds ONLY the last 10 s, so it can explain a stop during a short absence such as a robot-tier restart, never the 5-minute torque-off, which is known from its latch) | the first support case where the arm stopped across a robot-tier restart and the latch in STATE does not explain it; then `/status.arm` gains the ring, read-only |
| A new job, a wider path filter or shards in the proof workflow | a leg comes within 15 minutes of its timeout, or the owner wants the Windows leg for interface-only or script-only changes; either is an `OWNER-CI-EDIT` |
| A junction per dataset instead of generation directories behind a pointer file (C5-05's third shape: no entry-point change) | spike S10 shows a junction can be re-pointed while files of its old target are open AND the pointer design proves too wide in C5-05's generation-mode run |
| numpy / Python moves for the WSL images | `release/2.41` only |

## 6. Invariants and their fences

The full disposition is Appendix 3. The ones a coder is most likely to break, with the fence:

| Invariant | Fence |
|---|---|
| The node file is not edited in step 1 (path, method names, text) except where a package names the exact lines | `native/tests/test_node_file_is_where_tests_expect.py` (C4-04); `git diff --stat` in C4-05's acceptance |
| The shim never reaches a ROS image and is on `sys.path` only through `bootstrap.install()` | `native/tests/test_compat_isolated.py` |
| No rosbridge client can publish, advertise or serve | `test_rosbridge_subset.py` (Appendix 1 A5 row 10, CONFIRMED hole in real rosbridge) |
| The subset differs from rosbridge 2.4.2 only where `INTENTIONAL.py` says so; a slow call never delays another (owner R14: no call time limit) | the 23 transcript rows; `::test_a_ninth_slow_call_does_not_delay_a_stop` |
| A camera view built by `utils/mjpegStream.js::videoStreamUrl` asks for the bare topic and gets `<topic>/compressed` (revision 8) | `test_mjpeg_source.py::test_react_stream_url` |
| No listener of the app binds anything but `127.0.0.1` unless `LanMode = 1`; every listener is our own exclusive socket; `SO_REUSEADDR` is never set on Windows | `test_exclusive_listener.py` (+ its AST fence), `test_sidecar_lifecycle.py`, `SRV/test/test_daten_http_server_native.py` |
| The host navigates only to the port the station reported; a taken port is never left silently | `test_host_session.py::test_the_host_navigates_only_to_the_reported_port`, `test_stable_port.py` |
| Every child process is started by `spawn_child` (no console window, defined handles, secrets on stdin); every process ends when its parent is gone | `test_spawn_child.py` (+ its AST fence), `test_host_supervisor.py::test_killing_the_host_leaves_no_process_and_frees_the_port` |
| The Daten sidecar has an owner: started, respawned and stopped by the robot tier, loopback only, behind the internal header | `test_sidecar_lifecycle.py` |
| The capture process and the engine each have exactly one OpenCV; the capture site's has Media Foundation | `test_capture_sites.py` |
| A camera is never open in two workers: previews stop before the probe and before the bridge | `test_capture_handover.py` |
| A V1 without a leader starts, activates to HOME and runs programs; only recording and „Leader an" are refused (owner R6) | `test_system_api_contract.py::test_hardware_ready_needs_no_leader`, `test_teleop_gates.py::test_a_kit_without_a_leader_activates_to_home_and_runs_a_program` |
| A dead or hung robot tier never leaves the arm energised behind a closed app without the question (owner R7) | `test_stop_flow.py::test_a_dead_tier_still_ends_with_torque_off_or_the_question` |
| The kit's state is the PC's, a user's data is the account's; the WebView profile never leaves the account (owner R8) | `test_kit_state.py`, `test_policy.py` |
| A stored arm check whose parameters lie outside the arm check's own bounds never reaches the node | `test_kit_admit.py` |
| No Windows account can create, change, rename or delete anything in another account's calibration folder; a folder is used only when its owner is the SID in its name and its ACL lets nobody else write (owner R17) | `test_kit_calib_folders.py` (every platform, through the security seam); `test_kit_acl_two_accounts.py` (the Windows leg: two real local accounts against the installer's ACL); C7-01 acceptance 15 (the installed kit root); `SCHOOL-PC` |
| The kit uses the newest original of any account, of either kind — an arm check or a skip's camera-only record (OQ-C4, revision 7, owner answers 2026-12-06: a skip acts kit-wide) — when it is admitted, else none (D-20261224-the-newest-calibration-or-none); a copy of either kind is never a candidate; a camera-only winner leaves no arm check standing; the author named is the original's owner as the file system records it | `test_kit_admit.py`; `test_station_lifecycle.py::test_a_second_account_sees_the_kit_s_arm_check` |
| The kit root's two ACLs have ONE source (`edubotics_proc/kit_calib.py`); the installer applies them and holds no copy | C7-01 acceptance 15, `test_packaging_shape.py` |
| `/task/status` is never latched | transcript case `task_status_is_not_replayed` |
| The default group's mutual exclusion (R1–R3) | differential r01–r03 + `test_lane_snapshot.py` |
| Nothing moves before `/edubotics/activate`; a refused glide leaves torque on | `test_activation_bridge.py`, `test_arm_bridge_home.py` |
| Teleop on refuses exactly the PLAN §2.4 set, and only that set | `test_teleop_gates.py` |
| The recorded action is the mapped leader reading before any clamp | `test_recorded_action_is_the_leader_reading.py` |
| A stop finalizes a running recording inside the budget chain | `native/tests/test_stop_budget.py`, the smoke's shutdown twins |
| Every tower-kit piece is live | `test_tower_kit_inventory.py` (Appendix 2) |
| The local zone is unreachable for another Windows account; the zones never accept each other's cookie | `test_front_local_zone.py`, `test_front_lan_zone.py`, gate `B-S12` |
| The token is in no file, and no hub call is silently anonymous | `test_hf_token_memory.py`, `test_hub_calls_carry_a_token.py`, the Daten smoke's private-dataset scenario |
| A dataset swap on Windows renames no directory | the Daten smoke with a foreign reader (C5-05), `test_platform_compat.py` |
| The rest pose stands BELOW the contract block, outside `CONTRACT_NAMES`: neither the block's sha256 nor `contract_hash()` moves (owner R9, placement OQ-C6; revision 7, owner answers 2026-12-06) | the existing `test_scene_fixture.py` UNEDITED (`CONTRACT_BLOCK_SHA256`, `::test_contract_hash_is_stable_and_pinned` with `0087eb45…`; P66); `test_rest_pose_route.py::test_the_rest_pose_is_outside_the_contract` |
| A model whose robot is unknown is refused on the V1 | `test_cloud_inference_node.py::test_an_unknown_model_is_refused_on_the_v1`, `test_inference_dataset_robot.py` |
| Text programs run in the full sandbox or not at all | C6-03's self-test rows; `test_selftest.py` |
| An update is acted on only from signed bytes, under one of two embedded keys, and not after its expiry | `test_update_manifest.py` |
| Maintenance and both updates are refused on a lan session; a lan session needs pairing and its own client address (owner R12) | `test_front_lan_zone.py`, `test_pairing.py` |
| One interpreter base for signed and unsigned builds: python-build-standalone at the 3.13 security level `python.pin` names, ≥ 3.13.18 (owner R10 as amended by OQ-C1; revision 7, owner answers 2026-12-06) | `test_stack_lock.py::test_python_pin_names_one_current_base`, `test_packaging_shape.py` |
| Every PE of the stage finds its DLLs inside the stage or in Windows | `test_stage_imports.py` |
| The four conditions of the second execution path | C6-04 |
| `edubotics_devboard`, `native/bench`, `native/spikes` never ship | `test_no_devboard_import.py`, `app_source_parity.py` |
| The installed app is the repo | `app_source_parity.py` |
| The cloud keeps serving 2.41.x clients — fenced from the commit that makes the two products diverge | `test_legacy_client_contract.py` (C4-00, recorded from `v2.41.9`), `test_legacy_version_keys.py`, `test_version_native_keys.py` |
| Every package the first installer needs is an ancestor of C7-01 | a spec-time check, not a repository test: `scratch/fold-C/probes/p02_index_closure.py` over this spec (§4.2, P46) |
| The proof workflow has exactly three jobs, R13's path condition and no later edit | `RAS/tests/test_native_proof_workflow.py` (C4-01): job list, step names, path condition, timeouts |
| On Windows a dataset's directory is resolved at the named entry points only, and its sibling files keep the logical name | C5-05: the generation-mode run on LINUX (`SRV/test/test_dataset_generations.py`, both smokes with `--generations`) and the AST fence |
| The stop budgets are four named constants in order (30 < 40 < 120 < 130 s) | `native/tests/test_stop_budget.py` (C4-08a; extended by C5-04, run on Windows by C5-08) |
| The board gets a heartbeat only from an executor worker and only while the sensor loop's stamp is younger than 0.25 s (SPEC-B §8.5) | `test_arm_bridge_heartbeat.py` |
| The heartbeat group is never starved by legitimate load, and IS starved when every worker is stuck | `thread_budget.py` + `test_heartbeat_budget.py` (three tests) |
| Outside inference a rail message reaches the arm link unchanged; what the producers emit is what spec B's parity test reads (the fixture's floats are exact on Linux glibc only — revision 7, C4-0R) | `test_arm_bridge_rail.py`, `RAS/tests/test_native_rail_fixture.py` (C4-0R) |
| An engine stall never changes the spacing of arm samples in the recorder; a stamped leader sample is never moved; `ClockMap` and `SourceHistory` are not edited | `test_board_stamps_keep_spacing.py` (CONFIRMED red on today's path), the class-body hash in C5-01 |
| Cloud-Inferenz's holds latch nothing (SETPOINT has no stream watchdog) and need no mode switch | `test_arm_bridge_rail.py::test_a_fifteen_second_gap_latches_nothing` (soft board) |
| Revision 6: on `v1_studio` the cloud tick's rail message is `[row_e @ 0, row_{e+1} @ 1/fps]` (one point when no next row is queued), read through `Schedule.next_row()` only; revision 10 (owner F9): on EVERY profile, the OMX included; the bridge turns it into exactly one setpoint (a row or a rest frame) | `test_cloud_inference_node.py::test_the_v1_tick_sends_the_next_row`, `::test_the_omx_tick_sends_the_next_row_too` (revision 10, replacing `::test_the_omx_tick_is_unchanged`), `test_cloud_schedule.py::test_next_row_is_the_plan_the_next_tick_pops_or_blends` (revision 7: the next tick's row equals `next_row()` unless that tick adopts a chunk, which may blend it), an AST check that the tick reads no `queue`; `test_arm_bridge_rail.py::test_two_points_are_one_setpoint_with_its_slope` |
| A `setpoint_lost` latch, a lost arm link, or ANY other latch the board sets during a run (owner R18) ENDS a cloud run, once, in German, on the default group; nothing clears a latch but a student's new activation | `test_arm_bridge_rail.py::test_a_setpoint_lost_latch_ends_the_cloud_run_once_in_german`, `::test_any_latch_in_setpoint_ends_the_cloud_run_once` |
| The board's restart (`boot`, not displayed by spec B) reaches the student only as C's own sentence; a kit without a leader shows no fault row | `test_arm_bridge_events.py::test_boot_alone_shows_only_our_sentence`, C4-09 acceptance 10 and 15 |
| A tag on `main` releases the cloud and builds no client; the mode comes from a committed marker, never from a missing value; a cloud-only tag is `v3.0.N` and has no GitHub Release | `test_deploy_approval_gate.py` (cloud-only arrivals, four mutations, `test_a_cloud_only_release_cannot_run_w4_w5_w5b`, `ReleaseProductIsDecidedByTheMarker`), `test_main_cloud_only_release.py` (C4-00 … C7-01) |
| The native app shares no id, no directory and no data root with the WSL product, starts no `wsl.exe`, and copies nothing from it | `test_packaging_shape.py::test_the_native_installer_shares_no_id_and_no_path_with_the_wsl_product`, `test_no_wsl_invocation.py`, `test_policy.py` |
| No private key is in the repository, in CI or in a build; firmware and update manifests are signed by the owner by hand | `test_update_manifest.py` (scan), C7-01 acceptance 8, spec B's `test_native_keys.py` |
| Only the one embedded, owner-signed pilot image can be sent to a board | generated `firmware_allowlist.py`, C7-02 acceptance 5 |
| (Revision 10) A camera role is a Media Foundation device link, never an OpenCV index; a frame on the bus is a complete JPEG of the role's size | `test_mf_devices.py`, `test_capture_fidelity.py` (C4-10b) |
| (Revision 10) The native recorder may run a newer LeRobot than training only while the 0.5.1 trainer trains and the API accepts what it writes | `native/tests/fence/`, `app/tests/test_native_recorder_dataset.py`, `test_lerobot_pin_lockstep.py` (C5-00) |
| (Revision 10) On the V1 app a move is one rail message and „Stopp" reaches the board as `stop('path')`; a simulator run never reaches the link | `test_one_message_rail.py` (C6-01b) |
| (Revision 10) A collision outside TELEOP is an arm fault, never the CollisionModal | `test_board_collision_fsm.py`, `test_studio_on_bridge.py` (C5-03, C6-01) |

**Unfenced today, relied on here** (each gets its fence in the package named; Appendix 3 C4): the
non-latched `/task/status`; the node file's path as a test contract; `feetech_arm_node.py` importable
as a library; cross-process monotonic time; the default group's exclusion as a safety property;
`_sensor_alive_mono` as the heartbeat's input; a free executor worker; the nanosecond truncation of
`_trajectory_publisher`; and, found in revision 4, that `autocal/store.py::read` checks no parameter
of a stored arm check (C4-11's `admit_arm_check`).
**Still unfenced after this spec:** the Windows budget of the tower guard (no number exists; C4-01
only records it); real camera capture on Windows (GitHub runners have no camera; `SCHOOL-PC` / rig);
the lan zone's plain HTTP (accepted by the owner); a forged arm check an account writes into its
OWN calibration folder, inside the bounds — it is used, under that account's name (decided, owner
R17); a window a student program creates (a written residual of the sandbox sign-off); the servo dynamics the tower
guard does not model (Appendix 3 C4 item 13: X7 measures it, nothing fences it); the CPython-version dependence of the
default group's starvation race (Appendix 1 A4: the same scheduler code serves differently on 3.12 and 3.13);
revision 7.

## 7. Ask-first items (CLAUDE.md "When to ask the user") this work touches

Status after `SPEC-DECISIONS.md` (2026-11-25).

| Item | Where | Status |
|---|---|---|
| Editing CI/CD config | C4-00 | **Approved**: owner Q-C1 = yes (stop building the WSL product), Q-C13 = (b) (the cloud-only release mode) and **R15** (Dependabot across `main` and `release/2.41`), for exactly the edits C4-00 lists: the `push` trigger of `docker-publish.yml`; in `release.yml` one output line, one step, one appended `if:` line and one new job; the marker file; the Dependabot file's `target-branch` entries |
| | C4-01 | **Approved: owner R13** (it reverses Q-C8) for exactly this: the new workflow `.github/workflows/native-proof.yml` and ONE job in `ci.yml` that calls it — the Linux leg on every pull request, the Windows leg on pull requests that touch `native/**` or the server, with the timeouts and the expected cost C4-01 names. **The file is written once**: later packages add tests under `native/tests` and extend the staging script, never a job (the independent check of revision 4 found the earlier „later packages add jobs" wider than R13). What the two legs will contain by the end of Phase 6, with its estimated minutes, is listed in C4-01 so the owner sees the whole cost now. Any later edit of that file, and anything else in `ci.yml` or another workflow, is NOT covered (`OWNER-CI-EDIT`) |
| | C5-00 (revision 10) | **Approved in substance by the owner's N3 (2026-12-11):** „a CI fence: 0.5.1 trains a 0.6.1-written fixture"; the one step in `native-proof.yml` (a second, hash-locked LeRobot 0.5.1 environment running the fence and `test_chunk_engine_parity.py`) is shown with the package: `OWNER-CI-EDIT` |
| | C7-01, C7-02, C7-04, C7-06 | **Not approved yet**: gate `OWNER-CI-EDIT` on each, raised when the package is due (C7-06's Dependabot clean-up is inside R15). Revision 9: C7-01's ask also covers W6's 2.x guard step (`publish-gui-version.yml`, a production workflow): the check unchanged, its comment and message reworded, one test |
| `git push` | T-WIN runs | Pre-approved for `spike/*` branches only, by the build session; never by a coder or by me. A pull request's own run needs the branch pushed: that is the build pipeline's owner-gated CI round, as for every feature |
| Safety paths: the activation gate | C4-09 | In principle (P§2.4 "Boot", "Energise"), signed after the rig run. The `=0` rollback: **decided, owner Q-C6: not carried** |
| Safety paths: the activation sequence of a V1 WITHOUT a leader | C4-09, C5-02 | **Decided, owner R6 (2026-11-28)**: activation glides to HOME and stays there with teleop off; programs, jog, hand-guide and Cloud-Inferenz work; recording and „Leader an" are refused with a German sentence; `hardware_ready` needs no leader. Signed in two parts: the home-only activation with C4-09's rig run (`OWNER-SIGNOFF-BOOT` — every V1 today is such a kit), the refusals of recording and „Leader an" with C5-02's (`OWNER-SIGNOFF-TELEOP-GATES`) |
| Safety paths: torque-off by the STATION when the robot tier is dead or hung | C4-09, C5-04 | **Decided, owner R7 (2026-11-28)**: a short-lived arm-link client reads the fall direction, the page shows today's tower question, then torque off. Nothing else may make the station touch the torque; in particular not an arm it merely finds torqued at app start |
| Safety paths: what the board does on its own (the BOOT key stops and holds; torque off after 5 minutes without a heartbeat — revision 9: 300 s after the later of the last heartbeat and the last successful ENERGISE, owner R5 as reworded by D1 on 2026-12-08, a refusing servo asked again once a second; the latch after a restart with a held arm) | spec B's (R4, R5); C4-09 and C6-01 only show the state and clear a latch inside a student's activation | no decision of this spec; the user guide says that a V1 left alone goes limp after five minutes and may fall back toward the tower (the owner accepted it with R5) |
| Safety paths: collision gating, the two HOME families and the V1's HOME as recovery pose | C5-03, C6-01 | In principle (P§2.4, Q16), conditional on the collision bench and O10. Not blanket. **Revision 10: O10 decided (owner N7; scope M5 = (a), 2026-12-11)** — the stop covers every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7) (programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides) through the board's PROGRAM scope, switched on after X11 shows 0 false trips on all of them (180 legs); a trip outside TELEOP is an arm fault; SETPOINT stays off |
| Safety paths: when the arm stops on „Stopp" — one rail message per move and `stop('path')` (revision 10) | C6-01b | **Decided: owner N4 (2026-12-11)** — the arm stops sooner, along its path, instead of finishing the ≤ 1 s chunk; the Rule §2 note is named again when the package's pull request is asked for |
| Safety paths: the teleop handover bound tied to TELEOP's register, the leader-stillness wait and the retries (revision 10) | spec B's B14, C5-02 | **Decided: owner N2 (2026-12-11)** — a stricter refusal at `Acceleration` 254 and a wait, never a new motion; nothing changes while every register cell is 50 |
| Safety paths: the inference rail message on every profile, the OMX included — „Drive the arm during inference exactly as during recording." (revision 10) | C5-07 (and the fleet's 2.41.10) | **Decided: owner F9 (2026-12-11), a Rule §2 sign-off without a measurement gate**; question 17's H-D1 checks the result |
| Rule §5 — the native engine lock on a newer LeRobot than the training and inference sites (revision 10) | C5-00 | **Decided: owner N3 (2026-12-11), Rule §5 amended**; the CLAUDE.md sentence lands with C5-00's code; allowed only while the cross-version fence passes |
| Safety paths: the leader gates (HIGH-6, the manual block, the cloud refusal) re-keyed | C5-02 | Yes (P§2.4 "Teleop on blocks …", Q31), conditional on the link-loss bench |
| Safety paths: the fixture contract (the rest pose) and every constant the guards read | C5-04 | The rest pose joining the contract: yes (P§2.4 "Orderly end"). **Decided, owner R9, its placement amended by OQ-C6 (revision 7, owner answers 2026-12-06): it stands BELOW the contract block, like 2.41.4's `HANDHELD_BOARD`, and OUTSIDE `CONTRACT_NAMES`, so the block and its sha256, `contract_hash()`, every stored arm check and the printed kit sheets stay as they are.** Its VALUE: owner signs (`OWNER-SIGNOFF-REST-POSE`). No constant a guard reads is touched |
| Safety-adjacent: which stored arm check the node is given | C4-08a (the kit root, the account's folder, the ACL check), C4-11 (`admit_arm_check`), C7-01 (the installer's ACL) | **Decided: owner R8 and R17 (2026-11-29, answering OQ-1).** One calibration folder per Windows account inside the kit root, writable only by its creator; the kit uses the newest admitted arm check of any account and the System page names whose it is; no elevation at run time. The native code only ever withholds, retires or copies a stored calibration; it edits nothing under `workflow/`. Changing the two ACLs or the folder-trust rule later is ask-first. **Amended by OQ-C4 (revision 7, owner answers 2026-12-06): a skipped arm check acts KIT-WIDE** — the newest admitted record of either kind (an arm check or a skip's camera-only record) of any account wins; a camera-only winner is copied with its own marker and leaves no arm check standing, so the tower guard keeps the uncalibrated (larger) residual on every account (C4-11, Appendix 4 B6) |
| Safety paths: the tower guard's model for the wrist camera | not touched | **Not pre-approved**; gate `O5-geometry` |
| Safety paths: the second execution path's sandbox | C6-02 … C6-04 | In principle (P§2.4 "Student-code sandbox"), conditional on S1–S5; a failure goes to O11 |
| Safety paths: Cloud-Inferenz's hold / stall / end rules | C4-09 | The hold rule is unchanged (on an empty queue the node publishes nothing; the board holds its last goal, SPEC-B §8.10). **One NEW end rule, in two steps:** (1) a `setpoint_lost` latch or a lost arm link ends the run through `_end_inference` — decided by the conductor on spec B's open point and **confirmed by the owner on 2026-11-25** (`SPEC-DECISIONS.md` M18); (2) revision 4, from spec B's final rule that EVERY latch set in SETPOINT ends that mode on the board: the same end for `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault` and `stop_key`, each with its own sentence — **confirmed by the owner on 2026-11-29 (`SPEC-DECISIONS.md` R18)**: every latch the board sets during a cloud run (`setpoint_lost`, `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key`, `idle_torque_off`) ends it at once through the one `_end_inference` with the latch's German sentence; the student activates again. **Revision 8 (`VERIFY-BC-2026-12-07.md` finding 10; R18's reading, confirmed by the owner on 2026-12-07):** `restart_hold` joins the list — a board restart during the run (the `boot` event with a new `boot_id`, or the `restart_hold` latch) ends it the same way, with `ARM_BOARD_RESTARTED_DE`. The rig run is still part of C4-09's sign-off (`OWNER-SIGNOFF-BOOT`). **Revision 6 (owner MD1, 2026-12-02):** the board interpolates between consecutive rows — the rail message carries the next row, C4-09 maps it to one setpoint with its slope; decided, no Rule §2 change (it keeps Q10; Rule §2's Cloud-Inferenz sentence gains the interpolation, Appendix 3). `Acceleration` 254 and the tracker are spec B's, conditional on X1 and the owner's sign-off (MD5, MD6). **Revision 7 (spec B revision 7):** the arm link clamps every inference row like today's driver and sends a row whose slope the board would refuse as a rest frame — the board refuses only a corrupt frame; and (seam S2; spec B's O-V2 = OQ-C5, answered „yes" — revision 7, owner answers 2026-12-06) a MALFORMED inference rail message — more than two points, a first point not at 0, a non-increasing time step — ends the run through `_end_inference` with `CLOUD_BAD_ACTION_DE`, as Rule §2 already ends a malformed chunk |
| The manual-mode arbiter / lock order, the motion-lock policy | not changed | C5-02's glide takes the EXISTING transient manual claim; no new lock, no new order |
| Renaming files other layers reference; env var names | C4-08a (`robot_env.py`), C5-05 (`EDUBOTICS_DATA_ROOT`), C7-06 (whole-file moves, and one file of spec B's — `native/protocol/reference_paths.py` — as SPEC-B §8.8 asks) | Implied by P§1 (no compose); each move is listed in its package |
| Production secrets | C7-02 (the update manifest's Ed25519 keys) | **Decided, owner Q-C4 and R11**: he creates and holds TWO pairs offline (a main and a backup key, on different media) and signs by hand; both public keys are embedded; no CI secret; no agent creates, receives or holds a private key. `OWNER-UPDATE-KEY` is his action. The firmware keys are spec B's (Q-B3, same custody, `native/KEYS.md`) |
| Unsigned pilot builds | C7-01 | **Decided, owner R10, amended by OQ-C1 and OQ-C2 (revision 7, owner answers 2026-12-06)**: unsigned first, on PCs whose Smart App Control is OFF and whose AppLocker state was checked and recorded before the install; Smart App Control is read again at every start and an unsigned build starts only when the read does not prove it „on" or in evaluation (`SAC_BLOCKS_PILOT_DE`); the per-PC sheet says that switching it on stops EduBotics until a signed release exists. The interpreter is python-build-standalone ≥ 3.13.18 for signed and unsigned builds alike, moved with every 3.13 security release (C4-01); python.org's PSF-signed embeddable build (no 3.13 Windows release after 3.13.17) is no longer used. Bringing Microsoft's Artifact Signing forward is worth considering (owner, not decided) |
| Changing `GUI_RELEASE_REPO` / the update channel | C7-02 adds variables, changes none | The new workflow is production: owner starts it |
| The trainer image's production variable (`RUNPOD_TRAINER_IMAGE`) | no package sets it by hand; its one automated writer, `release.yml::trainer-image-var`, keeps running for every tag on `main` | **Decided, owner Q-C13 = (b)**: a cloud-only tag rebuilds the trainer, pins the variable and redeploys the API together (Rule §3's coupling); no freeze |
| Writing the policy key and a firewall rule | C7-03 (the per-machine installer, run by IT) | Yes in substance (P§2.3); **owner R12** fixes the rule's scope (program, port, Domain and Private profiles, local subnet; removed at uninstall), the pairing secret, and that maintenance, the app update and the firmware update are done at the PC only |
| A merge to `main` that deploys the cloud API | C4-00 (the drift guard), C5-07, C7-02 | **Owner action** each time (`OWNER-MERGE-CLOUD`, `docs/deploy/MERGE-CHECKLIST.md`); all three are additive, no migration |
| Railway: a new service | C7-04 | **Decided, owner Q-C9**: he creates it; `OWNER-RAILWAY-SERVICE` is his action, no workflow of this spec does it |
| `wsl --unregister`, volume deletion, anything inside the WSL product | never | C7-05 starts no `wsl.exe`, reads two registry keys and one file's existence, and copies nothing (owner Q-C3); C7-01 shares no path with it |
| Paid checks | none | The OMX train-and-run baseline is skipped (owner, spec B's Q-B4); the V1 trial's training is the owner's own run at the gate |
| Stopping a student's training; RunPod; Modal deploys; migrations | not touched | — |
| Reintroducing a software inference guard | none | — |

Blockers that still need the owner before their package: `OWNER-CI-EDIT` (C7-01, C7-02, C7-04,
C7-06), `OWNER-MERGE-CLOUD` (C4-00, C5-07, C7-02), the `OWNER-SIGNOFF-*` set (C4-09's includes the
cloud-run end rules and the home-only activation of a kit without a leader), `OWNER-POLICY` (C7-03), `OWNER-UPDATE-KEY`, `OWNER-INNO-LICENCE`,
`O5-geometry`, `OWNER-FW-CI` (spec B's, before any firmware can be embedded) and `OWNER-GO-REMOVAL`.
OQ-1 was answered on 2026-11-29 (R17, §12.3). Revision 7's seven owner questions (§12.3, OQ-C1 … OQ-C7) were
answered on 2026-12-06, each as recommended (revision 7, owner answers 2026-12-06); none is open.
None of the blockers stops C4-0R, or C4-00 … C4-08b once spec A's WP-A8 and the branch cut exist
(C4-00 needs the owner's merge for its one cloud edit).

## 8. What this machine cannot prove

Host: macOS arm64, Docker available, `python3` 3.13.13 (not 3.14.5 as the matrix says), conda env
`lerobot` (Python 3.12.13, numpy 2.2.6, OpenCV 4.13.0, **LeRobot 0.5.2 not 0.5.1, no `cryptography`,
no `pytest-xdist`, no `pupil_apriltags`**), no `pwsh`, no Windows, no robot, no iPad.

| Cannot be proven here | Packages whose real proof is elsewhere |
|---|---|
| Anything on Windows: pywebview / WebView2, AppContainer, Job Objects, named pipes with security descriptors, MSMF, `LockFileEx`, timer jitter, installers, the firewall rule | C4-01, C4-04 (timer leg), C4-07 (S12), C4-10, C4-12, C5-05, C5-08, C6-02, C6-03, C6-04, C7-01, C7-02, C7-03 → `PROOF-RUN`, `SCHOOL-PC` |
| That the kit root's two ACLs do on NTFS what Microsoft's documentation says (owner R17: a standard account can create its own calibration folder and cannot write into another's; the owner read back is the creator) | C4-08a's two-account probe on the Windows leg, C7-01 acceptance 15 on the installed kit root → `PROOF-RUN`; domain, Entra and roaming accounts → `SCHOOL-PC` |
| The server suite on CI's pinned stacks (1.26.4 leg; the native lock) | every package that edits the server package → CI |
| LeRobot-dependent tests at 0.5.1 | C4-05, C5-01, C5-08 → the native lock (a fresh venv on this host would do; I did not build one) |
| The real detector tests (`pupil_apriltags`) | C4-11 → CI (`EDUBOTICS_REQUIRE_PUPIL=1`) |
| The reference image (amd64, 7 GB) | C4-04 … C4-06 record against it in CI; here I used `ros:jazzy-ros-base` (arm64) |
| Anything on the arm: timing, teleop, collision, the rest pose, the arm check on the native app | C4-09, C4-11, C5-01 … C5-04, C6-01 → `RIG-V1-HAT` |
| Camera capture on real hardware | C4-10 → `SCHOOL-PC` / rig; revision 10: C4-10b and C4-10c through reviewer A's HC-1 … HC-10 (spec B's `S-CAM` rows) — whether Windows really shifts MSMF indices on unplug (HC-5), real cameras' formats (HC-1), the dim-room frame rate (HC-8), school-PC CPU |
| LeRobot 0.6.1 on Windows CPython 3.13 and a 0.6.1-written dataset from real cameras trained by 0.5.1 on a GPU (revision 10; reviewer C proved the latter only on CPU, 4 steps, synthetic frames) | C5-00 → `B-S7-061`; the trial (`TRIAL-PASSED`) |
| Any success-rate effect of CRF 21 or of the timing column (revision 10: nobody, LeRobot included, measured one) | C5-00, C5-01 → the owner's trial, question 17 |
| A locked-down school PC (AppLocker, frozen PCs, device policies) | C4-12, C6-03, C7-01, C7-05 → `SCHOOL-PC` |
| A PC that has the WSL product installed: the detector's registry keys and file, both products side by side, what `wsl.exe` does where WSL is absent | C7-05, C7-01 → `SCHOOL-PC` |
| A real board's behaviour on `mode('hold')` from SETPOINT, and a heartbeat under a slow laptop's load | C4-09 → spec B's soft board (CI), then `RIG-V1-HAT` and `SCHOOL-PC` |
| The pilot firmware image (owner-signed, after `OWNER-FW-CI`) | C7-01, C7-02 → it does not exist yet |
| iPad Safari | C7-03, C7-04 → `IPAD` |
| The cloud suite on CI's pins (here 7 failures on Python 3.13 without FastAPI) | C4-00, C5-07, C7-02 → CI |
| The Windows facts the review fold rests on and nobody ran: the socket bind matrix (exclusive, wildcard, another account), AppContainer's file and pipe access in a per-user install, loopback inside a container, what the job memory limit does to a JVM, Smart App Control and AppLocker against an unsigned stage, a directory rename under a real-time scanner, `os.kill(pid, 0)`, the timer resolution of a windowless process, session end and sleep | C4-06, C4-07, C5-05, C6-02, C6-03, C7-01, C4-12 → spec B's spikes as extended in §3.1, `PROOF-RUN`, `SCHOOL-PC` |
| The amd64 server image of 2.41.x (its rosbridge version is CONFIRMED only on 2.38.0 of the same base pin) | C4-04, C4-06 → C4-04's first step |
| LeRobot 0.5.1's own hub call sites; `huggingface_hub`'s behaviour with the guard variable | C5-06 → the Daten smoke's private-dataset scenario |
| The VC++ runtime on a PC without it; the capture site on an N edition | C7-01, C4-10 → `SCHOOL-PC` |
| The pairing flow and the client-address rule on a real school network (NAT, client isolation, a second VLAN) | C7-03 → `SCHOOL-LAN`, `IPAD` |

## 9. Rollback

| Phase | What a single variable, setting or revert does |
|---|---|
| 4–6 | Nothing built here ships to a school from `main` before C7-01; rollback is `git revert` of the package. C4-00's revert restores the `docker-publish` trigger and the full release from a `main` tag, and is meaningful only before C4-02 (afterwards `main`'s server package no longer matches the ROS images). A bad cloud-only release is rolled back as a cloud release is today (W2 / W3 with `allow_rollback`, the trainer variable reset to the previous digest with `--skip-deploys`); there is no client to roll back. The WSL product is untouched on `release/2.41`, which ships through spec A's WP-A8 |
| 5 | `wrist_camera = false` (the kit state; `POST /wrist-camera` at the PC) returns to one camera; `EDUBOTICS_ARM_TRIM=0` and `EDUBOTICS_HOME_FLOOR_TOL_M=0` keep working (they are in `robot_env.FORWARDED`). The cloud's two reserve keys, the two `training_params` keys and the two model-meta keys are additive: revert + W2 (rows written meanwhile keep their extra keys, which nothing else reads). The generation layout of Windows datasets is not rolled back by a revert: a dataset stored as `<name>.gen-<n>` stays readable only by a build that knows the pointer — which is why C5-05 lands before any pilot data exists |
| 6 | The sandbox has no off switch (a code run without it would break Rule §2 condition 4); the rollback is "no code runs" — the station does not start the broker, and the node refuses in German (`runner_down`), Blockly keeps working |
| 4–6, revision 10 | `CAPTURE_BACKEND=opencv` returns C4-10c's reader to OpenCV (the default until the spikes pass); C4-10b's behaviours are arguments of the capture process, so reverting its call site restores today's capture; C6-01b's one-message rail is ONE registration in `rail.py` — reverted, every move is today's chunks again (with F2); C5-00 is a `git revert` of the lock and the port's two packages — datasets it wrote stay readable by 0.5.1 (the fence proves it), and a resume after the revert appends with 0.5.1's CRF 30, which decodes (reviewer B's E2); the Rule §5 sentence and the capture process's q95 (`CAPTURE_JPEG_QUALITY` back to 80, the tower's `profile_id` back to today's) go with the revert |
| 7 | Per-user install: the previous version is still on disk (`app-<previous>\`): the launcher goes back to it by itself when a new version's self-test fails, and by hand through the pointer file or the previous installer. An advertised version: start `publish-native-version` with the previous version's signed manifest. `LanMode = 0` closes the lan zone; „Neuen iPad-Code erzeugen" throws every iPad out. `UpdateMode = managed` stops self-updates. A firmware is never rolled back by the app (owner Q25): spec B's roll-forward rule. **A lost or exposed MAIN update key** (owner R11): the next release is signed with the backup key and carries a new pair — no PC is touched by hand; only when BOTH keys are lost is a new build installed by hand once (`native/KEYS.md`) |
| 7 removal | `git revert` of C7-06 / C7-07 restores the trees; the WSL product never depended on `main` after C4-00 |

## 10. Code-truth corrections (documents vs. the code; the code wins)

1. **PLAN §3 item 6 / VERIFICATION §4.6** ("a page from a non-loopback host is a Pi, so the engine
   serves the Pi agent's contract") covers the iPad only. The PC's own window is a LOOPBACK page: the
   System tab is `piOnly` (`StudentApp.js`: `.filter((n) => piMode || !n.piOnly)`), and Pi mode cannot
   simply be switched on for it — `features/piAuth/piAuth.js::ensurePiSession` would demand a cloud
   ticket before any rosbridge connection (offline recording gone) and
   `utils/robotLocality.js::robotIsRemote` would flip. Hence RC-1's station mode. CONFIRMED by reading.
2. **PLAN §6 Phase 4 gate** ("the React build connects …") cannot be met by an unchanged build for the
   same reason; RC-1 … RC-6 are its precondition.
3. **research/01 §10** ("today's node … runs with import-level changes only") is not literally true:
   three module-top imports stop it — `communication/communicator.py` imports `rosbag_recorder.srv`,
   `data_processing/data_converter.py` imports `cv_bridge`, and `physical_ai_server.py` imports
   `InferenceManager` (torch and `lerobot.policies` at import). C4-02 and C4-05 remove them first.
   CONFIRMED (`grep`).
4. **research/01 §2.8** (prototype "latched `/task/status`"): both publishers are VOLATILE
   (`Communicator.init_publishers`; VERIFICATION §6 A4). CONFIRMED by reading.
5. **research/03 §3.1** ("`roboter_studio_control.py`: drop with the OMX"): `LeaderToggle.jsx`,
   `useRsBridgeStatus.js` and the preview leader gate use that JSON contract, and with a V1 leader it
   is the teleop switch. It is served same-origin (Appendix 4 B4).
6. **VERIFICATION §6 C2** is right and narrower than it reads: only
   `scene_provenance._write_into_meta` opens a directory unguarded; the same pattern in
   `workflow/autocal/store.py` and `hf_token_crypto.write_key_file` is already inside `except OSError`.
   CONFIRMED by reading; the Windows failure itself is PLAUSIBLE.
7. **VERIFICATION §6 C3** CONFIRMED by simulation (`fcntl` made unimportable): `hub_sync`,
   `daten.hub_reads`, `daten.library`, `daten.node_service` fail to import. A naive scan also flags
   `lerobot_dataset_wrapper` and `inference_manager` — a false positive (pyserial's POSIX backend).
8. **CLAUDE.md, v1_studio section** says the boot-home floor decision is
   `feetech_arm_node.boot_home_floor_decision` — correct; **research/01 §4.2 item 7** lists it under
   "stdlib geometry". All of `boot_home_floor_decision`, `boot_home_tower_decision`,
   `boot_home_resend_refusal`, `tower_glide_state`, `tower_fall`, `tower_state_payload`,
   `build_boot_home`, `boot_home_verify_decision` are module-level in `feetech_arm_node.py`, whose top
   imports rclpy; the engine imports that file as a library under the shim. CONFIRMED.
9. **CLAUDE.md, React section** ("rendered by the untracked `tools/frontend-harness/render-robot-pictures.sh`"):
   that directory does not exist in this checkout. C5-09 is gated on the owner providing it. CONFIRMED (`ls`).
10. **The test matrix handed to me** (2026-09-20): `python3` is 3.13.13 here, not 3.14.5; the `lerobot`
    env has no `pytest-xdist` (the server suite ran serially, 22 min 52 s), carries LeRobot 0.5.2 and
    no `cryptography`. CONFIRMED.
11. **CLAUDE.md "Common commands"** (gui suite "Ran 3390 … errors=5"): here `Ran 3218`, `errors=10`
    (nine `No module named 'yaml'`), `skipped=92` — environmental.
12. **`RUN/runner_limits.py`** imports `resource` at module top and `supervisor.py` imports it, so the
    supervisor's reusable parts cannot be imported on Windows as they are (research/03 §6 treats the
    supervisor as a design, not as importable code). CONFIRMED.
13. **research/03 §8.1** proposes that the capture process serves `/video/stream` so frames never
    transit the recorder's process. They transit it anyway (the recorder needs them); the robot tier
    serves MJPEG from the newest frame it already holds. Design choice, stated so nobody builds both.
14. **My own revision-1 claim** ("lifting `ClockMap.MAX_LAG_S` for the two board sources keeps a
    stalled engine's backlog spacing") was wrong beyond `WINDOW_S`: the deque is pruned by arrival
    time, as spec B's correction C12 says. CONFIRMED again here with the real `SourceHistory`: on
    today's path (arrival = engine receipt) a burst after stalls of 0.8, 1.5 and 3.0 s sits 0.005 ms
    apart; fed the sample's own time it stays 9.998–10.003 ms. C5-01 is rewritten on SPEC-B §8.7.
15. **My revision-1 premise for the heartbeat** (spec B's correction C13): the HF whoami wait is not
    on the default group — `/register_hf_user` and `/get_registered_hf_user` run on `_hf_cb_group`
    (Reentrant). The default group still blocks about 5.2 s inside `/workflow/start`. The
    thread-budget scenarios of C4-09 name the right groups.
16. **`%LOCALAPPDATA%\EduBotics` is not free.** The WSL GUI writes its `.env` and profile there
    (CONFIRMED, `gui/app/constants.py`), and spec A's D-A3 puts each account's WSL disk at
    `…\EduBotics\wsl\ext4.vhdx` from 2.41.3 on (Phase 0; revision 3 wrote 2.41.1, which became the arm-check fix alone). Revision 1 made that folder the native data root,
    with an uninstaller that may delete the data root. Fixed: `%LOCALAPPDATA%\EduBoticsStation`, an
    own `AppId` (the WSL product's is `{B7E3F2A1-8C4D-4E5F-9A6B-1D2E3F4A5B6C}`, its directory
    `{autopf}\EduBotics` — CONFIRMED), and a test (C7-01, Appendix 4 B6).
17. **CLAUDE.md, manual-mode arbiter** ("the Feetech arm must not get the hold"): true for the
    pre-energise use. `_hold_follower_at_measured_pose` has a second use — "after an aborted manual
    glide it stops the ≤ 1 s chunk still playing on either rail" (its docstring, CONFIRMED) — and that
    one-point message, with zero velocities at 0.05 s, reaches the V1 too. The rail fixture carries it.
18. **Nothing documents that `_trajectory_publisher` truncates `time_from_start`**
    (`int((t − int(t))·1e9)`). CONFIRMED by running it: 1/30 s becomes 33 333 333 ns, and the driver's
    own 0.02 s home grid has a smallest step of 19 999 999 ns. Spec B's parity with the driver depends
    on these exact values, hence a generated fixture and not a hand-written one.
19. **`RUNPOD_TRAINER_IMAGE` has exactly one automated writer**, `release.yml::trainer-image-var`
    (CONFIRMED by grep over `.github/workflows`). A `main` that refuses every tag, as revision 2's
    C4-00 did, would have left it without any path while maintenance mode skips W2a/W2b. Resolved by
    the owner (Q-C13 = b): a tag on `main` stays a release of the cloud half.
20. **The image smokes are the only place the recorder, Daten and code smokes run**
    (`docker-publish.yml::smoke-test`); they stop for `main` with C4-00. `record_fsm_smoke.py` needs
    rclpy only in its shutdown child and `daten_smoke.py` not at all (CONFIRMED by reading), so they
    come back early on the native stack (C4-05b).
21. **Revision 1's C7-06 gutted the moved driver file** ("the node class and the bus loops are
    deleted"). Spec B's tests read that file by AST as the reference of the firmware's guards
    (SPEC-B §8.8); C7-06 now moves it whole.
22. **My revision-2 workaround for SETPOINT** (leave it with `mode('hold')` after 0.5 s without an
    action, re-enter on the next) would itself have latched against the protocol as then written:
    nothing restarted the stream clock on re-entry (spec B's reference model, SPEC-B §8.10 / P34).
    Settled instead: SETPOINT has no stream watchdog. The idle switch is gone from C4-09.
23. **Every end of a cloud run is serialised with the cloud tick only because it runs in the node's
    default group** (`_end_inference` is called from the tick and from default-group services;
    CONFIRMED by reading its call sites). An end started from the arm bridge's own group would run
    beside the tick. Hence C4-09 ends a run through a one-shot timer created on the server node with
    no callback group — the pattern the collision one-shots use (R2).
24. **A cloud-only tag creates no GitHub Release**: only `release-installer.yml` (W5) and the Pi
    tarball job publish one, and W6's first proof is that the release exists with both assets
    (`test_publish_gui_version.py`, case „no such release" — CONFIRMED by reading). So W6 cannot
    advertise a cloud-only tag even if it is started for one.

Found by the two reviews and re-checked for revision 4, or found while folding (each CONFIRMED by a
probe of §11 unless it says otherwise):

25. **My Appendix 1 said the shipped images carry rosbridge 2.7.0 and that rosbridge has no server-side
    call timeout.** Both wrong for the product this app replaces: the amd64 server image carries
    `rosbridge_server 2.4.2` and `web_video_server 2.1.1` (the Pi image 2.7.0 / 3.1.0), and 2.4.2 cuts
    every call at `default_call_service_timeout = 5.0` with „Timeout exceeded while waiting for
    service response" while the handler runs on (P37, P38). Today's product therefore reports a
    failure for any call longer than 5 s. The native subset has no time limit by the owner's decision
    R14, recorded as an INTENTIONAL difference.
26. **My C4-10 default could not capture a frame**: `opencv-python-headless` is built with
    `-DWITH_MSMF=OFF` (opencv-python's `setup.py`, fetched by the round-2 reviewer) and the repo says
    so itself — `gui/requirements.txt`: „The full opencv-python wheel is required (NOT -headless — we
    need the Windows capture backends)" (P36).
27. **"The sidecar, as today" was a listener on every interface**: `daten/http_server.py::make_server`
    defaults to `0.0.0.0:8095`, `main()` takes no argument, and the process is started, niced and
    respawned by the ROS launch file, which the native app does not have (P33).
28. **`SCENE_PROBE_REFUSED_DE` and every other probe sentence live in `camera_bridge.py`**, not in
    `gui_app.py` as Appendix 2 said, and since 2.41.2 the probe returns one of seven reasons, two of
    them formatted with a measured rate (P36): a byte-equal copy in the station was never possible.
29. **`docker-publish.yml`'s push trigger has five path globs**, not four: the workflow file itself is
    the fifth (P42).
30. **`contract_hash()` hashes `CONTRACT_NAMES`' values, not the block's text** — so a rest pose can
    stand in the block without moving the hash (owner R9), but two tests assert today that every
    assignment of the block IS a contract name and must be rewritten with it (P39). Revision 7, owner answers
    2026-12-06 (OQ-C6):
    the pose stands BELOW the block instead, so neither test changes and the block's sha256 stays (P66).
31. **`autocal/store.py::read` checks schema, fixture id, contract hash, profile and image size, and
    no parameter.** The arm check's bounds run when it is solved, not when it is loaded (P41). That
    was enough while the file was one account's own; with kit state per PC (owner R8) it is why
    C4-11 adds `admit_arm_check`.
32. **Two listeners the native app reuses SET `SO_REUSEADDR`**: `daten/http_server.py::Server`
    (`allow_reuse_address = True`) and `camera_ingest_node.py` (`setsockopt(…, SO_REUSEADDR, 1)`)
    (P47). The reviews' "Python sets neither option on Windows" holds for defaults only; on Windows
    that option lets another process bind the same address and port.
33. **python.org's last 3.13 Windows binary is 3.13.17**: `ftp/python/3.13.18/` exists and holds no
    embeddable zip (P40). A URL-and-hash pin of that zip can never move again. Revision 7, owner answers 2026-12-06
    (OQ-C1):
    the base moves to python-build-standalone (C4-01).
34. **`pupil-apriltags==1.0.4` (CI's and the server image's pin) has no cp313 Windows wheel;
    `1.0.4.post11` has** (cp313 for `win_amd64`, manylinux x86-64 and macOS arm64); `proxy_tools`, a
    pywebview dependency, exists only as an sdist (P35).
35. **React sends the BARE camera topic to `/video/stream`** (`ImageGridCell.js`, `CameraFeedOverlay.jsx`,
    `RobotHero.jsx::streamUrlFor`, the last percent-encoded; since 2.41.4 also `calibration/HandheldView.jsx`,
    Appendix 2 T25) because web_video_server appends
    `/compressed` itself; B3's "the newest frame of that topic" would have served nothing (P34). (Superseded at
    `v2.41.9`: one builder, the raw topic, a per-attempt `t`; Appendix 4 B3 — revision 8.)
36. **`StartupGate.js` routes on `piMode`** (`StartupGateRouter`), so a station page would get the
    full-screen Windows gate with „Umgebung starten" behind it; **`LeaderToggle.jsx`** tells the
    student that the arm restarts and to activate on the Startseite; **`problems.js`** tells a kit
    without a leader to switch the hidden toggle on; **`MyModels.js`** calls
    `navigator.clipboard.writeText` unguarded (P48).
37. **`os.kill(pid, 0)`** (`daten/download_worker.py`) and **`os.rename` onto an existing name**
    (`daten/node_service.py`) do not do on Windows what they do on POSIX; `hub_sync.swap_in` is two
    directory renames (P45). The Windows meaning of signal 0 is PLAUSIBLE (Python's documentation).
38. **`main()` no longer lets every executor error out.** Since `c34c142e` (PR #70, merged after both
    reviews) `ros_shutdown.ended_by_shutdown` treats `ExternalShutdownException` or `RCLError` with
    the context down as the stop: real rclpy may RAISE from `spin()` on a shutdown. Appendix 1's R14
    said "`spin()` returns without an exception" for the reference side; corrected, and the shim
    serves the one new import (`rclpy.impl.implementation_singleton`) (P49).
39. **C7-01's `dependsOn` closure lacked the host**: computed from revision 3's index, C4-12, C4-08b,
    C5-03 and C5-04 were no ancestors of C7-01, and C4-09's acceptance read a fixture of C4-0R without
    depending on it (P46).
40. **A dataset name becomes a directory at four places, not one** (found by the independent check of
    revision 4 and re-found by me, P51): `daten/library.py`, `daten/node_service.py`,
    `data_processing/data_manager.py` (the recorder's `_save_path` and the old download's `save_dir`)
    and `communication/communicator.py`, while every sibling file is derived by six helpers of
    `dataset_sync.py`. Revision 4's first text of C5-05 said "ONE function" and allowed none of those
    files to be edited.
41. **`CollisionMonitorMixin._init_collision_monitor` returns before it creates any subscription when
    the profile says `collision_enabled=False`** (line 307; the three subscriptions follow at 361–386).
    C5-02's added subscription must therefore sit before that return (P52).
42. **Spec B does not display the event `boot`**, so "the code's sentence" does not exist for it; and
    `leader_absent` IS a displayed code with a fault-like sentence, which a kit without a leader must
    not show as a standing row (both from spec B's final terms, `scratch/fold-seam.md` §10; found by
    the independent check).

Found by the final verification (revision 7; each with its evidence in `VERIFY-C-2026-12-02.md`):

43. **C4-11's admission bounds refused every real arm check.** The stored `mount` is the absolute frame `M_nom @ T(δ)`
    while `arm_check.judge` bounds the deviation; and the droop limit is a warning (D42), not a refusal. CONFIRMED by
    running the real `arm_check.run` (V1 and OMX: |t| 0.1453 m / 0.118 m against 0.005 m).
44. **2.41.6 shipped most of C5-01's sampler work** (`GridSampler(…, leader_stamped=)`, `observation_at`, the rule
    stamp); only `TakeIntegrity`'s gap half and the construction site remain. And `TakeIntegrity`'s third positional
    parameter is `gap_threshold_s`, so the new flag must be keyword-only.
45. **2.41.6's `record_rule.py::_write_into_meta` repeats `scene_provenance`'s unguarded directory `os.open` + `fsync`**
    and runs at EVERY new `grid` dataset; C5-05 now fixes both.
46. **2.41.6's `capture_clock.py` was named nowhere**: `camera_bridge.py` imports it, so C7-06's move would have
    broken every camera route. T2, C4-10, C7-06 and Appendix 3 carry it now.
47. **The V1 driver's tower pull-in wait** (`FeetechArmNode._reading_after_pull_in`, 2.41.0's fix R-3) is a method
    of the node class, so the native home's „module-level decisions only" would have dropped it.
48. **`next_row()` cannot equal what the next tick pops** when that tick adopts a chunk (the blend); C5-07's property
    is restated (P1–P3). CONFIRMED with the real `Schedule`.
49. **C5-07's two new `training_params` keys would break the 60 s start dedupe** (`_find_recent_duplicate` runs
    before the dataset check; `_canonical` strips only `dataset_revision`).
50. **A model recorded below 10 fps would have lost every inference row** under revision 6's „the bridge refuses a
    span the board's R2 refuses" (the recorder allows 1–60 fps); spec B's revision 7 sends such a row as a rest frame,
    and C4-09 no longer pre-refuses (seam S1).
51. **Real rclpy raises on shutdown more often than R14 said**: a waiting `SingleThreadedExecutor` (the sensor loop's
    shape) raises `ExternalShutdownException` 20 of 20 times; and the pinned Windows base carries rclpy **7.1.4**, the
    Pi 7.1.11, the dev image 7.1.13 — three schedulers. The default group's starvation race flips between CPython 3.12
    and 3.13 with byte-identical code.
52. **roslib 1.4.1 has no `fragment` handling** (A5 row 18 said „roslib reassembles"): today a message over
    1 000 000 characters never reaches the page. Row 16's 1 s wait applies only to a name the graph lists; row 19
    accepts a longer list.
53. **Today's Startseite hero camera view streams nothing** on Windows and on the Pi: web_video_server does not decode
    the percent-encoded `topic` React sends; and the Kamera-Tafel's BEST_EFFORT preview is most likely not received by
    web_video_server's RELIABLE subscription (T25). Both are today's product bugs; the native app's behaviour is an
    INTENTIONAL difference (OQ-C7; revision 7, owner answers 2026-12-06: today's product gets both fixes on
    `release/2.41`, the preview's after RG-2H — not spec C's work). **Fixed in today's product from `main`**
    (2.41.7/2.41.8: the preview RELIABLE; 2.41.9: the hero's topic raw), not on `release/2.41` (Q1-E); spec C's two
    INTENTIONAL entries for them are gone (Appendix 1 A7; revision 8).
54. **On Windows the runner breaks in two files C6-03 forbade**: `project_relpath` compares with `/` and the
    breakpoint channel passes a POSIX descriptor (`pass_fds` is POSIX only); and `sandbox_exec`'s `execv` is a new
    process on Windows, so a `javac` failure would read as success.
55. **Windows classifies descendants of a window-owning process by that window's visibility** (minimised → Low QoS):
    revision 4's „none of the three processes owns a window" did not protect the robot tier, capture or arm link.
56. **Python 3.13.18 (2026-10-25) is an expedited security release with no Windows binary**: K21's „if an advisory
    appears" has happened (OQ-C1; revision 7, owner answers 2026-12-06: the base moves to python-build-standalone ≥
    3.13.18).
57. **`SystemPage.js` disables „Stoppen" while no tier runs**, so revision 4's dead-tier path could not be re-entered
    from the page; **`scan_requires_leader`** decides seven texts of that page; **`/environment/start` refuses with 400**
    on the Pi, not 409; the station must create the robot-key directory (the Pi's `ensure_dir`).
58. **pywebview 6.2.1 registers its own `NewWindowRequested` handler**, which navigates the MAIN window to a popup's
    URL, and a `'*'` `WebResourceRequested` filter that runs Python for every request; and its built-in bridge
    functions are page-callable without `js_api`.
59. **The C4-0R fixture's floats are platform-bound**: libm `pow` differs between macOS and glibc in the last bit for
    746 of the sample counts n ∈ [2, 1200].
60. **`autocal/chain.py` imports `ik_solver` at module top** (`BASE_AXIS_X['omx']` built at import), so C7-07 could not
    delete `ik_solver.py` inside its `files.may`.
61. **The kit root's ACL let a standard user take `kit.json` / `owner.lock` over for good** (delete, recreate, own,
    protect the DACL); an OWNER RIGHTS ACE closes it (PLAUSIBLE until the two-account probe).
62. **(Revision 10, the data-pipeline review.) A camera role is an OpenCV INDEX today** (`CameraBridge.__init__` binds
    `cam.win_index`, `_CaptureWorker.run` reopens `self.index`), and MSMF's index is a position in
    `MFEnumDeviceSources`, so a replug can bring the other camera back in a role (reviewer A's MA-1); revision 7's „keyed
    by the PnP `instance_id`" named only the stored key, while the device is still opened by index. C4-10b.
63. **A silent but still enumerated camera takes up to ≈ 100 s to be reopened**, not „10 s": ten failed reads, each
    waiting out MSMF's `reader->Wait(10000)` (reviewer A's MA-4); IDEA-C3's item (3) and the camera design's §4.2
    counted one timeout. C4-10b's 3 s rule.
64. **The ingest closes a camera connection after 5 s without a frame** (`camera_ingest_node._client_handler`'s
    `conn.settimeout(5.0)`), losing the next frame and breaking the pipe on the one after (reviewer A's p4), and it
    publishes any payload as `format='jpeg'` (mi-1, mi-2). C4-10b (g).
65. **The Pi's tower node stamps with the wall clock** (`scene_camera_node.py::SceneCameraNode.step`,
    `time.time_ns()`), and KNOWN-ISSUES blames usb_cam, which stamps the monotonic V4L2 buffer time plus one shift
    taken at start (reviewer A's MA-2). Not this plan's (the Pi is frozen, PLAN §2.3): the fleet's F4 fixes it in 2.41.10.
66. **LeRobot 0.5.1 hard-codes CRF 30 in a private static method** (`LeRobotDataset._build_streaming_encoder`), so no
    public 0.5.1 path writes CRF 21, and 0.6.1's `resume()` encodes with the CALLER's encoder, default AV1 (reviewers C
    and B). C5-00.
67. **Every 1 s chunk join makes the commanded goal jump** on today's V1 driver and on the board's executor: a chunk's
    first point sits at 1/30 s and is applied at once (reviewer E's D2; the smooth-motion research modelled each leg as
    one continuous interpolation and never saw it). The fleet's F2; C6-01b.
68. **Modal's `smoke_test` never decodes a JPEG** (it feeds `ChunkEngine.chunk` random arrays), so decode parity was
    checked only by DEPLOY §2b's manual run in the server image (reviewer D's MINOR-2); Q19's goldens close it on the
    cloud side, C4-05 (5) on the engine.
69. **`dataset_paths.confine` accepted `<dataset>\NUL` and `<dataset>\CON` on Windows** (spike S9, run 1), device names
    that resolve below the root; fixed in `c8386b6d` (PR #108). C5-05 keeps it.
70. **On Windows a wildcard bind beside our exclusive `127.0.0.1:P` succeeds** (spike S12, run 1 expected it to fail);
    it receives none of the literal's requests, but a foreign `[::]:P` does receive `localhost`'s, which tries `::1`
    first. Appendix 4 B2.

## 11. Probes run (all under `docs/plans/2026-11-20-native-app-firmware/scratch/architect-C/`)

| # | Command | Observed |
|---|---|---|
| P1 | `git rev-parse HEAD`, `git status --porcelain` at start | `66382d27…`, clean |
| P2 | `find PKG -name '*.py' \| wc -l`; `wc -l physical_ai_server.py`; `grep -rlE '^\s*(import rclpy\|from rclpy)'` | 111 files, 61 088 lines; node 8 542 lines; 8 rclpy importers, 7 message importers |
| P3 | `probes/win_import_blockers.py` (POSIX-only stdlib made unimportable, every module imported) | 95 import; blocked by `fcntl`: `hub_sync`, `daten.hub_reads`, `daten.library`, `daten.node_service` (+ two false positives through pyserial) |
| P4 | `docker run ros:jazzy-ros-base` + `apt install ros-jazzy-rosbridge-server`; `probes/rosbridge_reference_client.py` | rosbridge 2.7.1; the 14 rows of Appendix 1 A5, incl. `"Service /nope/service does not exist"` verbatim and a client `publish` reaching a ROS subscriber |
| P5 | `probes/rclpy_semantics_reference.py` in the same container | Appendix 1 A2 (group concurrency 1 / 2 / 8; timer catch-up once then the original grid; guard coalescing; latched replay; exception leaves `spin`) |
| P6 | per-API `grep -rE` counts over the package | Appendix 1 A1 item 3 |
| P7 | a Python scan of `MGR/src` (non-test) for the server's and the arm container's names | 31 service names, 20 topics named by React; not named: `/get_policy_list`, `/get_saved_policies`, `/browse_file`, `/dataset/edit`, `/dataset/get_info` |
| P8 | `grep -ln "'physical_ai_server.py'" test/*.py` | 41 files |
| P9 | T-SERVER serially in the `lerobot` env (`--continue-on-collection-errors`) | 4 217 passed, 53 failed, 13 skipped, 14 errors, 1 372 s. Causes: `cryptography` missing (28), LeRobot 0.5.2 (15 incl. the collection error), the owner's uncommitted `test_autocal_service.py` (20). No numpy-2 or OpenCV failure |
| P10 | T-DEPSFREE with `python3` 3.13.13 | Ran 3 218, errors=10 (PyYAML missing: 8 modules + 2 tests), skipped=92 |
| P11 | pi_agent suite | Ran 769, OK (skipped=1) |
| P12 | T-CLOUD with `python3` 3.13.13 | Ran 1 374, failures=7, skipped=28 (4 need FastAPI in a child interpreter; 3 others not triaged: `test_two_instances_claim_one_row_once`, two `CkptBad` tests) — not CI's stack |
| P13 | T-REACT, T-ESLINT | 349 files, 5 991 passed, 2 expected fail; eslint exit 0 |
| P14 | `python3 -m unittest discover -s tests -p "test_scene_split.py"` | Ran 80, OK on OpenCV 4.13.0 / numpy 2.4.6 |
| P15 | `uv pip compile` of the engine's direct pins for `x86_64-pc-windows-msvc`, Python 3.13, `--only-binary :all:` | resolves: 97 packages; numpy 2.2.6, opencv-python-headless 4.13.0.92, torch 2.7.0, torchvision 0.22.0, av 15.1.0, pyarrow 25.0.0, huggingface-hub 1.23.0, pupil-apriltags 1.0.4.post11; no torchcodec; rerun-sdk, wandb, cmake, imageio-ffmpeg present in the full closure |
| P16 | reads: `piMode.js`, `pageHost.js`, `robotLocality.js`, `piAuth.js`, `authGate.js`, `StudentApp.js`, `SystemPage.js`, `nginx.conf`, `agent.py` router and `handle_status`, `pi_tickets.py`, `routes/version.py`, `inference_sessions.py`, `v1_studio_config.yaml`, `robot_profiles.py`, `communicator.py`, `collision_monitor.py`, `scene_provenance.py`, `hub_sync.py`, `camera_bridge.py`, `camera_ingest_node.py`, `feetech_arm_node.py`, `activation_agent.py`, `runner_limits.py`, `supervisor.py`, `ci.yml::python-tests`, the bringup launch | the facts tagged CONFIRMED in the appendices |
| P17 | `ls tools/frontend-harness` | absent |
| P18 | `git status --porcelain` during and at the end | see the tree check at the end of §12 |
| P19 (rev. 2) | reads: `SPEC-DECISIONS.md`; SPEC-B §8.1–§8.8, B04, B10, B13, B14, §9, §11–§13, appendix protocol §4 (codes 50–68, 200–218 and their sentences), §7 (the stream watchdog); SPEC-A WP-A8 and §12 | the facts cited as SPEC-B / SPEC-A in this revision |
| P20 | `grep -n "_sensor_alive_mono\|_heartbeat_cb_group\|num_threads" physical_ai_server.py`; `sed` of `_ensure_sensor_executor`, `_sensor_loop`, the heartbeat group, `main()` | the sensor loop stamps `_sensor_alive_mono` before every `spin_once(timeout_sec=0.1)`; the 1 Hz heartbeat has its own MutuallyExclusive group; `MultiThreadedExecutor(num_threads=8)`; `executor.add_node(node)` |
| P21 | `sed` of `communicator.py` (the three callbacks, `_note_arrival`) and `capture_timeline.py` (`ClockMap`, `SourceHistory`, `_backdated`, `_newest_le`, `gap_source`, the sampler's leader path); `grep "SlotSampler(\|TakeIntegrity("` | each callback takes `time.monotonic()` and calls `_append_history(source, arrival, stamp, msg)`; the leader passes stamp 0.0; the sampler always back-dates the leader; one construction site in the node |
| P22 | `probes/board_stamp_probe.py` (the real `capture_timeline` module) | stalls 0.3 / 0.8 / 1.5 / 3.0 s: today's path min spacing 10.000 / 0.005 / 0.005 / 0.005 ms; history fed the sample's own time 10.000 / 10.000 / 10.000 / 9.998 ms; `_backdated` moved 32 of 400 stamped, jittered leader samples, worst 8.50 ms |
| P23 | `grep -rn "header.stamp"` over the server package and `MGR/src`; read of `jointStateInterpolator.js` | in the server package only `Communicator` READS a JointState stamp; the interpolator uses the sliding minimum of (arrival − stamp) and "absorbs any constant offset" |
| P24 | `probes/rail_fixture_probe.py` (real `trajectory_builder`, the node's `_trajectory_publisher` and the driver's `build_boot_home` loaded by AST, stand-in message classes) | 6 entries with exactly the five keys of SPEC-B §8.6: workflow chunks 30 points 0.033333333 … 1.0 s; a 25 fps `build_linear_segment` chunked at 25 points from 0.04 s; inference point 0.05 s; activation home 150 points 0.02 … 3.0 s; smallest step 19 999 999 ns. Separately: `physical_ai_server.workflow.handlers.trajectory.resegment_trajectory` imports and runs with neither rclpy nor LeRobot loaded (84 waypoints for a 40-point take with a lead-in) |
| P25 | `grep -rln "docker/open_manipulator\|'docker', 'open_manipulator'"` over tests, `tools/`, `.github/scripts`; `grep -n sys.path tools/feetech_provision.py`; `grep -n _DOCKER` | 24 readers (listed in C7-06); `feetech_provision.py` lines 81–82; `_DOCKER` in `test_feetech_bus.py` and `test_activation_agent.py` |
| P26 | `grep -ln RUNPOD_TRAINER_IMAGE .github/workflows/*.yml`; the `on:` blocks and job list of `docker-publish.yml` and `release.yml` | only `release.yml` sets the variable (`trainer-image.yml` names it); `docker-publish.yml` pushes on `main` for four path globs; `release.yml` jobs: version-preflight, supabase, trainer-image, trainer-image-var, cloud-api, teacher-web, docker, installer, pi-agent-tarball, next-step |
| P27 | `grep -n "AppId\|DefaultDirName\|UninstallDelete"` in `robotis_ai_setup.iss`; `grep LOCALAPPDATA gui/app/constants.py` | AppId `{B7E3F2A1-8C4D-4E5F-9A6B-1D2E3F4A5B6C}`, `{autopf}\EduBotics`; `[UninstallDelete]` names only `{commonappdata}\EduBotics\bundle`; the GUI keeps `.env`, the phone certificate and a WebView profile under `%LOCALAPPDATA%\EduBotics` |
| P28 | heads and imports of `.github/scripts/record_fsm_smoke.py`, `daten_smoke.py` | the record smoke has no scenario selection and imports rclpy only in its shutdown child; the Daten smoke imports LeRobot, PyAV, pyarrow and the package, no ROS |
| P29 | `git status --porcelain` before and after this revision | the same six files the owner's session modified; nothing of mine |
| P30 (rev. 3) | reads: SPEC-B §8.6 (the fixture's shape), §8.9, §8.10, §8.11; `release.yml`'s `version-preflight` and the `if:` / `needs` of every job; `test_deploy_approval_gate.py::_arrivals` and `workflow_problems`; `test_publish_gui_version.py::test_every_refusal_changes_nothing` | today a `main` tag runs `docker` (`always() && needs.teacher-web.result == 'success'`), `installer` (needs `docker` success), `pi-agent-tarball` (needs `installer` success) and `next-step`; the simulator evaluates `if:` expressions with STATED outputs and refuses an unstated name; W6 has the refusal case „no such release" |
| P31 | `grep -n "def _end_inference" -A32` and its call sites in `physical_ai_server.py`; the constants of `inference/cloud_texts_de.py` | `_end_inference(self, reason_de='', end_reason='robot_stop', publish=True)`, idempotent under `_cloud_end_lock`, called from the tick and from default-group callbacks; no sentence for a lost arm link exists yet |
| P32 | `git status --porcelain` before and after revision 3 | unchanged: the owner's six files |
| P33 (rev. 4; this and the following under `scratch/fold-C/`) | `grep -n "def make_server\|HTTP_PORT\|def main\|listening on" PKG/daten/http_server.py`; `sed -n 430,475p`; `grep -n -A14 daten SRV/launch/physical_ai_server_bringup.launch.py` | `def make_server(host='0.0.0.0', port=C.HTTP_PORT, …)`; `main()` calls `make_server()` without arguments and prints `listening on 0.0.0.0:8095`; the launch's `daten_sidecar = ExecuteProcess(cmd=[sys.executable, '-m', 'physical_ai_server.daten.http_server'], prefix='nice -n 10', respawn=True, respawn_delay=2.0, sigterm_timeout='3')`; `SetEnvironmentVariable('HF_HUB_DISABLE_TELEMETRY', '1')` first |
| P34 | `grep -rn "videoStreamBase\|/stream?" MGR/src` (non-test); `sed` of `CameraFeedOverlay.jsx` 90–112 and `RobotHero.jsx::streamUrlFor` | three builders: `ImageGridCell.js` `…/stream?quality=…&type=ros_compressed&default_transport=compressed&topic=${topic}&t=${timestamp}` (raw, bare topic from `/image/get_available_list`, which strips `/compressed`); `CameraFeedOverlay.jsx` the same with `streamTopic` stripped of `/compressed` („Passing the already-/compressed-suffixed name makes it subscribe to the phantom `<topic>/compressed/compressed`"); `RobotHero.jsx` `…&topic=${encodeURIComponent(bare)}` without `t`; `videoStreamBase` returns `'/video'` (superseded at `v2.41.9`: one builder, the raw topic, a per-attempt `t`; Appendix 4 B3 — revision 8) |
| P35 | `probes/p03_wheels_cp313_win.py` (PyPI's JSON API) → `logs/p03_wheels_cp313_win.log` | usable on cp313 `win_amd64`: `opencv_python-5.0.0.93-cp37-abi3-win_amd64.whl`, `opencv_python_headless-4.13.0.92-cp37-abi3-win_amd64.whl`, `numpy` 2.2.6 and 2.4.6, `pupil_apriltags-1.0.4.post11-cp313-cp313-win_amd64.whl` (and a manylinux cp313 wheel), `pywebview-6.2.1`, `pythonnet-3.2.1` (tag `cp311…cp315`), `clr_loader`, `cffi-2.1.1`, `bottle`, `torch-2.7.0-cp313`, `av-15.1.0`, `pyarrow-25.0.0`, `aiohttp-3.14.1`, `cryptography-49.0.0` (abi3), `segno` (pure). **NONE**: `pupil-apriltags==1.0.4` (sdist only), `proxy-tools==0.1.0` (sdist only). The WSL GUI's pins read from `RAS/gui/requirements.lock`: `opencv-python==5.0.0.93`, `numpy==2.4.6`, `pywebview==6.2.1`, `pythonnet==3.2.1`, `proxy-tools==0.1.0` |
| P36 | `git show bc2096dc`; `grep -n "^SCENE_\|^PROBE_\|^def probe_scene_camera\|FIRST_FRAME" gui/app/camera_bridge.py scene_split.py`; `sed -n 819,925p camera_bridge.py`; `cmp` of the two `scene_split.py`; `grep -n "opencv" gui/requirements.txt` | `probe_scene_camera(index, clock, log, sleep) -> str`; returns `''`, `SCENE_PROBE_SELFTEST_DE`, `SCENE_OPEN_FAILED_DE` + `_NOT_ACTIVATED_DE`, `SCENE_PROBE_NO_FRAMES_DE`, `SCENE_PROBE_BROKEN_DE`, `SCENE_PROBE_REFUSED_DE`, `SCENE_PROBE_TOO_SLOW_DE.format(rate=…)`, `SCENE_PROBE_UNCOMPRESSED_DE.format(rate=…)`; `PROBE_OPEN_ATTEMPTS = 3`, `PROBE_OPEN_RETRY_S = 1.0`; `FIRST_FRAME_WAIT_S = 10.0`; the twins are byte-identical; `gui_app.py::_on_tower_camera_toggled` stops the previews, probes, restarts them and uses `SCENE_PROBE_FAILED_DE` when the probe raises; „The full opencv-python wheel is required (NOT -headless — we need the Windows capture backends)" |
| P37 | `docker run --rm --platform=linux/amd64 --entrypoint=dpkg-query ghcr.io/svendanilborodun/physical-ai-server:2.38.0 -W ros-jazzy-rosbridge-server ros-jazzy-rosbridge-library ros-jazzy-web-video-server`; the same in `physical-ai-server-opi:2.41.2`; `grep amd64-0.8.2 build-images.sh` → `logs/p05_rosbridge_versions.log` | amd64 2.38.0: rosbridge-server and -library `2.4.2-1noble…`, web-video-server `2.1.1`; opi 2.41.2 (the released image): `2.7.0`, `3.1.0`; `PAS_BASE_IMAGE="robotis/physical-ai-server:amd64-0.8.2"` unchanged. The amd64 2.41.x image was not pulled |
| P38 | `grep` in that amd64 image's `rosbridge_server` and `rosbridge_library` sources → `logs/p06_rosbridge_242_source.log` | `default_call_service_timeout: float = 5.0`; `"call_service", lambda msg: Thread(target=self.call_service, args=(msg,)).start()`; `timeout: float = message.get("timeout", self.default_call_service_timeout)`; `server_ready_timeout: float = 1.0`; `"Timeout exceeded while waiting for service response"`; `f"Service {service_name} does not exist"`; `if math.isnan(inst) or math.isinf(inst):`; `max_message_size: int = 1000000` |
| P39 | `probes/p01_rest_pose_outside_hash.py` (the real `scene_fixture.py` source, a variant built in memory that assigns `REST_POSE` as the block's last statement) → `logs/p01_rest_pose_outside_hash.log` | block sha256 `9ea025fa…` → `8be0a6f8…`; `contract_hash()` `0087eb45f8e7…` in both (equal: True; it is also `test_scene_fixture.py`'s pinned `CONTRACT_HASH`); today's predicate `tuple(assigned) == CONTRACT_NAMES` is False for the variant, `== CONTRACT_NAMES + ('REST_POSE',)` is True; `REST_POSE` is not in `contract_values()`; `tools/export_scene_fixture.py` renders `sf.contract_values()` |
| P40 | `curl` of `python.org/ftp/python/3.13.{16,17,18,19}/` and each `python-<v>-embed-amd64.zip` → `logs/p04_python_org_and_apriltags.log` | 3.13.16 and 3.13.17: directory 200, embed zip 200 (3.13.17 has a `.sigstore` bundle); 3.13.18: directory 200, embed zip **404**; 3.13.19: no directory |
| P41 | `sed -n 120,200p PKG/workflow/autocal/store.py`; `grep -n "^[A-Z_]* = " arm_check.py` | `ArmCheckStore.read` returns `none` for a missing key or version, `contract_changed` for another `fixture_id`, `contract_hash`, `profile_id` or `image_size`, else `ok` — no parameter is examined; the bounds are module constants of `arm_check.py` (`OFFSET_MAX_RAD = math.radians(3.0)`, `TILT_MAX_RAD = math.radians(1.5)`, `MOUNT_MAX_M = 0.005`, `MOUNT_MAX_RAD`, `DROOP_ENVELOPE_MAX_RAD = 0.10`) |
| P42 | `sed -n '/^on:/,/workflow_call/p' .github/workflows/docker-publish.yml`; `grep -n "directory\|directories" -A9 .github/dependabot.yml`; `sed -n 200,255p cloud_training_api/app/main.py`; `grep -n VERSION cloud_training_api/Dockerfile` | five path globs (`robotis_ai_setup/docker/**`, `open_manipulator/**`, `physical_ai_tools/**`, `tools/**`, `.github/workflows/docker-publish.yml`); Dependabot: pip `/robotis_ai_setup/cloud_training_api`, `/gui`, `/pi_agent`; docker eight directories, six of them WSL-only; no `target-branch` anywhere; the drift guard warns when `GUI_VERSION` differs from the in-tree `VERSION`, which the image carries (`COPY VERSION ./VERSION`) |
| P43 | `probes/p07_arm_side_names.py` (string literals of the arm-container files ∩ React's non-test source) + a grep for the camera topics | five literals — `/edubotics/activate`, `/edubotics/activation_state`, `/edubotics/scene_camera_profile`, `/edubotics/tower_state`, `/joint_states` — and the two camera topics React names, `/scene/image_raw/compressed` and `/gripper/image_raw/compressed`: seven |
| P44 | `grep -rn "snapshot_download(\|hf_hub_download(\|upload_large_folder(\|upload_folder(\|create_repo(\|whoami(\|token=True\|HfApi(" PKG`, counted per file | 13 call sites in `data_processing/data_manager.py`, 5 in `hub_sync.py`, 2 in `daten/hub_reads.py`, 1 in `daten/download_worker.py` |
| P45 | `grep -n "os.kill(\|os.rename(" PKG/daten/*.py`; `grep -n -A40 "def swap_in" hub_sync.py` | `download_worker.py:90: os.kill(pid, 0)`; `node_service.py:915: os.rename(path, trash)`; `swap_in`: `target.rename(bak)` then `Path(tmp).rename(target)` |
| P46 | `probes/p02_index_closure.py` over §4.2 and the two work-package appendices, before the fold, after it and after the independent check → `logs/p02_index_closure_before_fold.log`, `…_after_fold.log`, `…_after_check.log` | before: 44 packages, C7-01 had 23 ancestors, and C4-08b, C4-0R, C4-12, C5-03, C5-04 were not among them — „F-4 RULE VIOLATED". After the fold: 29 ancestors, 14 on the exclusion list. After the check (C7-01 also depends on C4-13): 44 packages, 30 ancestors of C7-01, the 13 others exactly the stated exclusion list, no unknown id, no cycle, index and appendices state the same `dependsOn` — „F-4 RULE HOLDS" |
| P47 | `grep -n "allow_reuse_address\|SO_REUSEADDR" PKG/daten/http_server.py RAS/docker/open_manipulator/camera_ingest_node.py`; `python3 -c "import http.server, socketserver, inspect; …server_bind"` | `http_server.py:408: allow_reuse_address = True`; `camera_ingest_node.py:182: srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)`; `socketserver.TCPServer.server_bind` sets `SO_REUSEADDR` whenever `allow_reuse_address` is true |
| P48 | greps and reads of `StartupGate.js`, `LeaderToggle.jsx`, `MyModels.js`, `SystemPage.js`, `piMode.js`, `PiUpdateGate.jsx`, `useAgentUpdate.js`, `piAuth.js`, `Record/model/problems.js`, `recordCopy.js`, `useRsBridgeStatus.js`, `CollisionModal.js`, `roslib`'s `Service.js` / `Topic.js`, `useRosServiceCaller.js` | `StartupGateRouter`: `if (piMode) return <PiStartupGate>…; return <StartupGateImpl>…` (lines 61–70; „prüfe ob Docker Desktop läuft" line 309); `LeaderToggle.jsx` 247 („Aktiviere den Roboter auf der Startseite, bevor du ihn bewegst."), 417–418 („der Arm startet neu und die Kamera verbindet sich neu"), „sichere, aufrechte Grundstellung"; `MyModels.js` 195 `navigator.clipboard.writeText(job.model_name)`, 367 the banner; `SystemPage.js` 384 `body: force ? { force: true } : {}`, 706, 908, 1252, 519–520, the pill „Beide Arme erkannt" keyed on `hardwareReady`; `fetchPiMarker` „a non-2xx, a timeout or a network error resolves to false"; `RS_LOCAL_BASE = 'http://localhost:8769'`; `PiUpdateGate` arms on `piMode`; `piAuth.js` 528–541 shows an agent's own `message` for a code it does not know; `stalledSourceProblem` answers `leaderOff` for `followerOnly`; `useRsBridgeStatus` exposes `hasLeader`; the collision modal shows a refused call's `message` as its hint and offers „Trotzdem fortsetzen (Notentriegelung)" after two failed attempts; roslib 1.4.1's `Service.js` has no `timeout`, its `Topic.js` defaults `compression` to `'none'`; React's call timer is 10 000 ms |
| P49 | `git log --oneline -6`; `git show 75f544d5 --stat`; `cat PKG/ros_shutdown.py` | `c34c142e Merge pull request #70: the executor's shutdown race is the stop, not a crash` on `main`; `ros_shutdown.shutdown_error_types()` imports `rclpy.executors.ExternalShutdownException` and `rclpy.impl.implementation_singleton.rclpy_implementation` inside `try` and returns `(ExternalShutdownException, rclpy_implementation.RCLError)`; `main()`, `_sensor_loop`, `StudioCamera._spin_loop` and `record_fsm_smoke.py`'s child call `ended_by_shutdown(error, rclpy.ok)` |
| P50 | `git status --porcelain`, `git rev-parse HEAD`, `git branch --show-current` during revision 4 | start (2026-11-28): `75f544d5` on `fix/sigint-spin-race`, one commit past `main`; from 2026-11-29: `c34c142e` on `main`. Modified by me: the seven SPEC-C files only; by others: `PLAN.md`, `SPEC-DECISIONS.md` and spec B's three files (`SPEC-B-proofs-firmware-armlink.md`, its two appendices) |
| P51 | `grep -rn 'safe_child(\|safe_under(\|dataset_root()\|confine(\|confine_any(' --include=*.py PKG` (without `dataset_paths.py`); `grep -n '^def \|RESERVED_SUFFIXES' PKG/data_processing/dataset_sync.py` | id → directory: `daten/library.py:203` (and its listing at 268–274), `daten/node_service.py:466` (listing at 1322), `data_processing/data_manager.py:279` (`_save_path`) and `:2490` (`save_dir`), `communication/communicator.py:1244` (`GetDatasetInfo`); `edit_worker.py` and `v3_surgery.py` only confine paths they are handed. Sibling helpers in `dataset_sync.py`: `folder_id`, `record_path`, `record_next_path`, `session_marker_path`, `lock_path`, `journal_path`; `listed_names`; `RESERVED_SUFFIXES` |
| P52 | `grep -rhn 'std_msgs/String\|std_msgs/msg/String' MGR/src` (non-test), counted; `sed -n 389,400p cloud_training_api/app/services/dataset_preflight.py`; `grep -n 'dataset_repo_id' …/hf_publish.py`; `grep -n '_init_collision_monitor\|collision_enabled\|create_subscription' PKG/safety/collision_monitor.py` | React names the type 22 times `std_msgs/String` and 19 times `std_msgs/msg/String`; `preflight_dataset(dataset_name, token, model_type, revision) -> dict` returns `_preflight_dataset`'s result, whose docstring reads „Returns the parsed meta/info.json dict (with `features` guaranteed present)"; `hf_publish.py:266` builds the model meta from the row (`dataset_repo_id`, `dataset_fps`, `policy_type`); `_init_collision_monitor` (line 223) returns at 307 for `collision_enabled=False`, its three `sensor_node.create_subscription` calls are at 361, 364, 386 |
| P54 | Microsoft's documentation, fetched and read on 2026-11-29 (nothing ran on Windows): `learn.microsoft.com/windows/win32/secauthz/ace-inheritance-rules`, `…/win32/fileio/file-access-rights-constants`, `…/win32/secauthz/owner-of-a-new-object`, `…/win32/api/aclapi/nf-aclapi-setnamedsecurityinfow`, `…/windows-server/identity/ad-ds/manage/understand-security-identifiers` | „No inheritance flags set: No effect on child container or noncontainer objects"; „the system maps generic security identifiers (SIDs), such as CREATOR_OWNER, to the appropriate SID. If an inherited ACE is an inherit-only ACE, any generic rights or generic SIDs are left unchanged"; `FILE_ADD_SUBDIRECTORY` 4 „For a directory, the right to create a subdirectory", `FILE_ADD_FILE` 2, `FILE_DELETE_CHILD` 0x40; „The owner of a new object is the default owner security identifier (SID) from the primary or impersonation token of the creating process … The system does not allow you to set a token's default owner to a SID that is not valid, such as the SID of another user's account"; „An object's owner implicitly has WRITE_DAC access to the object"; for the owner parameter: „If the caller does not have the SeRestorePrivilege constant …, this SID must be contained in the caller's token, and must have the SE_GROUP_OWNER permission enabled"; S-1-3-0 Creator Owner ID „A SID to be replaced by the SID of the user who creates a new object. This SID is used in inheritable access control entries"; for files created by members of the administrative groups „the default owner is the Administrators group". By this spec's own label rule that makes the ACL design PLAUSIBLE, not CONFIRMED |
| P55 | `git status --porcelain` and `sed -n 1,30p PKG/workflow/autocal/store.py` on 2026-11-29, while folding R17 | code and test files are being modified in the working tree by another session, uncommitted, and the list grew while I wrote: `workflow/autocal/mat_check.py`, `service.py`, `store.py`, `texts_de.py`, a new `camera_only.py`, and tests (`test_autocal_camera_only.py`, `test_autocal_skip.py`, `test_fixture_guard.py`, `test_tower_guard.py`) — `store.py` gains a camera-only record (`camera_only.json`, „owner request 2026-11-29") that `Store.read` never answers. Not mine, not touched; C4-11 names it as a change in flight |
| P53 | the independent check: one read-only sub-agent (89 tool calls) over the seven files against `REVIEW-C2.md` §5, `SPEC-DECISIONS.md` R6–R15 and `scratch/fold-seam.md`; then `probes/p08_crossrefs.py` and `probes/p09_tables.py` over the result → `logs/p08_crossrefs.log` | 4 major, 10 minor findings and a list of nits, each verified in the text before it was acted on (§14.4); afterwards: every package id, probe id, RC row, K and M row and appendix section that the seven files name exists; every table row has its header's column count |
| P56 (rev. 7, 2026-12-02/06; scripts and logs of the nine verifiers under the session scratchpad, summarised in `VERIFY-C-2026-12-02.md` §4) | real rclpy: the A2 scenarios on 7.1.13 (`ros:jazzy-ros-base`), 7.1.11 (`ros:jazzy`) and 7.1.4's `executors.py` / `task.py` taken from the amd64 base's ROS layer; 640 + 240 shutdown runs; the vendored scheduler over an 845-line stand-in layer on CPython 3.12 / 3.13 / 3.14 | every A2 class reproduced; R14 raises (single-threaded, idle: `ExternalShutdownException` 20/20); the starvation race flips with the CPython version; IDEA-C1 feasible (§15) |
| P57 | `dpkg-query -W ros-jazzy-rclpy ros-jazzy-rcl` in `physical-ai-server:2.38.0` (amd64) | `7.1.4-1noble…`, `9.2.7-1noble…` (re-run by me) |
| P58 | rosbridge 2.4.2 + web_video_server 2.1.1 in the amd64 2.38.0 image, driven from Node by the app's own roslib 1.4.1; a local nginx in front of an echo server | row 18: 0 callbacks for 1.2 MB messages; row 16: 17 / 33 ms absent, 1 035 ms client-only; row 19: a longer list accepted; a 6 s call → „Timeout exceeded" at 5 052 ms; the hero's `%2F…` topic → „Invalid topic name", 0 parts; 20 of 20 parts byte-equal where a publisher exists |
| P59 | the real `arm_check.run` through `test_autocal_arm_check._run` (quiet kit and a 0.12 rad sag, V1 and OMX) with C4-11's bounds as revision 4 wrote them | the stored mount fails 4/4, the droop check 2/2; the mount deviation passes |
| P60 | the real `capture_timeline` (`GridSampler(leader_stamped=True)`, `TakeIntegrity`, `SourceHistory`) under engine and record-tick stalls; the real `cloud_schedule.Schedule` with a `next_row` per the research | a 0.30 s leader hole + 0.15 s follower hole → `gap_source() None`; 3.0 s stalls → `('camera','scene')`; a blended adoption pops `0.3·pred + 0.7·new` |
| P61 | `edubotics_debug.project_relpath` with `ntpath`; the embeddable 3.13.17 zip (`_socket.pyd` without `AF_UNIX`; vcruntime FileVersion 14.51.36247.0); the wheels' listings by HTTP range reads | `None` for a Windows path; no AF_UNIX; torch / opencv-python ship no VC DLL, numpy its own |
| P62 | `curl` of python.org's 3.13.18 release page and `ftp/python/3.13.18/…-embed-amd64.zip`; Microsoft's „Quality of Service" page (re-run by me) | „expedited security release … No installers"; zip 404; „Processes which directly own a window (or are descendants of window owning processes)…" |
| P63 | `grep` / `sed` of `SystemPage.js`, `RobotHero.jsx`, `arm_check.py`, `edubotics_debug.py` (re-run by me) | `disabled={stoppingEnv \|\| (!robotTierUp && !cloudOnly)}`; `topic=${encodeURIComponent(bare)}`; `'mount': {… M[:3, 3]}`; `root = project_root.rstrip('/') + '/'` |
| P64 | `git -C …/spec-b-verify log` and greps of spec B's revision 7 (`35e37d53`) | §8.3's `setpoint(q_rad, v_ff=None, span_s=0)` with the clamp and the rest-frame fallback, `sp_slope_dropped`; `firmware_info().features` bit 0; `config_tighten('tracker_scale_pct', 20–100)`; `I_SETPOINT … v_ff f64[6], span_us u32`; owner questions O-V1 … O-V5 |
| P65 (revision 7, owner answers 2026-12-06) | `verify-c/probe_camera_only_admission.py` (in this folder): the real `camera_only.run` on `autocal_sim` kits, 60 per arm, mats also moved 8 and 13 mm; each accepted record re-checked from what it STORES | 350 records accepted, 10 refused by `run` itself; stored `tower_fit_rms_m` = the `fixture_layout` gate's reading to 1.4e-17 m; the mat's shift at the zone centre and its turn rebuilt from `mat_pose` with `mat_check.w_from_m` = the `mat_misplaced` gate's readings to 1.7e-18 m / 1.1e-16°; `print_scale` 1.0 and `tilt` [0, 0] exactly; every `kb` inside the lens gates |
| P66 (revision 7, owner answers 2026-12-06) | `verify-c/probe_rest_pose_below_block.sh`: a scratch copy of the server package and the paths `test_scene_fixture.py` reads, a placeholder `REST_POSE` added below `HANDHELD_BOARD` | `test_scene_fixture.py` unedited: 26 passed; `contract_hash()` `0087eb45f8e74b0c` unchanged; `REST_POSE` in neither `CONTRACT_NAMES` nor `contract_values()` |
| P67 (revision 10) | read `lerobot_record.py::record_loop` in LeRobot 0.5.1's and 0.6.1's sources (the local copies under `docs/plans/2026-11-16-scene-camera-tower-autocal/scratch/`) | the teleop branch records `action_values = act_processed_teleop`, BEFORE `robot_action_processor` and `robot.send_action`; 0.5.1's policy branch records the robot processor's output, also before `send_action`'s `max_relative_target` clip, and 0.6.1's `record_loop` has no policy branch (policies run in `lerobot-rollout`) — so reviewer E's „LeRobot records the sent, clipped action" holds for no branch, is not folded, and PLAN's „before any clamp" stands |
| P68 (revision 10) | `grep -n "chunked_publish(\|publisher="` over the server package at `0b6dbae5` | five callers (`motion._publish_motion`, `handlers/trajectory.replay_trajectory`, the jog, the manual home glide, the replay daemon), all `should_stop`-polled; the real `WorkflowManager` gets `publisher=self._trajectory_publisher`, the simulator's `sim_arm.publish` — C6-01b's registration by publisher keeps the simulator off the link |
| P69 (revision 10) | read `v3_surgery.py` at `0b6dbae5` | `FEATURE_KEY_RE = ^[A-Za-z0-9._-]+$` admits `edubotics.timing`; `_VIDEO_INFO_KEYS` = codec, pix_fmt, height, width, fps (LeRobot's merge rule, reviewer B) |
| P70 (revision 10) | a checker over both appendices: every `dependsOn` names an earlier package, and §4.2's index names the same `dependsOn` as the appendix | 0 violations; C4-01b (merged into C4-01) is the one appendix heading without an index row, as before |

Not probed (stated so nobody assumes it): the released amd64 2.41.x server image (P37 ran in 2.38.0
of the same base pin and in the released opi 2.41.2 image); every Windows fact the review fold rests
on (§8's row; the reviewers' agents read the primary sources, `scratch/review-C2/research-agent-report.md`);
LeRobot 0.5.1's own hub call sites; python-build-standalone's asset list for 3.13.x; anything on Windows —
including what `wsl.exe` does on a PC without WSL (the reason C7-05 starts no process is PLAUSIBLE,
not observed) and the registry layout of an installed WSL product; LeRobot 0.5.1 in a fresh venv;
spec B's client (it does not exist as code yet); rclpy's ready-entity order; whether rclpy's
`publish` blocks from a foreign thread (my runtime states its own rule); whether a real board keeps
its goal across `mode('hold')` from SETPOINT (M18).

## 12. Open risks, seam points, owner questions

### 12.1 Open risks

| # | Risk | Severity | Handling |
|---|---|---|---|
| K1 | One of R1–R22 is reproduced "almost": the runtime passes its scenarios and the node still behaves differently under load | High | characterisation transcripts against the real stack (Appendix 1 A7), added per area; the rig run of every phase gate |
| K2 | The compat runtime's Windows timer misses the on-time rule (`ON_TIME_TICK_PERIODS` 1.5 at 30 fps = 50 ms) | High | S11's bar; the runtime records jitter on every Windows run; alternative primitive named |
| K3 | GIL load in the robot tier (node + rosbridge JSON + base64 camera frames + MJPEG + ingest) on a slow laptop | High | measured in C4-12's run and on `SCHOOL-PC`; alternative: MJPEG and the camera liveness subscriptions served by the capture process. Since revision 2 it also bears on the heartbeat (K14) |
| K4 | `main` and `release/2.41` drift in shared server code; a fix is applied to one only | Medium | spec A's cherry-pick rule; `test_legacy_client_contract.py` guards only the cloud contract |
| K5 | The station is a new network-facing program (lan zone) written by us | High | it ports `pi_auth.py` rather than re-inventing it; lockstep test; the listener exists only under an admin-written policy, behind a scoped firewall rule, and (owner R12) serves a robot session only to an iPad that was paired at the PC; maintenance, app and firmware updates never over it |
| K6 | A node crash loop (respawn every 2 s) hammers the arm link with reconnects | Medium | supervisor back-off after 3 exits in 60 s (C4-08a) |
| K7 | Two React "modes" already exist (Pi, Windows) and this adds station and cloud; a wrong branch shows the wrong surface | Medium | RC-1's four-marker × two-host truth table; the Pi snapshot must equal today's |
| K8 | GPL components in a proprietary installer (x264 inside the PyAV wheel; the JDK is GPLv2 + Classpath Exception) | Medium (legal) | decided, owner Q-C10: review before any non-pilot distribution; recorded as an open release condition (C7-01, C7-02's runbook); the notices are generated in C7-01 |
| K9 | The owner's working tree changed under this spec (see the tree check) | Low | the spec cites symbols; every "files.may" names files, not lines |
| K10 | `CLAUDE.md` is edited by spec B's B19 and by C4-13 / C5-10 / C6-05 / C7-11; `native/KEYS.md` by spec B and by C7-02 | Low | the later package rebases; C7-02 edits only the reserved section |
| K11 | The rest pose cannot be found (no pose is both tower-clear from every start and stable when limp) | Medium | then the orderly end is "the tower question, then torque off" for every stop — today's behaviour — and the owner is told; C5-04 says so in its record |
| K12 | The lock's four unused heavy packages (rerun-sdk, wandb, cmake, imageio-ffmpeg; CONFIRMED in the closure) | Low | C4-01's curated `--no-deps` lock leaves them out; `test_stack_lock.py` asserts it |
| K13 | After C4-00 the recorder, Daten and code smokes no longer run for `main` (they lived in the image build), while C4-02 and C4-05 edit the recorder's files | Medium | C4-05b brings the recorder and Daten smokes back on the native stack right after the runtime boots; the code smoke returns with C6-04; until C4-05b the server suite and the proof runs are the only fence — stated in C4-00 |
| K14 | The heartbeat rides the node's executor: 8 stuck workers, or one GIL hold near a second, stop a moving arm (stop-and-hold, fail-safe, but a lesson is interrupted) | High | C4-09's budget table and three tests; a WARN line with the busy-worker count at a 0.5 s gap; the slow-laptop number is `SCHOOL-PC`'s |
| K15 | No import (owner Q-C3): a school that uninstalls the old product with its disk before uploading loses its datasets, and every kit's arm check is run again | Medium (accepted by the decision) | the notice (C7-05), the switch guide, the old uninstaller's own consent box (default no); nothing of ours deletes it |
| K16 | Both products on one PC: ports, the arm's COM port, the camera | Low | separate ids, directories, data root and ports (C7-01, Appendix 4 B2); a held COM port answers spec B's `port_busy` with its sentence; coexistence itself is proven only on `SCHOOL-PC` |
| K17 | `TRIAL-PASSED` has no number: the removal of the OMX and the WSL stack rests on a judgement | Medium (accepted by the decision) | the protocol fixes what is recorded and makes the owner write the success rule BEFORE the trials (C5-10) |
| K18 | `main` now has a third release mode. A cloud-only release bumps four version sites, three of them in frozen WSL files; its channel check still runs although nothing is uploaded; a hand dispatch of `docker-publish.yml` on `main` would still build from frozen sources | Low | the marker and the `== 'true'` gate fail closed; the runbook section in `docs/deploy/DEPLOY.md`; C7-01 ends the mode |
| K20 | Ending a cloud run on a board latch is a new end rule on an ask-first path | Low (it only ever ends a run) | **closed**: confirmed by the owner for `setpoint_lost` and `armlink_gone` on 2026-11-25 (`SPEC-DECISIONS.md` M18) and for every latch the board sets during a run on 2026-11-29 (R18) |
| K19 | The pilot firmware binary is not in the repository; a build depends on a fetched file | Low | the sha256 comes only from the committed, owner-signed manifest; a mismatch stops the build (C7-01) |
| K21 (rev. 4; revision 7, owner answers 2026-12-06) | The pilot's interpreter could never be patched: python.org's last 3.13 Windows binary is 3.13.17 (P40), and R10 had kept the PSF-signed embeddable build while the app is unsigned | Low since OQ-C1 (was Medium) | **decided, owner OQ-C1 (2026-12-06):** `python.pin` names ONE base, python-build-standalone ≥ 3.13.18, for signed and unsigned builds alike, moved with every 3.13 security release python-build-standalone publishes; the `pilot` stage and the „signing off ⇔ pilot" rule are gone (C4-01, C7-01). The release checklist lists every CPython 3.13 security release newer than the pin and moves the pin with the next app release (C4-01 (b)). What remains: python-build-standalone is unsigned upstream, so an unsigned pilot carries no publisher signature on any PE (little lost: the wheels' 168 PE files were unsigned anyway, and Smart App Control must be off, OQ-C2); a security fix reaches a pilot PC only with a new app release. CPython 3.14 is no way out: the stack stops at cp313 (numpy 2.2.x, torch 2.7.0), and LeRobot 0.7.0 (2026-11-05) still caps `numpy<2.3`. **Revision 7: the case has happened** — 3.13.18 (2026-10-25) is an expedited security release (the `ssl` module's distrust of compromised CA keys, CVE-2026-115557; Expat; `tarfile`) with no Windows binary, and the lan-zone switch would not protect the PC's own HTTPS calls — the case that forced OQ-C1's answer |
| K22 (rev. 4) | The stored arm check is the arm model's and the tower guard's input, and with kit state per PC (owner R8) it would have been one file every account can rewrite | Medium since owner R17 (was High) | **decided, owner R17:** one calibration folder per Windows account (`kit\calib\<sid>\`), writable only by its creator through the folder's ACL; a folder is used only when its owner is the SID in its name and its ACL lets nobody else write; the kit uses the newest ADMITTED original of any account (the arm check's own bounds, C4-11) and names its author. What remains, as decided: an account can forge an arm check of its OWN inside the bounds — it is used, under that account's name. What is not yet OBSERVED: the ACL design rests on Microsoft's documentation (P54) until the two-account probe on the Windows leg (C4-08a) and `SCHOOL-PC` with domain and Entra accounts; if that probe fails, the kit must not ship with a shared kit root — the coder stops and reports. **Revision 7, owner answers 2026-12-06 (OQ-C4):** a skip's camera-only record takes part in the same race and is copied like an arm check, so after any account's skip every account runs with the uncalibrated arm model and the tower guard's uncalibrated (larger) residual until an arm check newer than the skip exists — the conservative side; the amber skip warning and the kit line say so on every account (C4-11, RC-6) |
| K23 (2026-12-25) | The window speaks to WebView2 by the numbers of its methods (`webview2_com.py`): a mistake there ends the process instead of raising an error | Medium | The four mistakes that kill cannot be made (nothing is given back, nothing of ours is freed, what was only lent is refused after its call, the table is generated and held to Microsoft's header); the station outlives the window and saves the recording; C7-01's launcher says so and offers to open it again; any rule of the page that cannot be set costs the page (`unlocked`); from C4-12c on such a mistake costs the window and not the host; the way back to a C# window is named in §5 with its trigger |
| K24 (rev. 4) | Generation directories (C5-05) change what „the dataset's folder" is on Windows, and a dataset name becomes a directory at four places of the code, not one (§10 item 40): a reader that still joins `<root>/<name>` itself reads nothing or a stale generation | High for C5-05 (it is that package's largest part) | the entry points are named and each calls `dataset_paths.dataset_dir`; the six sibling helpers key on the logical name; **the layout can be switched on under POSIX by a test seam, and the server suite's Daten tests and both smokes run a second time with it on the Linux leg** — a missed reader fails there, long before Windows; with the seam off the POSIX layout is byte-identical to today's; that the four are ALL the entry points is PLAUSIBLE until that run. If it does not go green inside the package, the coder stops and reports. S10 also records the junction shape (§5) |
| K25 (rev. 4) | The proof on every pull request (owner R13) costs runner minutes, and a private repository's runners have 2 vCPU | Low | C4-01 names the budget: timeouts 60 min (Linux leg) and 90 min (Windows leg, per base); ESTIMATED about 30 billed minutes more than today for a pull request that touches neither `native/**` nor the server, about 130 for one that does, plus what later packages add to the two legs (the smokes about 6 minutes per leg, the code smoke about 4, the reference re-check about 10 when it runs); the first three runs' measured durations replace the estimates in `native/ci/README.md`. The Windows leg runs only for `native/**` and the server package (R13's two paths). The workflow is written once: a leg near its timeout is a finding for the owner, since shards are a workflow edit |
| K26 (rev. 4) | A pilot PC whose Smart App Control or AppLocker state changes AFTER install blocks an unsigned module at the next start | Medium (accepted with R10) | a child that Windows refuses to create under an application-control policy is reported as `POLICY_BLOCK_DE` (one German sentence naming Smart App Control or the school's policy and the IT sheet's paragraph), never a traceback; `--selftest` (every compiled module of every site directory) runs at install and at the first start of each new version, and a failing one falls back to the previous version; the per-PC sheet records the state at install (C7-01). A module blocked only at a later start surfaces through the same sentence when its process fails to start — which module is then in the log only. Revision 7: Microsoft documents that evaluation mode can switch to enforcement on its own and that a user can now switch it on without a clean install, so the host reads the state at EVERY start (C7-01) and names it before a child fails. **Decided, owner OQ-C2 (revision 7, owner answers 2026-12-06):** the precondition is „off"; an unsigned build refuses to start (`SAC_BLOCKS_PILOT_DE`) whenever the start's read proves „on" or evaluation, and the per-PC sheet says that switching Smart App Control on stops EduBotics until a signed release exists |
| K28 (rev. 7) | The scheduler differs by rclpy release (Windows base 7.1.4, Pi 7.1.11, dev image 7.1.13) and the default group's starvation race by CPython version (3.12: the timer wins; 3.13: the service wins, same code) | Medium | the reference fixtures record the image's rclpy version and the scheduler files' sha256 (A6); `r01` records `service_calls_done` and never compares it; IDEA-C1 (ADOPTED, revision 7, owner answers 2026-12-06; proven at C4-04) vendors the reference image's release; behaviour under contention is measured on `SCHOOL-PC`, never assumed equal |
| K29 (rev. 7) | Camera views over HTTP/1.1: each `<img>` MJPEG stream holds one of the browser's ~6 connections per host, WebKit does not close a removed image's multipart connection (bug 23402, open), and a silent stream raises no `onerror` — **the cause of today's freeze, found and fixed in 2.41.9 by the page's stream reader (`useMjpegStream`, KNOWN-ISSUES)**; what stays: the per-host connection cap and C4-06/C4-07's relay rules (6b, 13) (revision 8) | Medium | IDEA-C3 item (0); C4-06 6b and C4-07 13 (no per-session cap that closes a stream, revision 8); the `IPAD` and `SCHOOL-PC` soak |
| K30 (rev. 7) | iPad Safari after a screen lock: WebKit bug 308073 (open, iOS 26.3) reports that a new `ws://` connection to a LAN IP stays CONNECTING until the page is reloaded — the lan zone could show „Getrennt" after every lock | Medium | C7-03's checklist gains „lock the iPad for 2 minutes mid-session; rosbridge reconnects without a manual reload"; if it fails, a reload after N failed reconnects on a lan page is a new named React change (RC-16), because `rosConnectionManager.js` is outside C7-03's `files.may` |
| K31 (rev. 10) | C5-00 moves the engine lock to LeRobot 0.6.1 while training and inference stay on 0.5.1: a later 0.6.x/0.7 recorder change could write what 0.5.1 cannot train | Medium | the cross-version fence (the 0.5.1 trainer trains, the API's preflight accepts the native recorder's fixture) on every proof run; Rule §5 as the owner amended it allows the gap only while the fence passes |
| K32 (rev. 10) | C4-10c's Media Foundation reader is ≈ 700–1000 lines of ctypes COM with Windows-only tests | Medium | it ships behind the same process interface with OpenCV as the default; its default flips only after HC-1, HC-2, HC-4, HC-5 and HC-8 pass on `SCHOOL-PC`; PyAV `dshow` is the next rung |
| K33 (rev. 10) | One rail message per move (C6-01b) makes a stop depend on reaching the board: without a fallback a lost stop would let the arm finish the whole move instead of ≤ 1 s | Medium | the stop rides spec B's priority lane, which never answers it `busy`; a stop that is refused or times out is followed, inside `chunked_publish` and so for every caller, by one hold at the commanded point; a dead link is stopped by the board's heartbeat watchdog within 1.0 s, decelerating on the path. The residual: a link that keeps sending heartbeats yet delivers neither the stop nor the hold — no known failure mode of spec B's arm link |
| K27 (rev. 4) | The detector in the native app is `pupil-apriltags 1.0.4.post11`, in the WSL product `1.0.4` (no cp313 Windows wheel exists for it, P35) | Low | the real-detector tests and the calibration goldens run on post11 in the native proof from C4-01 (`EDUBOTICS_REQUIRE_PUPIL=1`); a golden that moves is a finding for the owner before any kit is calibrated natively. That the two builds detect alike is PLAUSIBLE (same upstream C library release line) until that run |

### 12.2 Seam points with spec B and spec A (state after spec B's revision 4, 2026-11-28)

| # | Point | State |
|---|---|---|
| M1 | Test location: B's tests in `robotis_ai_setup/tests/test_native_*.py`; C's in `native/tests/` (pytest) | Both stand. C's bridge file and C4-0R's test follow B's naming so today's job runs them. No file overlaps |
| M2 | What `traj` accepts | **Settled** (SPEC-B §8.6): the driver's `_trajectory_cb` rule. C delivers `rail_messages_v1.json` in C4-0R, first and without a gate, because it is B13's gate |
| M3 | `setpoint()` only in mode `setpoint` | Adopted; see M18 for the stream watchdog. Revision 6 (owner MD1/MD2, 2026-12-02): `setpoint(q, v_ff=None, span_s=0)` — C4-09 sends the next row's slope; spec B validates it (R0–R4) and interpolates on the board |
| M4 | The heartbeat's source and rule | **Settled** (SPEC-B §8.5) and built exactly so in C4-09: 20 Hz, own MutuallyExclusive group, main executor, only while `_sensor_alive_mono` is younger than 0.25 s. C fences the thread budget with a table, scenario tests, a saturation test and a GIL probe; no reserved worker, no priority |
| M5 | Proximity for `teleop_on` covers all six joints | Adopted: the sync glide's target includes the mapped leader claw value |
| M6 | Paths C will move | **Settled** (SPEC-B §8.8). C7-06 moves the driver files WHOLE and carries `native/protocol/reference_paths.py`, `tools/feetech_provision.py`'s `sys.path` line and the tests' `_DOCKER` paths. Revision 1 would have deleted the node class inside the moved file: withdrawn |
| M7 | Spike workflows | Revision 4 (owner R13): C's proof is ONE workflow on `main`, `.github/workflows/native-proof.yml`, called by `ci.yml`; `spike/c-**` pushes and dispatches still start it. No copy of it exists anywhere. Spec B's own spike workflow is untouched |
| M8 | Runner `windows-2025` | Adopted |
| M9 | Clock mapping of the board sources | **Settled, not as I proposed** (SPEC-B §8.7): `ClockMap` unchanged, fed the arm link's `arrival_mono_ns` and `board_us`; the leader's mid-point directly. C's placement inside that rule: the unchanged `ClockMap` instance lives in the arm bridge, `/joint_states` and `/leader/action` carry the result as their header stamp (engine-monotonic seconds), and `Communicator` appends such a sample with arrival = time = that stamp. Spec B's test 3b is unaffected. For spec B to know: those two topics' stamps are no longer wall time |
| M10 | Who starts the arm link, and scans with the robot tier down | The station starts it — first, with one end of a pipe pair it created; the robot tier gets the other end — and restarts the two **as a pair** (M21). A scan with the tier down and owner R7's fallback use a short-lived arm-link process paired with the station itself |
| M11 | Firmware update: consent and "arm laid down" are the engine's; the allowlist | Adopted in C7-02; the allowlist is generated from the owner-signed `SIGNED-MANIFEST.json`. Revision 4: the call is streamed (M29), started only from the PC's own window (owner R12), and shown by the System page's card (RC-14) |
| M12 | Shared documents | `CLAUDE.md` (K10); `native/KEYS.md`: C7-02 writes only the section spec B reserved |
| M13 | Spike S14 | Dropped by spec B (owner Q-C3); no package of C waits for it |
| M14 | The fixture's outer shape | **Settled** (SPEC-B §8.6): B13's reader takes exactly C's shape — a non-empty JSON array, the five keys, integer `sec` / `nanosec`, six finite measured values, a real boolean `torque_on`; the meta file is not read — and requires one message over 60 points, one single-point message and one with `torque_on: false`. C4-0R's acceptance names all three |
| M15 | `traj(…, purpose=…)` | The bridge cannot tell a jog from a replay or a program on the rail: every rail message is `program`; only the bridge's own home glide says `home`. Spec B calls the field diagnostic only |
| M16 | The leader's limp check (`leader_fingerprint` / 209 `max_torque`, 218 `torque_limit_ram`; `leader_torqued`) | Adopted: shown through C4-09's generic sentence path; activation and `leader-enable` fail with spec B's sentence in C5-02; C never writes the leader |
| M17 | The pilot firmware artefact | Adopted (SPEC-B §8.1): C7-01 embeds the `--channel pilot` image named by `SIGNED-MANIFEST.json`; gates `B-FIRMWARE-ARTIFACT` and `OWNER-FW-CI`. In spec B's final plan the first release-signed image and its upload are its release gate `PILOT-FW-1` (after B18 and `OWNER-FW-CI`) — that is what `B-FIRMWARE-ARTIFACT` waits for; before it a kit runs spec B's reproducible `prod` build flashed by esptool and the app embeds nothing |
| M18 | SETPOINT across Cloud-Inferenz's holds (up to 15 s) | **Settled, not as I proposed** (SPEC-B §8.10): SETPOINT has no stream watchdog; the heartbeat watchdog guards it and latches `setpoint_lost` 1.0 s after heartbeats stop. C4-09 drops its idle mode switch. The latch ENDS the cloud run (C4-09: one default-group one-shot → `_end_inference`, a German sentence, no automatic `clear_latch`) — decided by the conductor, **confirmed by the owner on 2026-11-25**. Revision 4, from spec B's final general rule: every other latch set during a run ends it the same way with its own sentence (M27) — **confirmed by the owner on 2026-11-29, R18** |
| M19 | `heartbeat()` must return without waiting for the arm-link process | **Settled** (SPEC-B §8.9): `heartbeat()` and `setpoint()` never block and never raise; `True` / `False`; code 69 `armlink_gone` through `on_link_state`; request methods wait at most 2.0 s. C4-09's adapter has no drop layer and its budget table uses 2.0 s for a link request |
| M20 | Where the signed pilot binary is fetched from, and its file name | **Settled** (SPEC-B §8.11): release `hat-a-fw-b<n>`, asset `edubotics-hat_a-prod-b<n>.bin` in the public release channel, uploaded by the owner; `firmware.pin` is exactly `none` or the build number; the URL is derived; the build calls spec B's `fwcheck.verify_signed_image`, never a check of its own (C7-01) |

**Spec B's revision 4.** Every term below is taken from `scratch/fold-seam.md` (status FINAL after spec B's
own independent check; re-read on 2026-11-29 after its last change at 11:43, whose seven changed values
and rules — the 120 s hello wait, torque mask 0 for an update, the two added `clear_latch` keys, the
idle torque-off's trigger, „every latch ends TELEOP or SETPOINT", the 10 s state ring, `PILOT-FW-1` —
are each applied below; where the file and SPEC-B §8 ever differ, §8 wins). None is "pending".

| # | Point | What spec C does with it | Where |
|---|---|---|---|
| M21 | IPC: one pre-connected duplex pipe per arm-link process, created by the station (`multiprocessing.Pipe(duplex=True)`), the end handed down by inheritance and named in argv (`--ipc-handle <int>`); no name, no listener, no authkey; one client per process, restart as a pair | the station creates the pair, starts the arm link first, then the robot tier with the other end, then closes both of its own copies (else a dead peer is never seen); the tier uses `ArmLinkClient.from_handle`, the station's short-lived client `from_connection`; `spawn_child(inherit_handles=[h])` is the one place a handle is inherited. The arm link waits `IPC_HELLO_WAIT_S` = 120 s for the FIRST hello (final value; a begun frame has 2 s; exit code 4 otherwise): the tier's `bootstrap` connects before it imports the node, and an exit 4 is a failed start of the pair | Appendix 4 B1.3; C4-05, C4-08a, C4-09 |
| M22 | `boot_id` in HELLO_ACK and in every `FollowerSample`; event `boot` before the first sample of a new `boot_id` | the arm bridge replaces the follower's `ClockMap` on (a) another `boot_id`, (b) a lower `board_us`, (c) the follower leaving `ok` and returning; the recorder sees a source gap, never a time that runs backwards | C4-09 (`state.py`), C5-01 |
| M23 | Latch `RESTART_HOLD` (clear key `'restart_hold'`, event `restart_hold` 123) after a boot that adopted a torqued arm | activation state `failed` with spec B's sentence; cleared only inside the student's activation, like every latch; the station does nothing by itself for an arm found torqued at app start (decided by me, §12.3) | C4-09, C5-03 |
| M24 | Samples with a non-zero `missed_mask` are never delivered; `stats()['partial_samples']`, `Health.partial_samples` | the bridge publishes nothing for them (a follower gap, which the recorder's existing gap rule judges); the count is `/status.arm.partial_samples` and, when it rose, one English log line | C4-09 |
| M25 | CONFIG is sent once per `ArmLinkClient`; the arm link re-applies it after every board session | C5-03 sends each `config_tighten` once at robot-tier start and never again after `boot` (FX-E8, as spec B folded it) | C5-03 |
| M26 | Collision: latch `COLLISION` (clear key `'collision'`), event `collision` (110); in TELEOP `on_teleop_state(LOST, 'collision')` | revision 3's `COLLISION_HOLD` / `collision_stop` are renamed; the recovery flow is unchanged | C5-03 |
| M27 | BOOT key (owner R4): latch `STOP_KEY` (clear key `'stop_key'`), event `stop_key` (121), `clear_latch` refused `stop_key_held` (35) while pressed. **General rule (final): EVERY latch set in TELEOP or SETPOINT ends that mode** — `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key` → HOLD in that cycle, later setpoints refused `latched`, in teleop `on_teleop_state(LOST, <that code>)`. `clear_latch` has ten keys (`runaway` and `servo_torque_lost` added; `bus_fault` clears itself) | each ends what owns the arm (a program, a jog, a replay; a cloud run through the one-shot of M18) with spec B's sentence for that code; teleop reads `LOST` with the code, the bridge stops publishing `/leader/action`, so a running recording ends by the recorder's own source-stop rule; cleared only by the student's activation (or `leader-enable`), with exactly the keys of the latches that are set; an activation while the key is pressed fails with the sentence of `stop_key_held` | C4-09, C5-02, C6-01 |
| M28 | Torque off after `T_IDLE_TORQUE_OFF_S` = 300 without a heartbeat while a servo is believed torqued or last read `Torque_Enable 1` (owner R5; final trigger wording — revision 9: 300 s after the later of the last heartbeat and the last successful ENERGISE, owner R5 as reworded by D1 on 2026-12-08, a refusing servo asked again once a second, spec B appendix protocol §5.5): latch `IDLE_TORQUE_OFF`, event `idle_torque_off` (122); the latch clears on the next successful `energise()` or by `clear_latch` | a returning engine reads the latch from STATE: activation `failed` with the latch's sentence, NO automatic energise (the activation energises); the dead-tier path of owner R7 relies on it as the floor when the station itself is gone | C4-09; Appendix 4 B1.4 |
| M29 | `firmware_update(image, sha256, build_number, progress_cb)` streamed, `FW_UPDATE_TIMEOUT_S` = 120, update-only session, `DFU_CONFIRM` sent by the arm link; refusals `dfu_rejected` (36), `update_only_session` (38), `wrong_variant` (37), event `dfu_aborted` (124) | C7-02's job thread (never the heartbeat group, never `REQUEST_TIMEOUT_S`); progress to `/firmware/update/status/<id>`; C asks for „Arm abgelegt" and calls `torque_off()` first — the board's final precondition is torque mask 0 in EVERY state (a held arm, an idle HOLD included, is refused `dfu_state`), so C never starts an update on an arm that is only holding; C sends no confirm; every refusal through the generic sentence path | C7-02; Appendix 4 B4; RC-14 |
| M30 | A V1 without a leader (owner R6): `on_link_state(leader='absent', code='leader_absent')`, events `leader_ok` (not displayed) / `leader_lost`, `teleop_prepare()` → `code='leader_absent'`, `teleop_on()` → `leader_absent` | `hardware_ready` needs no leader; activation is `home` only and ends `active` with teleop off; `has_leader` in `/roboter-studio/status` follows the arm link live; `leader-enable` answers 409 and START_RECORD is refused with `LEADER_MISSING_START_DE` | C4-08a, C4-09, C5-01, C5-02 |
| M31 | Boot energise (spec B §8.3): physical `edge`, `wrongway`; retryable `read`, `read_after_energise`, `not_probed`, `busy`; waiting `provision_fault` (+ sub-code), `bad_mode`; energise again each time the probe heals | the bridge's boot retry is 3 attempts 1.0 s apart for the retryable codes only, shows a physical code at once, waits on a waiting code and energises again when `kernel_state` leaves PROVISION_FAULT / BUS_SILENT into LIMP, until the first activation; activation is refused until one energise succeeded | C4-09 |
| M32 | New refusals `link_stale` (34), `traj_too_large` (71), `leader_out_of_range` (72), `port_silent` (73), `teleop_prepare_stale` (65), `challenge_expired` (39), `schema_mismatch` (70); event `ipc_overflow` (125, not displayed); `Health.ipc_dropped`; the `displayed` flag in `codes.py` | no code is special-cased: every displayed code goes through C4-09's one sentence path, every non-displayed one is logged in English only (`test_arm_bridge_events.py` iterates every code spec B marks as displayed, so a code spec B adds later needs no edit here). `port_silent` is the scan's „anderer USB-Anschluss" answer; `link_stale` and `traj_too_large` refuse a rail message with their sentence and the running motion goes on | C4-09, C4-08a |
| M33 | `ArmLinkClient.read_state_ring()` (optional for C): the board's last 10 s only — a short absence such as a robot-tier restart, never the 5-minute torque-off, which is known from its latch | not used this round (§5 names the trigger) | §5 |

**Spec B's revision 7** (`docs/spec-b-verify@35e37d53`, `VERIFY-B-2026-12-02.md` §6; each item checked against its
text before it was folded):

| # | Point | What spec C does with it | Where |
|---|---|---|---|
| M34 (S1) | The arm link clamps every setpoint like today's driver (`_write_targets`) and sends a row whose slope the board would refuse (R1 beyond V_j, R2 a span outside 5–100 ms, R4, non-finite) as a rest frame at the clamped `q`, counted `sp_slope_dropped`; never a dropped row (§8.3, B13; its C31, C32) | C4-09 judges no slope and clamps nothing: every 2-point message is `setpoint(q_rad, v_ff, span_s)` unchanged; revision 6's pre-refusal is withdrawn | C4-09, C5-07, §3.2 R-5 |
| M35 (S2) | A malformed inference rail message (more than two points, a first point not at 0 among two, a non-increasing time step) — spec B's owner question O-V2 = OQ-C5, answered „yes" on 2026-12-06 | sends nothing and ends the run once through the one `_end_inference` with `CLOUD_BAD_ACTION_DE`; a one-point message stays a rest frame (revision 7, owner answers 2026-12-06: no longer conditional) | C4-09 |
| M36 (S3) | HELLO_ACK `features` (bit 0 = `BP_TRACKER` compiled on) in `firmware_info()`; `config_tighten('tracker_scale_pct', 20–100)`, effective only with the tracker on (its O-V5) | a teachers' limit control is a §5 non-goal until the tracker is on; then shown only while bit 0 is set; both go into MD9's executor stamp | §5, C5-01 (deferred stamp) |
| M37 (S4) | `client.stats()['sp_slope_dropped']` | one English log line per 10 s when it rose | C4-09 |
| M38 (S5–S7) | `leader_stamped=True` matches §8.7; C4-0R's schema equals B13's reader (the V1's 2-point inference messages go to `setpoint`, not to `traj` parity); the System page's SW1 texts | no change | — |
| M39 | `I_SETPOINT` = `seq u32, q f64[6], v_ff f64[6] (rad/s), span_us u32` (its C35) | the adapter passes the slope through; nothing converts in C | C4-09 |

**Spec A.** (1) C4-00 is built on WP-A8 and composes with it without editing a line WP-A8 wrote:
in `release.yml` it adds one output line and one step (after WP-A8's `mode` step) to
`version-preflight`, appends one line to `docker`'s `if:` and adds one job. In the shared test file
`test_deploy_approval_gate.py` WP-A8's functions and its maintenance arrival stay; its two `main`
arrivals (every job runs) are replaced by the cloud-only arrivals, because that is the behaviour
the owner changed. (2) Spec A's D-A3 puts
each account's WSL disk at `%LOCALAPPDATA%\EduBotics\wsl`; the native app therefore keeps out of that
folder altogether (§10 item 16). (3) W6 stays on `main` for 2.41.x releases and no package of C
touches it, with one exception (revision 9): since C4-00's fourth
commit W6 refuses any version whose major is not 2, and C7-01 takes that guard over in its permanent form (the
same check, a reworded comment and message, a test with the first native VERSION); the native app is advertised by
C7-02's `publish-native-version.yml`. (4) Revision 4: owner R15's Dependabot edit lives in `main`'s `.github/dependabot.yml`
only (the file Dependabot reads is the default branch's); it makes the WSL ecosystems open their pull
requests against `release/2.41` and takes the frozen directories off `main`'s own list. Nothing on
`release/2.41` is edited by a package of C, and C4-00's legacy fence is RECORDED from the tag
`v2.41.9` (Q1-E), never from the branch head. Of spec A I read WP-A8, §12 and the decisions D-A3, D-A8, D-A12
and D-A13; of spec B, for revisions 2 and 3, the main file's §8 in full, B04, B10, B13, B14, §9,
§11–§13 and the code and watchdog parts of its protocol appendix; for revision 4 its published seam
terms (`scratch/fold-seam.md`) — spec B's own revision-4 text was still being written while I folded,
so I did not read it.

### 12.3 Owner questions

**Answered on 2026-11-25** (`SPEC-DECISIONS.md`); each is folded in where the last column says.

| Id | Answer | By | Folded into |
|---|---|---|---|
| Q-C1 | Yes: `main` stops building and tagging the WSL product; WSL fixes ship from `release/2.41` through spec A's WP-A8 | owner | C4-00 |
| Q-C2 | Inno Setup for both channels from one script; MSI only if a pilot school's IT asks | conductor | C7-01 |
| Q-C3 | No copy, upload first: there is no WSL data import | owner | C7-05 (rewritten), C7-06, §5, Appendix 3 and 4 |
| Q-C4 | Ed25519, the key created and held by the owner offline, signed by hand; no CI secret | owner | C7-02, `native/KEYS.md`'s reserved section |
| Q-C6 | `EDUBOTICS_REQUIRE_ACTIVATION=0` is not carried | owner | C4-09, Appendix 3 (retired rollback) |
| Q-C7 | Maintenance on a lan session: teacher or admin only — **amended by R12 (below)**: no maintenance on a lan session at all | conductor, then owner | C7-03, Appendix 4 |
| Q-C8 | No `ci.yml` change now; spike runs; asked again before C4-12 — **reversed by R13 (below)**; the gate `OWNER-CI-REASK` is gone | conductor, then owner | C4-01 |
| Q-C9 | A new Railway service that the owner creates | owner | C7-04 |
| Q-C10 | The licence review happens before any non-pilot distribution | owner | C7-01, C7-02's runbook, §5 |
| Q-C12 | Deferred to the removal gate | conductor | C7-06 (`OWNER-GO-REMOVAL`) |
| spec B's Q-B4 | The OMX train-and-run baseline is skipped; the V1's bar is the owner's judgement | owner | `TRIAL-PASSED`, C5-10 |
| Q-C13 | (b): a cloud-only release mode on `main` (W1, the trainer jobs, W2, W3 run; W4, W5, W5b do not) | owner | C4-00 (rewritten), C7-01, §5–§7, Appendix 3 |

**Answered on 2026-11-28** (`SPEC-DECISIONS.md` R6–R15, after the two reviews); each wins over
everything older in this spec.

| Id | Answer (owner) | Folded into |
|---|---|---|
| R6 | A V1 without a leader: activation glides to HOME and stays, teleop off; programs, jog, hand-guide and Cloud-Inferenz work; recording and „Leader an" are refused in German; `hardware_ready` needs no leader | C4-08a, C4-09, C5-01, C5-02; Appendix 4 B4, RC-6, RC-13, RC-15; §3.2 R-9; §7 |
| R7 | Robot tier dead or hung at „Stoppen" / app close: the station opens a short-lived arm-link client, reads the fall direction, shows today's tower question, then torque off | C4-09 (`edubotics_station/arm_fallback.py`), C4-08a (the supervisor), C5-04, C4-12; Appendix 4 B1.4; Appendix 2 T17; §7 |
| R8 | Kit state per PC under `%ProgramData%\EduBoticsStation\kit\`; personal data per account (refined by R17 below: the arm check in one folder per account) | Appendix 4 B6; Appendix 2 T5, T12; C4-08a, C4-11, C4-12, C7-01; §6 |
| R9 | `REST_POSE` in the contract block, outside `CONTRACT_NAMES` — **its placement amended by OQ-C6 (revision 7, owner answers 2026-12-06): BELOW the block, like `HANDHELD_BOARD`, still outside `CONTRACT_NAMES`** | C5-04; Appendix 2 T8, T22; §6; P39, P66 |
| R10 | Unsigned pilot; Smart App Control / AppLocker checked and recorded per PC; `--selftest` imports every compiled module; python.org's PSF-signed 3.13 embeddable build while unsigned, python-build-standalone with the first signed release — **amended by OQ-C1 and OQ-C2 (revision 7, owner answers 2026-12-06): one base, python-build-standalone ≥ 3.13.18, signed or not; the precondition is Smart App Control „off", read at every start** | C4-01 (`python.pin`, since 2026-12-06 one base), C4-13 (`docs/NATIVE-SCHOOL-PC.md`), C7-01; K21, K26; §7 |
| R11 | Two Ed25519 keys, both embedded; every manifest field signed incl. `issued_at`, `expires_at`, `min_version`; Inno Setup's licence checked and recorded | C7-02, `native/KEYS.md`'s reserved section, C7-01 (`OWNER-INNO-LICENCE`); §7 |
| R12 | iPad: pairing by the QR code shown at the PC; factory reset, app update and firmware update only from the PC; the firewall rule scoped and removed at uninstall | Appendix 4 B2, B4; C7-03, C7-02, C7-01; RC-7, RC-14; §7 |
| R13 | The native proof runs in CI on `main` from C4-01 (pre-approved CI edit, exactly this one) | C4-01 (C4-01b merged into it; the workflow written once, three jobs, R13's two paths; later packages add tests, never jobs); §4.1 T-WIN, `PROOF-RUN`; §7 |
| R14 | No time limit in the native rosbridge subset; an INTENTIONAL difference from rosbridge 2.4.2; calls awaited without a bounded pool | Appendix 1 A5 rows 5, 15, A7; C4-06; §10 item 25 |
| R15 | Dependabot across `main` and `release/2.41`; the `GUI_VERSION` drift guard re-keyed (pre-approved CI config edit, exactly this one) | C4-00 (edits 7, 8), C4-01, C7-06; §7 |

**Answered on 2026-11-29** (`SPEC-DECISIONS.md` R17, R18):

| Id | Answer (owner) | Folded into |
|---|---|---|
| R17 (answers OQ-1; refines R8) | Option (d): one calibration folder per Windows account inside the kit root (`…\kit\calib\<sid>\`, writable only by its creator through the folder's ACL); the kit uses the newest admitted arm check of any account and the System page names whose it is (from the file's NTFS owner). No elevation; nobody can alter another account's file. A forged file of one's own still carries the author's name | Appendix 4 B6 (the layout, the two ACLs, the trust rule, the selection), B4 (`/status.kit`, the reset), RC-6 (the kit line); C4-08a (`edubotics_proc/kit_calib.py`, the account's folder, the two-account probe), C4-11 (`admit_arm_check`), C4-12 (the host creates nothing there), C4-01 (the Windows leg's one administrator step), C7-01 (the installer applies the ACLs; uninstall); Appendix 2 T12; Appendix 3; §6, §7, K22; P54 |
| R18 (confirms my extension of M18) | Every latch the board sets during a cloud run (`setpoint_lost`, `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key`, `idle_torque_off`) ends it at once through the one `_end_inference` with the latch's German sentence; the student activates again | C4-09 (summary, acceptance 4b); §3.2 R-15; §6; §7; K20; M18, M27; Appendix 3 |

**Answered on 2026-12-06** (`SPEC-DECISIONS.md`, „Final verification answers (owner, 2026-12-06)"; revision 7, owner
answers 2026-12-06). The owner answered OQ-C1 … OQ-C4 one by one and everything else „all recommended"; each answer is
the verification's recommendation (its evidence: `VERIFY-C-2026-12-02.md` §7) and wins over everything older in this
spec. Where a folded default differed, the text is brought to the answer.

| Id | Question (revision 7, 2026-12-02) | Answer (owner, 2026-12-06) | Folded into |
|---|---|---|---|
| OQ-C1 | Move the pilot's interpreter to python-build-standalone ≥ 3.13.18 now (python.org ships no 3.13 Windows binary after 3.13.17; 3.13.18 is an expedited `ssl` security release)? | **Yes**: one base, python-build-standalone ≥ 3.13.18, moved with every 3.13 security release, signed or not; the `pilot` row of `python.pin` and the „signing off ⇔ pilot" rule go (amends R10's interpreter half) | C4-01 (the pin, the proof workflow's one base, acceptance 4 and 8), C7-01 (summary, the VC++ paragraph, acceptance 11), C6-02 (the AF_UNIX note), C7-11; §3.1 S7/S8, §6, §10 items 33 and 56, K21; Appendix 1 A4; Appendix 3 |
| OQ-C2 | Narrow R10's pilot precondition from „Smart App Control off or in evaluation" to „off"? | **Yes**: „off" only, checked at every start; the per-PC sheet says that switching it on stops EduBotics until a signed release exists; bringing Artifact Signing forward is worth considering (not decided) | C7-01 (the precondition, the installer's and the host's refusal, acceptance 11 and 14), C4-13 (the per-PC sheet), C7-03 (the IT sheet); §6, K26 |
| OQ-C3 | Keep 2.41.6's one-variable rollback `EDUBOTICS_RECORD_RULE=phase` on the native app? | **No** (the folded default): RETIRED in `robot_env.py`, the native app records `grid` only; `SlotSampler` stays untouched (2.41.6's N5 removes it later); dataset D4 keeps the rollback for today's product | C4-08a (acceptance 4), C5-01 (no `SlotSampler` change); §2, §15 IDEA-C2; Appendix 3; Appendix 4 B6 |
| OQ-C4 | Should a skipped arm check act KIT-WIDE instead of T24's per-account rule? | **Yes**: the newest admitted record of EITHER kind (an arm check or a skip's camera-only record) of any account wins; a copied camera-only record keeps the tower guard on the uncalibrated (larger) residual (replaces T24's per-account rule for the native app) | C4-11 (the selection, the camera-only admission, `/status.kit`, the tests), Appendix 4 B4, B6, RC-6, Appendix 2 T24; §6, K22 |
| OQ-C5 | = spec B's O-V2: end a cloud run on a malformed inference rail message? | **Yes**: more than two points, a first point not at 0 among two, or a non-increasing time step → nothing is sent and the run ends once through the one `_end_inference` with `CLOUD_BAD_ACTION_DE`; a one-point message stays a rest frame (Rule §2's existing end rule for a malformed chunk) | C4-09 (summary, acceptance 4 — no longer conditional); §6, §12.2 M35 |
| OQ-C6 | `REST_POSE` below the contract block, like 2.41.4's `HANDHELD_BOARD`, instead of inside it? | **Yes**: below the block; the block and its sha256 stay untouched; still outside `CONTRACT_NAMES` (amends R9's placement) | C5-04 (no block re-pin, no test rewrite; P66); §6, §10 item 30, the fences; Appendix 2 T8; Appendix 3 |
| OQ-C7 | Fix two bugs of TODAY's product on `release/2.41`: the Startseite hero's stream URL and the Kamera-Tafel preview's QoS? | **Yes**: drop `encodeURIComponent` in `RobotHero.jsx::streamUrlFor` now, the preview's QoS once rig gate RG-2H confirms it; through the usual release steps, each asked first | not spec C's work. **Superseded by Q1-E (revision 8):** both fixes shipped from `main` before the cut — 2.41.7/2.41.8 publish the preview RELIABLE, 2.41.9 sends the hero's topic raw (one builder, `utils/mjpegStream.js::videoStreamUrl`) —, so the two INTENTIONAL entries are gone (Appendix 1 A7); §10 item 53 |

Answered with them: **IDEA-C1 is ADOPTED** with the five conditions of §15 (four files vendored unchanged from the
reference image's release, 7.1.4 today; R14 judged by `ended_by_shutdown` on both sides; the thin layer's
`WaitSet.wait` untimed behind a `time.sleep` deadline thread; no claim of identical behaviour under contention).
C4-04 builds and proves them; a condition that fails there comes back to the owner. And a **one-day C# WebView2 host
spike** runs before C4-12, as an optional step with no gate (C4-12; §5's exit ramp).

For the record, OQ-1 as it was asked on 2026-11-29 (answer: (d), R17):

| Id | Question | Options | Folded default | Why it needs the owner |
|---|---|---|---|---|
| OQ-1 | With kit state per PC (R8) every account of a PC can write `arm_check.json`, and the arm model and the tower guard read it. `admit_arm_check` (C4-11) refuses a file outside the arm check's own parameter bounds (joint offsets ≤ 3°, axis tilts ≤ 1.5°, the mount, the droop envelope, finite numbers; `store.read` adds the contract hash, the profile and the image size), and the mat check at every start compares the stored camera and tower pose with the live tags. What remains: a hand-edited file INSIDE those bounds is indistinguishable from a real arm check of a badly assembled arm, and it can put the believed arm several centimetres from the real one (one joint offset of 3° is about 18 mm at the V1's 0.34 m reach; three offsets together more). The tower guard's calibrated residual (13.0 mm on the V1) assumes a truthful arm check and does not cover that. Before R8 a student could only spoil their own account's calibration; now it is the next student's too, silently. Is the folded default enough? | (a) the folded default: re-gate at every robot-tier start, and the System page's kit line names when and under which account the stored arm check was created (`created_utc` and the file's owner — who created the file; an edit in place does not change it); (b) only an elevated task writes the arm check (a standard user cannot edit the file; needs an installer-registered task and decides who may calibrate — a classroom-process change); (c) the arm check stays per ACCOUNT (each account calibrates once per kit; contradicts R8 for this one file); (d) one calibration folder per account inside the kit root (`…\kit\calib\<sid>\`, writable only by its creator through the folder's ACL), the kit uses the newest admitted arm check of ANY account and the kit line names whose it is from the file's NTFS owner — no elevation, nobody can alter another account's file, a forged one carries its author's name; it does not stop a student from writing a forged file of their own | (a); my recommendation for the first school with shared accounts is (d) | it is the tower guard's input (Rule §2 surface) on a shared PC; (b) and (c) change who calibrates and how often, (d) changes the kit folder's layout and its installer ACL |

For the record, Q-C13 as it was asked in revision 2:

| Id | Question | Options | Recommendation (not taken) | Why |
|---|---|---|---|---|
| Q-C13 | Between C4-00 and C7-01 `main` cannot tag, and a 2.41.x tag skips the trainer jobs: nothing can set `RUNPOD_TRAINER_IMAGE`. What if the trainer's handler or lock must change in that time? | (a) freeze the four trainer inputs on `main` for that window (a test enforces it; an emergency goes by hand: dispatch `trainer-image.yml`, set the variable with `--skip-deploys`, then W2); (b) give `main`'s `release.yml` a cloud-only mode in C4-00 (W1, the trainer jobs, W2, W3 run; W4, W5, W5b do not), which needs a version for such a tag and a larger CI edit beside WP-A8 | (a) | The trainer is no part of this plan; (b) enlarges the CI change the owner approved with Q-C1 and puts a second mode, beside WP-A8's, into the pipeline that writes production |

**Decided by me in this revision, listed so the owner can overrule them:** the old product is
detected by reading two registry keys and one file's existence, never by starting `wsl.exe` (C7-05);
no installer page for the notice; the native data root, install directories and `AppId` are separate
from the WSL product's (C7-01); two early packages were added (C4-0R for spec B's gate, C4-05b for
the smokes C4-00 takes from `main`). In revision 3: the cloud-only mode is decided by a committed
marker `.github/release-mode` (not by a VERSION rule alone); `main`'s `VERSION` becomes `3.0.0` and a
cloud-only tag is `v3.0.N`; the cloud-only summary is a job of its own (`next-step-cloud`), so that
WP-A8's `next-step` is not touched; a `setpoint_lost` latch ends the cloud run in C4-09 through a
default-group one-shot and also sets the activation state to `failed`, so that only a student's new
activation clears a latch.

**Decided by me in revision 4, listed so the owner can overrule them** (each is a deviation from the
reviews' wording or a point they left open; §14 has the reason beside its fix):
1. F-8: ONE proof workflow on `main` (`native-proof.yml`, called by `ci.yml`), no copied file, and
   C4-01b is merged into C4-01 — a copy was the only reason both existed.
2. F-30: the lan zone binds a robot session to the pairing cookie AND the client's address, instead of
   a per-tab secret beside the cookie: a per-tab secret needs every fetch, the WebSocket and every
   `<img>`/`<video>` URL of the SPA to carry it — a header cannot ride an image or a WebSocket
   request, so it would have to go into URLs — which is a React change in `piAuth.js` and in the three
   stream builders. (Revision 4's first text also argued with Safari's reload after a sleep; the
   independent check pointed out that `sessionStorage` survives a reload of the same tab, so that
   reason is withdrawn.) The residual (another page in the same Safari on the same iPad) is stated in
   the IT sheet.
3. F-14: external links leave the window through the host's `NewWindowRequested` hook into ONE
   validating function (`external_links.open_if_safe`: `https://` only, a host, no credentials,
   printable ASCII, at most 2048 characters — the cloud's `legal_links` rules — then the default
   browser), not through a station endpoint: an endpoint that opens URLs is one more thing any page on
   the origin could call.
4. F-15: a scan while the tier runs is REFUSED with 409 and the stop key beside it (today's Pi
   behaviour), instead of a confirm dialog with a body key; `cloud_only` stays page state as on the Pi
   and is not stored by the station.
5. F-24: a refused recovery glide uses the collision modal's existing hint line and its existing
   „Trotzdem fortsetzen (Notentriegelung)" path; no new modal branch in React.
6. F-29: the firmware update is a card on the System page (RC-14), local zone only, not a host-native
   dialog — it needs the progress stream and the German consent text the page already has patterns for.
7. F-7: BOTH interpreter stages are staged and proven from C4-01 on, so R10's later switch is a pin
   change; `pynput` (required by LeRobot, used by nothing the app runs) is left out of the curated
   lock by name, with its two Linux build dependencies, and `test_stack_lock.py` asserts that no
   staged module imports it.
8. Seam: the station does nothing by itself for an arm it finds torqued at app start (spec B's
   `RESTART_HOLD` / the 5-minute rule of R5 are the board's; a new automatic torque-off or glide at
   start would be a third stop rule nobody decided).
9. The transcripts' reference image is the released amd64 tag `2.41.3` resolved to a digest (the
   release `release/2.41` is cut from), never `:latest`.
10. Windows keeps `REPLACE_RETRY_S` = 5.0 s for the pointer swap and names errors 5, 32 and 33 as the
    retried ones; anything else fails at once with `DATASET_FILE_BUSY_DE`.
11. R13, read strictly: the proof workflow is written ONCE (three jobs) and its Windows leg runs for
    exactly R13's two paths (`native/**`, the server package). The smokes, the code end-to-end smoke
    and the reference re-check are therefore TESTS under `native/tests`, not jobs; a change of the
    interfaces, of a smoke script or of the workflow alone starts only the Linux leg. If the owner
    wants the wider filter or separate jobs, that is one `OWNER-CI-EDIT`.
12. Spec B's final rule „every latch set in SETPOINT ends that mode" is answered by ending the cloud
    run for every such latch, not only `setpoint_lost` — **confirmed by the owner on 2026-11-29
    (R18)**, which adds `idle_torque_off` to the list.
13. A board restart while the app runs (`boot`, which spec B does not display) is told to the student
    with C's own sentence `ARM_BOARD_RESTARTED_DE` and sets the activation state to `failed`; a kit
    without a leader shows NO fault row although spec B's `leader_absent` has a sentence — that
    sentence appears only where the student asked for the leader.
14. C5-05 addresses a dataset by a logical path and a physical directory, with the entry points
    named and the layout testable on Linux by a seam; the junction shape is left to spike S10.
15. Inside owner R17 (the decision fixes the folder per account, „newest admitted of any account"
    and the author from the NTFS owner; these details are mine): the account's folder IS its
    `EDUBOTICS_CALIB_DIR`, so another account's arm check is used through a COPY in the own folder
    with a marker, and a marked copy is never a candidate; an older own original is moved aside, not
    deleted, when a newer one of another account wins; „newest" is what its account had seen when it
    measured (C4-11a, 2026-12-24; until then the file system's last-write time, and one more than 300 s
    in the future was not admitted); a squatted folder name costs a suffix
    (`<sid>.2` … `.9`) and nine of them refuse the start; a folder whose owner resolves to no account
    name stays usable; `kit\` itself gets a tighter ACL than revision 4 said (Users may create and
    modify files there but not rename or delete the folder); `kit.json` stays one shared file.

### 12.4 Tree check

`git status --porcelain` was empty when I started revision 1. During that run six tracked files
became modified by someone else (the owner's working tree): `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`,
`docs/KNOWN-ISSUES.md`, `physical_ai_tools/physical_ai_server/physical_ai_server/physical_ai_server.py`,
`…/workflow/autocal/service.py`, `…/test/test_autocal_service.py` (the arm-check stillness fix that
2.41.1 will carry, `SPEC-DECISIONS.md` Q1). Before and after revisions 2 and 3 the status shows
exactly those six and nothing else; HEAD is still `66382d27` on `main`. I modified no tracked file, staged
nothing, committed nothing, switched no branch. Everything I wrote is under
`docs/plans/2026-11-20-native-app-firmware/` (gitignored): this spec, its six appendices and
`scratch/architect-C/` (probes, logs, the revision-1 copies and the patch scripts of revision 2).

**Revision 4.** The tree moved twice while I folded (P50): I started on `fix/sigint-spin-race` at
`75f544d5` (one commit past `main`: the executor shutdown fix), and from 2026-11-29 the checkout is
`main` at `c34c142e` with that fix merged as PR #70 and release 2.41.2 tagged. This revision is written
against `c34c142e`; the one thing the move changed in the spec is Appendix 1's rule 2 and row R14
(§10 item 38). `git status --porcelain` at the end shows, inside the plan folder, my seven SPEC-C files
and — modified by others — `PLAN.md`, `SPEC-DECISIONS.md` and spec B's three files; nothing outside the
plan folder. (The plan folder's documents are tracked although `docs/plans/` is in `.gitignore`;
`scratch/` is not tracked.) While I folded R17 and R18 (2026-11-29) CODE and test files under
`workflow/autocal/` and `test/` became modified by another session (a camera-only record for a
skipped arm check, uncommitted and still growing; P55). I did not touch them; C4-11 names the change
as in flight, and whoever builds C4-11 must read `store.py` as it then is. I modified no code, no test, no workflow, no other document; staged, committed, pushed
and dispatched nothing; pulled no Docker image (P37 and P38 ran in images already on this machine).
What I wrote besides the seven files is under `scratch/fold-C/`: the revision-3 copies
(`rev3-copies/`), the patch scripts, the probes and their logs.

## 13. Revision 2: what changed (2026-11-25)

| # | Change | Where | Because |
|---|---|---|---|
| 1 | New package C4-0R: the rail-message fixture with its generator, schema and test | Appendix 5 | SPEC-B §8.6: it is an external gate of spec B's B13 and must not wait for any package of C |
| 2 | C4-00 rewritten: starts after WP-A8; ONE step after WP-A8's `mode` step; the conflict surface named; what stops on `main`; the trainer-input freeze (the refusal and the freeze were replaced in revision 3, below) | Appendix 5 | owner Q-C1; spec A's WP-A8 |
| 3 | New package C4-05b: the recorder and Daten smokes on the native stack (Linux); C5-08 reduced to the Windows legs | Appendix 5 | C4-00 takes the image smokes from `main` (K13) |
| 4 | C4-04: three runtime-only extension points and the foreign-thread publish rule | Appendix 5, Appendix 1 A1 | the arm bridge's timers must run on the node's executor without editing `main()` |
| 5 | C4-09 rewritten: the heartbeat exactly as SPEC-B §8.5; the thread budget and its tests; `traj(joint_names, points, …)` pass-through; `/joint_states` stamped with the mapped engine time; setpoint mode left on idle; one generic path for every displayed code | Appendix 5 | SPEC-B §8.3–§8.7 |
| 6 | C5-01 rewritten: `ClockMap` and `SourceHistory` untouched; engine-stamped sources; `leader_stamped` in the sampler; new failing test (CONFIRMED red today) | Appendix 5 | SPEC-B §8.7 and its correction C12 |
| 7 | C5-02: a leader that is not limp fails activation and `leader-enable` with spec B's sentence (codes 209, 218, `leader_torqued`) | Appendix 5 | SPEC-B §8.4, owner Q-B2 |
| 8 | C5-10 and `TRIAL-PASSED`: no OMX baseline, the owner's judgement, what the protocol records | Appendix 5, §4.1 | owner, spec B's Q-B4 |
| 9 | C7-01: the embedded firmware is the owner-signed pilot image named by `SIGNED-MANIFEST.json`, allowlist generated, gates `B-FIRMWARE-ARTIFACT` + `OWNER-FW-CI`; own `AppId`, directories and data root; `release.yml` keeps WP-A8's parts and the trainer jobs; the licence review is a release condition | Appendix 6 | SPEC-B §8.1, B10; spec A's D-A3; Q-C2, Q-C10 |
| 10 | C7-02: the manifest is signed by the owner by hand, the workflow only verifies; `native/KEYS.md`'s reserved section; the firmware allowlist; `docs/deploy/NATIVE-RELEASE.md` | Appendix 6 | owner Q-C4; SPEC-B §8.4 |
| 11 | C7-05 replaced: no import; a read-only detector, one status key, one card, the switch guide; no `wsl.exe` | Appendix 6, Appendix 4 | owner Q-C3 |
| 12 | C7-06: whole-file moves; spec B's `reference_paths.py`, the provisioning tool's path and the tests' `_DOCKER` carried; `pi_agent/` decided at the gate; depends on the notice having shipped | Appendix 6 | SPEC-B §8.8; Q-C12 |
| 13 | C7-03, C7-04, C4-01b, C4-12: the decided questions written in; `OWNER-CI-REASK` before C4-12 | Appendices 5, 6 | Q-C7, Q-C9, Q-C8 |
| 14 | Appendix 3: the activation rollback is a retired rollback with the owner's decision; the no-import row; three more unfenced invariants | Appendix 3 | Q-C6, Q-C3 |
| 15 | Appendix 4: the data root; the import routes removed; the notice's key and route; the firmware route and the `embedded` flag | Appendix 4 | Q-C3; SPEC-B §8.1 |
| 16 | Appendix 1: rule 4 (extension points), R6 and R17 | Appendix 1 | items 4–6 |
| 17 | This file: §3.1 (S14 and the stall bench gate nothing; the pilot artefact; the leader), §3.2 (R-3, R-4, R-12 settled; R-13 … R-15), the gate table, the index (44 packages), §5, §6, §7, §9, §10 items 14–21, §11 P19–P29, §12 | here | all of the above |

### Revision 3 (2026-11-25, final round)

| # | Change | Where | Because |
|---|---|---|---|
| 1 | C4-00 rewritten again: no refusal; a tag on `main` is a CLOUD-ONLY release (W1, W2a, W2b, W2, W3 run; W4, W5, W5b skipped). Decided by the committed marker `.github/release-mode` through one new step after WP-A8's `mode` step; `docker` gated with `client_build == 'true'` (fail closed); a new job `next-step-cloud`; `VERSION` on `main` becomes `3.0.0`, cloud-only tags are `v3.0.N`; no GitHub Release, so W6 cannot advertise one; the runbook section; the trainer-input freeze is dropped | Appendix 5 | owner Q-C13 = (b) |
| 2 | `test_deploy_approval_gate.py`: cloud-only arrivals with must_run / must_skip, an empty-output arrival, four review mutations, `test_a_cloud_only_release_cannot_run_w4_w5_w5b`, the executed `ReleaseProductIsDecidedByTheMarker` | Appendix 5 (C4-00) | the coordinator's test list |
| 3 | C7-01: replaces the cloud-only mode by the native mode (marker `native`, `native-build` takes `docker`'s whole `if:`, `next-step-cloud` deleted) | Appendix 6 | Q-C13 = (b) |
| 4 | C4-09: no idle `mode('hold')`; the board stays in `setpoint` for the whole run; a `setpoint_lost` latch or `armlink_gone` ENDS the cloud run through a default-group one-shot → `_end_inference` with `CLOUD_ARM_LINK_LOST_DE`; no automatic `clear_latch`; the activation state turns `failed`; new failing test | Appendix 5 | SPEC-B §8.10; conductor's decision |
| 5 | C4-09: `heartbeat()` / `setpoint()` never block (no drop layer in the adapter); request methods wait at most 2.0 s in the budget table; `armlink_gone` handled | Appendix 5 | SPEC-B §8.9 |
| 6 | C4-0R: the shape is confirmed by spec B; acceptance names the three kinds its reader requires (over 60 points, one point, `torque_on: false`) | Appendix 5 | SPEC-B §8.6 |
| 7 | C7-01 / C7-02: `firmware.pin` is `none` or the build number; the URL is derived from the channel and the manifest's `release_tag` / `asset_name`; spec B's `fwcheck.verify_signed_image` is the one check | Appendix 6 | SPEC-B §8.11 |
| 8 | This file: R-14 and R-15 settled; M14, M18, M19, M20 settled; Q-C13 answered; K18 replaced, K20 added; §5, §6, §7, §9; §10 items 19 and 22–24; P30–P32; Appendix 3 gains the cloud-only row | here, Appendix 3 | all of the above |

## 14. Revision 4 (2026-11-28/29): review fold

Two independent reviews read revision 3 (`REVIEW-C.md`, round 1; `REVIEW-C2.md`, round 2, which
adjudicated round 1 and merged both into 32 fixes, F-1 … F-32, its §5), and the owner then decided
R6–R15 (`SPEC-DECISIONS.md`). This revision folds every one of the 32. The ids in the second column
are the reviews' own (C2-… round 2, R1-… round 1); every round-1 finding the second review kept is
bundled into one of the 32 and is folded with it. **Count: 32 of 32 folded — 25 as written, 7 with a
deviation (F-7, F-8, F-14, F-15, F-24, F-27, F-30), none left out.** The deviations are also listed
for the owner in §12.3. After the fold ONE independent, read-only checker compared the seven files
with `REVIEW-C2.md` §5, R6–R15 and the seam terms; it found three fixes and two decisions only partly
folded (F-4, F-19, F-21; R6, R13) and a set of inconsistencies. Each finding was verified in the text
and is corrected; §14.4 lists them. Spec B then published its FINAL seam terms with seven changed
values or rules; §14.4 lists where each is applied.

### 14.1 One row per fix

| Fix | Bundles | Where it is folded | State |
|---|---|---|---|
| F-1 (blocker) the Daten sidecar has no owner and listens on every interface | C2-B1, R1-M2 | new package **C4-05c** (four additive edits in `daten/http_server.py`: `--host`, `--port`, `--native`, the internal header checked before the link token; `SidecarSupervisor` in the robot tier: 2.0 s respawn, back-off, `port` control event); Appendix 4 B1.1, B2, B3; C4-07 (proxy adds the header, 502 `sidecar_down` meanwhile); C4-08a (the three `HF_*` variables in the environment handed down); §2; §4.2; P33 | done. Added beyond the fix: on Windows the sidecar's socket is exclusive instead of `SO_REUSEADDR` (N11), and before C5-05 the sidecar cannot import on Windows — stated as one `platform_skips.json` entry (N7) |
| F-2 (blocker) the capture default cannot capture; start order; hand-over; probe reasons | C2-B2, C2-M14 | §3.1 row S16; C4-01 (a capture lock: `opencv-python==5.0.0.93`, `numpy==2.4.6`); **C4-10 rewritten** (own site directory, `cv2` ImportError → Media Feature Pack sentence, lives for the whole app session, serves scan / preview / probe / bridge with the hand-over rule); C4-08a (start order arm link → robot tier, whose `ready` carries `ingest_port` → capture `bridge_start`, re-sent after a tier respawn); Appendix 2 T1–T4; Appendix 4 B1.2, B4; C7-03 (the IT sheet's Media Feature Pack line, acceptance 12); P35, P36 | done. The probe's reason is passed through unchanged for all seven reasons of release 2.41.2 — two of them carry a measured rate, so a byte-equal copy was never possible (N8) |
| F-3 (blocker) a V1 without a leader | C2-B3 | owner **R6**. C4-08a (`hardware_ready` = follower found, provisioned, compatible; `arms_identified`); C4-09 (activation `home` only → `active`, teleop off; `leader_absent`); C5-01 (START_RECORD → `LEADER_MISSING_START_DE`); C5-02 (`leader-enable` 409; the named test); Appendix 4 B4, RC-6, RC-13, RC-15; §3.2 R-9; §7 | done. Added: the Aufnahme page's banner told such a kit to switch on a toggle that is hidden → RC-15 (N5) |
| F-4 the index's dependency closure | C2-M2, R1-M3 | §4.2: C7-01 `dependsOn` += C4-12, C5-03, C5-04 (and C5-07, C5-08, C6-04, which it ships, and — since the independent check — C4-13, which creates the per-PC sheet C7-01 writes into); C5-09 a named release condition; C7-06 after C7-02, C7-03, C7-05 and C5-10; RC-6's package list += C5-04; the rule „every package is an ancestor of C7-01 or on the stated exclusion list" and its script (P46; a spec-time check: 30 ancestors, 13 excluded) | done. Added: C4-09 read C4-0R's fixture without depending on it (N2) |
| F-5 the rosbridge reference and the 5 s call cut-off | C2-M1, R1-M1, R1-m5 | owner **R14**. Appendix 1 A5 (header: 2.4.2 / 2.1.1 for amd64, 2.7.0 / 3.1.0 for the Pi; row 5 without a pool; rows 15–23: the 6 s call, the 1.0 s ready wait, NaN → `null`, > 1 000 000 characters, positional `args`, `char[]` base64, `compression`, both type spellings), A6 (reference = the released amd64 tag's digest), A7 (INTENTIONAL: no time limit, with its user-visible change); C4-06 (`::test_a_ninth_slow_call_does_not_delay_a_stop`); §10 item 25; P37, P38 | done |
| F-6 `/video/stream` serves the wrong topic | R1-M8 | Appendix 4 B3; C4-06 (`mjpeg.py`: `type=ros_compressed` serves `<topic>/compressed`; raw and percent-encoded topics; a test with React's three URL shapes); P34 | done |
| F-7 interpreter, VC++ runtime, host lock, apriltags, test lock, `pynput` | C2-M4, R1-M4, R1-M5, R1-N-9 | C4-01 (`python.pin` with two stages — one base since OQ-C1, revision 7, owner answers 2026-12-06; engine, capture, host and test locks; `pupil-apriltags==1.0.4.post11`; the curated lock names what it leaves out); C4-12 (the host lock and its one sdist exception `proxy-tools`); C7-01 (`vcruntime.pin`, `test_stage_imports.py`, `--selftest` from the installed path); P35, P40 | **deviation**: owner R10 decided AFTER the review that the unsigned pilot keeps python.org's PSF-signed embeddable build and python-build-standalone comes with the first signed release. So the pin has two stages and both are staged and proven from C4-01 on. `pynput` is named as EXCLUDED (nothing the app runs imports it; a test asserts it), not included |
| F-8 the proof in CI on `main` | R1 §4.1 | owner **R13**. C4-01 (`.github/workflows/native-proof.yml` on `main`: `workflow_call` + dispatch + `spike/c-**` pushes; one calling job in `ci.yml`; the Linux leg on every pull request, the Windows leg by path; timeouts and the estimated cost); §4.1 (T-WIN, gate `PROOF-RUN`); §7 | **deviation**: ONE workflow file and no copy, so C4-01b is merged into C4-01 and the review's `test_native_proof_copy.py` becomes `test_native_proof_workflow.py` (triggers, the one caller, the three jobs, their steps, pins). A copied file was the only reason two packages existed. Since the independent check the file is written ONCE with R13's two paths: later packages add tests under `native/tests`, never a job |
| F-9 the legacy client fence lands first | C2-M12 | C4-00 (edit 9: `test_legacy_client_contract.py`, recorded from tag `v2.41.3` by a checked-in recorder: request AND response shapes, one Cloud-Inferenz hello / infer / bye exchange, the 2.41.x page's columns ⊆ the allowlist); C7-06 only keeps it | done |
| F-10 Dependabot and the drift guard across two branches | C2-m2, C2-m3, R1-N-1, R1-N-2 | owner **R15**. C4-00 (edit 7: `target-branch: release/2.41` for the WSL ecosystems, frozen directories off `main`'s list; edit 8: the `GUI_VERSION` drift guard re-keyed; „five path globs"); C4-01 (`native/packaging` added); C7-06 (deleted directories removed); §10 item 29; P42 | done. Noted there (PLAUSIBLE, GitHub's documentation): Dependabot SECURITY updates act on the default branch only, so `release/2.41` gets version-update pull requests, not security ones (N10) |
| F-11 every listener exclusive; the reported port | C2-M8, R1-M7, R1-N-3 | Appendix 4 B2; C4-06 (creates `edubotics_proc/net.py::listen_exclusive` and its fence `test_exclusive_listener.py`); C4-07 (bind, then report; `Host` exactly `127.0.0.1:<P>`; `bind_failed` / `rebind`, never a silent move; ports below 49152; `/__session` `no-referrer` / `no-store`, encoded `next`); C4-12 (the host navigates only to the reported port); §3.1 S12's added case | done |
| F-12 kit state per PC | C2-M9, R1-M6 | owner **R8**. Appendix 4 B6 (kit root vs user root, `owner.lock`, the `DataRoot` template with a per-user part, the WebView profile in `%LOCALAPPDATA%`); Appendix 2 T5, T12; C4-08a (`test_policy.py`, `::test_a_second_account_sees_the_kit_s_arm_check`); C4-12 | done, with my finding N6: a shared, user-writable arm check is the tower guard's input → `admit_arm_check` (C4-11) and the question OQ-1, **answered by the owner on 2026-11-29 (R17, §14.5)**: one calibration folder per Windows account |
| F-13 the five ends | C2-M10 | owner **R7** for the dead or hung tier. Appendix 4 B1.4 (the table of ends); C4-08a (the supervisor) and C4-09 (`edubotics_station/arm_fallback.py`: a short-lived arm-link client paired with the station → fall direction → the tower question → `torque_off`; a hung tier's arm link is ended first); C4-12 (Windows session end; the host killed: EOF chain, a kill-on-close Job one level down, `station.lock`); C4-09 and C5-01 (a 60 s clock jump, the heartbeat's and the recorder's half of `test_clock_jump.py`); the second account (`port_busy`, `KIT_IN_USE_DE`); C5-04; Appendix 2 T17 | done. Since the independent check: the four stop budgets are named constants in one test (30 < 40 < 120 < 130 s, C4-08a), and ONE owner ends a stale station — the next host (C4-12); the station only writes its lock |
| F-14 the host | C2-M17, C2-m12, C2-m13, R1-m14 | C4-12 (control events `port`, `close`, `update`; `edgechromium` or the app refuses; `ALLOW_FILE_URLS = False`; downloads decided; the navigation lock, `NewWindowRequested` and `ProcessFailed` in ONE module; no `js_api`; one `fresh` nonce per app start; `station.lock` beside the mutex); C4-05 (`spawn_child`: no console window, defined handles); §5 (the native-host exit ramp) | **deviation**: an external link leaves through the host's new-window hook into one validating function (`external_links.open_if_safe`), not through a station endpoint — an endpoint that opens URLs is one more thing a page could call. Added: the module fails closed when a hook cannot be attached (`HOST_SHELL_UNLOCKED_DE`) |
| F-15 the React and station surface gaps | R1-M9, R1-m6 … m10, R1-N-5, R1-N-6, C2-m10 | Appendix 4 B3 (every file under `{app}\web\`, the web-manifest), B4 (`/lan/qr.svg`, `/wrist-camera`), B5 (RC-4 names `StartupGateRouter`; RC-6 += the address card, the `dialout` / `video` help, the reset text, C5-04's 409 branch; RC-1: a failed marker fetch on a loopback page retries; RC-11 removes the MyModels banner and guards `navigator.clipboard`); C4-08b; C4-02; P48 | **deviation** in two details: a scan while the tier runs is refused with 409 `SCAN_WHILE_RUNNING_DE` (the Pi's behaviour) instead of a confirm dialog with a body key; `cloud_only` stays page state, as on the Pi, and the station stores no reader for it |
| F-16 the shim's logging, name resolution, scan roots, timers | R1-m15, C2-m4, C2-m5, R1-N-4 | Appendix 1 A1 (rule 3: scan roots + `shim_callers.json`; rule 5: logging; rule 6: name resolution), A3 (R11 pacing, R20, R22); C4-04 (`edubotics_proc/win_timing.py`: `timeBeginPeriod(1)` and the throttling opt-out per process, read back in a test; no `Event.wait(timeout)` as a pacing wait; the default / alternative rewritten) | done |
| F-17 the wire inventory's exceptions | R1-m4 | C4-02 (the rule names `/collision_flag`, the relative `heartbeat`, config-made topics and the SEVEN arm- and camera-side names); P43 | done |
| F-18 boot energise; setpoints by name | C2-M15 | C4-09 (spec B's revision-4 codes: 3 × 1.0 s for the retryable ones, a physical one shown at once, a waiting one waited for and energised again when the probe heals; activation refused until one energise succeeded; setpoints built BY NAME, a mismatching message ends the run with `CLOUD_BAD_ACTION_DE`; the two named tests) | done |
| F-19 the Windows dataset swap | C2-M6, R1-m3 | §3.1 row S10 (real-time protection on, a foreign open handle, ≥ 200 swaps, + `SCHOOL-PC`); C5-05 (default: generation directories + a pointer file; `dataset_paths.dataset_dir`; retried errors 5 / 32 / 33, `REPLACE_RETRY_S`, `DATASET_FILE_BUSY_DE`; local NTFS only; the traps `os.kill(pid, 0)` and `os.rename`); P45, P51 | done — and re-scoped after the independent check: the review's „one function" met four entry points in the code that C5-05 was not allowed to edit. C5-05 now names a logical path and a physical directory, the entry points, the six sibling helpers, the files it may touch for exactly that, and proves the reach by running the generation layout on LINUX through a test seam |
| F-20 the Hugging Face token in memory | C2-M3, R1-m2 | C5-06 (every hub entry point fenced by an AST test: `snapshot_download`, `hf_hub_download`, `upload_large_folder`, `upload_folder`, `create_repo`, `whoami`, `token=True`; the guard variable set by the station and asserted in every process; LeRobot's own call sites proven unreachable; push delivery; the smoke „sync a PRIVATE dataset" against a hub that refuses anonymous requests); P44 | done |
| F-21 which robot a model was trained for | C2-M11, R1-m12 | C5-07 (`/trainings/start` stores `dataset_robot_type` and the joint names in `training_params`; the publish stamps `edubotics_model_meta.json`; the reserve answers from the row; a Hub read only for older rows; a V1 refuses an unknown one with `OTHER_ROBOT_UNKNOWN_DE`); RC-10 (the page reads the reserve's `null` on a V1 as unknown — revision 4's first text named a sentinel the API does not send); gate `OWNER-MERGE-CLOUD` | done |
| F-22 the leader toggle's wording | R1-M10 | Appendix 4 B5 **RC-13**; C5-02 (may edit `LeaderToggle.jsx`; `LeaderToggle.station.test.jsx`) | done |
| F-23 the rest pose and the contract hash | C2-m1, R1-m1 | owner **R9**. C5-04; Appendix 2 T8, T22; §6; P39 | done. Added (N4): two existing tests assert „every assignment of the block is a contract name" and are rewritten with it (`CONTRACT_UNHASHED_NAMES`); the React export renders `contract_values()`, so the pose is not exported; no driver mirror. Superseded by OQ-C6 (revision 7, owner answers 2026-12-06): the pose stands below the block, so neither test changes |
| F-24 the recovery glide's refusal | C2-m6 | C5-03 (a refused glide: the planner's sentence in the modal, the hand-guide path; one case in `test_board_collision_fsm.py`) | **deviation** (smaller): it uses the modal's EXISTING hint line and its existing „Trotzdem fortsetzen (Notentriegelung)" path, so no React change |
| F-25 the wrist camera's role row | C2-m7, R1-m9 | C5-01; Appendix 4 B4 (`POST /wrist-camera`, local zone, refused while the tier runs; `camera_roles` minus `gripper` while off) | done |
| F-26 the sandbox on a school PC | C2-M13 | C6-02 (pipes in the container's named-object namespace, `DATA_PIPE_SDDL`, `CONTROL_PIPE_SDDL`); C6-03 (`win_acl.grant_runtime` for the package SID in both channels; `-Xmx` below the job limit; every `JOB_OBJECT_UILIMIT_*` with a refusal test or a written residual; the „works" rows; the broker self-test; `SANDBOX_UNAVAILABLE_DE`: text programs refused on that PC, never a weaker sandbox); C6-04; C7-01 (`--selftest` runs one Python and one Java program from the installed path); §3.1 (an LPAC variant in S5) | done |
| F-27 Smart App Control and AppLocker | C2-M5, R1-m13, R1-m16 | owner **R10**. C7-01 (`SAC_BLOCKS_PILOT_DE`, `POLICY_BLOCK_DE`, `--selftest` over every compiled module, the lead time for identity validation in `docs/deploy/NATIVE-RELEASE.md`); C4-13 (`docs/NATIVE-SCHOOL-PC.md`: the state recorded per pilot PC before the install); §7; K26 | **deviation**: the review also asks for a note in `PLAN.md` §2.2. That file is not mine to edit; the decision stands in `SPEC-DECISIONS.md` R10 and here |
| F-28 the update manifest and its keys | C2-M16, R1-M13 | owner **R11**. C7-02 (canonical JSON; `schema`, `product`, `channel`, `repo`, `version`, `min_version`, `issued_at`, `expires_at`, `assets` with sizes and hashes, `key_id` — all signed; two embedded public keys and the recovery procedure in `native/KEYS.md`; the three named tests); C7-01 (`app-<version>\` directories with `current.txt`; gate `OWNER-INNO-LICENCE`) | done |
| F-29 a surface for the firmware update | R1-M11 | Appendix 4 B5 **RC-14** (`FirmwareUpdateCard` on the System page: the German consent, „Arm abgelegt", progress); B4 (`/firmware/update/status/<id>`); C7-02 | done (the card, not a host dialog; local zone only) |
| F-30 the iPad's lan zone | C2-M7, R1-M12, R1-m11 | owner **R12**. Appendix 4 B2, B4; C7-03 (pairing by `GET /pair/<secret>` from the QR code shown in the PC's window; `/lan/pairing/rotate`; maintenance, app update and firmware update answer `local_only` with `MAINTENANCE_AT_PC_DE`; the firewall rule scoped to program, port, Domain + Private, local subnet and removed at uninstall; the exclusive bind; the IT sheet's residuals, client isolation, DHCP reservation); RC-7 | **deviation**: a robot session is bound to the pairing cookie and the client's ADDRESS, not to a per-tab secret — that would have to ride every fetch, the WebSocket and every image and video URL of the page (a header cannot ride an image or a WebSocket request). The residual and the trigger for the per-tab secret (iPads behind one NAT address) are in §5; C7-03's acceptance 14 is the check from another VLAN |
| F-31 64-bit; managed updates per machine; uninstall | C2-m8, C2-m14 | C7-01 (64-bit install mode asserted; the per-machine channel is always `UpdateMode = managed`; uninstall removes the firewall rule and the policy key; `test_packaging_shape.py`); C7-03 | done |
| F-32 the small ones | C2-m9, C2-m10, C2-m11, the nits, R1-N-6 … N-8 | C4-13 (the heartbeat soak row of `docs/NATIVE-SCHOOL-PC.md`, with a bar the OWNER writes in before the run); C7-03 (iPad checklist: the copy button, the stream after 30 minutes and a tab switch, the WebSocket after sleep, the login after seven days); C4-01 (the T-WIN budget; `make_dev_venv.sh`, the one LeRobot 0.5.1 venv command); Appendix 2 T3 (the file name); C7-06 (registry retention for the `-opi:2.41.x` tags) | done |

### 14.2 What I found while folding (beyond the reviews)

| # | Finding | Folded into |
|---|---|---|
| N1 | PR #70 landed during the fold: real rclpy may RAISE from `spin()` on shutdown, and `main()` now treats that as the stop. Revision 3's R14 said the opposite, and the shim lacked the one new import | Appendix 1 A1 rule 2, A3 R14; §10 item 38; P49 |
| N2 | C4-09's acceptance reads C4-0R's fixture, but C4-0R was no dependency of it | §4.2, C4-09 |
| N3 | C7-06 deletes the WSL sources and must wait for the trial protocol (C5-10) as well as the notice, the update channel and the iPad mode | §4.2, C7-06 |
| N4 | Owner R9 breaks two existing tests that pin „block == `CONTRACT_NAMES`"; nothing else reads the block's text | C5-04, Appendix 2 T8; void since OQ-C6 (revision 7, owner answers 2026-12-06: below the block) |
| N5 | Three places tell a leaderless kit the wrong thing: the System page's pill „Beide Arme erkannt", the Aufnahme banner („Leader einschalten"), the hidden toggle | RC-6, RC-15, C5-02 |
| N6 | With R8 the arm check is a file every account of a PC can write, and nothing checks its parameters when it is loaded (`store.read`, P41) | C4-11 `admit_arm_check`; Appendix 4 B6; K22; OQ-1 → owner R17 (§14.5) |
| N7 | The sidecar cannot import on Windows before C5-05 (`hub_sync` imports `fcntl`) | C4-05c acceptance 8 |
| N8 | Two of the probe's seven reasons are formatted with a measured rate | Appendix 2 T3; C4-10 |
| N9 | The transcripts' reference must be a released tag resolved to a digest, not `:latest` (which moves with `main` until C4-00, then never) | Appendix 1 A6 |
| N10 | Dependabot security updates act on the default branch only (PLAUSIBLE) | C4-00 |
| N11 | Two listeners the app reuses set `SO_REUSEADDR` themselves, which on Windows lets another process bind the same port | C4-05c (the sidecar), C4-10 (the ingest listener); §10 item 32; P47 |
| N12 | python.org's last 3.13 Windows binary is 3.13.17, so the pilot's interpreter is frozen | C4-01 `python.pin`; K21; answered by OQ-C1 (revision 7, owner answers 2026-12-06) |
| N13 | `pupil-apriltags==1.0.4` has no cp313 Windows wheel | C4-01; K27 |
| N14 | Nobody had decided what the app does with an arm it finds torqued at app start; I decided: nothing (the board's rules cover it) | §5; §12.3 item 8 |
| N15 | `webview2_native.py` had no rule for a hook that cannot be attached; it now fails closed | C4-12 acceptance 5; K23 |
| N16 | The arm link waits 120 s for the first hello, counted from ITS start, and the node's imports can take tens of seconds: the tier must connect before it imports the node | C4-09 (`bootstrap`), Appendix 4 B1.3 |
| N17 | `_init_collision_monitor` returns before its subscriptions for a profile without the OMX e-stop: the teleop-state subscription needs a stated home | C5-02; §10 item 41 |

### 14.3 What changed in the shape of the plan

- **Packages: still 44.** C4-01b is merged into C4-01 (its id stays in Appendix 5 as a one-line stub so
  old references resolve); C4-05c is new.
- **Gates:** `SPIKE-RUN` is now `PROOF-RUN` (a pull request's run counts); `OWNER-CI-REASK` is gone
  (R13); `OWNER-INNO-LICENCE` is new (R11); C4-00 also carries `OWNER-MERGE-CLOUD` (its drift-guard edit
  deploys the API on merge).
- **React:** RC-13 (the leader toggle's station wording), RC-14 (the firmware card) and RC-15 (the
  Aufnahme page's missing-leader banner) are new; RC-1, RC-4, RC-6, RC-7 and RC-11 grew.
- **A new shared package**, `native/engine/edubotics_proc/` (one way to start a child, one control
  channel, one exclusive listener, the Windows timing calls), because five packages each needed a piece
  of it.
- **Seam:** every term is spec B's revision 4 (`scratch/fold-seam.md`, FINAL after spec B's own check); §12.2 M21–M33.
- **Risk tags raised:** C4-08b and C4-11 are `high` (the login gate and Pi-mode decision; the arm check the tower guard is given).
- **The index:** 44 packages; C7-01 has 30 ancestors, 13 packages are excluded by rule (C4-13 became a dependency).
- **Open:** nothing. OQ-1 is answered (R17) and the cloud-run end rule is confirmed (R18), both on 2026-11-29 (§14.5); one reading of mine stays named for the owner to overrule (§12.3 item 11: R13 read strictly).

### 14.4 The independent check, and spec B's final seam terms (2026-11-29)

**The check's findings**, each verified before it was acted on (P53):

| # | Finding | Verified | Correction |
|---|---|---|---|
| 1 | major, F-19: C5-05's „ONE function" meets four entry points in files it could not edit | yes (P51) | C5-05 re-scoped: logical path and physical directory, the entry points, the sibling helpers, the added `files.may`, the generation-mode run on Linux; K24; §10 item 40 |
| 2 | major: C4-11 tagged `medium` although `admit_arm_check` decides the tower guard's input | yes | C4-11 `high`, lenses + delivery; the index |
| 3 | major, seam: C4-09 demanded „the code's sentence" for `boot`, which spec B does not display | yes (seam §10) | `ARM_BOARD_RESTARTED_DE`, C's own; `test_boot_alone_shows_only_our_sentence`; §10 item 42 |
| 4 | major, R6: three places disagreed on a leaderless kit's leader row; `leader_absent` is a displayed code with a fault sentence | yes | ONE rule: as a link verdict the row has `message: ""` and no notice; as a refusal's answer the sentence is shown (Appendix 4 B4, RC-6, C4-09 acceptance 10) |
| 5 | minor, F-21: RC-10 waited for a sentinel `"unknown_legacy"` that C5-07 never sends | yes | RC-10 reads `null` on `v1_studio` |
| 6 | minor, R13: later packages added four jobs and a wider path filter to the pre-approved workflow | yes | the workflow is written once (three jobs, R13's two paths); the smokes, the code smoke and the reference re-check are tests; C4-04, C4-05b, C5-08, C6-04, C4-10, C4-12 no longer edit it; §4.1, §7, K25 |
| 7 | minor, F-4: C7-01 writes into a sheet C4-13 creates without depending on it; the ancestry „fence" is a scratch probe | yes | C7-01 `dependsOn` += C4-13; §6 calls the probe a spec-time check |
| 8 | minor: files a package must edit but may not (C4-10, C6-02, C7-01's IT sheet, the characterisation transcripts of C5-01 / C5-05 / C6-02, RC-6's package list, C5-04's budget test, C5-02's subscription) | yes, each | each `files.may` or attribution corrected; the subscription's home named (P52) |
| 9 | minor, F-13: „station stop 120 s" had no constant beside the 130 s one | yes | four named constants and one test, created by C4-08a |
| 10 | minor: K20, M18 and §7 still said the owner confirms the `setpoint_lost` end rule later; two sign-off gates for the leaderless activation | yes (`SPEC-DECISIONS.md` M18) | wording corrected; the sign-off split stated once |
| 11 | minor, F-13: three texts named three owners for ending a stale station | yes | the next host ends it (C4-12); the station writes the lock (C4-08a) |
| 12 | minor, seam: R-16 said only `clear_latch` clears `IDLE_TORQUE_OFF` | yes (seam §7) | R-16 rewritten |
| 13 | minor, F-30: the deviation's Safari reason does not hold; the VLAN check was only in the gate text | plausible (HTML storage rule; not observed on Safari) | reason withdrawn; C7-03 acceptance 14 |
| 14 | minor: C4-08b tagged `medium` although it changes the login gate and the Pi-mode decision | yes | `high`, lenses + delivery |
| 15 | nit: three CONFIRMED labels without a probe | yes | the VC++ observation relabelled PLAUSIBLE (round 1's); the two others re-observed (P52) |
| 16 | nits: the sidecar's `--native` in the tree; a bare test path; `OWNER-POLICY`'s meaning; three spec-B files in §12.4; `internal_secret` beside `secret=`; the 409 of `/scene-camera-profile`; three test names C4-09 did not name; K21 against C4-01 (d) | yes, each | each corrected where it stood |

**Spec B's seven changed terms** (`scratch/fold-seam.md`, top; no name or code number changed):

| # | Change | Applied in |
|---|---|---|
| 1 | The arm link waits `IPC_HELLO_WAIT_S` = 120 s for the first hello (was 2 s); a begun frame still has 2 s; exit code 4 | C4-09 (`bootstrap` connects before the node's imports; acceptance 1), Appendix 4 B1.3, §3.2 R-11, M21 |
| 2 | `firmware_update` needs torque mask 0 in every state; a held arm is refused `dfu_state` | C7-02 (summary, acceptance 5), Appendix 4 B4, §3.1, §3.2 R-17, M29 |
| 3 | `clear_latch` gains `runaway` and `servo_torque_lost` (ten keys) | C4-09 acceptance 9, §3.2 R-16, M27 |
| 4 | The idle torque-off also fires for a servo that last read torqued | §3.2 R-16, M28 (nothing visible to C changes) |
| 5 | Every latch set in TELEOP or SETPOINT ends that mode | C4-09 (a cloud run ends for each such latch; acceptance 4b), C5-02 (`on_teleop_state(LOST, <code>)` for each), §3.2 R-8 and R-15, §6, §7, M27, Appendix 3 |
| 6 | `read_state_ring()` holds only the last 10 s | §5, M33 |
| 7 | The first pilot firmware comes from spec B's release gate `PILOT-FW-1` (after B18 and `OWNER-FW-CI`) | C7-01's gate text, §3.1, M17 |

### 14.5 The owner's answers of 2026-11-29 (R17, R18)

| Decision | What changed | Where |
|---|---|---|
| **R17** — OQ-1, option (d): one calibration folder per Windows account inside the kit root; the newest admitted arm check of any account; the author from the file's NTFS owner; no elevation | The folded default (one shared `calib\` folder, re-gated, with a provenance line) is REPLACED. `kit\calib\<sid>\` is the account's `EDUBOTICS_CALIB_DIR`; two ACLs with one source (`edubotics_proc/kit_calib.py`: `KIT_ROOT_SDDL`, `KIT_CALIB_SDDL`); a folder is used only when its owner is the SID in its name and its ACL lets nobody else write; `admit_arm_check` picks the newest admitted ORIGINAL among all trusted folders, copies another account's into the own folder with a marker (a copy is never a candidate), keeps the bound re-check, and names the original's owner; the station creates the account's folder at the first „Umgebung starten"; the per-machine installer applies the ACLs and the uninstaller removes every account's folder only after asking. The WebView profile and everything else per account are untouched | Appendix 4 B6, B4, RC-6; C4-08a (summary, files, acceptance 7 and 7b), C4-11 (rewritten glue and acceptance), C4-12 (one sentence), C4-01 (the Windows leg's one administrator step, `prepare_windows_leg.ps1`), C7-01 (the installer step, uninstall, acceptance 15); Appendix 2 T12; Appendix 3; §6, §7, K22, §12.3; P54, P55 |
| | **How sure:** the ACL design is PLAUSIBLE — it rests on Microsoft's documentation, quoted in P54, and nothing ran on Windows. It is proven by `test_kit_acl_two_accounts.py` on the Windows leg (two real local standard accounts against `apply_installer_acl`), again against the installed kit root (C7-01 acceptance 15), and on `SCHOOL-PC` with the school's account types (domain, Entra, roaming) | C4-08a, C7-01, `docs/NATIVE-SCHOOL-PC.md` |
| | **Details that are mine inside the decision** (listed for overruling in §12.3 item 15): the copy-with-marker mechanism, „newest" by last-write time with a 300 s future limit, the superseded own original moved aside, the squatted-name suffix, the tighter ACL on `kit\` itself, `kit.json` staying one shared file | §12.3 |
| **R18** — every latch the board sets during a cloud run ends it at once through the one `_end_inference` with the latch's German sentence | Marked owner-confirmed wherever it was flagged as awaiting sign-off; `idle_torque_off` joins the list (the owner's wording); no other change | C4-09 (summary, acceptance 4b), §3.2 R-15, §6, §7, K20, M18, §12.3 item 12, Appendix 3 |

---

## 15. Ideas to take up when C is built (recorded 2026-11-29, not folded)

Owner, 2026-11-29: „Include it as idea in the spec." Nothing in this section changes a work package, a gate or a
decision of revision 4. Each idea is decided with the owner when its package comes up, after the probe it names —
except where it says it was decided: IDEA-C2 (2026-11-30) and **IDEA-C1, ADOPTED on 2026-12-06** (revision 7, owner
answers 2026-12-06; folded into C4-04).

### IDEA-C1 — Reuse rclpy's own scheduler instead of writing one (risk K1) — ADOPTED (revision 7, owner answers 2026-12-06)

**Why.** K1 is the risk that the runtime reproduces one of R1–R22 "almost" and behaves differently under load.
Most of R1–R11 (which callback may run when, callback-group locking, the multi-threaded executor's hand-out of work,
the order in which ready entities are served, futures) is decided by rclpy's scheduler, and C4-04 writes that
scheduler anew; Appendix 1 A4 even marks the ready-entity order an ASSUMPTION, not probed. **CONFIRMED on
2026-11-29 in `ros:jazzy-ros-base`** (`/opt/ros/jazzy/lib/python3.12/site-packages/rclpy/`): that scheduler is
plain Python — `executors.py` (1 083 lines), `callback_groups.py` (117, no `_rclpy` use), `task.py` (343, no
`_rclpy` use). What `executors.py` needs from the C layer below it is small: the handle methods `call_timer`,
`is_timer_ready`, `take_message`, `take_response`, `service_take_request` and `pointer` (each handle also a context
manager); the `WaitSet` methods `clear_entities`, `add_subscription`, `add_client`, `add_service`, `add_timer`,
`add_guard_condition`, `wait`, `get_ready_entities`; and the node collections `subscriptions`, `timers`, `clients`,
`services`, `guards`, `waitables`, `executor`.

**The idea.**
1. Vendor those three files byte for byte from Jazzy's rclpy (Apache-2.0; they keep their own notice and gain no
   modification line while unchanged), pinned to one rclpy release with its sha256 checked by a test.
2. Write only the thin layer beneath them in `edubotics_runtime` (wait set, timer handle, subscription and service
   queues, guard condition, context), porting rcl's timer rules (`rcl/src/rcl/timer.c`: period, next call time,
   catch-up and skipped periods) and the rmw queue rules (KEEP_LAST depth, latched replay) line by line.
3. Prove the thin layer directly against real rcl in the reference image with injected delays (the same call
   sequence, the same catch-ups and skips), in addition to the R1–R22 scenarios.
4. Run the differential scenarios under the same artificial load on both sides (a CPU hog, two 30 fps camera
   streams, a deliberately slow callback, a GIL-holding thread) and compare distributions (latency, frame counts,
   timer classes), not only order; repeat on `SCHOOL-PC`.

**What it fixes and what it does not.** It makes the scheduling itself the same code as real ROS: callback-group
locking, two commands running at once, status tickers surviving a blocked callback, the ready order (R1–R7, R10,
R11). It does not change the timer backend on Windows (K2), the GIL load of a slow laptop (K3, K14), shutdown and
signals (R13, R14), the clock (R17), the rosbridge subset (R15) or the message classes (R20): those keep their own
tests. A command queued before „Stopp" can still run after it, exactly as on today's ROS; closing that needs a
separate refuse-only stop fence (a new Rule §2 rule, owner sign-off), which this idea does not include.

**Probe before deciding.** Run the vendored `executors.py` over a stand-in layer with the scenarios r01–r11 of
Appendix 1 A3 and compare with the recorded reference. Until that probe has run, the idea is PLAUSIBLE.

**The probe ran (revision 7, 2026-12-02; `VERIFY-C-2026-12-02.md` §4).** Facts, CONFIRMED: the scheduler differs by
release — `executors.py` 919 / 1 037 / 1 083 lines and `task.py` 308 / 343 / 343 in rclpy 7.1.4 (the pinned amd64 base:
what Windows schools run) / 7.1.11 (the Pi base) / 7.1.13 (`ros:jazzy-ros-base` today; the „1 083" above is that
release); `callback_groups.py` (117) and `waitable.py` (100) are identical in all three. Neither `callback_groups.py`
nor `task.py` imports rclpy; `executors.py` imports 14 rclpy modules (client, clock, clock_type, context, exceptions,
guard_condition, impl.implementation_singleton, service, signals, subscription, task, timer, utilities, waitable), of
which 12 reach `_rclpy`; their transitive closure is 25 modules, 3 894 lines. Beyond the handle and `WaitSet` methods
listed above, `executors.py` also needs `_rclpy.WaitSet(n_subs, n_gcs, n_timers, n_clients, n_services, n_events,
ctx_handle)` and `RCLError`; `Timer(None, None, ns, clock, context=)` (a timeout timer for every `spin_once` with a
timeout); `GuardCondition(callback=None, callback_group=None, context=)`; `SignalHandlerGuardCondition(ctx)`;
`Clock(clock_type=STEADY_TIME)`; `Context.ok()`, `.handle`, `.on_shutdown()`; `InvalidHandle` and
`TimerCancelledError` (7.1.13); `Subscription.CallbackType`, `sub.msg_type`, `.raw`, `._callback_type`, `.callback`;
`srv_type.Request` / `.Response`, `Service.send_response`, `Client.get_pending_request`,
`header.request_id.sequence_number`; `entity._executor_event`, `gc._executor_triggered`; `callback_group.add_entity`
for every entity (the groups `assert` membership); `node.executor` as a settable property; `get_default_context`,
`timeout_sec_to_nsec`, `NumberOfEntities`. A stand-in of 845 lines (654 code lines) ran the vendored 7.1.13 and 7.1.4
files unmodified on CPython 3.12 (Linux), 3.13 (Linux, macOS) and 3.14 (macOS) and reproduced every A2 class of real
rclpy on 3.12 — concurrency 1 / 2 / 8, the ticker through a block, the catch-up (min gaps 0.38–0.67 ms, like rclpy's),
self-cancel, coalescing, latch depth, exception propagation, the ready order `tmr1, sub1, sub2, gc1, srv1, srv2`, R7,
R8, R9a, R9e, R18 and the shutdown classes — except the default group's starvation on 3.13 / 3.14 (Appendix 1 A4:
interpreter-dependent with identical code). **Verdict of the verification: ADOPT for C4-04, with five conditions** —
(1) vendor four files (`waitable.py` too), (2) from the A6 reference image's release (7.1.4 today; `test_reference_drift.py`
holds the sha256 equal), (3) R14 judged by `ended_by_shutdown` on both sides (the vendored single-threaded executor
raises like rclpy), (4) the thin layer's `WaitSet.wait` blocks untimed, woken by a `time.sleep` deadline thread (R11),
(5) no claim of identical behaviour under contention. The extension points of Appendix 1 A1 rule 4 (`busy_workers()`,
`cospin`) live in subclasses or in the thin `Node.executor` setter (7.1.13's `remove_node` never calls that setter).

**Decided by the owner (revision 7, owner answers 2026-12-06): ADOPT, with exactly these five conditions**, from
release 7.1.4 (the reference image's, Appendix 1 A6 — it matches today's Windows product; 7.1.13 would bring the pool
join and `_enter_spin`, and would need the reference moved first). C4-04 builds it and proves the five conditions in
its acceptance; a condition that fails there comes back to the owner — no agent drops a condition or falls back to a
self-written scheduler on its own. Its steps 1–4 above are C4-04's work (step 1 with four files, not three).

**Cost.** C4-04 writes less code (no executors or callback groups of its own) plus the thin layer, its tests
against rcl and the load runs. A later rclpy bump is a deliberate re-vendor, never automatic.

### IDEA-C2 — One observation rule for recording and inference (owner decisions D1–D8, 2026-11-30)

**What the owner decided.** Recording and inference pick observations by one rule, LeRobot's: at each
decision instant, the newest sample of every source at or before it. Until 2.41.6 the product recorded with the
phase-locked `SlotSampler` and inferred through `get_latest_data()`'s pair picker (about 20 ms apart); **since
`v2.41.6` (`f7237491`) both follow LeRobot's rule** (revision 7). The design, its reviews and the decisions are outside this spec, in
`docs/specs/2026-11-30-dataset-fidelity/` (`PROPOSAL.md` revision 3, `REVIEW-CRITIC.md`, `DECISIONS.md`
D1–D8; force-added to git like this folder).

**What it changes here.**
- C5-01 builds the native recorder on `GridSampler` (`observation_at`) rather than `SlotSampler`. On the native app
  `grid` is the ONLY rule (owner OQ-C3 = no, revision 7, owner answers 2026-12-06: `EDUBOTICS_RECORD_RULE` is RETIRED
  in `robot_env.py`); `EDUBOTICS_RECORD_RULE=phase` stays today's product's rollback (D4).
- The leader stays the newest reading at or before the slot instant, never interpolated (D2): stamped
  natively (`leader_stamped`), back-dated when unstamped. The recorded action stays a real leader reading.
- `leader_stamped` and the engine stamps matter to the recorder only: in inference mode `get_latest_data` returns no
  leader, and the follower is the newest delivered message, whatever its stamp (revision 7).
- C5-01's acceptance 3 wording changes from the "observation instant" to the slot instant `g`.
- Cloud-Inferenz's observation is the unchanged `Communicator.get_latest_data()` (`_cloud_inference_tick_body`):
  each camera's newest delivered frame and the newest follower — `observation_at` at `g = now`, held equal by
  `test_grid_sampler.py::test_observation_at_now_is_what_inference_reads`. One rule, two implementations, no pairing
  (D5). C4-09's rail picks no observation (revision 7).
- The rule that recorded a dataset is stamped in it, and resuming a dataset recorded under the other
  rule is refused in German like D58 (D3).

**Landed** as 2.41.6 (`v2.41.6` = `f7237491`, advertised 2026-12-02; `release/2.41` was cut from `v2.41.9` on 2026-12-07, Q1-E, which amends D6).
C5-01 starts from it and is rewritten against it (revision 7).


### IDEA-C3 — Camera streams that recover on their own, and a long soak test (recorded 2026-11-30)

**Why (revision 8).** In today's product a picture froze until a tab switch; 2.41.9 found the cause (an MJPEG `<img>`
never errors on an ended stream) and replaced every `<img src>` by a reconnecting reader. The native app keeps that
reader; what IDEA-C3 still adds is the server side and the soak:

**What it would change.** (0) (revision 7; revision 8: no longer the suspect — 2.41.9 found the freeze's cause — but
still a limit) First suspect for today's freeze: the browser's per-host HTTP/1.1
connection cap (about 6) — each `<img>` MJPEG stream holds one, plain HTTP gets no HTTP/2 multiplexing, and WebKit does
not close the connection of a removed image (bug 23402, open since 2011); count the open `/video/stream` connections per
client while the freeze happens. `mjpeg.py` then streams without `Transfer-Encoding: chunked`, and ends a stream
silent for the bound; if the `IPAD` gate fails, the
alternative is all camera views over ONE WebSocket of binary JPEG frames (one connection, explicit liveness,
server-side frame dropping). (Items (1) and (2) are deleted in revision 8: the page reconnects since 2.41.9.) (3) C4-10: a
camera whose `cap.read()` HANGS is reopened without a restart of the capture process (revision 7: today's
`_CaptureWorker.run` already reopens after `_MAX_READ_FAILURES` (10) failed reads and retries a failed open every 2 s;
only a hung read is not survived). (4) A soak test on `SCHOOL-PC`: hours of
streaming with tab switches, sleep and resume, a camera unplugged and plugged back; pass = no freeze longer than
the bound.

**When it is decided.** When C4-06 and C4-10 come up; the cause of today's freeze (KNOWN-ISSUES) is investigated
first, because the same cause may sit in code the native app keeps (revision 8: found and fixed in 2.41.9, the page
side; the native app keeps that reader).

**Revision 10 (the data-pipeline review).** Item (3) is answered by C4-10b and C4-10c: a time-based reopen after 3 s of
silence (a single MSMF read can still block ≈ 10 s; the station's restart cures a read that never returns), the camera
bound to its link, and the Media Foundation reader's own queue and timeout. Item (4)'s soak becomes reviewer A's HC-5
plus the hours-long run named here.

