# Fixes for specs B and C — both review rounds merged (2026-11-28)

Sources: `REVIEW-B.md` + `REVIEW-B2.md` (spec B), `REVIEW-C.md` + `REVIEW-C2.md` (spec C). Round 2 was zero-trust:
its own full pass first, then every round-1 finding adjudicated. Round 1 held up: spec B 28 of 32 findings
confirmed, 4 corrected, 0 refused; spec C 30 of 38 confirmed, 7 left plausible (need Windows), 1 corrected,
0 refused. The IDs below (`FX-…` for B, `F-…` for C) point to the exact change and its proof in the round-2
reports, §5.

**Totals:** spec B 58 fixes (2 blocker, 15 major, 33 minor, 8 nit); spec C 32 fixes (3 blocker, 21 major,
8 minor bundles). Neither spec is ready to code; both architectures stand.

---

## 1. Decisions needed from the owner first

| # | Decision | Recommendation | Blocks |
|---|---|---|---|
| 1 | **Follower setup path** (B FX-D5): provision through the HAT's USB socket before SW1 is glued, keep the board passthrough only for later servo swaps — or keep the passthrough as the only path | USB socket before gluing (no firmware path, no authority key needed for new kits) | B10, B11 |
| 2 | **Firmware signing** (B FX-B1, informational): check the signature on update only, not at every boot | Accept: Espressif says the boot check adds no real security without secure boot; it blocks key rotation and makes every bench flash need your key. Your key is then first needed at B10, not B03 | B03 |
| 3 | **ESP-IDF line** (B FX-B3, conductor) | The newest in-service line (round 1 built the probe project on v6.1.1 with one change), or stay on 5.5.6 with a written migration package before 2028-01 | B03 |
| 4 | **An energised arm the PC left alone for a long time** (B FX-F1, Rule §2) | Name it as a policy; extend the RG-H1 bench to a long hold before deciding | B8 bench |
| 5 | **BOOT key as a stop input** (B FX-F2) | Yes, zero hardware cost | B09 |
| 6 | **A V1 without a leader** (C F-3, Rule §2) — every V1 today has none | Activation = HOME only, teleop off, programs allowed; recording and leader-enable refused with a German sentence | C4-08a, C4-09, C5-01, C5-02 |
| 7 | **Native proof in CI on `main` from C4-01** (C F-8; reverses Q-C8) | Yes: Linux leg on every PR, Windows leg on PRs touching `native/**` or the server | C4-01 |
| 8 | **Kit state per machine, not per account** (C F-12) | Arm check, camera roles, scene profile, wrist flag in `%ProgramData%` for the per-machine install; user data stays per account | C4-08a, C4-12 |
| 9 | **Fallback when the robot tier is dead at „Stoppen"** (C F-13, Rule §2) | A short-lived arm-link client asks the fall direction → tower question → torque off | C4-08a, C5-04 |
| 10 | **`REST_POSE` outside `contract_hash()`** (C F-23) | Yes, otherwise every kit's arm check is voided | C5-04 |
| 11 | **Unsigned pilot builds** (C F-27) | Keep, but make Smart App Control and AppLocker off a stated pilot precondition, checked per PC | C7-01 |
| 12 | **Update signing** (C F-28) | Two embedded public keys (main + offline backup), signed manifest fields incl. expiry; record Inno Setup's licence | C7-02 |
| 13 | **iPad LAN mode** (C F-30; amends "any role, no claim" and Q-C7) | A pairing secret in the QR code; maintenance, app update and firmware update only from the PC itself | C7-03 |
| 14 | **rosbridge's 5-second limit** (C F-5, conductor + info) | Reproduce the 5 s rule (today's product already fails service calls over 5 s), or list every service that exceeds it | C4-06 |
| 15 | **Dependabot on two branches** (C F-10, CI config) | WSL ecosystems target `release/2.41`; `native/packaging` added | C4-00 |
| later | Carrier board before any sale (B FX-F3); the content of the `OWNER-FW-CI` job (B FX-F4) | at their gates | — |

---

## 2. Blockers (5)

