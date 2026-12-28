# Owner decisions on the three specs (2026-11-25)

New decisions live in `docs/decisions/` (one file per decision, from 2026-12-13 on); this table stays the record up to 2026-12-12.

This file records every answer to the questions the three spec architects raised, plus the questions the conductor decided under the standing rule "decide residuals yourself, ask only for ask-first items and the release go".
It sits beside `PLAN.md` and `VERIFICATION.md` §7 and, like them, overrides the research reports and CLAUDE.md for everything downstream.
The specs fold these answers in; where a spec and this file disagree, this file wins until the spec is corrected.

Specs: `SPEC-A-phase0-wsl-field-fix.md`, `SPEC-B-proofs-firmware-armlink.md` (+ appendices `protocol`, `proofs`), `SPEC-C-native-app.md` (+ six appendices).
Architects: A and B on Opus 5.5, C on Fable 5.2, all at effort xhigh. Spec C was written now, ahead of PLAN.md §8's "after spec B's Phase 1 results" (owner, 2026-11-25). Every B-dependent decision in C carries an `externalGates` entry.

## Spec A — Phase 0, release 2.41.5 (was 2.41.1, 2.41.2, 2.41.3, then 2.41.4; see Q1-A to Q1-D)

| # | Question | Answer | By |
|---|---|---|---|
| Q1 | What does 2.41.1 contain besides Phase 0? | *(Superseded by Q1-A.)* Ship both: Phase 0 plus the arm-check stillness fix (`autocal/service.py::_rest_window`, in the tree uncommitted on 2026-11-25). The fix must be on `main` before the `v2.41.1` tag. The arm-check part is proven only on the first kit (RG-10). | owner |
| Q2 | If S0-3 shows a standard user cannot import per user | Ship the safe part (A1, A5, A6, A8, A7) now and park A2–A4. Data loss must not wait. | owner |
| Q3 | How does `release/2.41` ship after the cut? | A maintenance path: CI also on `release/**`, plus a `release.yml` maintenance mode, decided by git ancestry, that skips W1/W2/W2b/W3/trainer for tags not on `main` (spec A WP-A8, on `main` before the `v2.41.1` tag). This pre-approves exactly that CI edit. | owner |
| Q4 | W6 also force-updates every Pi (same source, ~6 GB) | Accept; W6 unchanged. | owner |
| Q1-A | Amends Q1 (2026-11-26): ship the arm-check fix first? | **Yes, alone.** 2.41.1 = the arm-check stillness fix and the version bump only, through the normal `main` pipeline. Phase 0 follows as **2.41.2**; WP-A8 must be on `main` before the `v2.41.2` tag, and `release/2.41` is cut from `v2.41.2`. In `PLAN.md`, `VERIFICATION.md` and specs A–C every „2.41.1" that names Phase 0's release or the cut reads „2.41.2", and every „2.41.0" that names the release before Phase 0 reads „2.41.1". Cost accepted: a second hardware test round and a second ~6 GB pull on every Pi. | owner |
| Q1-B | Amends Q1-A (2026-11-28): a field fix before Phase 0? | **Yes, alone.** The first RG-1 attempt found the „Turm-Kamera“ probe refusing a working camera; 2.41.2 = that fix (the verifier's start-up allowance, the MSMF format read-back with the decoded fallback, the probe's precise reasons) and the version bump only, through the normal `main` pipeline. Phase 0 follows as **2.41.3**: every „2.41.2“ Q1-A gave Phase 0 reads „2.41.3“, and every release Q1-A names before Phase 0 reads „2.41.2“. | owner |
| Q1-C | Amends Q1-B (2026-11-29): another release before Phase 0? | **Yes, alone.** 2.41.3 = the skippable arm check (the camera measured alone when the arm check is skipped) and the version bump only, through the normal `main` pipeline (PR #72). Phase 0 follows as **2.41.4**: every „2.41.3“ Q1-B gave Phase 0 reads „2.41.4“, and every release Q1-B names before Phase 0 reads „2.41.3“. Spec C's tower-kit inventory must carry the new camera-only record. | owner |
| Q1-D | Amends Q1-C (2026-11-30): one release before Phase 0 and one after it? | **Yes.** (Amended 2026-12-02, dataset decision D10: `v2.41.5` is tagged but never released on its own; 2.41.6 carries Phase 0 to the schools, the cut from `v2.41.6` is unchanged.) 2.41.4 = the Kamera-Tafel hand lens step alone, through the normal `main` pipeline (PR #73, advertised by W6 on 2026-11-30). Phase 0 follows as **2.41.5** („2.41.5 after the other release“). The dataset-timing change (`docs/specs/2026-11-30-dataset-fidelity/` D6) then ships from `main` as **2.41.6**, and `release/2.41` is cut from **`v2.41.6`**, not from Phase 0's tag („Hold the cut, ship 2.41.6“). Phase 0's release or tag reads 2.41.5 wherever an older note gave it another number; the cut, the cut tag and what is recorded from it (`A-BRANCH-CUT`, C4-00's legacy-client recording, spec C's reference image) read 2.41.6; the release before Phase 0 reads 2.41.4. PLAN.md, spec A and spec C carry this as their first release-number note. Spec C's tower-kit inventory carries 2.41.3's camera-only record and 2.41.4's Kamera-Tafel (folded 2026-11-30). | owner |
| Q1-E | Amends Q1-D (2026-12-07): where is `release/2.41` cut, now that 2.41.7–2.41.9 shipped from `main` after 2.41.6? | **From `v2.41.9`** (`f005474c`). After 2.41.6 the owner shipped three more releases from `main` first: 2.41.7 = the black live picture fix alone (owner D3 „Fix alone first“; tagged, its release run cancelled, never advertised), 2.41.8 = the Kamera-Tafel resting on the table plus that fix („Straight to 2.41.8“, advertised 2026-12-06), 2.41.9 = the security round and the two camera bugs (the Startseite camera, the stream that froze until a tab switch: the stream reader), advertised 2026-12-07 (owner 2026-12-06: „2.41.9 first“, which also moved the camera fixes off `release/2.41` onto `main`). The cut was made on 2026-12-07 („Yes proceed“). The cut tag and everything recorded from it (`A-BRANCH-CUT`, C4-00's legacy-client recording, spec C's reference image) read `v2.41.9`; PLAN.md, spec A and spec C carry this as their first release-number note, and spec C edits its operative lines in place. No hardware test ran on 2.41.6, 2.41.8 or 2.41.9 (owner choice); a fix they need ships from `release/2.41` as a maintenance release. | owner |

## Spec B — proofs, firmware, arm link

| # | Question | Answer | By |
|---|---|---|---|
| Q-B1 | CI for `native/` | No `ci.yml` edit now. Tests run inside today's `python-tests` job; firmware builds and long fuzz runs stay local or on spike branches. The owner is asked again before the first pilot firmware. | conductor |
| Q-B2 | Leader servos `Max_Torque_Limit = 0`? | Yes: the leader is structurally limp. | owner |
| Q-B3 | Who holds the firmware release-signing key and the provisioning-authority key? | The owner, offline on an encrypted medium; signing and provisioning done locally. No CI secret. | owner |
| Q-B4 | Spend for the OMX train-and-run baseline | **Skip it.** No paid OMX training or Cloud-Inferenz trials. The V1's train-and-run success bar is set by the owner's judgement at the trial gate. The OMX teleop-lag baseline (no spend) stays. This amends PLAN.md §5's "Pass bars" for the train-and-run gate. | owner |

## Spec C — the native app

| # | Question | Answer | By |
|---|---|---|---|
| Q-C1 | Does `main` stop building and tagging the WSL product after the cut? | Yes. WSL fixes ship only from `release/2.41` through A8's maintenance pipeline. The cloud API and the teacher web keep deploying from `main`. | owner |
| Q-C2 | Installer technology | Inno Setup for both channels from one script; MSI only if a pilot school's IT asks. | conductor |
| Q-C3 | What does "data import from WSL" bring over? | **No copy, upload first.** There is no import: schools upload their datasets to Hugging Face before switching. The S14 spike and every tar-export piece are dropped. | owner |
| Q-C4 | Update-manifest signature | Ed25519, key created and held by the owner offline, signed by hand. No CI secret. | owner |
| Q-C6 | Carry `EDUBOTICS_REQUIRE_ACTIVATION=0` (arm homes at start) into the native app? | Not carried. Nothing moves until a student activates the robot. | owner |
| Q-C7 | Maintenance (factory reset, scene-camera profile) from an iPad session | Teacher or admin only, as on the Pi (SA-12). | conductor |
| Q-C8 | CI for the native product on `main` | Same as Q-B1: spike-branch proof runs now; the owner is asked again before C4-12. | conductor |
| Q-C9 | Where the cloud-host build for iPad Safari lives | A new Railway service the owner creates. | owner |
| Q-C10 | When the GPL licence review (x264 in PyAV, the JDK) happens | Before any non-pilot distribution. | owner |
| Q-C12 | Delete `pi_agent/` from `main` with the WSL stack | Deferred to the removal gate (OWNER-GO-REMOVAL on C7-06). | conductor |
| Q-C13 | Between "main stops tagging" and the first native release nothing can update the RunPod trainer image | **A cloud-only release mode on `main`** (owner chose it after seeing the pros and cons): a tag runs W1, the trainer image and its Railway variable, W2 and W3, and skips W4, W5 and W5b. It is replaced by the native mode in C7-01. This pre-approves exactly that CI edit. | owner |
| Q-C1 scope | What Q-C1 approves | Exactly C4-00's workflow edits: `docker-publish.yml` loses its push trigger, and `release.yml` gains the cloud-only mode (Q-C13), composed with A8 without editing A8's lines. | conductor |
| M18 follow-up | A `setpoint_lost` latch (or `armlink_gone`) during a Cloud-Inferenz run | Ends the cloud run through the one idempotent `_end_inference` with a German sentence. It never continues silently and never clears the latch on its own; the student must activate again. This is a new Cloud-Inferenz end rule (Rule §2): **confirmed by the owner 2026-11-25**, which closes spec C's K20. | owner |
| C4-00 details | How the cloud-only mode is built | A committed marker `.github/release-mode` (`cloud-only`, later `native`), read after A8's `mode` step; anything missing or unknown fails closed. `VERSION` on `main` becomes `3.0.0`; cloud-only tags are `v3.0.N` and never collide with `v2.41.x`. A cloud-only tag creates no GitHub Release, so W6 refuses it. | conductor (spec C) |

## Seam points settled between B and C (2026-11-25, spec B §8.5–§8.8)

- **M4, heartbeat:** a 20 Hz timer in its own MutuallyExclusive group on the main executor. It is sent only while the executor dispatches it AND the sensor loop's stamp is under 0.25 s old. Watchdog 1.0 s = 20 periods.
- **M2, `traj`:** follows the driver's `_trajectory_cb` acceptance rule (t0 > 0 and non-increasing times accepted; non-finite values, unknown names and empty messages dropped with the running trajectory kept). Spec C delivers `native/tests/fixtures/rail_messages_v1.json`.
- **M9, clocks:** `ClockMap` stays unchanged and is fed the arm link's arrival stamp plus `board_us`. Lifting `MAX_LAG_S` alone is not enough beyond `WINDOW_S`.
- **M14, rail fixture:** a non-empty JSON array; each entry has exactly five keys. It must contain at least one message over 60 points, one single-point message and one torque-off message.
- **M18, setpoint gaps:** SETPOINT has no stream watchdog. It holds its last goal through any gap while heartbeats arrive and latches 1.0 s after heartbeats stop. TELEOP keeps its own watchdog on the relay's setpoints.
- **M19, non-blocking client:** `heartbeat()` and `setpoint()` never block and never raise (latest-wins slot; code 69 `armlink_gone`). Request methods wait at most 2.0 s.
- **M20, pilot firmware:** the repo holds only `native/firmware/releases/<n>/SIGNED-MANIFEST.json`. The owner uploads the binary to the public release channel. `firmware.pin` is `none` or the build number, and the build verifies with B's `fwcheck`.
- **M6, moved driver:** `native/protocol/reference_paths.py` is B's single path source. C7-06 carries the provisioning tool's `sys.path` and the driver tests' `_DOCKER` paths.

## Review-round decisions (2026-11-28, after `REVIEW-B.md`/`-B2.md`, `REVIEW-C.md`/`-C2.md`; fix ids from `FIXES.md`)

Both review rounds' fix lists (`FIXES.md`; detail in `REVIEW-B2.md` §5 and `REVIEW-C2.md` §5) are folded into specs B and C. These are the owner's answers to the fixes that needed a decision; every other fix is an architect correction.

| # | Fix | Question | Answer | By |
|---|---|---|---|---|
| R1 | B FX-D5 (amends PLAN §2.1 "Provisioning") | How are new followers set up? | **Through the HAT's own USB socket before SW1 is glued** (no firmware path, no authority key for new kits). The board's passthrough stays only for later servo swaps on assembled kits. | owner |
| R2 | B FX-B1 (amends D-B12) | Firmware signature checked at every boot? | **On update only** (`SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT`, no ON_BOOT). The verification key lives in the app image and can be rotated by a signed update; `diag`/`bench` images may be flashed unsigned by USB; the owner's release key is first needed at B10, not B03. | owner |
| R3 | B FX-B3 (amends D-B3) | ESP-IDF line | **The newest in-service line** (round 1 built the probe project on v6.1.1 with one PSA change); every probe of spec B re-run on the chosen digest. | owner |
| R4 | B FX-F2 (amends PLAN §2.1 "Stop button") | BOOT key as a stop input? | **Yes:** the HAT's BOOT key (IO0) is read at runtime as „stop and hold". | owner |
| R5 | B FX-F1 (Rule §2; amends PLAN §2.4 "Link loss in a program") | An energised arm the PC left alone | **Torque off after 5 minutes** without a heartbeat while holding (reworded by D1, 2026-12-08: 300 s from the later of the last heartbeat and the last successful ENERGISE; a refusing servo is asked again once a second, Q1 — „Round 1" below): the board switches torque off and the arm falls limp where it is (the board cannot plan a glide). Replaces the plan's "slow release in damping mode after a long idle hold". The owner accepts that a limp V1 may fall back toward the tower; the bench records how it falls (RG-H1 extended to a long hold). | owner |
| R6 | C F-3 (Rule §2) | A V1 without a leader (every V1 today) | **HOME only, programs OK:** activation glides to HOME and stays there with teleop off; Roboter Studio programs, jog, hand-guide and Cloud-Inferenz work; recording and „Leader an" are refused with a German sentence. `hardware_ready` needs no leader. | owner |
| R7 | C F-13 (Rule §2) | The robot tier is dead or hung at „Stoppen" / app close | **Ask, then torque off:** the station opens a short-lived arm-link client, reads the fall direction, shows today's tower question, then switches torque off. | owner |
| R8 | C F-12 | Where kit state lives | **Per PC:** arm check, camera roles, scene-camera profile, wrist-camera flag and `station_id` machine-wide under `%ProgramData%\EduBoticsStation\kit\` for the per-machine install; personal data (datasets, login, WebView profile) stays per account. | owner |
| R9 | C F-23 | `REST_POSE` and `contract_hash()` | **Outside the fingerprint:** in the contract block but not in `CONTRACT_NAMES`, so `contract_hash()`, every stored arm check and the printed kit sheets stay valid. | owner |
| R10 | C F-27 (qualifies PLAN §2.2 "unsigned pilot") | Unsigned pilot builds vs Smart App Control / AppLocker | **Unsigned first.** Pilot precondition, checked and recorded per PC before install: Smart App Control off or in evaluation; on AppLocker PCs only the per-machine (Program Files) install. The app's `--selftest` imports every compiled module and names a block in German. While unsigned, the pilot keeps python.org's PSF-signed 3.13 embeddable runtime; the unsigned python-build-standalone runtime (C F-7) comes only with the first signed release. Long term: Microsoft Artifact Signing once the legal entity exists. | owner |
| R11 | C F-28 (amends Q-C4) | Update signing | **Two keys + expiry:** a main and an offline backup Ed25519 key, both embedded; every manifest field signed, including `issued_at`, `expires_at` and `min_version`. Inno Setup's licence terms are checked and recorded. | owner |
| R12 | C F-30 (amends PLAN §2.3 "any role, without a teacher claim step" and Q-C7) | Securing the iPad LAN mode | **Pairing + PC-only upkeep:** an iPad must first scan the QR code shown on that PC (it carries a pairing secret); factory reset, app update and firmware update only from the PC itself (local zone); the firewall rule scoped to the program, the port and the local subnet, removed at uninstall. | owner |
| R13 | C F-8 (reverses Q-C8; pre-approves exactly this CI edit) | Native proof in CI on `main` | **Yes, from C4-01:** the Linux leg (server suite on the native lock + `native/tests`) on every PR; the Windows leg on PRs touching `native/**` or the server package; timeouts and an expected cost per run named. | owner |
| R14 | C F-5 | rosbridge's 5 s service-call cut-off | **No time limit** in the native rosbridge subset (React's own 10 s timer decides). Recorded as an `INTENTIONAL` difference from rosbridge 2.4.2 with its user-visible change (calls of 5–10 s now succeed); calls are awaited without a bounded pool, so a slow call never delays a „Stopp". | owner |
| R15 | C F-10 (pre-approves exactly this CI config edit) | Dependabot across two branches | **Yes:** the WSL ecosystems target `release/2.41`, frozen directories leave `main`'s list, `native/packaging` is added, deleted directories are removed at C7-06; the `GUI_VERSION` drift guard re-keyed. | owner |

| R16 | B O-R4-1 (Rule §2; widens the runaway guard approved in PLAN §2.4) | Which runaway rule? | **The wider rule** of spec B revision 4: a torqued joint more than 400 ticks (≈ 35°) beyond its window for two consecutive cycles is switched off when it has been inside its band since it was energised, or when its naive error runs the long way. It replaces „would run the wrong way across the seam", which misses crossings whose goal lies near a window end. Still subject to B15's bench sign-off. | owner (2026-11-29) |
| R17 | C OQ-1 (Rule §2 surface; refines R8) | Protecting the per-PC arm check | **Option (d): one calibration folder per Windows account inside the kit root** (`…\kit\calib\<sid>\`, writable only by its creator through the folder's ACL); the kit uses the newest admitted arm check of any account and the System page names whose it is (from the file's NTFS owner). No elevation; nobody can alter another account's file. A forged file of one's own still carries the author's name. | owner (2026-11-29) |
| R18 | C revision-4 extension of M18 (Cloud-Inferenz end rule, Rule §2) | Which board latches end a cloud run? | **Every latch the board sets during a cloud run** (`setpoint_lost`, `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key`, `idle_torque_off`) ends it at once through the one `_end_inference` with the latch's German sentence; the student activates again. | owner (2026-11-29) |

**R18.** Reading (2026-12-07, final verification of 2.41.9, finding 10): `RESTART_HOLD` (a board restart during a run) is such a latch, so it ends the run too — **confirmed by the owner on 2026-12-07** („Push with the rule"). Lands in spec C C4-09 and §7 (revision 8).

Left at their gates (not asked now): a carrier board before any sale (B FX-F3); the content of the `OWNER-FW-CI` job (B FX-F4).

## Motion design (owner, 2026-12-02)

The owner answered **„Yes"** to folding the staged motion plan of `docs/specs/2026-12-02-smooth-motion/RESEARCH.md`
(revision 2: its §0 recommendation, §5 spec changes, §6 hardware gates, and its §8 questions answered as revision 2
recommends, which is also the independent critic's position in `REVIEW-CRITIC.md`). Every number below is the research's;
every simulation number is given for the two servo-planner models the data cannot tell apart (`vc` / `none`), and only
hardware gate X1 decides between them. MD1–MD4 hold now; MD5 and MD6's switch wait for X1 by the stated rule.

| # | Decision | Where it lands | Amends | By |
|---|---|---|---|---|
| MD1 | **Board row interpolation now, no Rule §2 change.** The inference rail message carries the next row: the cloud tick publishes `[row_e @ 0, row_{e+1} @ 1/fps]` (one point when the next row is not queued), read through a new public `Schedule.next_row()`, never through `queue` (critic M8 d); only on `v1_studio`, the OMX keeps today's one point at 1.5/fps (revision 10: superseded by the owner's F9 of 2026-12-11 — every profile sends the next row, the OMX from 2.41.10). The arm bridge maps a 2-point message to `setpoint(q = p₀, v_ff = (p₁ − p₀)/(t₁ − t₀), span = t₁ − t₀)` and a 1-point message to `setpoint(p₀)` (a rest frame). The board interpolates each row forward from the frame's µs arrival stamp: `goal = round(q + v_ff·min(age, span)/10⁶)` (research E0's generator). TELEOP stays direct (goal = the relayed reading). Simulated effect against spec C as written: lag 117 / 67 → 91 / 46 ms, fingertip 27.1 / 15.7 → 21.5 / 10.7 mm, train = run 5.6 / 4.6 → 2.3 / 2.2 mrad | spec B appendix protocol §5.4 (target generator), B08, B13/B14 (`setpoint(q, v_ff=None, span_s=0)`), §8.3; spec C C4-09 (the two-point mapping), C5-07 (the cloud tick, `Schedule.next_row`), Appendix 3 (Rule §2 text) | PLAN §2.5 „Inference" **now**: „one action per control tick; no board-side buffering" → one action per tick plus its successor's slope; nothing buffered beyond one row. Q10 and D-B8 are **kept** | owner („Yes", 2026-12-02) |
| MD2 | **SETPOINT gains `v_ff i16[6]` (ticks/s) and `span_us u32`** (F 16 → F 32), before B18 freezes protocol 1 where possible; after the freeze an append-only SETPOINT2 carries them (critic m6). The board refuses a frame on the first failing rule, exactly like today's window refusal (dropped, counted, `setpoint_refused`, the previous frame stays): R0 `q_j ∈ W_j` (today's check; `W_j` = the EEPROM window ∩ the per-cycle band [128, 3967]); R1 `|v_ff_j| ≤ V_j`; R2 `span_us = 0` or `5 000 ≤ span_us ≤ 100 000`; R3 SETPOINT: `span_us = 0 ⇒ v_ff = 0`, TELEOP: `span_us = 0`; R4 `q_j·10⁶ + v_ff_j·S` inside the window in exact integers, `S` = the longest the generator extrapolates the frame (`span + G` for a SETPOINT row, `H_TELE` in TELEOP). Fuzzed: 200 000 frames and 2 000 closed-loop sequences, no accepted target and no written goal outside `W_j` | spec B appendix protocol §3.2, §5.4; B08 (`ValidateFields`, the 48 vectors of `sim/out/setpoint_validate.json`); B18 | — (new fields) | owner („Yes", 2026-12-02) |
| MD3 | **The servo registers stay as specified:** `Goal_Speed` 2840, `Goal_Time` 0, `Acceleration` 50 in every mode until X1 and X8 are in | spec B appendix protocol §5.2 step 5 (the per-mode table, today all 50) | D-B8 kept now | owner („Yes", 2026-12-02) |
| MD4 | **Bench gates on a real V1 (G-EXEC-V1):** X1 (servo planner identification) is the **precondition** of everything after it; X8 (noise and heat) with it; X7 (program legs next to the camera tower) on **today's** product (MD14); and three new gates: X10 (backlash and dead zone), X11 (the collision residual refitted under the executor that ships), X12 (leader noise and relay timing). Each with the research's pass bar (§6) | spec B appendix proofs §2.1 (the table), B09 (the gate list), B15/B16 (X11), B17 (X3, X12) | — | owner („Yes", 2026-12-02) |
| MD5 | **`Acceleration` 254 after X1, by the stated rule, with the owner's sign-off:** 254 in TELEOP and SETPOINT if X1 finds a `vc`-like planner (lag ≈ v/2A + loop) and X8 passes (≤ 3 dB(A) above Acc 50 at equal speeds, temperature within the rating); otherwise 50 everywhere (under `none` the register shapes nothing). MOVING keeps 50 until X7 | spec B appendix protocol §5.2 step 5, D-B8, B17 | **conditionally, after X1 + X8 + the owner's sign-off:** D-B8 (Acc 50 → 254 in TELEOP/SETPOINT) and B17's acceleration rule (it replaces „teleop stays `Acceleration 50` unless the lag record needs more") | owner („Yes", 2026-12-02) |
| MD6 | **The tracker is fully specified and verified now, behind ONE compiled switch `BP_TRACKER` for TELEOP and SETPOINT together, and switched on only after X1:** `none`-like → on; `vc`-like → on if E0 fails X4, else only with a quiet leader (X12 ≤ 1 tick) and a clean collision refit (X11). Law of research §1.4 (TRACK/BRAKE, anti-windup, Q8 integers); **brake in place for a stale stream** (target = the tracker's own position re-read every cycle, `v_t = 0`, never a return): TELEOP extrapolates `q + v_ff·age` for at most `H_TELE` = 30 ms, then brakes; SETPOINT brakes after `span` + 10 ms (`G`), target and `v_t` extrapolated through the grace; a rest frame brakes once the joint passes `q`; link loss brakes; **per-joint limits** (MD8); the **band-edge constraint** with `Ae = A²/J + A·n_v` (holds under a full acceleration reversal). The relay then sends `v_ff` = EMA 0.5 of reading differences (re-tuned by X12) | spec B appendix protocol §5.4 („Tracker"), §5.5, §5.6, B08 (vectors, mutants, `TrackerSteps`, `RampNoLag`, `BrakeNoReturn`, `EdgeNoClamp`), B14, B17 | **conditionally, only when `BP_TRACKER` is switched on:** Q10 („a far goal is executed as is, shaped only by the servo registers") is then overturned for TELEOP and SETPOINT — the far goal is executed through the tracker's limits. Until then Q10 holds | owner („Yes", 2026-12-02) |
| MD7 | **Stops per source:** the BOOT key, the heartbeat watchdog and MODE HOLD stay HOLD_COMMANDED (with the mode's register): the shortest stop in both models. The tracker's brake serves only a stale stream (TELEOP older than 30 ms, SETPOINT older than `span` + 10 ms, link loss). Collision relax and the tracking stop stay HOLD_MEASURED (near-zero speed only) | spec B appendix protocol §5.5 | — | owner („Yes", 2026-12-02) |
| MD8 | **Tracker limits per joint** (research Q3): the p99.9 of the teleoperated leader over three SO-100 datasets × 1.25, as exact Q8 integers, V capped at `Goal_Speed` 2840 (joint 1: 2.60 rad/s, 12.9 rad/s², 527 rad/s³; …; stop `A_s` 39.0 rad/s², `J_s` 3 068 rad/s³), re-derived from the first V1 recordings (X3); a tighten-only CONFIG for teachers | spec B appendix protocol §5.4, `arm_spec.py` (render-time `isqrt32_ok`) | — | owner („Yes", 2026-12-02) |
| MD9 | **The executor stamp on datasets comes later** (research Q5): when a V1 dataset can exist (a leader ships, O4/R6), C5-01's stamp carries the motion parameters only — the register table per mode, `BP_TRACKER` on/off, the hash of the per-joint limit table, the generator rule version — **never the firmware build**; a resume across stamps is refused like D3/D58, and a further Daten merge check joins like `scene_camera` — the **tenth** (erratum 2026-12-06, seam SB6: release 2.41.6 made `record_rule` the ninth, so `MERGE_CHECKS` already ends `…'scene_camera', 'record_rule'`; a count, not a change of the decision). Non-goal until then | spec C C5-01 (deferred, with this rule) | — | owner („Yes", 2026-12-02) |
| MD10 | **A tighter tracking stop (IDEA-B1 #3) is evaluated on bench data** (research Q6): the goal − arm figures ignore gravity offsets (X2); with the tracker the goal stays 60 / 45 ticks ahead at normal timing and 124 / 82 at a far start, without it 120 / 92 and 326 | spec B B15, appendix protocol §7.2, §15 IDEA-B1 | — | owner („Yes", 2026-12-02) |
| MD11 | **No fixed delay of inference targets** (research Q7): no fixed delay closes the train = run gap (E2 + 8 ms reaches 1.8 mrad at 64 ms of lag); decided after X3 with real numbers | — | — | owner („Yes", 2026-12-02) |
| MD12 | **No OMX work before the native app** (research Q8, §7) unless an OMX rig shows the staircase; the cloud tick's next row is gated to `v1_studio`. **Revision 10: no longer covers inference motion** — the owner's F9 (2026-12-11) sends the next row on every profile, the OMX's in 2.41.10 | spec C C5-07 | — | owner („Yes", 2026-12-02) |
| MD13 | **No lower speed cap for inference than for teleop** (research Q9): one envelope for both, per joint | — | — | owner („Yes", 2026-12-02) |
| MD14 | **Measure X7 on today's V1 now** (research question 10, critic M7): the legs of `sim/program_path2.py` at tempo 1 and 2 on today's V1 driver, encoders at 100 Hz through `TowerGuard.margins`; bar `d_min` ≥ −1.0 mm and `sweep` ≤ 13 mm on every leg. No change before it; if it fails, the options (each ask-first) are a tempo cap near the tower, MOVING at `Acceleration` 254 (after X1/X8), or a dynamics term in the tower guard's allowance (a Rule §2 change) | spec B appendix proofs §2.1; `docs/KNOWN-ISSUES.md` (today's product) | — | owner („Yes", 2026-12-02) |

**Kept, not amended:** O9 (Cloud-Inferenz's 0.3·old + 0.7·new blend), M18 (SETPOINT holds through gaps while
heartbeats flow) and R18 (every latch ends a cloud run); the TELEOP stream watchdog (1.0 s); the collision scope O10.

## Final verification answers (owner, 2026-12-06)

The owner answered the questions of the final verification round (`VERIFY-B-2026-12-02.md` §7, `VERIFY-C-2026-12-02.md`
§7, spec C §12.3): OQ-C1 … OQ-C4 one by one, everything else „all recommended". Each answer is the round's
recommendation. Where spec C had folded a different default meanwhile, the spec text is brought to the answer.

| Id | Decision | Amends | Where it lands |
|---|---|---|---|
| OQ-C1 | The pilot's interpreter moves to python-build-standalone ≥ 3.13.18 now, one base moved with every 3.13 security release, signed or not; the `pilot` row of `python.pin` and the „signing off ⇔ pilot" rule go | R10's interpreter half (python.org's signed embeddable build) | spec C C4-01 (the pin), C7-01, K21 |
| OQ-C2 | The pilot precondition is „Smart App Control **off**" (no longer „or in evaluation"), checked at every start; the per-PC sheet says that switching it on stops EduBotics until a signed release exists. Bringing Artifact Signing forward is worth considering (not decided) | R10's precondition | spec C C7-01, K26 |
| OQ-C3 | The native app records `grid` only: `EDUBOTICS_RECORD_RULE` is RETIRED in `robot_env.py`, `SlotSampler` stays untouched (2.41.6's N5 removes it later) | — (dataset D4 keeps the rollback for today's product) | spec C C4-08a, C5-01 |
| OQ-C4 | A skipped arm check acts KIT-WIDE: the newest admitted record of either kind (arm check or camera-only) wins across every account's folder; a copied camera-only record keeps the tower guard on the uncalibrated (larger) residual | T24's per-account skip rule, for the native app | spec C C4-11, Appendix 4 B6 |
| OQ-C5 = O-V2 | An inference rail message with more than two points, a first point not at 0 among two, or a non-increasing time step is malformed: nothing is sent and the cloud run ends through the one `_end_inference` with `CLOUD_BAD_ACTION_DE`; a one-point message stays a rest frame | — (Rule §2's existing end rule for a malformed chunk) | spec C C4-09 (M35 becomes unconditional) |
| OQ-C6 | `REST_POSE` stands BELOW the contract block of `scene_fixture.py`, like 2.41.4's `HANDHELD_BOARD`: the block and its sha256 stay untouched; still outside `CONTRACT_NAMES` | R9's placement | spec C C5-04 |
| OQ-C7 | Today's product gets both camera fixes on `release/2.41`: the Startseite hero's stream URL (drop `encodeURIComponent` in `RobotHero.jsx::streamUrlFor`) now, the Kamera-Tafel preview's QoS once rig gate RG-2H confirms it. It ships through the usual release steps, each asked first. **Superseded by Q1-E:** both shipped from `main` (2.41.7/2.41.8, 2.41.9) before the cut. | — | today's product (after the `release/2.41` cut) |
| O-V1 | The V1 stays at the factory P 32; P 16 (LeRobot's SO-follower value) is decided with bench X2's and X8's records (a provisioning change, ask-first) | — | spec B X2, X8 |
| O-V3 | R2 keeps 5–100 ms: a model recorded below 10 fps runs as rest frames (revision 7's fallback); widen only if such a V1 model appears and X3 shows it matters | — | spec B §8.3, appendix protocol §5.4 |
| O-V4 | Whether `Maximum_Acceleration` (register 85) must be provisioned for MD5's `Acceleration` 254 is decided with X1's record (an EEPROM change to every kit, ask-first) | — | spec B X1, MD5 |
| O-V5 | The teachers' limit is as specified: one `tracker_scale_pct` (20–100 %) for all joints, effective only with the tracker on, from the next mode entry; a limit that also works with the tracker off would be a new Rule §2 limit and is not this key | — | spec B §8.3 `config_tighten`, B08 |
| IDEA-C1 | ADOPT reusing rclpy's own scheduler, with the five conditions of spec C §15: four files vendored unchanged (`executors.py`, `callback_groups.py`, `task.py`, `waitable.py`) from the reference image's release (7.1.4 today, sha256 held by `test_reference_drift.py`); R14 judged by `ended_by_shutdown` on both sides; the thin layer's `WaitSet.wait` untimed behind a `time.sleep` deadline thread (R11); no claim of identical behaviour under contention. C4-04 builds and proves it; a condition that fails there comes back to the owner | the „decide at C4-04" of IDEA-C1 (now decided, proof at C4-04) | spec C C4-04, §15 |
| C#-host spike | One day for a small C# WebView2 host spike before C4-12, as the exit ramp from pywebview (its handlers navigate the main window; its internals are moving) | — | spec C C4-12 (optional spike before it) |

## Round 1 (2026-12-08 … 2026-12-11; `DECISIONS-R1.md`, `DECISIONS-R1-OPEN.md`, `BUILD-LOG-round1.md`)

Round 1 built B01, B03, B04, B06, B07a, B07, B08, B13a, B13 (spec B) and C4-0R, C4-00 (spec C). The owner answered the
final review's thirteen questions on 2026-12-08 („Yes, all recommendation") and delegated the remaining open questions
on 2026-12-10; the camera questions OD-CAM-1/2/3/4/6/7 went to the data-pipeline review (five reviewers).

| # | Decision | Supersedes / amends | Where it lands |
|---|---|---|---|
| D1 | The idle torque-off counts 300 s from the LATER of the last HEARTBEAT and the last successful ENERGISE; no once-per-silence flag (an ENERGISE without heartbeats after a torque-off is torqued off again) | R5's wording | spec B B08, §8.4, §9; appendix protocol §5.5 |
| D2 | The leader link carries the read-only bus alone; only `discovery.py` opens a port (an AST fence) | — | spec B B13, §8.12 |
| D3 | Discovery pings the Feetech ids at 1 Mbaud first; only a port that answered no ping is PROBEd and pulsed | the order of appendix protocol §4.2 | spec B B13; appendix protocol §4.2 |
| D4 | Rail parity stays ≤ 1 tick (whole-tick waypoints on the wire) | — | spec B B13 |
| D5 | The rail fixture decides `exact` by the result; exactness is required only under `EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE=1`, which `ci.yml`'s python-tests sets (one line) | C4-0R acceptance (1) | spec C C4-0R |
| D6 | ARM_SPEC (0x48): the board sends an 8-byte hash over every `arm_spec.py` constant after each HELLO_ACK; a different hash is refused | — | appendix protocol §2, §3.3, §4.1 |
| D7 | The legacy-client contract is the union of every `v2.41.x` tag, each fixture sha256-pinned | C4-00 item (8) | spec C C4-00 |
| D8 | The teacher web's Docker directory stays in Dependabot on `main` | C4-00 edit 7 | spec C C4-00 |
| D9 | The frozen GUI and Pi folders keep a `main` entry with limit 0 and ignore-all until C7-06 | C4-00 edit 7 | spec C C4-00 |
| D10 | (a) `docker-publish.yml` refuses a dispatch on `main`; (b) the release-channel check runs only when clients are built | C4-00 item (d) | spec C C4-00 |
| D11 | The flaky D14 recorder test is fixed in its own PR (merged as `a3da439b`) | — | — |
| D12 | One registry of today's files the native code reads (`native/protocol/reference_paths.py`) | the tools' own path constants | spec C C4-0R; spec B |
| D13 | `release/2.41` gets its own first commit; only cherry-picks between the branches | — | PR #97 (`b2dfa5e5`) |
| Q1 | A servo that refuses the idle torque-off is asked again once per `T_IDLE_RETRY_US` (1 s); an event only when the refusing set changes; review FW-R5 adds: an unanswered read-back is unknown, the servo stays in the retry and the read mask until a read shows 0 | implements D1 | appendix protocol §5.5 |
| Q2 | Dependabot never proposes `supabase/setup-cli`'s next major (v3 installs the CLI from npm with floating dependencies beside the production credentials); long term a pinned, SHA-256-checked CLI | — | `.github/dependabot.yml` (C4-00's 4th commit) |
| Q5 | A maintenance release refuses a VERSION whose major is ≥ 3 (on `main` and in `release/2.41`'s own `release.yml`); W6 refuses any major but 2 | — | C4-00; C7-01 takes W6's guard over (revision 9) |
| Q12 = OD-CAM-5 | The MJPEG source sends at most `max_fps` parts a second per stream (default 15, URL 1–30), the newest frame, by the rule `≥ 1/max_fps − T/2`; a third INTENTIONAL entry | — | spec C C4-06, Appendix 1 A7 |
| Q16, Q18 | The Windows spikes run from `main` after round 1 merges, while the repository is public; the workflow is staged with the repository's pins by `stage_workflow.py` | spec B §3.4 | spec B §3.4, B04 |
| Q19 | Before any Modal deploy of `inference_app.py` from `main`, the two parity tests run in the 2.41.9 server image (`DEPLOY.md` §2b); C4-01's proof job must run `test_chunk_engine_parity.py` | — | spec C C4-01 |
| Q20 | A reconnect with a frame in flight always ends the rail message (STATE's `last_cmd_id` also counts refused commands) | — | spec B §8.12 |
| Q21 | The priority lane for STOP, TORQUE_OFF and MODE HOLD; at most 11 ids unanswered; the board remembers 32 | — | spec B §8.12; appendix protocol §2 |
| O3 | A follower link that ended `failed` is re-discovered by B14's supervisor every 2.0 s | — | spec B §8.12 |
| O4 | No end-session message after `schema_mismatch` / `arm_spec_missing` | — | spec B §8.12 |
| O5 | A missing ARM_SPEC re-PROBEs; three misses per connect → 74 `arm_spec_missing` (own sentence); only a received different hash is `schema_mismatch` | D6's first build | appendix protocol §2, §4.1, §4.3 |
| Versions | 2.x = the WSL product, 3.0.x = `main`'s cloud-only bridge (VERSION 3.0.0 since C4-00), the first native version open until C7-01 (4.0.0 recommended; owner „decide later", 2026-12-10) | — | spec C C7-01 |

Also built and recorded without a new decision (the reviews' fixes): the motion epoch of the board client (reviews
AL-R6 … AL-R8: a newer motion command ends a rail message `superseded`, no code, no sentence; nothing older is re-sent
behind a stop; a refused MODE leaves the owed STOP), code 126 `traj_aborted`, the raw X‖Y verification key (B03's spec
correction), the board's command memory of 32, `cmd_id` 0 refused, one bus-progress counter, HOLD_MEASURED keeping a
missing servo's goal.

### Revision 9 (2026-12-11): what changed in the specifications
- **Spec B main** — the revision-9 header; B03 (raw X‖Y key, esptool 5.6.0 spelling), B04 (as built; acceptance 1
  and 2), B06 acceptance 5 (199/200 ms), B07a (register 7 not read, `model`), B08 (D1, the retry, FW-R5, the command
  memory), B13a and B13 (as built: ARM_SPEC handling, silence 1.5 s, the window, discovery order, one APPEND in flight,
  abort, `superseded`, acceptance 3 and 4), B14 (the motion epoch is its seam; the sync glide is a second TRAJ
  producer; O3), §3.4 (spike branches staged from `main`), §8.3 (`traj` mode `replace` only), §8.4 (the arrival
  stamp; D1), the new §8.12 (the motion epoch, the priority lane, the re-send fence, the reconnect rule, O3, O4), §9
  (two rows), the new §16 (the places where the code and the specification differed, and which was followed).
- **Spec B appendix protocol** — header; §2 (ARM_SPEC after HELLO_ACK, memory 32, `cmd_id` 0, sessions), §3.3
  (ARM_SPEC row, LOG sanitising), §3.4 (the re-send's preconditions), §3.8 (`n_pos`), §4.1 (74, 126, `superseded`),
  §4.2 (ping first), §4.3 (two sentences, `traj_too_large`), §5.2 (one progress counter), §5.3, §5.4
  (HOLD_MEASURED), §5.5 (the idle torque-off as reworded by D1), §6.2 (register 7), §8 (the raw key; `bench`'s BT).
- **Spec B appendix proofs** — header; §3.2 (the staged workflow, the task registration, the gate).
- **Spec C main** — header (C4-00 merged; versions; W6's guard; decided package changes); §10 seam (3); §7's CI row.
- **Spec C appendix phase 4–5** — header; C4-0R (acceptance 1, paths, as built); C4-00 (as built and merged; item
  (d)); C4-01 acceptance (3); C4-06 (the rate rule, acceptance 1, 6, 6b, new 6c); C4-09 (a `boot` before the first
  sample is an attach; the motion epoch; codes 74 and 126).
- **Spec C appendix compat-runtime** — header; A7's third MJPEG entry. **Appendix system-api** — header; B3's
  `/video/stream` row. **Appendix phase 6–7** — header; C7-01 (versions, W6's guard with files.may and acceptance
  16, acceptance 9 and 13).
- No owner decision of an earlier round changed; R5 is read as D1 rewords it.

## Data-pipeline review (2026-12-11; owner: „take all recommendations"; `DATA-PIPELINE-REVIEW-SUMMARY.md`, `DECISIONS-R1.md`)

Five zero-trust reviewers (A cameras, B recording and Daten, C training, D inference, E robot) judged 92 points:
47 best known, 46 with something better, 12 majors, no blocker. The native plan's two majors were reviewer A's MA-3
(no capture-fidelity package) and reviewer E's D3 (B14's handover bound at `Acceleration` 254).

| # | Decision | Replaces | Where |
|---|---|---|---|
| N1 | C4-10b: cameras bound to their Media Foundation link (never an OpenCV index), a time-based reopen (3 s), the camera's own JPEG with a frame check, read split from derivation, the ingest without its 5 s idle cut and with every payload checked, constant frame rate + 50 Hz anti-flicker + a German „zu dunkel" warning; OD-CAM-3's raw Media Foundation reader behind the same interface (C4-10c), OpenCV the default until the camera spikes pass; the wire stamp stays the after-read QPC | C4-10's „today's capture code unchanged" | spec C C4-10b, C4-10c, C4-11, Appendix 2 T2/T4, Appendix 4 B3; spec B appendix proofs §3.3, §4.2 |
| N2 | B14 with reviewer E's C1 (handover bound by TELEOP's register: 0.30 rad at 50 or with the tracker, 0.10 rad at 254 without), C2 (PREPARE reports the leader's speed; the engine waits for a still leader and retries at most twice), C3 (pluggable relay tick source, `sys.setswitchinterval(0.0005)`, a `RealProcess` timing test; X12/BC-4 measures both; since 2026-12-27 `sys.setswitchinterval(0.001)`: below 1 ms Windows does not wait at all, C4-12b) | the fixed 0.30 rad; one retry | spec B B14, §8.3, appendix protocol §3.8, §5.6, §6.5; spec C C5-02, C5-03 |
| OD-E6 | No `Acceleration` cell moves to 254 before C1 and the chunk-join fix are in (F2 in the shared `chunked_publish`, both products; C6-01b goes further in the app) | MD5's X1/X8 rule alone | spec B B17, §5, §9, appendix protocol §5.2 |
| N3 | The native recorder on LeRobot 0.6.1 at h264 yuv420p `g` 2 CRF 21 `tune=psnr` `preset=veryfast` (the paused port's WP1 + WP3, rebased), before C5-01's first recording; training and inference stay on 0.5.1; a CI fence (the 0.5.1 trainer trains, the API's preflight accepts, a 0.6.1-written fixture); **Rule §5 amended** (the CLAUDE.md sentence lands with the code); OD-CAM-7's q95 for the Windows tower outside frame in the same commit (C5-00 sets C4-10b's `CAPTURE_JPEG_QUALITY`) | Rule §5's one-version rule for the native site; CRF 30 | spec C C5-00, C4-10b, Appendix 3's §5 rows |
| N4 | One rail message per move and `stop('path')` on „Stopp" in the app (reviewer E's D2 fix (b)); the fleet's F2 changes the fixture C4-0R records | the ≤ 1 s chunk tail (a §5 non-goal) | spec C C6-01b, C4-0R, C4-09 |
| N5 | A per-frame timing column `edubotics.timing` in V1 datasets from the first (reviewer B's OD-B3) | — | spec C C5-01 |
| N6 | A resumed dataset keeps its own encoder profile; no new refusal (reviewer B's OD-B4) | CAMERA-DESIGN §4.3's refusal across profiles | spec C C5-00 |
| OD-B1 | The per-episode checkpoint (the fleet's F1) proven in the native recorder | — | spec C C5-01 |
| N7 = O10, scope M5 = (a) | The collision stop covers every moving arm motion — programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides — through the board's PROGRAM scope (MOVING/STOPPING, which every rail message enters, whatever its `purpose`); it switches on only after X11 shows 0 false trips on all of them (180 legs in seven classes; reviewer E's OD-E3, the owner's answer M5 = (a) of 2026-12-11); SETPOINT stays off; a trip outside TELEOP is an arm fault **What „covers“ means (2026-12-25):** in every mode the stop judges a joint only once it rests (|ω| ≤ 0.05 rad/s). A program or a glide that runs into a hand trips when its leg ends or the arm stalls, not while it moves; until then only the servos' own torque limit bounds the force (`SPEC-B-appendix-protocol.md` §7.4). The owner reads this before PROGRAM is signed. | O10 open | spec B B16, appendix protocol §7.4, appendix proofs X11; spec C C5-03, C6-01 |
| N8 | F-11 as spike S12 measured it (wildcards bind beside `127.0.0.1:P` but receive none of its requests; `localhost` tries `::1` first; the host uses `127.0.0.1`); Windows device names refused by `dataset_paths.confine` (S9); exact decode goldens instead of R21's ±1 (reviewer D's Q19, MINOR-3); OD-CAM-2's upload rule with the re-encode off the timer thread (MINOR-1); OD-CAM-6 accepted | R21's ±1; „always q90" | spec C Appendix 4 B2, C5-05, C4-05, Appendix 1 R21, C5-07, C5-00 |
| OD-E4 | The relay's clock: measure the timer and the STATE-clocked variant in X12/BC-4, ship the one that passes | the timer by spec | spec B B14, B17, appendix proofs X12 |
| OD-E5 | On-board teleop stays conditional on B17's lag; `O8.json` adds its non-lag gains and its bus-fault cost | — | spec B B17 |
| F9 (owner, 2026-12-11, a Rule §2 sign-off without a measurement gate) | „Drive the arm during inference exactly as during recording." Every profile's inference rail message is `[row_e @ 0, row_{e+1} @ 1/fps]` through `Schedule.next_row()` — „unless the builder proves another form closer to teleop" (the owner's clause) —: the OMX in maintenance release 2.41.10 (the shared package, on `main` first; being built on `fix/dpr-motion-joins`, in progress when this was written), the V1 app in C5-07, whose exception for the OMX is dropped; reviewer D's OD-D1 is closed and question 17's H-D1 only checks the result (inference lag minus teleop lag ≤ 20 ms expected) | MD12's gating of the next row to `v1_studio`; OD-D1 (a) and the review summary's „measure first" for F9 | spec C C5-07, §1, §5, §6; SPEC-DECISIONS MD12 |

**Measure first (open, each with its trigger in spec C §5 or spec B §5):** OD-B2 (slot backlog), OD-B5 (byte-identical
untouched files), OD-D3 (pre-hold chunk), OD-D4 (local CPU inference), OD-D6 (hedged request), reviewer C's D1 (GPUs by
cost per step, after the ten production logs — how they are read is the owner's open Q6) and D3/D4 (augmentation and
bf16 A/Bs). (F9 left this list: the owner decided it the same day, row above.) Reviewers' delegated decisions OD-CAM-1 … 7 and Q19 stand.

**From round 2's builders (not decisions; recorded in spec B revision 10):** B02 already provides
`test_native_bench_teleop_lag.py::KnownLag::test_recovers_37ms`, so B17 names
`test_native_bench_v1_lag.py::ArmLinkSamples::test_a_known_37ms_lag_from_arm_link_samples`; X7's „executed = commanded
gives 0" holds to resolution only (`sweep` ≤ 0.5 mm, `d_min` on the 1 ms refined grid), and its leg split is „leaves the
previous leg's straight joint-space line or runs back along it"; B05 opens the run pipe on a global name and in the
container namespace, and C6-02 records both. **Spikes:** run 2 passed all eight GitHub records (S7, S8, S9, S10, S11,
S12, S13a, S16; PR #108).

**Not folded, code truth:** reviewer E's „LeRobot records the sent, clipped action" holds for no branch — LeRobot
0.5.1's and 0.6.1's `record_loop` record the teleop action (`act_processed_teleop`) before the robot processor and
`send_action`'s clip, 0.5.1's policy branch records the robot processor's output, also before that clip, and 0.6.1
has no policy branch (read in both sources; the critic corrected the first wording); the plan's „before any clamp"
stands.

### Revision 10 (2026-12-11): what changed in the specifications
- **Spec B main** — the revision-10 header; B02 (X7's leg split, acceptance 7's resolution), B05 (the run pipe on two
  names, as built), B14 (C1–C3, the relay read with a silent servo, the recorded action's convention, acceptance 10–12),
  B16 (O10 decided, its acceptance), B17 (OD-E6, BC-4, the new failing test, `O8.json`'s criteria), §5 (five rows: two
  changed, three added), §8.3
  (`teleop_prepare`'s `leader_speed_rad_s`, `teleop_on`'s bound), §9 (two rows changed, one added).
- **Spec B appendix protocol** — header; §3.8 (`leader_speed f64[6]`), §5.2 (OD-E6 in two cells), §5.6 and §6.5 (the
  bound), §7.4 (the compiled scope).
- **Spec B appendix proofs** — header; §2.1 X7, X11 (180 legs of every moving arm motion, BC-6, M5 = (a)), X12 (BC-4); §3.3 (run 2, run 1's
  two findings, the `S-CAM` rows); §4.2 (O5's procurement rule).
- **Spec C main** — header; §3.1 (S7, S16, S12, S10/S9, collision, teleop-lag rows); §4.1 (three gate ids,
  `OWNER-CI-EDIT`'s list); §4.2 (C4-10b, C4-10c, C5-00, C6-01b rows; C4-11, C5-01, C5-03, C7-01 rows); §5 (the stop
  row struck, the OMX rail row's trigger, the measure-first row, three new rows); §7 (six rows: one changed, five added); §10 items 62–70;
  §12.1 K31–K33; IDEA-C3's note.
- **Spec C appendix phase 4–5** — header; C4-0R (F2's note); C4-01 acceptance (3); C4-05 acceptance (5) and its gate;
  C4-09 (`rail.py`); new C4-10b and C4-10c; C4-11 `dependsOn`; new C5-00; C5-01 (revision-10 paragraph, `dependsOn`,
  gate, files, acceptance 11–13); C5-02 (the bound, the stillness wait, two retries, a test); C5-03 (the bound,
  acceptance 3, gate, default); C5-05 (S9); C5-07 (OD-CAM-2, files, acceptance 6).
- **Spec C appendix phase 6–7** — header; C6-01 acceptance (9); new C6-01b; C6-02 acceptance (6); C7-01 `dependsOn`.
- **Spec C appendices compat-runtime** (R21), **system-api** (B2's S12 facts, B3's camera row), **invariants** (the
  collision, pin-site, gates and Rule §5 rows), **tower kit** (T2, T4, the wrist-camera note).
- **F9 (owner, 2026-12-11)** — spec C C5-07 (the OMX's one-point exception dropped, its test replaced), §1's
  inference paragraph, §5's OMX row struck, §6's next-row row, the phase 4–5 appendix's revision-6 note and C4-0R's
  note (the fixture's `inference_point` entries); MD12's row; PLAN's inference row.
- **PLAN.md** — the review's paragraph; the collision-scope row and O10; the teleop proximity note; the inference row (F9).
- No owner decision of an earlier round changed except where a row above says what it replaces.
- **Fix round (the critic's review of revision 10, no blocker):** C6-01b's stop fallback moved into `chunked_publish`
  for every caller, K33 and the glide's sentence reworded (M1); C4-10b's source seam, through which C4-10c reaches the
  read path (M2); the rebinding rule for a link that changes with the port, acceptance (4b), HC-5's bar (M3);
  reviewer E's BC-4 bar and its „neither passes" branch (M4); the reference lock in `python_locks.sh` and `LOCKS`,
  and its lockstep with the training lock (M6); the minors m1–m14 (what LeRobot records, the C4-05 index gate, F2 as
  the chunk-join fix, a total and strict `handover_bound_rad`, the stillness values as assumptions and acceptance
  11's noise, `DARK_LUMA`'s rule and where `dark` travels, the first-frame clock and the reader's timeout, q95 with
  C5-00, the garbage frame after the preamble, how CRF 30 is observed and the fixture's tolerance, C7-03's
  loopback measurement, C7-11's and Appendix 3's citations, F9 in progress with the owner's clause and the companion
  commit, reviewer E's m5 in the MOVING row, the counts here and the reset of `last_stop_was_on_path`). M5 (N7's
  scope): the owner answered (a) — every moving arm motion (programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides), on only
  after X11 shows 0 false trips on all of them; X11's leg list, B16, appendix protocol §7.4, C5-03 (3), C6-01 (9),
  Appendix 3's collision row, PLAN's row and O10 say so; SETPOINT stays out.

## Owner decisions 2026-12-12 (leader, boards, wrist camera) (`DECISIONS-R1.md` „Owner answers 2026-12-12 (evening)", `LEADER-DESIGN-O4.md` revision 3)

The owner asked for the lighter leader's design only (no stand-in), answered the design's questions Q1–Q4 and its
remaining supply question the same day, confirmed the two boards and chose the wrist camera. The evening's other
answers (the HAT bench, C4-01's `urdf-parser-py` skip and Python pin, B14's acceptance 6) are folded by their own
branches and are not repeated here.

| # | Decision | Replaces / amends | Where it is folded |
|---|---|---|---|
| O4-Q1 | **The leader's servos are Feetech STS3215 on every joint, used only as position sensors** (torque off forever; the owner asked for easy turning). **The variant (owner, the same night): „note down for the leader only C001 servos" — ST3215-C001 on all six** (it supersedes the design's revision-2 C044/C046). CONFIRMED from Feetech's C001 page: 7.4 V class, operating 6–7.4 V, stall torque 19.5 kg·cm @ 6 V (its own list says 16.5), a 12-bit magnetic encoder, 4096 per 360°; PLAUSIBLE, not on that page: gear ratio 1:345 and Model_Number 777 (the sample ping confirms it), so `LEADER_ACCEPTED_MODELS` narrows to {777}. 1:345 is the stiffest STS3215 gearing: the feel of the base, wrist and claw is a risk, LEADER-FEEL its bar, the owner's call if it fails (removing the gears, SO-100's method, is his option; default „gears in"); more friction may let LEADER-STAY shrink the springs. C001 shares the follower's housing and, PLAUSIBLY, its model number, so the voltage-class check, one leader dot colour, the id label and separate spares matter more. The sample bench: 2 × C001 beside a follower 12 V part. Two zero-free-length springs (shoulder ≈ 0.65 N·m, elbow ≈ 0.81 N·m through a belt) carry the arm's weight, an overhead spring reel is the fallback. Zero on the follower's jig pose, identity mapping (the claw too), nothing stored per kit | PLAN §2.1's „easier-turning 12 V servos"; IDEA-B2 (adopted, below) | PLAN §1 note, §2.1, §4 O4; spec B §17 (B11, §6.2, §8.4, §15, appendix protocol §6.5, appendix proofs §2, §4.1); spec C revision 11 (§3.1, §4.1, C5-01, C5-09) |
| O4-Q2 = the rollover fix, option 1 | `mapping.py` reads each leader tick relative to its window's centre, so a few ticks past an end count as „at the end" (clamped, no motion); a mechanical stop a few degrees before the end stays a possible extra layer (option 5) | — | spec B B14's fix round, on its branch `feat/native-r2-b14` (B13's `mapping.py`, test `Seam`); referenced from spec B §17 and appendix protocol §5.6 |
| O4-Q3 | **No calibration step:** a read-only „Leader prüfen“ with the leader in its printed holder (the fingerprint and one sample, the mapped pose against HOME within 0.05 rad per joint; no motion, nothing written; a leader that fails is re-provisioned by EduBotics) | spec C's O4 row („a calibration step on the System page") | spec C §3.1, revision 11 |
| O4-Q4 | **No glitch rule now** (dropping a reading that jumps more than 0.5 rad in 10 ms); decided after the 2-hour LEADER-GLITCH bench records real leader glitches | — | spec B appendix proofs §2 (LEADER-GLITCH) |
| Leader supply | **The leader's own regulated 6 V 2 A supply on a 5.5 × 2.1 mm barrel plug into its own Bus Servo Adapter (A), never XT60** (the follower's 12 V XT60 supply cannot reach the 7.4 V leader servos); a supply-voltage READ (`Present_Voltage` 5.0–8.4 V) refuses a leader on the wrong supply at provisioning (before any write) and at every PREPARE (new fp code `voltage`); the O8 fallback onto the HAT's bus needs a leader bus cable with a 12 V → 6 V step-down | PLAN §2.1 „One 12 V XT60 supply per board" for the leader | PLAN §1, §2.1, §4 O8; spec B B11, B17, §6.2, §8.4, appendix protocol §4.3, §5.6, §6.5, appendix proofs §2 (B2d, LEADER-LIMP); spec C C5-02 |
| No stand-in | No second V1 as a stand-in leader for now | spec B's interim leader (B11's gate, LEADER-LIMP, X11's sync glides, appendix proofs §4.1) | PLAN Phase 3; spec B B11, B17, §7, appendix proofs §2, §2.1 X11, §4.1 |
| Boards | The follower on the Waveshare Bus Servo Driver HAT (A) (ESP32 and servo bus circuit, our firmware); the leader on the Waveshare Bus Servo Adapter (A) (USB serial, about 5 USD) | confirms PLAN §2.1 | PLAN §2.1 |
| O5 | **The wrist camera is the Innomaker U20CAM 720p; the owner designs its mount.** Its mount, cable route and effect on the claw's reach and the tower guard's arm model are still to be designed (C5-01's `O5-geometry`) | PLAN O5's „model" | PLAN §1 note, §2.1, §4 O5; spec B appendix proofs §4.2; spec C revision 11 (§3.1, §4.1, C4-10, C4-10b, the tower-kit appendix) |

**IDEA-B2 adopted (2026-12-12, owner O4), with four deviations from LeRobot's SO-101 recipe:** the servos are
sensors only (torque off forever, structurally limp as Q-B2 already required); one variant on every joint, the
owner's ST3215-C001 — SO-101's own 1:345 shoulder part (PLAUSIBLE ratio) — instead of SO-101's per-joint gearing, so
the 12 V question of the idea's check (1) is answered by a 7.4 V part; the counterbalance springs carry the weight;
and the leader has its own 6 V supply. The claw map is the identity (the follower's claw mechanics copied), the general
form of the idea's two-point map. Checks (2) ticks per output turn and (3) LEADER-LIMP run on C001 in the design's
sample bench; check (4) holding at rest is LEADER-STAY.

## Ideas recorded for later (not decisions)

| # | Idea | Where it is | When it is decided | By |
|---|---|---|---|---|
| IDEA-B1 | Six upgrades of the V1 collision stop: current as the signal, an inertia term with a speed-dependent threshold, a servo-response tracking stop, lower torque caps where gravity allows, programs in scope (Cloud-Inferenz stays off), a fit per kit. **Item 5 decided 2026-12-11 (owner N7, scope M5 = (a)): every moving arm motion joins the compiled scope after X11; Cloud-Inferenz stays off** | spec B §15, pointers in B15 and B16 | when B15/B16 come up, with the B6 data each item names, before B18 freezes protocol 1; each yes is a Rule §2 sign-off. **Item 3 since 2026-12-02 (MD10):** evaluated on bench data (B5, X2's gravity offsets) under the executor that ships; it needs a goal that does not race far ahead of the arm, which the tracker gives, and the board generator at `Acceleration` 254 at normal timing too (research §4.3) | owner recorded it (2026-11-29) |
| IDEA-C1 | Reuse rclpy's own scheduler (`executors.py`, `callback_groups.py`, `task.py`, unchanged) over a thin layer of our own, instead of writing one; prove the thin layer against real rcl and the scenarios under load (risk K1) | spec C §15, pointer in C4-04 (Appendix 5) | when C4-04 comes up, after its probe (r01–r11 over a stand-in layer) | owner recorded it (2026-11-29) |
| IDEA-C2 | One observation rule (LeRobot's) for recording and inference — owner decisions D1–D8 of `docs/specs/2026-11-30-dataset-fidelity/` (leader not interpolated, resume across rules refused, `grid` default after the no-rig test, recording and inference in one release, WP-1 kept, WP-4 its own spec later) | spec C §15, pointer in C5-01 (Appendix 5) | decided; ships in today's product as 2.41.6 (before the `release/2.41` cut, Q1-D), after the critic re-check of proposal revision 3 | owner decided D1–D8 (2026-11-30) |
| IDEA-B2 | LeRobot's SO-101 leader recipe as O4's default: STS3215 servos with gentler gearing, mapped one-to-one in calibrated joint space, a two-point claw map | spec B §15 | when O4's mechanical design starts, before B11/B13 fix the leader, after the 12 V question and a ticks-per-turn check. **Adopted 2026-12-12 (owner O4) with deviations** — „Owner decisions 2026-12-12" above | recorded by the conductor at the owner's request (2026-11-30) |
| IDEA-C3 | Camera streams that recover on their own (`mjpeg.py` ends a silent stream, the page reconnects, the capture reopens a dropped camera) plus an hours-long soak on `SCHOOL-PC` (revision 10: item 3 answered by C4-10b's 3 s reopen and C4-10c's reader) | spec C §15 | when C4-06 / C4-10 come up, after today's freeze (KNOWN-ISSUES) is investigated (the page half shipped in 2.41.9) | recorded by the conductor at the owner's request (2026-11-30) |

## Facts found while specifying (not decisions)

- A concurrent session's uncommitted fix (2026-11-25) shows that 2.41.0's arm check can never prove rest on a real clock, so no kit can be calibrated on 2.41.0. Hence Q1.
- The executed PowerShell tests run locally in the existing `review-pwsh-own:local` image (57 tests, 0 skipped); CI stays authoritative.
- CLAUDE.md's "V1 boot probe pings id 7" is wrong: only the scan prober does (spec B C1).
