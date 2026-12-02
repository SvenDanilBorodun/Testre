# Owner decisions on the three specs (2026-11-25)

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
| Q1-D | Amends Q1-C (2026-11-30): one release before Phase 0 and one after it? | **Yes.** (Amended 2026-12-02, dataset decision D10: `v2.41.5` is tagged but never released on its own; 2.41.6 carries Phase 0 to the schools, the cut from `v2.41.6` is unchanged.) 2.41.4 = the Kamera-Tafel hand lens step alone, through the normal `main` pipeline (PR #73, advertised by W6 on 2026-11-30). Phase 0 follows as **2.41.5** („2.41.5 after the other release“). The dataset-timing change (`docs/plans/2026-11-30-dataset-fidelity/` D6) then ships from `main` as **2.41.6**, and `release/2.41` is cut from **`v2.41.6`**, not from Phase 0's tag („Hold the cut, ship 2.41.6“). Phase 0's release or tag reads 2.41.5 wherever an older note gave it another number; the cut, the cut tag and what is recorded from it (`A-BRANCH-CUT`, C4-00's legacy-client recording, spec C's reference image) read 2.41.6; the release before Phase 0 reads 2.41.4. PLAN.md, spec A and spec C carry this as their first release-number note. Spec C's tower-kit inventory carries 2.41.3's camera-only record and 2.41.4's Kamera-Tafel (folded 2026-11-30). | owner |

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
| R5 | B FX-F1 (Rule §2; amends PLAN §2.4 "Link loss in a program") | An energised arm the PC left alone | **Torque off after 5 minutes** without a heartbeat while holding: the board switches torque off and the arm falls limp where it is (the board cannot plan a glide). Replaces the plan's "slow release in damping mode after a long idle hold". The owner accepts that a limp V1 may fall back toward the tower; the bench records how it falls (RG-H1 extended to a long hold). | owner |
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

Left at their gates (not asked now): a carrier board before any sale (B FX-F3); the content of the `OWNER-FW-CI` job (B FX-F4).

## Ideas recorded for later (not decisions)

| # | Idea | Where it is | When it is decided | By |
|---|---|---|---|---|
| IDEA-B1 | Six upgrades of the V1 collision stop: current as the signal, an inertia term with a speed-dependent threshold, a servo-response tracking stop, lower torque caps where gravity allows, programs in scope (Cloud-Inferenz stays off), a fit per kit | spec B §15, pointers in B15 and B16 | when B15/B16 come up, with the B6 data each item names, before B18 freezes protocol 1; each yes is a Rule §2 sign-off | owner recorded it (2026-11-29) |
| IDEA-C1 | Reuse rclpy's own scheduler (`executors.py`, `callback_groups.py`, `task.py`, unchanged) over a thin layer of our own, instead of writing one; prove the thin layer against real rcl and the scenarios under load (risk K1) | spec C §15, pointer in C4-04 (Appendix 5) | when C4-04 comes up, after its probe (r01–r11 over a stand-in layer) | owner recorded it (2026-11-29) |
| IDEA-C2 | One observation rule (LeRobot's) for recording and inference — owner decisions D1–D8 of `docs/plans/2026-11-30-dataset-fidelity/` (leader not interpolated, resume across rules refused, `grid` default after the no-rig test, recording and inference in one release, WP-1 kept, WP-4 its own spec later) | spec C §15, pointer in C5-01 (Appendix 5) | decided; ships in today's product as 2.41.6 (before the `release/2.41` cut, Q1-D), after the critic re-check of proposal revision 3 | owner decided D1–D8 (2026-11-30) |
| IDEA-B2 | LeRobot's SO-101 leader recipe as O4's default: STS3215 servos with gentler gearing, mapped one-to-one in calibrated joint space, a two-point claw map | spec B §15 | when O4's mechanical design starts, before B11/B13 fix the leader, after the 12 V question and a ticks-per-turn check | recorded by the conductor at the owner's request (2026-11-30) |
| IDEA-C3 | Camera streams that recover on their own (`mjpeg.py` ends a silent stream, the page reconnects, the capture reopens a dropped camera) plus an hours-long soak on `SCHOOL-PC` | spec C §15 | when C4-06 / C4-10 come up, after today's freeze (KNOWN-ISSUES) is investigated | recorded by the conductor at the owner's request (2026-11-30) |

## Facts found while specifying (not decisions)

- A concurrent session's uncommitted fix (2026-11-25) shows that 2.41.0's arm check can never prove rest on a real clock, so no kit can be calibrated on 2.41.0. Hence Q1.
- The executed PowerShell tests run locally in the existing `review-pwsh-own:local` image (57 tests, 0 skipped); CI stays authoritative.
- CLAUDE.md's "V1 boot probe pings id 7" is wrong: only the scan prober does (spec B C1).