| Spec | ID | Problem | Fix |
|---|---|---|---|
| B | FX-C1 | The continuous runaway guard switches joint 4 off on a legal far move (joint 4's window is 2,504 ticks, the rule's limit 2,048; confirmed by running today's rule on 910 → 3186). The tracking check uses the wrapped error, the wrong sign on that joint | Runaway only when the position is ALSO outside the joint's window (+ band); tracking error = goal − present; vectors over every in-window pair of every joint |
| B | FX-C2 | The board's provisioning mode unlocks only in LIMP, but every arm that needs provisioning boots into PROVISION_FAULT; no firmware update is possible there either, so a release that fixes a false refusal can never be installed | Allow provisioning unlock and DFU in PROVISION_FAULT (all servos torque-off), DFU also in BUS_SILENT and MIXED_TORQUE after torque-off |
| C | F-1 | No package starts, restarts or confines the Daten data server; "as today" it listens on `0.0.0.0:8095` of a school PC (confirmed in `daten/http_server.py::make_server`) | The robot tier owns it: loopback, port 0, internal secret, respawn, port reported to the station |
| C | F-2 | `opencv-python-headless` is built without Media Foundation, so the capture process has no camera backend (today's GUI pins the FULL wheel for exactly this reason); the capture process starts before the ingest port exists; the tower-kit appendix is stale against 2.41.2's probe | Full `opencv-python` in the capture process only; start order arm link → robot tier (reports its port) → capture; capture lives for the whole app session; the 2.41.2 probe reasons passed through |
| C | F-3 | A V1 without a leader — every V1 today — has no defined behaviour in activation, `hardware_ready` or recording | Owner decision 6, then the leaderless branch everywhere |

---

## 3. Spec B — the fixes in build order

**Before B01 (what the first package freezes forever)**
- FX-A1 (major): firmware-update pieces fixed at 512 B, resume point in 512-B units (today: 960-B pieces, resume in KB — cannot be expressed).
- FX-A2 (major): an update-only session, so a board two protocol versions behind can still be updated.
- FX-A3 (major): per-message ACK deadlines (update ≥ 5 s, flash erase up to 400 ms per sector by datasheet); flash writes only in safe states; update outside the 2 s request timeout.
- FX-A4…A9 (minor/nit): freeze schedule per milestone, build number location, a random `boot_id` in every follower sample, IPC payload bound, a schema hash in the handshake, frame sizes.

**Before B03 (toolchain, signing, skeleton, graph)**
- FX-B1 (major) signing on update only; FX-B3 ESP-IDF line (decisions 2–3).
- FX-B4 (major): run the guard vectors on the board's own CPU (QEMU) in every build; build the host core with unsigned `char`.
- FX-B5 (major): the 200 ms freeze detector also exempts provisioning mode and flash operations (today it restarts the chip right after a provisioning unlock).
- FX-B6 (major): hidden dependencies in the package graph made explicit (B07a, B13a split out).
- FX-B2 (minor): updates refuse another build variant.

**Before B07/B08 (kernel and guards)**
- FX-C1, FX-C2 (blockers above).
- FX-C3a (major): on adopting a torqued arm, read each servo's goal register and clamp it into the window.
- FX-C3b (major): a boot that adopts a torqued arm latches a stop, so a command still in flight cannot move it by itself.
- FX-C4 (major): the stop generator divides by zero when the arm pauses on a point — fix the formula, cap 2 s.
- FX-C5…C17 (minor): heartbeat at session start, collision trip → HOLD, torque writes read back, guard input domains, fingerprint details, APPEND time base, one exception stated, names aligned with spec C, update timeout and rolled-back builds, no re-sent commands, bus-task allocation fence, explicit DFU confirm, passthrough register allowlist.

**Before B10/B11 (update, provisioning, benches)**
- FX-D1 (major): passthrough timeout ≤ 500 ms (today shorter than the tool's 200 ms EEPROM write budget needs).
- FX-D4 (major): the link-loss bench needs a state log the shipped build lacks — add it read-only, or bench on `bench` + confirm on `prod`.
- FX-D2, FX-D3 (minor): real random nonce for the unlock; signed file kept until uploaded.
- FX-D5: decision 1.

**Before B13/B14 (arm link, IPC, seam)**
- FX-E1 (major): replace the named pipe (no access control, one silent peer blocks it — probe confirmed) with a pre-connected pipe handed to both children, or a locked-down pipe with a 2 s handshake.
- FX-E2 (major): a half-failed servo read is never delivered as a sample (today: frozen angles reach the engine).
- FX-E3 (major): no wall-clock timing in CI tests; injectable clock.
- FX-E4…E11 (minor/nit): bounded outbound queue, leader-bus runtime fence, discovery details, two German remedies, CONFIG re-sent after a board reboot, sentences.

**Residuals (F, G):** decisions 4, 5 and the later ones; nits on numbers and wording.

---

## 4. Spec C — the fixes in build order

**Tier 0 — before any Phase-4 code**
- F-1, F-2, F-3 (blockers above).
- F-4 (major): the first native release must depend on the window host, collision recovery and orderly end.
- F-5 (major): the rosbridge contract is wrong ("no call timeout"; the Windows image ships rosbridge 2.4.2, which cuts calls at 5 s) — decision 14 and the missing recorded behaviours.
- F-6 (major): the video stream must append `/compressed` to the topic React sends (confirmed in `CameraFeedOverlay.jsx`, `RobotHero.jsx`), else every camera view is black.
- F-7 (major): Python from python-build-standalone (python.org stopped Windows builds of 3.13); ship the Visual C++ runtime the torch wheel needs; a host lock incl. `proxy_tools`; `pupil-apriltags==1.0.4.post11` (1.0.4 has no Windows cp313 wheel — confirmed).
- F-8 (major): decision 7.
- F-9 (major): the fence that keeps 2.41.x schools working moves to C4-00 (before the cloud changes) and covers Cloud-Inferenz and the Supabase reads.
- F-10 (minor): Dependabot and the version-drift guard for two branches.
- F-11 (major): every listener exclusive (`SO_EXCLUSIVEADDRUSE`), `127.0.0.1` only, the host navigates only to the port the station really bound.
- F-12, F-13 (major): decisions 8, 9.
- F-14 (major): the host's failure modes and its channel to the station (renderer must be WebView2, no file URLs, no console windows, …).
- F-15 (major bundle): React gaps — the startup screen locking up a station page, the System page's missing cards and routes, marker-fetch retry, MyModels banner.
- F-16, F-17 (minor): runtime logging and name resolution, timer rules, wire-inventory exceptions.
- F-18 (major): the boot-energise retry (3 × 1 s) and its German sentence from spec B, setpoints built by joint name.

**Phase 5**
- F-19 (major): Daten dataset swaps on Windows use generation directories by default (NTFS refuses a directory rename while a file inside is open; GitHub's runners have Defender off, so the planned spike cannot see it).
- F-20 (major): keeping the Hugging Face token in memory silently makes some hub calls anonymous — private-dataset sync and model upload break; fence every hub entry point.
- F-21 (major): the cross-robot model refusal fails open; store the dataset's robot type and joint names at training start instead of reading Hugging Face later.
- F-22 (major): the Leader toggle's text and overlay contradict the sync glide.
- F-23 (minor): decision 10. F-24, F-25 (minor): the recovery glide's refusal branch; the wrist-camera role setting.

**Phase 6**
- F-26 (major): the sandbox — AppContainer access to its own runtime folder in both installs, pipe namespace, memory limit, UI limits, a self-test that runs one Python and one Java program from the INSTALLED path; on failure text programs are refused, never run with a weaker sandbox.

**Phase 7**
- F-27, F-28, F-30 (major): decisions 11, 12, 13.
- F-29 (major): a screen for firmware updates (consent + progress, PC only).
- F-31, F-32 (minor): 64-bit install mode, managed updates for per-machine installs, uninstall cleanup; soak bar, iPad checklist rows, budgets.

---

## 5. Seam between B and C (fix both sides together)

| Fix | B side | C side |
|---|---|---|
| A board reboot is visible in every sample (`boot_id`), ClockMap resets on it | FX-A6 | C4-09 `state.py` |
| Board stays latched after adopting a held arm | FX-C3b | activation clears it only through a student action |
| Half-failed reads not delivered | FX-E2 | C4-09 counts and shows them |
| CONFIG (collision scope) re-sent after every board reboot | FX-E8 | C5-03 |
| One name for the collision latch and event | FX-C12 | C5-03 |
| Boot-energise retry rule and sentence | §8.3 already | F-18 |
| One pre-connected pipe instead of a named pipe | FX-E1 | the station hands the ends to its children |

---

## 6. What was verified, and what still needs Windows or the rig

Confirmed by the coordinator in the code or by running it: the joint-4 runaway trip (today's `wrong_way_joints`),
the provisioning dead end and the DFU resume field (spec text), the freeze detector vs. provisioning mode, the
Daten server's `0.0.0.0` bind, React's stream URLs without `/compressed`, the missing release dependencies, the
GUI's own note that MSMF needs the full OpenCV wheel, `pupil-apriltags` 1.0.4 missing for Windows cp313, and the
V1 profile's `has_leader=False`.

Not verifiable here (each has its gate in the reports' §6.2): anything on Windows (bind matrix, AppContainer,
MSMF on the full wheel, the VC++ runtime on a clean PC, Smart App Control, NTFS renames under a scanner, timers,
sleep and logoff), the servo registers and flash timing on the HAT, the rig, an iPad, a school network.
