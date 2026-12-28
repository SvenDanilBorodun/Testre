# SPEC B — Proofs, firmware and the arm link (PLAN Phases 1–3)

Date 2026-11-25; **current revision 10 of 2026-12-11** (the data-pipeline review; each revision's block follows this
paragraph, the newest last); **revision 4 of 2026-11-28/29** (the review fold: all 58 fixes of `REVIEW-B2.md` §5 and the owner's
R1–R5 of `SPEC-DECISIONS.md`, then the fold's own independent check; what changed and where is §14). Architect B. Base `main` @ `2fe3c4c8` (release 2.41.2;
nothing spec B reads changed since `66382d27`, the base of revisions 1–3 — the driver, bus, geometry, activation agent,
provisioning tool and `capture_timeline.py` are byte-identical, FX-G2). Proposed build branch
`feat/native-b-firmware-armlink` (from the then-current `main`); Windows proof runs on `spike/*` branches (§3.4).
**21 work packages** (B01–B19 plus B07a and B13a, FX-B6). Read with its two appendices:

- `SPEC-B-appendix-protocol.md` — the board protocol, the kernel state machine, the executor, every guard
  with its vector family, the codes and their German sentences.
- `SPEC-B-appendix-proofs.md` — every bench script (B1–B13, RG-H1, the VR gates, LEADER-LIMP, the OMX teleop-lag
  baseline) and every Windows spike (S1–S5, S7–S13, S16, S-J): what it measures, the harness, the record, the proposed
  pass bar, who runs it, and the decided fix for every failure mode.

Decisions file: `PLAN.md` + `VERIFICATION.md` §7 + `SPEC-DECISIONS.md`. Where this spec disagrees with `FINDINGS.md`,
`BRIEF.md`, a research report or `CLAUDE.md`, the plan and the code win, and the disagreement is listed in §11. The
owner's answers of 2026-11-25 to Q-B1 … Q-B4 are folded in (§1.1, §13); so is Q-C3's consequence for this spec (the
S14 WSL-export spike is dropped: there is no data import).

**Revision 6 (2026-12-02, motion design).** The owner answered „Yes" to folding the staged motion plan of
`docs/specs/2026-12-02-smooth-motion/RESEARCH.md` (revision 2, with the independent critic's `REVIEW-CRITIC.md`;
`SPEC-DECISIONS.md` MD1–MD14). **Now, no Rule §2 change:** SETPOINT gains `v_ff` and `span_us` with five validation
rules; the board interpolates each inference row forward from its µs arrival stamp (the target generator); the
registers stay as written (`Acceleration` 50). **Next:** the motion gates X1–X12 on a real V1, X1 first (appendix proofs
§2.1). **After X1, by the stated rule:** `Acceleration` 254 in TELEOP/SETPOINT (owner sign-off; D-B8 amended
conditionally) and the tracker — fully specified and verified now, behind one compiled switch `BP_TRACKER` for TELEOP
and SETPOINT together; Q10 is overturned only if and when it is switched on. Deliberate stops stay HOLD_COMMANDED.
Changed here: §1 (D-B8, new §1.2), B06, B08, B09, B13, B14, B15, B16, B17, B18, §5, §6.1, §8.3, §8.4, §8.10, §9,
§15 IDEA-B1;
in the appendices: protocol §3.2, §5.2, §5.4–§5.6, §6.1, §6.3, §6.4, §7.2, §9.2 and proofs §2.1.

**Revision 7 (2026-12-02, final verification; the report is `VERIFY-B-2026-12-02.md`).** Every decision, number and
interface re-checked against `main` @ `7822a590` (release 2.41.6 and the motion fold), the Waveshare wiki and schematic
of the HAT (A), and re-run probes (§12 P48–P58). **Code base:** the driver, bus, geometry, activation agent and
provisioning tool are still byte-identical to this spec's base; `capture_timeline.py` is **not** any more (2.41.6 added
`observation_at` and `GridSampler`; `ClockMap` and `SourceHistory`, the only parts B reads, are unchanged) and
`communicator.py` lost the camera pair picker (§8.7). **Changed:** D-B4 (the HAT's circuits as the schematic shows
them), D-B15 (QEMU runs every integer family, not only the ported guards: a `long` product differs on the ESP32 in
138 458 of 200 000 generator cases and nowhere on the host, P50), B02 (X7's tools, runnable now on today's product),
B03 (the HAL drives no bus direction), B08 (fixed-width integers; the generator's exact integer formula; a SETPOINT
outside its mode; MODE entry discards the old frame; CONFIG `TRACKER_SCALE_PCT`; HELLO_ACK `features`), B09 (the
QEMU families; X1/X2/X10 record the servo's factory and dead-zone registers), B13 (an engine setpoint is clamped like
the driver's `_write_targets`, never refused for a near-limit value; a slope the board would refuse goes out as a rest
frame; the SW1 set-up verdict), B14 (`I_SETPOINT` carries the slope; the relay reads `features`), B18, §6.1, §6.2,
§4, §8.3, §8.4, §8.7, §11 C30–C37, §12 P48–P58; in the appendices: protocol §1, §3.1, §3.2, §3.8, §4.2, §5.2,
§5.4, §5.5, §6.2, §6.3, §8, §9.1 and proofs §2 (B9, HIL, KIT-ASSEMBLY) and §2.1 (X1, X2, X7, X10). No owner decision was
changed; the questions this round raises are in the report.

**Revision 7, seam fold from spec C (2026-12-06; `VERIFY-C-2026-12-02.md` §6, items SB1–SB5).** B14 and §8.2: the
power-throttling opt-out sets BOTH bits with state 0 and reads them back (SB1; B14 acceptance 8). Appendix proofs §3.3
and B05: the sandbox spikes S1–S5 are spike results, never the product's rules; spec C's C6-02/C6-03 decide the product
and win where a decided fix here differs (S1's loopback, S3's UI limits, B05's pipe DACL now `D:P`; SB2). §8.6 and B13
acceptance 1: the rail fixture's floats are exact only on Linux glibc, so `DriverParity` takes them as inputs and never
bit-compares a local recomputation (SB3). §8.4: the samples keep flowing across ENERGISE and through the pull-in that
follows (SB4; B14 acceptance 9). Appendix protocol §4.1: EVENT `setpoint_refused` is displayed (SB5). No owner decision
changed.

**Revision 8 (2026-12-07, verification against release 2.41.9, `VERIFY-BC-2026-12-07.md`).** Nothing spec B reads changed between `7822a590` and
`f005474c` (v2.41.9); the report's findings 1–5 are folded. B08 and appendix protocol §5.4, §6.3: the
`setpoint_validate` family and its fuzz cover all six joints, the claw included (finding 1). B02 depends on B01 as well
as B06 (B01's `reference_paths.py`; §4's graph and edge list, finding 2). §8.5 and B14 acceptance 3: a 950 ms gap is
18 missed beats, not 19 (finding 3). §13 records the owner's answers O-V1 … O-V5 of 2026-12-06, and §9 lists
`link_stale` for the owner's B09 sign-off (finding 4). `SEAM-B-C-rev4.md` now says which of its terms revisions 6 and
7 superseded (finding 5). No owner decision changed.

**Revision 9 (2026-12-11, round 1 built and verified: `BUILD-LOG-round1.md`; the reviews `VERIFY-R1-firmware.md`,
`VERIFY-R1-armlink.md` and `VERIFY-R1-ci-seams.md` with every re-check; the owner's D1–D13 of `DECISIONS-R1.md` and
the decided open questions of `DECISIONS-R1-OPEN.md`; `SPEC-DECISIONS.md` „Round 1").** B01, B03, B04, B06, B07a,
B07, B08, B13a and B13 are built on `feat/native-round1` (`41d44ded`, PR #106, not yet merged when this was
written). Where the code and this file disagreed, this revision follows the code unless a row of §16 says otherwise;
§16 lists every such place. Folded: D1 (R5 reworded — the idle torque-off counts 300 s from the later of the last
HEARTBEAT and the last successful ENERGISE; a servo that refused it is asked again once per `T_IDLE_RETRY_US` = 1 s,
and an unanswered read-back is unknown, not off; appendix protocol §5.5, §9), D2 (the leader link carries the
read-only bus alone; only `discovery.py` opens a port), D3 (discovery pings first; appendix protocol §4.2), D4 (rail
parity stays ≤ 1 tick), D6 (`ARM_SPEC`, the 8-byte hash over every `arm_spec.py` constant, appendix protocol §3.3,
with code 74 `arm_spec_missing`), decision 20 (a reconnect with a frame in flight always stops), decision 21 (the
priority lane), O3 and O4. New in the seam: §8.12 — the board client's motion epoch, which every producer of motion
goes through, B14's sync glide included —, code 126 `traj_aborted`, `superseded` without a code, `traj` with
`replace` only, and the arrival stamp's wording (§8.3, §8.4; review CI-21). B03's spec correction: the signing
verification key is compiled as the raw 64-byte X‖Y, never as PEM (B03, appendix protocol §8; it binds B10). The
spike branches are staged with the repository's current pins (§3.4, B04). B04 acceptance 1 and 2, B06 acceptance 5
and B13 acceptance 3 and 4 follow the code. No owner decision changed beyond D1–D13.

**Revision 10 (2026-12-11, the data-pipeline review: `DATA-PIPELINE-REVIEW-SUMMARY.md`, its five reports
`VERIFY-DATA-A-cameras.md` … `VERIFY-DATA-E-robot.md`, and the owner's „take all recommendations" of the same day,
`DECISIONS-R1.md`; `SPEC-DECISIONS.md` „Revision 10").** Folded, each with the owner decision named where it changes
the text: **N2** — B14 gains reviewer E's C1 (the handover bound follows TELEOP's `Acceleration` register: 0.30 rad at
50 or with the tracker, 0.10 rad at 254 without it), C2 (PREPARE reports the leader's speed over 200 ms; the engine's
stillness wait and at most two retries are spec C's C5-02) and C3 (a pluggable relay tick source, timer or
STATE-clocked, `sys.setswitchinterval(0.001)`, a `RealProcess` timing test; B17's X12 measures both, BC-4, OD-E4).
**OD-E6** — (revision 11, B14's verification MINOR-6: before any TELEOP cell moves to 254, also a board-side soft entry or a re-check of the first relayed setpoint against the newest STATE, because a leader still moving at `teleop_on` makes the first step exceed the bound by its travel meanwhile) no `Acceleration` cell moves to 254 before C1 is in force and the chunk-join fix is in (F2: the shared `chunked_publish` starts every chunk after the first at the previous goal, on `main` for both products — built on `fix/dpr-motion-joins`, `d334791c`, not merged when this was written; spec C's C6-01b then sends one message per move in the app);
§5, §9 and appendix protocol §5.2 say so.
**N7 (O10 decided; its scope answered by the owner as M5 = (a))** — B16's compiled scope becomes {TELEOP, PROGRAM},
covering every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7) (programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides), in the first build after X11 shows 0 false trips on all of
them (180 legs, BC-6); SETPOINT stays off; B16, §5, §9, appendix proofs X11. **From round 2's
builders:** B02 (built, `5040a007` on `feat/native-r2-b02`, not merged when this was written) provides
`test_native_bench_teleop_lag.py::KnownLag::test_recovers_37ms`, so B17 names another failing test; X7's „an
executed path equal to the commanded one gives 0" holds to the measure's resolution only (`sweep` ≤ 0.5 mm, `d_min` 0
on the 1 ms refined grid), and X7's leg split is „the first message whose arm points leave the previous leg's
straight joint-space line or run back along it" (B02 acceptance 7, appendix proofs X7); B05 (built, `5db0deb5` on
`feat/native-r2-b05`, not merged) opens the run pipe on a global name AND in the container's named-object namespace
and records both (spec C's C6-02 records both too). **Spikes:** run 2 of the Windows spikes (2026-12-11, image
`windows-2025-vs2026 20261207.335.1`) passed S7, S8, S9, S10, S11, S12, S13a and S16 on GitHub, every record valid
(`fix/native-spike-harness`, `0b1940e3`, PR #108, not merged when this was written); run 1 found two real issues,
fixed before run 2 (appendix proofs §3.3). The O5 wrist-camera requirement gains reviewer A's procurement rule
(appendix proofs §4.2). Measure-first items of the review that touch this spec stay open with their triggers (§5).
No owner decision of an earlier round changed.

Claim labels: **CONFIRMED** = observed by a probe listed in §12; **PLAUSIBLE** = argued, not observed;
**ASSUMPTION** = taken as given, must be proven by the named gate.

---

## 0. What this spec delivers, in one paragraph

A frozen, generated board protocol (one schema → C structs + Python codec + shared vectors); a firmware kernel
for the Waveshare Bus Servo Driver HAT (A) that boots read-only, adopts a held arm (and latches, so nothing in flight
moves it), runs a 100 Hz loop with a time-stamped waypoint executor and a stop generator, and carries **every guard of
today's V1 driver**, proven equal to the Python driver by full-domain vectors plus mutants on the host and on the
board's own CPU (QEMU); a signed update path (verified on update, R2) with rollback and no eFuses, updatable from any
older firmware; a gated provisioning passthrough for servo swaps (new kits are provisioned over USB before SW1 is glued,
R1); the BOOT key as a stop-and-hold input (R4) and a torque-off after five minutes without the PC (R5); a Python bus
simulator and a soft board (the C kernel through `ctypes`) so most of it is proven in CI; the **arm-link process**
(both COM ports, the read-only leader reader, the ~100 Hz teleop relay, the sync-glide hook, the engine-liveness gate)
with a typed IPC over one pre-connected pipe; the new firmware guards (runaway, tracking, gravity-compensated
collision stop); and all Phase-1 proofs — the bench scripts with
records and proposed bars, the OMX teleop-lag baseline, and the 14 Windows spikes with a harness that runs as a
standard user on GitHub and on the owner's locked-down PC. There is no OMX train-and-run baseline: the V1's
train-and-run success bar is the owner's judgement at the trial gate (Q-B4). Spec C consumes the **seam contract** in §8.

---

## 1. Decisions taken by this architect (not owner forks; each with its reason)

| # | Decision | Why |
|---|---|---|
| D-B1 | All new code under one new top-level `native/` (`protocol/`, `firmware/`, `armlink/`, `devboard/`, `bench/`, `spikes/`). | Additive, no existing path filter of W2/W3/W4 matches it (§12 P17), and Phase 7 can tell the native product from the WSL product at a glance. Spec C adds its own siblings (`native/engine/`, …). |
| D-B2 | Every test of `native/` lives in `robotis_ai_setup/tests/test_native_*.py` (sys.path insertion, like `test_feetech_bus.py`). C is compiled by those tests with `cc`. | `ci.yml::python-tests` already discovers that folder, so CI proves `native/` **without editing `ci.yml`** (an ask-first item, §9). Settled by Q-B1 (2026-11-25): no `ci.yml` edit now; firmware container builds and long fuzz runs stay local or on `spike/*` branches; the owner is asked again at gate `OWNER-FW-CI` (D-B18). |
| D-B3 | ESP-IDF **v6.1.1** (owner R3, FX-B3: the newest in-service line), image `espressif/idf@sha256:2b4f966c37eaedc19542b0637a5f850b2eff9478d8e858192aa0073d92c2dc91` (index; amd64 `sha256:e5b767c64fdfdf427aa14cc7aaa15d24caf2f22c78241c5a3ed18150cfa7f05c`, arm64 `sha256:4cdef32c405221e80ef70e7b00f2ae38231f9c269aec2fb96dc56de7acbe3a9d`). | v6.1 was released 2026-08-27, so it is in Espressif's Service period ("recommended for new projects") until ≈ 2027-08 and supported until ≈ 2029-02 (30-month policy, `SUPPORT_POLICY.md`, read 2026-11-29); v5.5 (2025-07-21) left Service on 2026-07-21. Every probe that depends on the line was re-run on this digest (§12 P42–P44): builds for `esp32`, signed apps without secure boot (ECDSA, verified on update only) + rollback resolve, `CONFIG_ESP32_REV_MIN=0`, app and bootloader bit-identical across two build paths, 0 radio sections, the key in the app only, the custom app description at offset 288, PSA ECDSA (mbedTLS 4 removed `mbedtls/ecdsa.h`), `bootloader_random_enable`, `OTA_WITH_SEQUENTIAL_WRITES`, the guard vectors under QEMU, esptool 5.6.0's external-signature path. Move to the next in-service line before v6.1's end of support (a WP of its own, trigger: Espressif's EOL date or a security fix that skips v6.1). The v5.5.6 results of revisions 1–3 (P14, P23, P29, P30, P36) are kept for history. |
| D-B4 | Host link 2 000 000 baud 8N1 on ESP32 UART0 (CH343P "C2": U2 behind the socket the schematic calls `Type_C2`, its DTR/RTS wired to the auto-program circuit); servo bus 1 000 000 baud on UART1, GPIO19 TX / GPIO18 RX, which reach the bus only through SW1 in its ESP32 position. **What the HAT's schematic shows (revision 7, CONFIRMED, §12 P49):** an ESP-WROOM-32 module (no PSRAM; the flash size is stated neither on the wiki nor in the schematic — 4 MB by the module's datasheet, B9 reads it); a second CH343P (U1, `Type_C1`, DTR/RTS not connected) whose TXD/RXD reach the bus only through SW1's other position; the TTL half-duplex is switched **by the TX line itself** (a PNP on TXD enables the 74LVC1G126 driver while TX is low, a '1' is the 10 kΩ pull-up's passive level, and the 74LVC1G125 receiver is off while TX is low, so the ESP32 hears no echo) — no direction pin, no UART RS-485 mode; an SP3485 RS-485 transceiver sits on the same TX net and its receiver is AND-ed (74LVC1G08) into the bus RX, so its 4-pin terminal must stay empty (§6.2); the ESP32's UART0 is also wired, without a switch, to the Raspberry Pi header's GPIO14/15. | 80 MHz APB / 2 Mbaud is an exact divisor; STATE (95 B on the wire × 100 Hz, ≈ 4.75 %), HEARTBEAT (16 B × 20 Hz = 320 B/s) and in TELEOP the SETPOINT stream (44 B × 100 Hz, ≈ 2.2 %) leave the link nearly idle (FX-A9, §12 P45, P56); S13c measures latency and may lower it. The passive high level of the bus is why B1 records the edge rise. |
| D-B5 | Loop 100 Hz (driver: 50 Hz). Follower read every cycle = SYNC_READ(56, 6 B) of ids 1–6; health round-robin one servo per cycle (READ 62..70 + READ 40); write the 7-byte block at 41 only while executing/teleop/setpoint/relaxing. | Re-derived bus cost 1.58–2.06 ms (+ the health reads: 23 B + 15 B on the wire ≈ 0.46–0.62 ms with t_turn 20–100 µs) of a 10 ms cycle (§12 P6). The 50 Hz cap was a usbipd/WSL artefact (`feetech_arm_node.py` docstring). The one per-id READ retry of missing servos is spec B's own (LeRobot #4207 retries the whole sync-read, FX-G2). |
| D-B6 | The board's TRAJ default is **today's replace semantics** (`JUMP`: the whole queue replaced, the first point applied at once, clock restarted at receipt), with `FROM_CURRENT` splice and `APPEND` as opt-in flags. | Phase 4 (engine step 1) must reproduce today's motion; the chunk-boundary-bump fix is a measured opt-in (VR12), not a silent behaviour change. |
| D-B7 | The command clamp `[m, 4095−m]` is applied **per cycle to the interpolated goal**, and the arm link **subdivides** a segment at the radian-limit crossing before converting. | Clamping only the waypoints differs from today's per-sample clamp on band-crossing segments — by 157 ticks in the architect's sample and 297 in round 1's (a sample, not a bound: the design, subdivision plus the per-cycle clamp, is what removes it, FX-G1); in-band the integer interpolation differs by ≤ **1 tick** (§12 P10, CONFIRMED). |
| D-B8 | No per-cycle step-cap refusal of TRAJ chunks on the board (research 02 proposed one). `Goal_Speed` 2840 + `Acceleration` 50 stay the hardware second limit, written with every goal, exactly as today. **Revision 6 (owner 2026-12-02, MD3/MD5):** kept now; `Acceleration` comes from appendix protocol §5.2's per-mode table, which is 50 in every mode until X1 and X8 are in. **Conditionally amended:** after X1 finds a `vc`-like planner and X8 passes, and with the owner's sign-off, TELEOP and SETPOINT write 254; under a `none`-like planner 50 stays (the register shapes nothing); MOVING keeps 50 until X7. The optional tracker (MD6, behind `BP_TRACKER`) shapes a far goal, it refuses none, so it adds no step-cap refusal either. | Parity: today's driver refuses no fast trajectory. A new refusal is a new Rule §2 guard nobody asked for. Trigger to revisit: VR12/B5 shows the registers insufficient. |
| D-B9 | No per-rig joint-sign override in the native stack. The V1 design's signs (all +1 until VR3 says otherwise) are compiled into `native/protocol/arm_spec.py`; a different direction convention is a new arm spec plus re-provisioning. | Today's env knob already "requires re-provisioning" (`feetech_arm_node._parse_signs` comment); there is no `.env` in the native product. |
| D-B10 | No wire switch disables a guard. Today's one-variable rollbacks (`EDUBOTICS_FEETECH_*` = 0) become build-variant constants; the shipped `prod` variant has every guard on. `CONFIG` is tighten-only. | A wire-disableable guard is a guard a bug can disable. The app never downgrades firmware (owner Q25), so a guard that false-refuses is fixed by a roll-forward release — which is installable from every state a false refusal can leave the board in, PROVISION_FAULT, BUS_SILENT and MIXED_TORQUE included, and from a firmware two protocol versions behind (FX-C2, FX-A2). |
| D-B11 | Three build variants: `prod` (pilot/school), `bench` (diagnostics and the BLE experiment, never shipped), `diag` (Phase-1 read-only diagnostics). HELLO_ACK and the image's own description report the variant; the arm link refuses to operate `bench`/`diag` firmware outside `--bench` mode (`bench_firmware`); DFU refuses an image of another variant unless the session is a bench session, and the never-downgrade counter is kept per variant (FX-B2); `bench` images carry a bench key, never the release key (appendix protocol §8). Register 40 takes only {0, 1} in all three (the bench damping release is dropped, R5). | Bench capabilities must never reach a classroom, also not over DFU; a HAT that once ran a high-numbered bench image must still accept the next pilot build. |
| D-B12 | Board signature scheme = ESP-IDF "signed apps without secure boot", ECDSA P-256 (the V1 scheme, any chip revision), **verified on update only** (`SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT`, no `…_ON_BOOT_…`: owner R2, FX-B1); app rollback on; **no** anti-rollback/secure-boot/flash-encryption option (they burn eFuses). Never-downgrade is a soft NVS counter per variant. The verification key lives in the **app only** (§12 P42: 1 hit in the app, 0 in the bootloader), so a signed update can rotate it; `diag` and `bench` images are flashed unsigned by esptool; the owner's release key is first needed at B10 (gate `OWNER-KEYS`), not B03. | Owner Q4 (no eFuses); Espressif: boot verification without secure boot "doesn't add significant security by itself" while it would pin the key into the bootloader (no rotation over the air) and make every bench flash need the owner's key (REVIEW-B2 N11). Scheme resolves for ESP32 rev ≥ 0 (§12 P42). |
| D-B13 | Provisioning passthrough is unlocked by an ECDSA P-256 signature (raw r‖s, verified with PSA) over a true-random, single-use, expiring board challenge, verified against a compiled **provisioning-authority public key**; the student app has no code path to it (AST fence). The private key is the owner's, offline (Q-B3). It serves **servo swaps on assembled kits only**: new followers are provisioned over the HAT's own USB socket before SW1 is glued (owner R1). | Owner Q6 ("only an EduBotics tool"), enforceable without trusting the app; R1 removes the passthrough from every new kit's path, so the authority key is needed only for a swap. |
| D-B14 | The arm link never synthesises a board HEARTBEAT; it relays one per engine heartbeat (20 Hz, sent by the engine only while its executor dispatches and its sensor loop is fresh, §8.5), and **only HEARTBEATs feed the board's link watchdog** (appendix protocol §2, §5.5) — and the idle torque-off clock (R5). When the engine is silent ≥ 1.0 s the arm link stops the teleop relay, drops engine setpoints and reports `engine_silent`; it sends no STOP of its own — the board's heartbeat watchdog latches, once and deterministically. | Otherwise a dead or blind engine behind a live arm link — or an executor that still streams chunks or queued actions with a dead sensor loop — would keep the board's watchdog fed (§12 P34). |
| D-B15 | Shared vectors cover each guard's **full input domain** — every value the decoder can produce (−32767…32767 for a decoded position, FX-C8), every legal threshold boundary, and for the new continuous guards every in-window (goal, present) pair of every joint plus the seam crossings (FX-C1) — and each guard WP compiles listed mutants that must fail. The vectors run on the host (also with `-funsigned-char`) and on the board's own CPU under the pinned image's QEMU (FX-B4) — **every** integer family, not only the ported guards (revision 7): B08's `stop`, `generator`, `setpoint_validate` and `tracker`, B15's `runaway` and B16's `collision` (the last within its tolerance, not by hash). `core/` uses only `<stdint.h>` fixed-width types. | A 1/16-grid vector set **missed** a `>=`-for-`>` mutant of the wrong-way rule; the full-domain set catches it (§12 P8–P9); an error-only domain missed rev 3's joint-4 runaway false trip (P37); host and Xtensa differ in `char` signedness and `long` width (P44), and the new motion arithmetic multiplies µs by ticks: a generator written with `long` gives the same hash as `int64_t` on the host and differs in 138 458 of 200 000 cases on the ESP32 (P50), so a host-only run of B08's families proves nothing about the board. |
| D-B16 | The German sentences for every board and arm-link code live in `native/protocol/edubotics_boardproto/texts_de.py` (spec B owns them); sentences whose meaning is unchanged are byte-equal to today's driver strings (lockstep test). | PLAN: German stays on the PC; one table next to the codes. |
| D-B17 | The leader's read-only bus class has no write method at all (PING/READ/SYNC_READ only), AST-fenced, and its one send function refuses at run time every instruction byte other than 0x01/0x02/0x82 (FX-E5). | Owner: "The PC never writes to the leader bus." Structural, not a convention: a numeric literal would pass a name fence. |
| D-B18 | The CI question of Q-B1 is a **script refusal**, not a note: `sign_release.sh --channel pilot` (the one way a `prod` image becomes a pilot firmware, the artefact spec C embeds) exits 3 until `native/bench/signoffs/OWNER-FW-CI-<n>.json` records the owner's answer (any answer), and unless the image's `BUILD-MANIFEST.json` shows the three checks CI does not run: two identical builds, a passed radio map check, and the guard vectors passed under QEMU (FX-B4). The question put to the owner names the job's content (FX-F4): a container build `--check-repro --map-check --check-key --qemu-vectors` of `prod`, `diag` and `bench`, and 10⁷ fuzz executions per run. | Q-B1: "before the first pilot firmware the owner is asked again"; a gate that the release step itself enforces cannot be skipped by forgetting it, and the same step is the one place the unfenced release checks (§6.2) are enforced. |
| D-B19 | Signing never moves a secret: `sign_release.sh` signs with the **host's** `openssl dgst -sha256 -sign <key on the medium>` (the owner's passphrase prompt), converts DER → raw r‖s with a stdlib script, and only the public key and the raw signature enter the pinned container, where espsecure (esptool 5.6.0 in the v6.1.1 image; `espsecure.py` is a deprecated alias of `espsecure`) `sign_data --version 1 --pub-key … --signature …` assembles and `verify_signature` checks the result. The provisioning tool signs the passthrough challenge the same way (host `openssl`, raw r‖s sent). Host ECDSA signatures are randomised, so a signed file is kept until its upload is confirmed (FX-D3). | Q-B3 (owner-held offline, signed locally, no CI secret). `espsecure`'s own `--keyfile` refuses a passphrase-protected PEM, while its pre-calculated-signature path accepts an external signature that then verifies (§12 P29 on v5.5.6, P43 on v6.1.1); so the key file may stay passphrase-protected inside the encrypted medium and never enters Docker's file sharing. |
| D-B20 | The leader is **structurally limp**: provisioned `Max_Torque_Limit = LEADER_MAX_TORQUE = 0` on ids 11–16 (claw included), a compile-time literal like the follower's `ARM_MAX_TORQUE`, never a command-line value; the arm link checks registers 16 = 0, 48 (RAM `Torque_Limit`) = 0 and 40 = 0 read-only before every PREPARE. | Q-B2 = (a). Register 16 is copied into RAM register 48 at power-on (`feetech_bus.py` comment, marked "R2-verify": ASSUMPTION until the LEADER-LIMP bench, appendix proofs §2). |
| D-B21 | The engine ⇄ arm-link IPC is **one pre-connected duplex pipe** the station creates (`multiprocessing.Pipe()`) and hands to its two children by handle inheritance (FX-E1); no pipe name, no listener, no authkey. | CPython's `Listener` creates a named pipe with the default security descriptor and an `accept()` that a silent peer blocks forever (REVIEW-B2 N10, p04); a connected single-instance pipe has nothing to connect to (§12 P41: a silent peer costs the arm link its handshake deadline — 120 s for the first `I_HELLO`, 2 s for a begun frame — and nothing more). Simpler than a locked-down named pipe (no SDDL, no handshake server) and the same on Windows and POSIX. |
| D-B22 | A board restart that adopts a torqued arm latches `RESTART_HOLD` (cleared only by CLEAR_LATCH), not `LINK_LOST` with a cause byte (FX-C3b, folded with a deviation). | Its own sentence and its own clear key: "the board restarted" is not "the link was lost", and the latch mask had to grow anyway for R4/R5 (u16). |

### 1.1 Owner answers folded in (2026-11-25, `SPEC-DECISIONS.md`)

| # | Answer | Folded into |
|---|---|---|
| Q-B1 (conductor) | No `ci.yml` edit now; `native/` tests run in today's `python-tests` through `robotis_ai_setup/tests`; firmware builds and long fuzz runs stay local / spike-only; the owner is asked again before the first pilot firmware | D-B2, D-B18, release gate `OWNER-FW-CI` (asked when B18 merges; B10's script refusal enforces it), §5, §6.2, §7, §8.1, §8.4, §9 |
| Q-B2 = (a) (owner) | Leader servos provisioned with `Max_Torque_Limit = 0`: structurally limp | D-B20, B07a acceptance 3, B11, B13 acceptance 6, §6.1, §6.2, §8.4, §9, appendix protocol §4, §6.2, §6.5, §9, appendix proofs LEADER-LIMP and §4.1 |
| Q-B3 = (a) (owner) | The owner holds the firmware release-signing key and the provisioning-authority key offline on an encrypted medium and signs and provisions locally; no CI secret. The app's update-manifest key (spec C, C7-02, Q-C4) is held the same way | D-B12, D-B13, D-B19, gate `OWNER-KEYS` (B10 since R2; was B03), B03/B10/B11 (`native/KEYS.md`, `sign_release.sh`, `--authority-key`), §5, §6.1, §7, §8.1, §8.4, §9, §10, appendix protocol §3.5, §8, appendix proofs HIL, P7 |
| Q-B4 = skip (owner) | No OMX train-and-run baseline (no paid training, no Cloud-Inferenz trials); the V1's train-and-run success bar is the owner's judgement at the trial gate. The OMX teleop-lag baseline stays | §0, B02, B17, §5, §7, §9, appendix proofs §2 |
| Q-C3 (owner, spec C) | No data import from WSL | the S14 spike is dropped from B04 and appendix proofs §3.3 |

**Review-round decisions (2026-11-28, `SPEC-DECISIONS.md` R1–R5; R6 is spec C's but reaches the seam):**

| # | Answer | Folded into |
|---|---|---|
| R1 (owner, FX-D5) | New followers are provisioned **through the HAT's own USB socket before SW1 is glued**; the board passthrough stays only for later servo swaps on assembled kits | D-B13, B10 (passthrough scope), B11 (kit runbook `native/bench/KIT-ASSEMBLY.md`), §8.4, appendix protocol §3.5 |
| R2 (owner, FX-B1) | Firmware signature checked **on update only** (no ON_BOOT); the key lives in the app and is rotatable by a signed update; `diag`/`bench` flashed unsigned; the owner's release key is first needed at B10 (its public half) and first signs at gate `PILOT-FW-1` | D-B12, B03 (no key needed), B10 (`OWNER-KEYS`), §4 (`PILOT-FW-1`), §9, §10, `native/KEYS.md`, appendix protocol §3.6, §8 |
| R3 (owner, FX-B3) | The newest in-service ESP-IDF line; every probe re-run on the chosen digest | D-B3 (v6.1.1 pinned), §12 P42–P44, appendix protocol §8 |
| R4 (owner, FX-F2) | The HAT's BOOT key (IO0) is read at runtime as "stop and hold" | B08/B09, §8.3, §8.5, appendix protocol §5.2, §5.5, latch `STOP_KEY`, event `stop_key` |
| R5 (owner, FX-F1, Rule §2) | **Torque off after 5 minutes** without a heartbeat while holding (revision 9, owner D1: 300 s from the later of the last heartbeat and the last successful ENERGISE; a refusing servo asked again once a second, decision Q1); the arm falls limp where it is (the owner accepts that a limp V1 may fall back toward the tower); replaces the damped release; RG-H1 extended to a long hold | B08/B09, B15 (damping dropped), §6.2, §8.4, §8.5, appendix protocol §5.5, §7.3, appendix proofs RG-H1/HIL |
| R6 (owner, spec C F-3) | A V1 without a leader activates to HOME only; programs, jog, hand-guide and Cloud-Inferenz work; recording and „Leader an" are refused | B13/B14 (leader optional, re-scan), §8.3 `teleop_prepare`, appendix protocol §4.2 |

### 1.2 Motion design folded in (owner, 2026-12-02, `SPEC-DECISIONS.md` MD1–MD14)

| # | Answer | Folded into |
|---|---|---|
| MD1 | The board interpolates each inference row forward from its µs arrival stamp (target generator, research E0); TELEOP stays direct; nothing buffered beyond one row (PLAN §2.5 amended) | appendix protocol §5.2 step 4, §5.4; B08; §8.3 `setpoint`, §8.4 |
| MD2 | SETPOINT gains `v_ff i16[6]` and `span_us u32` (F 16 → F 32), refused by R0–R4 like today's window refusal | appendix protocol §3.2, §5.4, §6.3; B01/B18 (the layout before the freeze, else an append-only SETPOINT2); B08; B13 (`convert`) |
| MD3, MD5 | Registers as written now (`Acceleration` 50); 254 in TELEOP/SETPOINT after X1 (`vc`-like) and X8, with the owner's sign-off | D-B8, appendix protocol §5.2's per-mode table, B17 |
| MD4, MD14 | Motion gates X1–X12, X1 the precondition; X7 on today's product now; X10–X12 new | appendix proofs §2.1; B09, B15, B16, B17 |
| MD6, MD8 | The tracker fully specified and verified now behind `BP_TRACKER` (TELEOP and SETPOINT together), per-joint limits, brake in place for a stale stream, the band-edge constraint with `Ae`; switched on by X1's rule; Q10 overturned only then | appendix protocol §5.4 „Tracker", §5.6, §6.3, §6.4 (M-T1 … M-T5); B08; B14 (the relay's `v_ff`) |
| MD7 | Deliberate stops (BOOT key, heartbeat watchdog, MODE HOLD) stay HOLD_COMMANDED; the tracker's brake only for a stale stream | appendix protocol §5.5 |
| MD10 | The tracking stop (and IDEA-B1 item 3) re-derived on bench data under the shipped executor | B15, appendix protocol §7.2, §15 |

---

## 2. Architecture (what B builds, and where)

```
native/
  protocol/                      ONE source of the wire
    bp_schema.py                 message tables (board family 0x01–0x7F, IPC family 0x80–0xBF), codes, versions
    arm_spec.py                  V1 follower + the O4 leader (§17): ids, names, limits, signs, windows, models,
                                 safety-EEPROM values, guard constants (lockstep with the driver's literals)
    render.py                    renders every generated artifact below; `--check` fails on drift
    reference_paths.py           the ONE place naming today's driver/tool/ClockMap files read by B's tests (§8.8)
    edubotics_boardproto/        Python package (stdlib only; shipped in the app)
      frame.py                   COBS + CRC-32 framing, bounded stream decoder (hand-written)
      _generated.py              codec (generated)          codes.py (generated)     arm_spec_gen.py (generated)
      texts_de.py                German sentence per code (hand-written, linted)
      convert.py                 rad<->tick, the radian clamp with subdivision (lockstep with the driver)
      reference/                 Python reference of executor, stop generator, watchdogs, collision (vectors' oracle)
      fwcheck.py                 verify a signed pilot image against its SIGNED-MANIFEST.json (§8.11; C7-01 calls it)
    vectors/                     codec_v0.json, guards/*.json, executor/*.json, collision/*.json (generated)
    fuzz/RUNS.md                 libFuzzer run log (command, execs, result)
  firmware/
    core/                        portable C11 kernel, NO ESP-IDF include (fenced)
      generated/                 bp_msgs.{h,c}, bp_codes.h, bp_arm_spec.h (generated)
      bp_frame.{h,c} fbus.{h,c} guards.{h,c} executor.{h,c} kernel.{h,c} watchdog.{h,c} health.{h,c}
      collision.{h,c} gravity.{h,c} dfu.{h,c} passthrough.{h,c} bp_hal.h
    host/                        host build: vector runner, unit tests, trace replay, libbpkernel (for ctypes),
                                 fuzz targets + run_fuzz_container.sh
    hat_a/                       ESP-IDF v6.1.1 project: main/, hal_esp32.c, partitions.csv, sdkconfig.defaults.<variant>,
                                 build.sh (digest-pinned container, --check-repro, --map-check, --check-key,
                                 --qemu-vectors, writes BUILD-MANIFEST.json), sign_release.sh (owner-run on the host,
                                 D-B19), sig_der_to_raw.py (stdlib)
    keys/                        release_pub.pem, provision_authority_pub.pem (PUBLIC only, handed over by the owner;
                                 the bench key is a session key and never committed)
    releases/<n>/SIGNED-MANIFEST.json   one per pilot firmware (§8.11)
  devboard/edubotics_devboard/   dev/CI only, never shipped: feetech_sim.py, softboard.py (ctypes), fakes,
                                 arm_cases.py (the 12 enumerated arms of B02/B08, FX-G2)
  armlink/edubotics_armlink/     shipped in the app: transport, discovery, board_client, rail (§8.6), leader_bus,
                                 leader, mapping, teleop, ipc, client (engine-side API), dfu, __main__
  bench/                         bench-only: lib/ (bench_arm, bench_bus, record), scripts B1–B13, RG-H1, VR, OMX-LAG,
                                 leader_limp_check, schema/, records/, signoffs/ (incl. OWNER-FW-CI), README.md (runbook),
                                 KIT-ASSEMBLY.md (provision before SW1 is glued, R1)
  spikes/                        windows/ harness + spike scripts, github/windows-spikes.yml (NOT a workflow on main),
                                 schoolpc/, results/, DECISIONS.md
  KEYS.md                        key custody runbook: the three owner-held keys (firmware release, provisioning
                                 authority, spec C's app update manifest), generation, storage, use, rotation, loss
  README.md
```

Process view (Windows product; spec C owns the host/engine boxes):

```
station (spec C) creates ONE pre-connected pipe, hands one end to each child, closes its copies (D-B21)
engine (spec C) ──IPC v1 (multiprocessing.connection over the inherited end)──► arm-link process (spec B)
                                                                                     ├─ follower COM: board protocol ─► HAT (A) firmware ─► ids 1–6
                                                                                     └─ leader COM: Feetech, READ-ONLY ─► plain adapter ─► ids 11–16
```

---

## 3. Work packages

Notation: paths are repo-relative. "Full regression" = `cd robotis_ai_setup && python3 -m unittest discover -s tests`
whose result must have **no failure or error beyond the environment baseline** of the machine (§10: here 10 errors,
all `No module named 'yaml'` (9) or a gitignored foreign scratch directory (1)); CI's `python-tests` is the real gate.
Every new `.py/.c/.h/.sh/.ps1` carries the EduBotics proprietary header (`CLAUDE.md` licensing paragraph).
No WP edits `CLAUDE.md` except B19. **`files.mustNot` common to every WP** (`COMMON_MUSTNOT`):
`robotis_ai_setup/docker/**`, `physical_ai_tools/**`, `open_manipulator/**`, `.github/**`, `robotis_ai_setup/gui/**`,
`robotis_ai_setup/installer/**`, `robotis_ai_setup/wsl_rootfs/**`, `robotis_ai_setup/pi_agent/**`,
`robotis_ai_setup/cloud_training_api/**`, `robotis_ai_setup/supabase/**`, `robotis_ai_setup/modal_*/**`,
`robotis_ai_setup/runpod_training/**`, `classroom_kit/**`, `VERSION`, `CLAUDE.md`, `docs/**` (B19 excepted).
`tools/**` is in `COMMON_MUSTNOT` except for B11.
**Python floor (FX-G4):** every module under `native/` runs on **Python 3.12** (CI's `python-tests`) and 3.13 (what the
app ships): no 3.13-only syntax or API. **Time in tests (FX-E3):** logic tests of the kernel, the arm link and the
client run on an injectable clock and an in-process transport (`edubotics_armlink.clock.FakeClock`,
`InProcessTransport`; the soft board's injected time) — no `sleep`, no wall-clock bound; at most one real-process
class per test module (`…RealProcess…`) with loose bounds (± 200 ms, p99 only, never a max); the tight numbers (1.0 s
± 10 ms, 100 µs) are proven by spike S11 and the benches. Budget: the whole `test_native_*` set ≤ 6 minutes on CI's
2-vCPU runner, measured and recorded at B18. **The truth by 2026-12-24:** the set grew to 1 585 tests in 87 modules and
took 32.1 minutes in one process on the 4-vCPU runner (main, run 51458070392) and over 40 with B09 (run 51469140480,
cut). Since then every module has a process of its own, four at once: 15 to 23 minutes by those runs' times per module
(computed; `ci.yml`'s `native-tests` carries the measured time). The 6 minutes are no bar any more; the arm link's CPU
budget (B14 acceptance 6) is.

### Phase 1 — proofs

#### B01 — Board protocol: one schema, generated codecs, framing, vectors, fuzz harness
- **summary.** Create `native/` (README, `.gitignore` entries for `native/**/build/`, `native/firmware/hat_a/sdkconfig*`
  (except `sdkconfig.defaults*`), `managed_components/`, `*.pem` except `native/firmware/keys/*_pub.pem`, host
  binaries). Write `native/protocol/bp_schema.py` (the tables of `SPEC-B-appendix-protocol.md` §2–§4 as data: message
  id, family, direction, version, fields with C type and Python type, fixed vs extensible length, codes with name and
  sentence key) and `render.py`, which writes `native/firmware/core/generated/{bp_msgs.h,bp_msgs.c,bp_codes.h}`,
  `native/protocol/edubotics_boardproto/{_generated.py,codes.py}` and `native/protocol/vectors/codec_v0.json`, each
  with a "GENERATED — do not edit" notice; `render.py --check` exits non-zero on any drift. Hand-write
  `edubotics_boardproto/frame.py` and `native/firmware/core/bp_frame.{h,c}` (COBS, CRC-32/ISO-HDLC table-driven,
  bounded stream decoder per appendix §1). Build helper `native/firmware/host/Makefile` (targets `vectors`, `unit`,
  `fuzz`) and `native/firmware/host/fuzz/fuzz_frame.c` + `run_fuzz_container.sh` (Ubuntu 24.04 container, apt
  `clang`, `-fsanitize=fuzzer,address,undefined`). Extend `robotis_ai_setup/tests/test_licence_headers.py` so `ROOTS`
  includes `native` and `EXTENSIONS` includes `.c` (coverage extension only). Create
  `native/protocol/reference_paths.py` (§8.8): the one place that names today's reference files (`DRIVER_NODE`,
  `DRIVER_BUS`, `DRIVER_GEOMETRY`, `PROVISION_TOOL`, `CAPTURE_TIMELINE`, repo-relative); every later B test, generator
  and bench tool imports it.
  **What B01 freezes, and what it only defines (revision 4, Group A):** the framing and PROBE, PROBE_ACK, HELLO (with
  `host_kind 4` = update-only, FX-A2), HELLO_ACK (with `boot_id` and `schema_hash`, FX-A6/FX-A8, and — revision 7 —
  `features`, the build's compiled switches: bit 0 `BP_TRACKER`), HEARTBEAT, ERROR and
  ACK are frozen here (FX-A4); DFU_* in their 512-byte form (FX-A1) and DFU_CONFIRM (FX-C16) are defined here and frozen
  after the P7 bench (B10); everything else at B18. `bp_schema.py` also carries, per type, its ACK deadline and re-send
  budget (FX-A3, appendix protocol §3.4) and the `displayed` flag of every code (FX-G5); `render.py` writes the
  `schema_hash` of each protocol version into both codecs and the IPC header with its `len u32` and
  `IPC_MAX_PAYLOAD` (FX-A7). The first frozen firmware announces `proto_min = 1`.
- **dependsOn** []. **externalGates** [].
- **layers** native-protocol (new), native-firmware/core (new), tests, repo-config (.gitignore).
- **files.may** `native/README.md`, `native/protocol/**`, `native/firmware/core/bp_frame.*`,
  `native/firmware/core/generated/**`, `native/firmware/host/**`, `.gitignore`,
  `robotis_ai_setup/tests/test_native_protocol_*.py`, `robotis_ai_setup/tests/test_native_reference_paths.py`,
  `robotis_ai_setup/tests/test_licence_headers.py`.
  **files.mustNot** `COMMON_MUSTNOT`, `tools/**`.
- **testCommands**
  - `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_protocol_*.py' -v`
  - `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_licence_headers.py' -v`
  - `python3 native/protocol/render.py --check`
  - `native/firmware/host/fuzz/run_fuzz_container.sh frame 10000000` (local, Docker; not CI)
  - full regression.
- **acceptance**
  1. `render.py --check` exits 0; `test_native_protocol_generated.py::GeneratedFilesAreCurrent` byte-compares every
     rendered artifact with the checked-in file.
  2. `test_native_protocol_codec.py::CodecVectors::test_c_and_python_agree`: the Python codec round-trips every case
     of `codec_v0.json` (encode(fields) == hex, decode(hex) == fields) and the C runner built by the test with
     `cc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined` prints `0 mismatches` for the same file.
     When `GITHUB_ACTIONS` is set and `cc` is missing, the test FAILS (never skips); locally a missing `cc` skips
     with a printed reason.
  3. `test_native_protocol_frame.py::ProbeFrame::test_probe_is_not_a_feetech_packet`: `frame.encode_wire(PROBE)`
     equals exactly `00 03 01 01 01 02 04 09 45 44 42 50 7d a4 df f2 00`, contains no `0xFF`, and
     `feetech_bus.FeetechBus` fed these bytes through a fake serial raises `FeetechBusError` from `_read_status`.
  4. `crc32(b"123456789") == 0xCBF43926` in both codecs; CRC/COBS vectors include empty, 1-byte, 254/255/256-byte runs
     of non-zero bytes and all-zero payloads.
  5. Robustness: 10⁶ seeded random and mutated streams through the Python decoder and through the sanitised C decoder
     raise nothing but the codec's own reject path, and every accepted frame re-encodes to the identical bytes.
  6. A libFuzzer run of ≥ 10⁷ executions on `fuzz_frame` (frame + every message decoder) finished without a finding,
     recorded in `native/protocol/fuzz/RUNS.md` (command, clang version, execs, corpus size, result).
  7. `test_licence_headers.py` scans `native/` and `.c` (today no tracked `.c` exists under its roots, so the extension
     breaks nothing — CONFIRMED by `git ls-files`); because that test only judges files that carry a header, a new
     `test_native_protocol_headers.py::EveryNativeSourceHasTheProprietaryHeader` requires the two-line proprietary
     header on every `.py/.c/.h/.sh/.ps1` under `native/` (generated files included — `render.py` writes it; `build/`
     directories skipped like `SKIP_DIRS`).
  8. `test_native_reference_paths.py`: every path in `reference_paths.py` exists; no other module under `native/` or
     `robotis_ai_setup/tests/test_native_*.py` contains the string `feetech_arm_node.py`, `feetech_bus.py`,
     `feetech_geometry.py`, `feetech_provision.py` or `capture_timeline.py` outside an import of `reference_paths` (AST
     string-constant scan), so spec C's later move of the driver (C7-06) is one edit.
  9. `test_native_protocol_frozen.py::FrozenAtB01::test_bootstrap_layouts_and_framing` (FX-A4): the rendered layouts
     of PROBE, PROBE_ACK, HELLO, HELLO_ACK, HEARTBEAT, ERROR, ACK and the framing constants equal
     `native/protocol/FROZEN-BOOTSTRAP.json` (written by this WP; a change fails unless a new protocol version is
     added beside it); `FrozenAfterP7` and `FrozenAtB18` are present and skipped with their milestone named until
     B10 and B18 add their files. There is no "v0" test.
  10. `test_native_protocol_codec.py::Dfu512::test_resume_detail_is_exact` (FX-A1): the codec vectors include a
     DFU_DATA of 512 B, a last shorter chunk, and `dfu_offset` ACKs whose `detail · 512` equals `bytes_written` at every
     drop point 1…3 999 (P39); a DFU_DATA of 513 B or at an offset not divisible by 512 is refused by the decoder.
  11. `test_native_protocol_codec.py::Deadlines::test_every_command_type_has_a_deadline` (FX-A3): every H→B type with
     a `cmd_id` has an ACK deadline and a re-send budget in `bp_schema.py`, the flash class ≥ 1 s, DFU_BEGIN/END ≥ 5 s,
     PASSTHROUGH = its `timeout_ms` + 100 ms.
  12. `test_native_protocol_codec.py::SchemaHash::test_changes_with_any_layout` (FX-A8): changing one field type or
     order of any message of a version changes its `schema_hash`; whitespace and comments in `bp_schema.py` do not.
  13. `test_native_protocol_codec.py::IpcHeader` (FX-A7): an IPC frame of 1 048 576 payload bytes round-trips; one of
     1 048 577 is refused by both codecs; the serial decoder still refuses a payload > 1024.
- **failing test** `robotis_ai_setup/tests/test_native_protocol_frame.py::ProbeFrame::test_probe_is_not_a_feetech_packet`
  — input: the `PROBE` message of the schema; asserts the golden bytes above and the Feetech parser's refusal. Fails
  today: `native/protocol/edubotics_boardproto` does not exist. The golden bytes were computed for the pinned layout
  and checked to contain no `0xFF` (§12 P12).
- **risk** high (a new wire contract). **lenses** correctness, delivery, regression.

#### B02 — Bench toolkit, the Phase-1 benches on today's V1, and the OMX teleop-lag baseline
- **summary.** Build `native/bench/` (bench-only; never imported by `edubotics_armlink`/`edubotics_boardproto`).
  `lib/driver_ast.py` loads today's driver functions and constants from
  `robotis_ai_setup/docker/open_manipulator/feetech_arm_node.py` exactly the way `test_feetech_bus.py::_load_node_functions`
  does (read-only; env knobs popped; the driver file is never edited). `lib/bench_arm.py` composes them into a
  bench driver over `feetech_bus.FeetechBus`: `probe()` = the driver's `probe_bus`; `energise()` = the same
  read → edge guard → seed → `Torque_Enable 1` → post-energise verify sequence as `FeetechArmNode.set_torque(True)`
  (built by binding the extracted methods onto a stub, the `_TorqueStubNode` pattern, never re-typed); `glide_home()`
  = `build_boot_home` + `interpolate_trajectory` + `rad_to_command_tick` at 50 Hz, preceded by
  `boot_home_floor_decision`; `hold()`; `health()` (READ 62..70 + READ 40 per servo); `torque_off()`.
  `lib/bench_bus.py` subclasses `FeetechBus` for the bench's extra reads (the LEADER-LIMP one-servo enable included);
  its register-40 rule is the driver's {0, 1} (value 2 and 128 refused: the damping bench is dropped, owner R5).
  **The 12 arms** of acceptance 1 (and of B08's choke-point test) are one enumerated, shared module,
  `native/devboard/edubotics_devboard/arm_cases.py` (pure data plus a fake-serial reply builder; written by B06, which
  has no external gate, so B08 can use it without waiting for B02's bench records — FX-G2, FX-B6): (1) all six at HOME ticks; (2) joint 3 at tick 4060 (edge); (3) joint 2 at tick 2047, one below its window
  (pull-in); (4) servo 4 silent on the seed read; (5) servo 2 silent on both post-energise reads; (6) joint 3 wrapped
  4090 → 5 after the enable (wrong way); (7) joint 1 at tick 39 (edge, far outside its window); (8) joint 3 at tick
  4055 (one below the refused band, allowed); (9) the claw at tick 1748, 300 below its window (pull-in); (10) servo 5
  missing on the first post-energise read and present on the second (energised); (11) a redundant energise of a
  torqued arm with joint 3 at 4060 and no bus fault (transition gate false: re-seeded, not refused); (12) the same
  with the bus-fault latch up (`edge`: the latch widens the gate). `lib/record.py`
  writes and validates the record schema `native/bench/schema/bench-record-1.json` (appendix proofs §1). Scripts per
  appendix proofs §2: `rg_h1_hold_home.py` (incl. R5's long hold and limp-fall record), `b2_power.py`,
  `b7_goal_write_autotorque.py`, `b9_register_dump.py`,
  `vr_checks.py`, `teleop_lag.py` (the analyzer shared with B17), `omx/record_teleop_pair.py` (rclpy, run inside the
  WSL product's `physical_ai_server` container). **X7 (revision 7; MD14: measured on today's V1 now, appendix proofs
  §2.1):** `x7/x7_legs.json` — a Roboter-Studio **Blockly** program (imported with „Importieren") the owner runs on the
  real robot (tower kit installed, a valid arm check or the camera-only record) at the run bar's tempo 1 and then 2:
  „Grundstellung", one „Solange sichtbar" pass over an empty table (its retreat is the observation-pose leg —
  `interpreter.py` and a grasp retry are the only callers of `motion.go_to_observation_pose`; no text-API call takes
  that leg), „Grundstellung" again, the claw opened and closed around those legs, and „bewege zu" points at the
  research's hover targets (`sim/program_path2.py::legs`), so every leg passes the product's own floor and tower
  checks; `x7/x7_record.py` (rclpy, run with `docker exec` in the
  `physical_ai_server` container like OMX-LAG) records `/leader/joint_trajectory` (what the server commanded) and
  `/joint_states` (the encoders, **50 Hz**: today's driver reads and publishes at `LOOP_HZ` 50 and nothing else may
  master its bus) with header stamps and arrival times; `x7/x7_analyze.py` (run offline in the release's server image)
  splits the recording into legs — revision 10, as built: a leg is a straight joint-space line published as ~1 s
  chunks that each continue it, and a new leg begins at the first rail message whose arm points leave the previous
  leg's straight line or run back along it (for a program that is each new message after the commanded path came to
  rest; a message that moves only the claw starts none) —, rebuilds the commanded path the way the driver
  interpolates it, linearly interpolates the encoders to 10 ms, and evaluates `d_min` and `sweep` exactly as
  `sim/program_path2.py` does (`TowerGuard.margins` with the test suite's nominal frames and the contract-place
  tower; `sweep_dev` over the swept boxes), reporting the interpolation bound a·Δt²/8 beside each leg. The X7 part
  depends only on B01 (its `reference_paths.py`) and may merge ahead of the rest of B02, which waits for B06. Owner runbook `native/bench/README.md` (German-free; English bench
  instructions with safety notes: hand near the 12 V switch, never under the arm). **No OMX train-and-run baseline is
  built** (owner Q-B4 = skip, 2026-11-25: no paid training, no Cloud-Inferenz trials): there is no script, record or
  gate for it in this spec. The V1's train-and-run success bar is **set by the owner's judgement at the trial gate**
  (spec C's `TRIAL-PASSED`), not derived from a measured OMX rate; this amends PLAN §5's "Pass bars" for that gate
  only. The OMX teleop-lag baseline (no spend) stays.
- **dependsOn** [B01, B06] (B01's `reference_paths.py`, which every B02 tool reads and to which B02 adds
  `FIXTURE_GUARD`; B06's shared `arm_cases.py`; revision 8). **externalGates** owner bench sessions with the pilot V1 on its plain adapter: RG-H1 (with its
  long hold and the limp-fall record of R5), B2a–d, B7
  (single loose servo), B9 (incl. esptool chip info), VR1/VR3/VR4/VR9/VR11/VR16 records, VR5–VR8/VR10/VR12–VR15 under
  today's WSL product; the OMX teleop-lag baseline (OMX-LAG); **X7 on the pilot V1 with the tower kit** (MD14, revision
  7); owner approval of every proposed bar (appendix proofs §2).
- **layers** native-bench (new, bench only), tests.
- **files.may** `native/bench/**`, `robotis_ai_setup/tests/test_native_bench_*.py`, `native/README.md`,
  `native/protocol/reference_paths.py` (the `FIXTURE_GUARD` constant only, revision 7).
  **inputs (read-only)** `native/devboard/edubotics_devboard/arm_cases.py` (B06's), the server package's
  `workflow/fixture_guard.py` and `scene_fixture.py` (through `reference_paths.py`).
  **files.mustNot** `COMMON_MUSTNOT`, `tools/**`, `native/armlink/**`, `native/protocol/edubotics_boardproto/**`,
  `native/devboard/**`.
- **testCommands**
  - `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_bench_*.py' -v`
  - `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_feetech_*.py'` (driver untouched: today
    `Ran 324 … OK`, §12 P2)
  - full regression.
- **acceptance**
  1. `test_native_bench_arm.py::EnergiseMatchesDriver::test_same_bytes_as_driver_set_torque`: for the 12 enumerated
     arms of `arm_cases.py` (above), the packet list `bench_arm.energise()` writes equals byte for byte the list the
     driver's extracted `set_torque(True)` writes on the same replies, and the refusal kind equals;
     `test_native_bench_arm_cases.py::TwelveArms` fails if the module holds any other number or an unnamed case.
  2. `test_native_bench_bus.py`: register-40 values 2 and 128 refused always (no damping method exists).
  3. `test_native_bench_fences.py::ProductNeverImportsBench`: no module under `native/armlink`, `native/protocol`,
     `native/firmware` imports `native.bench`/`bench` (AST).
  4. `teleop_lag.py` recovers a synthetic 37 ms lag within ±1 ms on 5 joints with noise (seeded) and reports per-joint
     lag, median, p95.
  5. Every script validates its output against the schema before writing; a record with a missing raw-file hash is
     refused.
  6. External: the records listed in externalGates exist under `native/bench/records/phase1/` with
     `verdict_by_script` and, for each bar, an owner sign-off file in `native/bench/signoffs/` (appendix proofs §1.3).
  7. `test_native_bench_x7.py` (revision 7): `x7_analyze.py` on a synthetic recording — the commanded legs of
     `sim/program_path2.py` and, as the "encoders", the research's simulated executed path for the same legs sampled
     at 50 Hz with header stamps — reproduces the research's `d_min` and `sweep` per leg within 0.2 mm and the leg
     split exactly; an executed path equal to the commanded one gives 0 to the measure's own resolution (revision 10,
     as built: `sweep` ≤ 0.5 mm — an executed sample between two samples of the 1 mm line stands up to half a step
     off them —, `d_min` on the 10 ms grid never below −0.2 mm and up to 0.7 mm above 0 on the tempo-2 legs, because
     the grid can step over a fast leg's binding point, and `d_min` refined to 1 ms around the three closest samples
     0 within 0.2 mm; the analyser reports both `d_min` values); every block type in
     `x7_legs.json` is in the server's dispatch tables or Blockly's built-ins (the `tutorials-validate` rule);
     `x7_record.py` subscribes and never publishes (AST). The server package is read through `reference_paths.py` (`FIXTURE_GUARD`, added here).
- **failing test** `test_native_bench_arm.py::EnergiseMatchesDriver::test_same_bytes_as_driver_set_torque` (input
  above; fails today: module absent).
- **risk** high (bench code energises and moves a real arm). **lenses** correctness, delivery, regression.

#### B03 — HAT (A) firmware skeleton and the diagnostic build; B1 bus timing, B3 port-open reset
- **summary.** ESP-IDF project `native/firmware/hat_a/` on the pinned image (D-B3, **v6.1.1**): `CMakeLists.txt` with
  `idf_build_set_property(MINIMAL_BUILD ON)` and `PROJECT_VER "b<n>-<variant>"`, `main/CMakeLists.txt` linking with
  `-u bp_image_desc` (the custom image description at offset 288, appendix protocol §3.6; without the flag the linker
  drops it, §12 P42), `partitions.csv` (nvs 0x6000, otadata 0x2000, phy_init 0x1000, ota_0 0x20000 + 0x1E0000, ota_1
  0x1E0000; partition table at 0x10000, 4 MB flash ASSUMPTION until B9 reads the flash ID), `sdkconfig.defaults` +
  `sdkconfig.defaults.{prod,bench,diag}` (appendix protocol §8: signatures **checked on update only**, owner R2),
  `build.sh --variant {prod|bench|diag} [--check-repro] [--map-check] [--check-key] [--qemu-vectors]
  [--scratch-key|--bench-key <pub>]` (runs `idf.py build` twice in two different container paths and compares sha256
  with `--check-repro`; with `--map-check` greps the map file and fails on any linked section from
  `libnet80211|libpp|libcoexist|libbtdm|libwpa|libphy` for `prod`/`diag`; with `--qemu-vectors` builds B07a/B07's
  guard-vector runner for esp32 and runs it under the image's `qemu-system-xtensa`, comparing every family's hash with
  the driver's, FX-B4 — the families exist from B07 on, so B03 runs the harness on B07a's families and B07 adds the
  rest). HAL `hal_esp32.c` (UART0 host 2 Mbaud, UART1 bus 1 Mbaud pins 19/18, `esp_timer` 100 Hz ISR notify, bus task
  pinned core 1 at `configMAX_PRIORITIES-2`, link task core 0 — UART1 in plain UART mode: the HAT switches the bus
  direction from the TX line itself (D-B4), so the HAL drives no direction pin, sets no `UART_MODE_RS485_*` and
  expects no echo of its own bytes (revision 7) —, RTC_NOINIT boot counter (diagnostic only),
  `esp_reset_reason`, chip revision, MAC, the random `boot_id` drawn inside `bootloader_random_enable()`/`disable()`,
  IO0 as an input with pull-up for the BOOT key, R4). The bootstrap subset of the protocol (PROBE/PROBE_ACK,
  HELLO/HELLO_ACK incl. the update-only session, HEARTBEAT, ERROR, LOG) and the read-only boot probe report in
  HELLO_ACK (pings 1–16, model, fingerprint registers through B07a's `fingerprint_check`, Torque_Enable, register 42 of
  torqued servos). Diag-only commands `DIAG_BUS_TIMING` (shapes: SR(56,6)×{6}, SR(56,15), READ(62,9)+READ(40,1),
  SW(41,1 B) of the value just read back), `DIAG_ECHO`; the read-only `DIAG_STATE_RING` (every variant, FX-D4). Bench
  host scripts `native/bench/b1_bus_timing.py`, `b3_port_open_reset.py` (also spike S13b; counts resets by `boot_id`
  and `uptime_ms`, never by `boot_count` or the reset reason — an EN-pin reset reads `ESP_RST_POWERON` on the ESP32 and
  RTC_NOINIT survives only software restarts, FX-A6), `native/bench/s13c_echo_latency.py`. Flashing runbook in
  `native/bench/README.md` (owner; host esptool `5.6.0`, the version in the pinned image, §12 P42; `diag` and `bench`
  images are flashed **unsigned** by esptool, R2, so B03 needs no owner key at all).
  **Keys and signing (Q-B3, R2; the release key's public half is first needed at B10, its private half first signs at
  gate `PILOT-FW-1`).** `build.sh` compiles the variant's public
  key as `CONFIG_SECURE_BOOT_VERIFICATION_KEY` (appendix protocol §8): `prod`/`diag` → `native/firmware/keys/
  release_pub.pem`, or, until the owner's public key is committed, `--scratch-key` (a throwaway public key in a temp
  directory outside the repo, its private half never written; `sign_release.sh` refuses such an image, and a
  scratch-key `diag` image is fine on the bench because it is never signed); `bench` → `--bench-key <pub>` (the bench
  session's own key, never committed). **Revision 9 (B03's spec correction):** the key is compiled as ESP-IDF's
  verifier reads it — the raw 64-byte X‖Y of the public point, which `tools/fwbuild.py::key_raw` derives from the
  PEM; ESP-IDF v6.1.1's `esp_secure_boot_verify_ecdsa_signature_block` refuses any other length at run time
  (`SIGNATURE_VERIFICATION_KEYLEN` 64), so a PEM would build and then refuse every signed update; and
  `main/CMakeLists.txt` links with `-u esp_secure_boot_verify_ecdsa_signature_block`, without which the verifier
  and the key are dropped. `--check-key` finds that raw X‖Y **once in the app and never in
  `bootloader.bin`** (the proof that boot verification is off, §12 P42), and every build writes
  `build/<variant>/BUILD-MANIFEST.json` (variant, app/bootloader sha256, `build_number`, commit, `repro` = both builds
  identical or `not_checked`, `map_check` = `pass`/`fail`/`not_checked`, `qemu_vectors` = `pass`/`fail`/`not_checked`,
  `key` = sha256 of the compiled public key, `key_kind` = `release`/`scratch`/`bench`).
  `native/firmware/hat_a/sign_release.sh --channel bench --image <unsigned.bin> --key <path>` (D-B19; `bench` signs
  `bench` images with the bench key, for P7's update images): run on the host with the key's medium mounted; exits 2
  before reading anything when `CI` or `GITHUB_ACTIONS` is set, when the key path resolves (symlinks followed) inside
  the git work tree, or when it is missing; signs with `openssl dgst -sha256 -sign "$KEY"` (the PEM may be
  passphrase-protected: openssl prompts), converts with `sig_der_to_raw.py` (stdlib DER parser → 64-byte r‖s),
  assembles and verifies in the pinned container with the public key only (`espsecure sign-data --version 1 --pub-key
  <pub> --signature sig.raw`, then `verify-signature` — esptool 5.6.0's spelling, revision 9), and writes `SIGNED-MANIFEST.json` beside the output (unsigned
  and signed sha256, `build_number`, variant, channel, commit, key fingerprint). It logs "key: (outside the
  repository)", never the path, copies nothing, and its temp files (`umask 077`) hold only the digest and the
  signature. The signature is randomised (host ECDSA, §12 P43), so the script never claims two signings are equal.
  `native/KEYS.md` (the custody runbook, English): the three owner-held keys — the firmware release key and the
  provisioning-authority key (ECDSA P-256, this spec) and the app update-manifest key (Ed25519, spec C C7-02, gate
  `OWNER-UPDATE-KEY`; one section reserved for spec C's signing procedure) — plus the bench key (a session key, made
  and discarded at the bench, never a release key); generated by the owner on his own machine with the network off
  (`openssl ecparam -name prime256v1 -genkey -noout | openssl ec -aes256 -out <medium>/<name>.pem`), kept on an
  encrypted medium that is mounted only while signing or provisioning (a second encrypted copy stored apart is
  recommended; the owner decides); never in the repository, a CI secret, a cloud drive, a container, the build
  session's machine or a log; only the public halves (`openssl ec -pubout`) are handed over and committed under
  `native/firmware/keys/`. Rotation: a signed update carries the new public key (§10).
- **dependsOn** [B01, B07a] (B07a's bus codec, register-40 rule and fingerprint, FX-B6). **externalGates** the owner
  flashes the unsigned `diag` image onto HAT (A) #1 with esptool, the V1 follower bus connected and SW1 in the ESP32
  position; runs B1 and B3 (Windows, standard user) and S13c; owner approves B1/B3 bars. (`OWNER-KEYS` moved to B10,
  owner R2.)
- **layers** native-firmware (new), native-bench, tests.
- **files.may** `native/firmware/hat_a/**`, `native/firmware/core/**` (bootstrap handlers, `bp_hal.h`; not B07a's
  files), `native/firmware/host/**`, `native/firmware/keys/release_pub.pem`,
  `native/firmware/keys/provision_authority_pub.pem` (public files from the owner, committed verbatim when they
  arrive), `native/KEYS.md`, `native/bench/b1_*.py`, `native/bench/b3_*.py`, `native/bench/s13c_*.py`,
  `native/bench/README.md`, `robotis_ai_setup/tests/test_native_hat_a_*.py`,
  `robotis_ai_setup/tests/test_native_core_*.py`, `robotis_ai_setup/tests/test_native_keys.py`.
  **files.mustNot** `COMMON_MUSTNOT`, `tools/**`, `native/armlink/**`, any private key anywhere.
- **testCommands**
  - `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_hat_a_*.py' -v`
  - `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_core_*.py' -v`
  - `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_keys.py' -v`
  - `native/firmware/hat_a/build.sh --variant diag --check-repro --map-check --check-key --qemu-vectors` (local
    Docker; `--scratch-key` until the owner's public key is committed)
  - `native/firmware/hat_a/build.sh --variant prod --check-repro --map-check --check-key --qemu-vectors` (local
    Docker; same)
  - `native/firmware/hat_a/sign_release.sh --self-test` (local, Docker): generates a throwaway passphrase-protected
    key pair in a temp directory outside the repo, runs the same openssl → `sig_der_to_raw.py` → espsecure assemble →
    verify path over a random 4 KiB file, expects "Signature is valid" and, with a second throwaway public key,
    "Signature is not valid", then deletes both (the replay of §12 P29/P43); it never reads `native/firmware/keys/`
- **acceptance**
  1. `test_native_hat_a_config.py::NoEfuseBurningConfig::test_no_option_that_burns_efuses`: none of
     `CONFIG_SECURE_BOOT=y`, `CONFIG_SECURE_FLASH_ENC_ENABLED=y`, `CONFIG_BOOTLOADER_APP_ANTI_ROLLBACK=y`,
     `CONFIG_SECURE_BOOT_V2_ENABLED=y`, `CONFIG_SECURE_UART_ROM_DL_MODE_*=y`, `CONFIG_ESP32_DISABLE_BASIC_ROM_CONSOLE=y`,
     **`CONFIG_SECURE_SIGNED_ON_BOOT_NO_SECURE_BOOT=y`** (R2) appears in any `sdkconfig.defaults*`;
     `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`, `CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT=y`,
     `CONFIG_SECURE_SIGNED_APPS_ECDSA_SCHEME=y`, `CONFIG_SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT=y`,
     `CONFIG_ESP_CONSOLE_NONE=y`, `CONFIG_APP_REPRODUCIBLE_BUILD=y` do; the `Dockerfile`/`build.sh` image reference
     equals D-B3's digest.
  2. `test_native_core_diag.py::DiagIsReadOnly::test_diag_never_writes_goal_or_torque`: the host-built core with a
     recording HAL answers PROBE, HELLO and `DIAG_BUS_TIMING` for every shape; the recorded bus writes contain no
     WRITE/SYNC_WRITE whose span reaches registers 40 or 42–47, and the only write at all is the 1-byte SYNC_WRITE at 41.
  3. `test_native_core_includes.py::CoreHasNoIdfIncludes`: no file under `native/firmware/core/` includes an
     `esp_*`, `freertos/*`, `driver/*` or `hal/*` header.
  4. Locally: `build.sh --check-repro` prints two identical sha256 for app and bootloader; `--map-check` prints 0
     linked radio sections; `--check-key` finds the compiled public key's raw X‖Y (revision 9: never its PEM text) once in the app and
     not in `bootloader.bin`; `--qemu-vectors` reports equal hashes; `BUILD-MANIFEST.json` records all four outcomes (probe
     evidence: §12 P42, P44).
  5. External: B1 record shows the proposed bars met (appendix proofs B1) or a decided fix chosen; B3 record shows
     0 resets in 1 000 open/close cycles with DTR/RTS deasserted before open, and the count with pyserial defaults —
     resets counted by a changed `boot_id`.
  6. `test_native_hat_a_signing.py::Custody` (runs `sign_release.sh` under `bash` with a stub `openssl` and a stub
     `docker` on `PATH` that record their argv): exit 2 and no stub called when `CI=true` or `GITHUB_ACTIONS=true`;
     exit 2 for a key path inside the work tree, also through a symlink placed outside it; exit 2 for a missing key;
     stdout and stderr never contain the key path; the key path appears in exactly one stub call, the host `openssl
     dgst -sha256 -sign` (never in a `docker` argv, never in a `cp`/`mv`/`cat`); the container sees only the public
     key, the unsigned image and the raw signature; a `key_kind: scratch` manifest is refused (exit 3); `--channel
     bench` refuses a `prod` image and the release key's fingerprint (exit 3: the release key signs only pilots).
  7. `test_native_hat_a_signing.py::DerToRaw`: `sig_der_to_raw.py` turns 1 000 DER ECDSA-P256-SHA256 signatures made
     with `cryptography` (a key generated in memory by the test, never written) into 64-byte r‖s that verify with the
     same public key; truncated, over-long and non-INTEGER DER are refused. Under `GITHUB_ACTIONS` a missing
     `cryptography` fails the test (CI's `python-tests` installs it for the cloud API); locally it skips with the reason.
  8. `test_native_keys.py` (created here, extended by B10): no file under `native/` or `tools/` and no
     `robotis_ai_setup/tests/test_native_*.py` contains a PEM private-key header (the needle is assembled at run time,
     so the test never matches itself; `robotis_ai_setup/tests/` as a whole is NOT scanned: today's
     `test_phone_camera.py` carries a dummy RSA PEM marked `gitleaks:allow`, §12 P32); `native/firmware/keys/` holds
     only `release_pub.pem` and `provision_authority_pub.pem` (when present), each a `PUBLIC KEY` PEM of curve P-256;
     no file under `.github/` names `sign_release.sh` or `--authority-key` (no CI run ever signs or provisions, Q-B3).
  9. Locally: `sign_release.sh --self-test` passes (testCommands).
  10. `test_native_core_boot.py::BootIdAndKey` (host core, recording HAL): HELLO_ACK carries a `boot_id` that changes on
     every injected reset and the `schema_hash` of the accepted version; an update-only HELLO (`host_kind 4`) at the
     firmware's `proto_max` is accepted while a normal HELLO outside the range is refused `firmware_too_old`, and in it
     an ENERGISE is answered `update_only_session` (FX-A2, FX-A6, FX-A8).
- **failing test** `test_native_hat_a_config.py::NoEfuseBurningConfig::test_no_option_that_burns_efuses` (input: every
  `sdkconfig.defaults*` file; fails today: files absent), `DiagIsReadOnly` above, and
  `test_native_hat_a_signing.py::Custody::test_refuses_under_ci_before_touching_anything` (input: `CI=true`, an existing
  key path outside the repo; asserts exit 2 and an empty stub-call log; fails today: the script is absent).
- **risk** high (firmware on hardware; the bootstrap layouts become the update path's contract). **lenses**
  correctness, delivery, regression.

#### B04 — Windows spike harness; platform and Python-stack spikes (S7–S13, S16)
- **summary.** `native/spikes/windows/run_as_standard_user.ps1` (UTF-8 BOM, CRLF; creates local standard users
  `ebspike1`/`ebspike2` with random passwords that are never echoed (`::add-mask::` on CI), runs the selected spike
  group as `ebspike1` through a scheduled task (`-LogonType Password -RunLevel Limited`), waits, copies records;
  every spike first asserts the token is not in `BUILTIN\Administrators` (enabled) and has Medium IL, else writes a
  FAILED record `not_standard_user`). `spike_common.py` (record writer per appendix proofs §3.1). Spike scripts
  `s07_stack_imports.py`, `s08_install_size.py`, `s09_paths.py`, `s10_daten_concurrency.py`, `s11_timers.py`,
  `s12_session_cookie.py`, `s13_serial.py` (PC-only parts), `s16_msmf.py` (no S14: the WSL-export spike was dropped
  with the data import, owner Q-C3; `s11_timers.py`
  also proves that two processes' `time.monotonic_ns()` are one clock — the premise of the seam's clock mapping, §8.7 —
  by the bracket test of §12 P26, 10 000 round trips — and the Windows leg of the IPC (FX-E1): a
  `multiprocessing.Pipe()` end handed to a child through `STARTUPINFO.lpAttributeList['handle_list']`, the child
  wrapping the number, a silent child costing only the 2 s handshake, EOF within 100 ms after the peer dies once the
  parent closed its copies, and a third process (also `ebspike2`) finding nothing to connect to); the S7 lock
  `native/spikes/windows/stack/spike-lock-cp313-win.txt` compiled with the pinned uv of `.github/scripts/uv-requirements.lock`
  (`uv pip compile --python-platform x86_64-pc-windows-msvc --python-version 3.13 --generate-hashes`; spike-only, not
  the product lock). The workflow definition `native/spikes/github/windows-spikes.yml` (draft linted clean, §12 P16;
  jobs `platform`, `stack`, `sandbox`, each with `if: startsWith(github.ref_name, 'spike/<group>') ||
  startsWith(github.ref_name, 'spike/all')`). School-PC kit `native/spikes/windows/schoolpc/run_all.ps1` + README.
  Results land in `native/spikes/results/<github|schoolpc>/<spike>.json`; `native/spikes/DECISIONS.md` carries the
  decided fix for every failure (appendix proofs §3.3).
- **As built (revision 9; `native/spikes/README.md` is the procedure).** The scheduled task is registered with
  `Register-ScheduledTask -User … -Password … -RunLevel Limited` (no `-LogonType Password` form takes a password). The
  standard-user gate is stricter than the summary: a UAC-filtered administrator (Administrators deny-only at Medium
  IL) is refused too, and every GitHub job first runs `spike_common.py gate-self-test` as the runner's administrator,
  which must refuse (review CI-15). Records never carry an account, computer or domain name, an FQDN or a UNC path
  (`<computer>`, `<domain>`, `school-standard-user`; review CI-16); passwords avoid `%`, which `::add-mask::` decodes
  (CI-17); job bounds are platform 90 min and stack 210 min (CI-18); a spike that judged nothing reads `PASS (nothing
  judged …)` (CI-19). S16 passes on MSMF in the FULL `opencv-python` (the capture site; the headless result is recorded
  only); S13a writes a GitHub record too; the S7 lock installs with `--no-deps` and compiles with `--only-binary :all:`
  and C4-01's five exclusions. Not built: S11's occluded window (minimised only), S12 on a second school-PC account
  (recorded, not run), S10's reader as another account. For B14: CPython's Windows `PipeConnection` raises
  `ValueError` on concurrent `send_bytes` from two threads, so ONE writer thread is required (§8.2), and S11 is re-run
  with B14's real client. Revision 11 (B14's verification): MMCSS raises a thread's priority by the task's category,
  and how much the scheduler grants depends on the foreground state — S11 measures the relay with the window
  minimised; the power-throttling opt-out is probably a no-op for the relay (CPython ≥ 3.11 sleeps on a high-resolution
  waitable timer) but harmless, and stays; a later refinement stamps each heartbeat with the engine's send time, so
  the board's silence clock and the arm link's can be told apart. Defender's real-time scan is off on GitHub's image: S10's school-PC run is the only real
  Defender answer. The draft reaches a spike branch through `stage_workflow.py` (§3.4).
- **dependsOn** [] (FX-B6: S13b/S13c, the two spikes that need the `diag` firmware, are B03's scripts and run in B03's
  bench session; nothing else here waits for firmware). **externalGates** the build session pushes
  `spike/platform-<yyyymmdd>-<n>` and `spike/stack-<yyyymmdd>-<n>` (pre-approved, §3.4); the owner runs the school-PC
  kit as a standard user; results reviewed; decided fixes recorded.
- **layers** native-spikes (new), tests.
- **files.may** `native/spikes/**`, `robotis_ai_setup/tests/test_native_spikes_*.py`. **files.mustNot**
  `COMMON_MUSTNOT`, `tools/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_spikes_*.py' -v`;
  `zizmor --min-severity low native/spikes/github/windows-spikes.yml` (run on a copy placed under a temporary
  `.github/workflows/`); `actionlint` on the same copy.
- **acceptance**
  1. `test_native_spikes_workflow.py`: the YAML's `on` is exactly `{push: {branches: ["spike/**"]}}`; top-level
     `permissions` is exactly `{contents: read}`; every `uses:` is pinned to a 40-hex SHA of an action the repository pins exactly once in
     `.github/workflows/*.yml` (revision 9, review CI-R2: the draft's own SHA may be stale; the copy
     `stage_workflow.py` writes carries the repository's pins and passes every check of this item); every checkout has `persist-credentials: false`; no `secrets.` anywhere;
     no `${{` inside any `run:`; `timeout-minutes` set on every job; `actions/upload-artifact` has `retention-days ≤ 3`.
  2. `test_native_spikes_ps1.py`: every `native/**/*.ps1` carries the attribute `*.ps1 text eol=crlf`, starts with the UTF-8 BOM in the
     committed blob and is CRLF in the working tree; the index holds it LF (`git ls-files --eol`; revision 9:
     „CRLF in the index" is impossible under `eol=crlf`, which normalises the index to LF).
  3. `test_native_spikes_records.py`: the record schema validates the example records; a record with
     `user_is_admin: true` is invalid.
  4. External: for every spike of this WP, a GitHub record and (where the spike lists a school-PC part) a school-PC
     record exist, and `DECISIONS.md` names the decided fix for every failed check (no "TBD").
- **failing test** `test_native_spikes_workflow.py::OnlySpikeBranches::test_trigger_is_exactly_spike_branches` —
  input `native/spikes/github/windows-spikes.yml`; fails today: file absent.
- **risk** medium (no product code; CI minutes; credentials hygiene). **lenses** correctness, regression, delivery.

#### B05 — Sandbox spikes S1–S5 and S-J
- **summary.** `native/spikes/windows/sandbox/` (ctypes only, no third-party): `appcontainer.py` (profile create/reuse,
  SID derivation, ACLs via `icacls *SID:(OI)(CI)RX|M`, `CreateProcessW` with
  `PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES` and `HANDLE_LIST`, created suspended, assigned to a job, resumed),
  `pipes.py` (`CreateNamedPipeW` with SDDL `D:P(A;;GA;;;<user>)(A;;GRGW;;;<AC SID>)S:(ML;;NW;;;LW)` — revision 7,
  seam SB2: a protected DACL, as spec C's `DATA_PIPE_SDDL` —
  `FILE_FLAG_FIRST_PIPE_INSTANCE`), `job.py`, child probes `child_s1.py`, `child_s5.py`, the S4 spike-only pipe adapter
  `pipe_socket_adapter.py` (socket-like `recv/sendall/settimeout` over overlapped I/O) used to run a listed subset of
  `physical_ai_tools/physical_ai_server/test/test_code_rpc*.py` and `test_code_program_stop.py` with `AF_UNIX`
  monkeypatched (read-only use of those tests; the subset and its count are recorded), S2/S-J scripts (Temurin 21 JDK
  zip pinned by URL + sha256 from the Adoptium API; `jlink --add-modules java.base,java.compiler,jdk.compiler`;
  SmokeMain from `robotis_ai_setup/docker/code_runner/runner/java`, read-only). Records + `DECISIONS.md` rows.
  **Revision 7 (seam SB2):** these are SPIKE results, not the product's rules. Spec C's C6-02/C6-03 decide the
  product's sandbox and prove what B05 does not (the per-user layout grant, the container pipe namespace, the JVM under
  a job limit, `asyncio`/`socketpair`, LPAC); where a decided fix of appendix proofs §3.3 differs, C's rule wins.
  **Revision 10 (as built, `5db0deb5` on `feat/native-r2-b05`, not merged when this was written):** the must-work
  check `open_run_pipe` is made on TWO names and both results are recorded — a pipe on a global name
  (`\\.\pipe\<name>`, the S4 adapter's) and one created in the container's named-object namespace
  (`GetAppContainerNamedObjectPath`, opened from inside as `\\.\pipe\LOCAL\<name>`, spec C's C6-02); the check
  passes when the container opens the namespace pipe, and the global name's result is information for C6-02, which
  records both on its own Windows leg. Also as built: a process-open attempt is judged only on the control rights
  it was granted; S3's jobs run without a container; S4 runs on numpy 2.4.6.
- **dependsOn** [B04] (harness). **externalGates** `spike/sandbox-<yyyymmdd>-<n>` runs; school-PC run; if any S1–S5
  must-fail check succeeds on both, the owner decides O11 (Q27: "confirm the failure first, then decide").
- **layers** native-spikes, tests. **files.may** `native/spikes/windows/sandbox/**`, `native/spikes/DECISIONS.md`,
  `native/spikes/results/**`, `robotis_ai_setup/tests/test_native_spikes_sandbox.py`. **files.mustNot**
  `COMMON_MUSTNOT`, `tools/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_spikes_sandbox.py' -v`.
- **acceptance**
  1. `test_native_spikes_sandbox.py::EscapeMatrixIsComplete::test_every_s5_attempt_listed`: the S5 attempt table
     equals exactly {`open_broker_process`, `open_engine_process`, `write_outside_run_dir`, `create_global_object`,
     `enumerate_pipes`, `dpapi_unprotect_user_blob`, `shellexecute_runas`, `breakaway_from_job`}, each with a
     `severity` of `escape` or `information`, and `enumerate_pipes` is `information` (listing names grants no access;
     its result is recorded, never escalated to O11, FX-E9); S1's must-fail set
     equals {`connect_loopback_engine_port`, `connect_internet`, `read_user_documents`, `open_engine_process`} and
     must-work {`open_run_pipe`, `import_socket_ctypes_subprocess`, `sys_monitoring_present`}.
  2. External: records for S1–S5, S-J (GitHub + school PC) with every check's expected/observed; failures carry a
     decided fix or the O11 escalation.
- **failing test** the `EscapeMatrixIsComplete` test above (fails today: files absent; guards the matrix against
  silent shrinkage later).
- **risk** medium. **lenses** correctness, regression, delivery.

### Phase 2 — the firmware kernel

#### B06 — Feetech bus simulator (dev/CI only)
- **summary.** `native/devboard/edubotics_devboard/feetech_sim.py`: per-servo model with the register map of
  `feetech_bus.py` (EEPROM vs RAM, factory defaults per model 777/2825 from B9 when available, else the values of
  appendix protocol §9.1 marked ASSUMPTION), `Lock` (0 = EEPROM writes persist), `Max_Torque_Limit` copied to
  `Torque_Limit` at power-on, goal clamp into `Min/Max_Position_Limit` with the RAW value read back at 42 (LeRobot
  #3585 model), a naive wrap-unaware position loop with `Goal_Speed`/`Acceleration` profile (100 steps/s² per LSB),
  Present_Speed/Load (load = configurable gain × `feetech_geometry.limp_gravity_torques` + injected external torque,
  ±1000, sign bit 10), status byte, Return_Delay turnaround, power-on `Torque_Enable 0`, the F3 switch
  (`goal_write_auto_torque`: off|out_of_window|always; default from B7, else `out_of_window`), fault injection (drop or
  corrupt a reply, silent servo, brown-out = RAM reset, overload bit, all-silent bus (SW1), extra devices at 7 and
  11–16, a forced position offset to cross the seam, an EEPROM commit delay while `Lock = 0` — the status reply of an
  EEPROM WRITE delayed by `eeprom_commit_ms`, FX-D1, appendix protocol §9.2). `SimBus` serves byte-level half-duplex
  transactions (PING, READ, WRITE, SYNC_READ in list order, SYNC_WRITE broadcast) with a write log; `FakeSerial` is
  pyserial-shaped (`read/write/reset_input_buffer/in_waiting/timeout`); deterministic injected time.
  `arm_cases.py`: the 12 enumerated arms of B02 and B08 (listed in B02's summary), as data plus a reply builder for
  `FakeSerial` and a loader for `SimBus` (FX-G2, FX-B6). **Revision 6 (MD4):** the position loop carries the two
  planner variants the research could not tell apart — `vc` (the `Acceleration` trapezoid above) and `none` (the
  register does nothing) — with the research's fitted inner loop (`sim/servo.py`) and its heavy-joint variant (appendix
  protocol §9.2); until X1 decides, every planner-dependent scenario runs under both.
- **dependsOn** []. **externalGates** [] (B7/B9 values refine defaults later; X1, X2 and X10 replace the planner
  variants and the inner loop by the measured ones).
- **layers** native-devboard (new), tests. **files.may** `native/devboard/**`,
  `robotis_ai_setup/tests/test_native_feetech_sim*.py`. **files.mustNot** `COMMON_MUSTNOT`, `tools/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_feetech_sim*.py' -v`; full regression.
- **acceptance**
  1. Cross-validation with today's code (read-only use): the driver's extracted `probe_bus` on a factory sim arm
     returns `(False, …'EEPROM-Positionsgrenzen'…)`; after `tools/feetech_provision.provision(bus, 'V1-SIM', signs,
     spec)` on the sim arm jigged at the URDF zero, `probe_bus` returns `(True, '')` and the record's windows equal
     `[(1024,3072),(2048,4095),(2048,4095),(796,3300),(1024,3072),(2048,3072)]` (§12 P11).
  2. The driver's extracted `set_torque(True)` on a sim arm with joint 3 parked at tick 4060 refuses `edge`; with a
     forced wrapped present after energise refuses `wrongway` and the sim's write log ends with `Torque_Enable 0` to
     all six.
  3. Brown-out injection makes `Torque_Enable` read 0 and RAM registers return to defaults.
  4. A `SYNC_READ` with servo 4 silent returns replies 1–3 only (the tail-break behaviour `FeetechBus.sync_read` relies
     on), and the driver's read-fail latch timeline (1.0 s wall clock) reproduces against the sim.
  5. The real `tools/feetech_provision.provision` on a plain-adapter `FeetechBus(timeout_s=0.2)` over the sim
     succeeds with `eeprom_commit_ms = 199` and fails with `eeprom_commit_ms = 200` (revision 9, review AL-11: a
     faithful simulator adds the turnaround and the wire time to the commit, so the boundary lies there), and with a
     20 ms reply budget it fails (the delay is real; FX-D1).
  6. `test_native_feetech_sim.py::ArmCases::test_twelve_named_cases` — exactly 12, each named, each loadable.
- **failing test** `test_native_feetech_sim.py::DriverAgainstSim::test_probe_refuses_unprovisioned_sim_arm` (input: a
  factory-default sim arm; asserts the driver's own refusal text). Fails today: module absent.
- **risk** medium (never shipped; but it is the oracle of the kernel tests). **lenses** correctness, regression.
- **Follow-up (revision 11, B14's acceptance 6):** the arm-link logic tests spend most of their time in this
  simulator's 1 ms physics loop (`_protect`, `_load` and `_gravity_torque` dominate the profile); speeding it up is the
  way to bring their CI total (≈ 153 s, budget 160 s) back under 90 s. Behaviour must stay byte for byte — it is the
  kernel tests' oracle.

#### B07a — Firmware core I-a: servo-bus codec, the register-40 rule, the EEPROM fingerprint (split out, FX-B6)
- **summary.** The pieces B03's boot probe and HELLO_ACK need, so B03 no longer depends on all of B07:
  `native/firmware/core/fbus.{h,c}` (packet build/parse, checksum, LE16, sign-magnitude decode over the full
  −32767…32767 range, `bp_torque_enable_byte_in_span` + `bp_check_safe_torque_enable` returning an error code, applied to
  WRITE and to every per-servo block of SYNC_WRITE before framing; allowlist `{0,1}` in **every** variant — the bench
  damping value 2 is gone with owner R5), `guards.{h,c}`' `fingerprint_check` (the extended register set of appendix
  protocol §6.2 without `Lock`, with `Return_Delay` compiled out until B9 and the per-model Phase byte only once B9
  recorded it, FX-C9; revision 9: register 7 is not even read until B9 sets `RETURN_DELAY_CHECKED` —
  `BP_FP_NOT_READ`, review FW-4 —, a failed model read is reported `model` as the driver does, and the renderer
  refuses the per-model Phase byte until B9 records it) and `describe_status_bits` → code list; `arm_spec.py` → `generated/bp_arm_spec.h` +
  `edubotics_boardproto/arm_spec_gen.py`. Vector families `reg40_span`, `probe`, `status_bits` (appendix protocol §6.3),
  their generator part, the host runner (built twice: default and `-funsigned-char`, FX-B4) and the mutants of these
  families.
- **dependsOn** [B01]. **externalGates** [].
- **layers** native-firmware/core, native-protocol, tests. **files.may** `native/firmware/core/{fbus,guards}.*`
  (fingerprint and status bits only), `native/firmware/core/generated/**`, `native/firmware/host/**`,
  `native/protocol/arm_spec.py`, `native/protocol/render.py`, `native/protocol/vectors/**`,
  `native/protocol/edubotics_boardproto/arm_spec_gen.py`, `robotis_ai_setup/tests/test_native_guard_*.py`,
  `robotis_ai_setup/tests/test_native_arm_spec_*.py`. **files.mustNot** `COMMON_MUSTNOT`, `tools/**`,
  `native/armlink/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_guard_*.py' -v`;
  `… -p 'test_native_arm_spec_*.py' -v`; `python3 native/protocol/render.py --check`; full regression.
- **acceptance**
  1. The families `reg40_span`, `probe`, `status_bits` report 0 mismatches in the sanitised C runner, also with
     `-funsigned-char`.
  2. Mutants 7, 8, 9 of appendix protocol §6.4 fail ≥ 1 vector each.
  3. `test_native_arm_spec_lockstep.py` (the arm-spec half): `SERVO_IDS`, `JOINT_NAMES`, `JOINT_LIMITS_RAD`,
     `HOME_JOINTS_RAD`, `GRIPPER_OPEN_RAD`, `_DEFAULT_SIGNS`, `WRITE_ACCELERATION`, `GOAL_SPEED_CAP_STEPS`,
     `SEED_SPEED_STEPS`, `_DEFAULT_*` guard values, `_GOAL_EDGE_MARGIN_MAX_TICKS`, `POST_ENERGISE_READ_ATTEMPTS`,
     `READ_FAIL_STOP_S`, `BOOT_TORQUE_ON_ATTEMPTS`, `BOOT_TORQUE_ON_RETRY_S`, `PHYSICAL_TORQUE_REFUSALS` equal the
     driver's literals (AST); `ARM_MAX_TORQUE`, `GRIPPER_MAX_TORQUE`, `PROTECTION_CURRENT`, `OVERLOAD_TORQUE`,
     `RETURN_DELAY` equal `tools/feetech_provision.py`; `position_limit_window` equals `feetech_bus.position_limit_window`
     on every limit/sign pair; `LOOP_HZ` is the one deliberate difference (100 vs 50) and is listed in the test;
     `arm_spec.LEADER_MAX_TORQUE` is the literal 0 (owner Q-B2; its lockstep with the tool's own literal lands with B11)
     and the `probe` family includes `Max_Torque_Limit` 0 on every follower id, refused `max_torque` (appendix
     protocol §6.2–§6.3); the passthrough register allowlist of appendix protocol §3.5 equals the set of registers
     `tools/feetech_provision.provision` writes (AST of its `_write_verify_*`/`bus.write` calls, FX-C17).
- **failing test** `test_native_guard_vectors.py::Reg40::test_c_matches_driver_span_rule` (input: the `reg40_span`
  domain; fails today: no `fbus.c`).
- **risk** high (the register-40 rule and the provisioning fingerprint — ask-first, §9). **lenses** correctness,
  delivery, regression.

#### B07 — Firmware core I-b: the ported pure guards, proven by vectors from today's driver
- **summary.** `guards.{h,c}` (`edge_parked`, `wrong_way`, `cmd_clamp`, `seed_effective_goal`, `boot_band_ok`).
  Vector generator `native/protocol/vectors/gen_guard_vectors.py` (loads the driver read-only like
  `test_feetech_bus.py`; domains per appendix protocol §6.3, now over every decoded value −32767…32767 for `edge`,
  `wrong_way` and `band`, FX-C8), host runner (default and `-funsigned-char`), the QEMU runner of `build.sh
  --qemu-vectors` extended to these families (FX-B4), and `test_native_guard_mutants.py` (compiles each listed mutant
  of `guards.c` with a `-D` switch and asserts ≥ 1 vector fails).
- **dependsOn** [B07a]. **externalGates** owner sign-off per ported guard is collected at B09 (vectors here + HIL
  there).
- **layers** native-firmware/core, native-protocol, tests. **files.may** `native/firmware/core/guards.*`,
  `native/firmware/core/generated/**`, `native/firmware/host/**`, `native/firmware/hat_a/build.sh` (the
  `--qemu-vectors` family list only), `native/protocol/vectors/**`, `native/protocol/render.py`,
  `robotis_ai_setup/tests/test_native_guard_*.py`. **files.mustNot** `COMMON_MUSTNOT`, `tools/**`, `native/armlink/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_guard_*.py' -v`;
  `python3 native/protocol/render.py --check`; `native/firmware/hat_a/build.sh --variant prod --qemu-vectors` (local
  Docker); full regression.
- **acceptance**
  1. **B07's own families** — `edge`, `edge_gate`, `wrong_way`, `clamp`, `seed`, `band` (FX-B6: `choke_point`,
     `read_fail`, `write_block` and `stop` are B08's; `convert`, `traj_accept` and `fw_notes` are B13's; `runaway` is
     B15's) — report 0 mismatches in the sanitised C runner, also with `-funsigned-char`, and their QEMU hashes equal
     the driver's (§12 P44 shows the harness on v6.1.1).
  2. Mutants 1–6, 10, 12, 13 of appendix protocol §6.4 each fail ≥ 1 vector.
- **failing test** `test_native_guard_vectors.py::WrongWay::test_c_matches_driver_over_full_error_domain` — input:
  663 525 cases (error ∈ [−36862, 36862] × thresholds {0,1,401,2047,2048,2049,3000,4094,4095}); and
  `test_native_guard_mutants.py::test_ge_instead_of_gt_is_caught`. The probe (§12 P8–P9) showed a 1/16-grid set passes
  this mutant with 0 mismatches and the full-domain set catches it with 8.
- **risk** high (Feetech torque-on guards and edge ceilings — ask-first, §9). **lenses** correctness, delivery, regression.

#### B08 — Firmware core II: kernel, executor, watchdogs; the soft board
- **summary.** `kernel.{h,c}` (state machine of appendix protocol §5 with every cell of the acceptance table of §5.1;
  command handling; the torque choke point as one synchronous sequence inside a bus cycle, with the same-cycle
  register-40 read-back and the one repeat of a torque-off, FX-C7; read-only boot + adopt — register 42 of every torqued
  servo read and clamped into the window as the held goal, FX-C3a — and the `RESTART_HOLD` latch of a boot that
  adopted, FX-C3b; read-fail latch; brown-out detection from the round-robin READ 40 and from the read-back; the BOOT
  key's debounce, stop and `STOP_KEY` latch, R4; the update-only session and `link_stale`, FX-A2/FX-C5; the flash-write
  rule and `flash_epoch`, FX-A3/FX-B5), `executor.{h,c}` (512-waypoint ring, JUMP/FROM_CURRENT/APPEND with APPEND
  relative to the queue base, FX-C10, integer interpolation with `div_round_half_away`, per-cycle command clamp,
  PATH_DECEL stop generator in integer µs with the `v = 0` branch, FX-C4, HOLD_COMMANDED, HOLD_MEASURED),
  `watchdog.{h,c}` (the heartbeat-fed link watchdog in MOVING/STOPPING/TELEOP/SETPOINT, the TELEOP stream watchdog, and
  the **idle torque-off 300 s after the later of the last heartbeat of any session and the last successful
  ENERGISE**, owner R5 as reworded by D1, with the once-a-second retry of a refusing servo, decision Q1; appendix
  protocol §5.5),
  `health.{h,c}`, the state ring (§3.7). Python reference `edubotics_boardproto/reference/{executor,stop,watchdog}.py` +
  generated vectors. Host library `libbpkernel.{so,dylib}` (plain `-O1 -g`) and
  `native/devboard/edubotics_devboard/softboard.py` (ctypes; HAL over `SimBus` or over a real plain adapter via
  pyserial; serves the board protocol on an in-process `FakeSerial` pair or `socket://127.0.0.1:<port>`; injects time,
  flash durations, the IO0 level and resets with a fresh `boot_id`, appendix protocol §9.3). Every soft-board scenario
  can dump a trace (`*.bptrace`: HAL inputs/outputs); the sanitised host runner replays the traces and must produce
  identical outputs. Every scenario below runs on the injected clock — no wall-clock wait (FX-E3).
  **Revision 6 (owner 2026-12-02, MD1/MD2/MD6/MD8):** `generator.{h,c}` — SETPOINT acceptance R0–R4 in the link task
  before a frame replaces the current one, the µs arrival stamp taken there when the CRC checks, and the target
  generator of appendix protocol §5.4 (a row interpolated forward, `q + v_ff·min(age, span)`; a rest frame and a TELEOP
  frame write `q`); `tracker.{h,c}` behind the compiled switch `BP_TRACKER` (TELEOP and SETPOINT together; **off** in
  every shipped build until X1's rule switches it on, owner sign-off): the integer law of §5.4 „Tracker" with
  `div_rha` and `isqrt32`, the per-joint limits rendered from `arm_spec.py` with the render-time `isqrt32_ok`
  assertion, the TRACK/BRAKE selection (grace `G` 10 ms, `H_TELE` 30 ms, the rest-frame latch), BRAKE re-reading its own
  position every cycle, the band-edge constraint with `Ae`, MODE entry initialising the tracker from the held goal.
  Python reference `edubotics_boardproto/reference/{generator,tracker}.py` (from the research's `sim/pipelines2.py`,
  `sim/tracker2.py`); vector families `setpoint_validate`, `generator`, `tracker` (appendix protocol §6.3).
  **Revision 7:** every product of µs and ticks (the generator, R4, PATH_DECEL) is `int64_t`, and `core/` uses only
  `<stdint.h>` fixed-width types — `long` is 4 bytes on the ESP32 and 8 on the host (§12 P50); the generator's goal is
  exactly `div_round_half_away(q·10⁶ + v_ff·min(max(age, 0), span_us), 10⁶)`, and the reference uses that integer
  function, never `round`/`np.round` (which round half to even, as the research's float simulation does); a SETPOINT
  is accepted only in mode TELEOP or SETPOINT (else dropped, `setpoint_refused` with rule 5), and MODE entry discards
  the newest frame and the rest-frame latch, so a frame of an earlier episode is never resumed; CONFIG key 4
  `TRACKER_SCALE_PCT` (the teachers' tighten-only limit, appendix protocol §3.2, §5.4); HELLO_ACK `features`
  (appendix protocol §3.1: bit 0 = `BP_TRACKER`, the report B14's relay and spec C read).
- **dependsOn** [B06, B07a, B07]. **externalGates** [] (switching `BP_TRACKER` on in a shipped build: X1, X4 and the
  owner's sign-off, MD6 — not a gate of this package, which builds and verifies it).
- **layers** native-firmware/core, native-devboard, native-protocol, tests. **files.may** `native/firmware/core/**`,
  `native/firmware/host/**`, `native/devboard/**` (not `arm_cases.py`, B06's), `native/protocol/edubotics_boardproto/reference/**`,
  `native/protocol/vectors/**`, `native/protocol/bp_schema.py` (no layout change of the B01-frozen messages),
  `native/protocol/render.py`, `robotis_ai_setup/tests/test_native_kernel_*.py`,
  `robotis_ai_setup/tests/test_native_executor_*.py`. **files.mustNot** `COMMON_MUSTNOT`, `tools/**`, `native/armlink/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_kernel_*.py' -v`;
  `… -p 'test_native_executor_*.py' -v`; full regression.
- **acceptance** (each a named test in `test_native_kernel_scenarios.py` against `SimBus` unless noted)
  1. `BootIsReadOnly::test_no_write_before_energise`: all-torqued sim arm and all-limp sim arm, 200 cycles after boot
     + PROBE + HELLO: the sim write log is empty; HELLO_ACK `torque_mask` 0x3F (adopted) / 0x00 (limp); the adopted
     arm has `RESTART_HOLD` set and a TRAJ before CLEAR_LATCH is refused `latched` (FX-C3b); the limp arm has no latch.
  2. `Adopt::test_reset_mid_trajectory_holds_and_guards_stay_silent` (FX-C3a): a reset injected while a TRAJ runs
     (one joint's register 42 holding a seed outside its window) → the held goal equals `clamp(reg42, window)` per joint,
     STATE `goal` shows it, MODE SETPOINT after CLEAR_LATCH writes exactly that goal, and B15's continuous guards (once
     present) stay silent for 5 s.
  3. `TorqueChokePoint::test_energise_bytes_equal_driver`: for the 12 arms of `arm_cases.py`, the bus writes of
     ENERGISE equal the driver's `set_torque(True)` writes and the refusal codes map the driver's kinds `edge` → `edge`,
     `wrongway` → `wrongway`, the driver's `read` on the **seed** read → `read` and on the **post-energise** read →
     `read_after_energise` (FX-C12); the same-cycle register-40 read-back follows every `Torque_Enable` write and is the
     only extra bus traffic.
  4. `NoGoalToLimp::test_no_goal_write_to_a_limp_servo`: after TORQUE_OFF(mask 0x04) and any command mix, no SYNC_WRITE
     block for id 3 reaches registers 41–47 (P6) — **except ENERGISE's seed** (`Goal = Present` before `Torque_Enable`,
     the driver's rule and PLAN §2.4's one exception), which the test lists and checks byte for byte (FX-C11).
  5. `LinkLoss::test_stop_within_bound_and_no_motion_after`: executing a 3 s TRAJ, host silent from t=0.5 s → at
     t = 0.5 + 1.0 s the kernel enters PATH_DECEL, reaches HOLD within the stop bound of appendix protocol §5.4, latches
     `link_lost`; 5 s of further silence and of HEARTBEATs produce no new goal (P4).
  6. `ReadFailLatch::test_timeline_matches_driver`: servo 4 silent from t0: latch at t0 + 1.0 s (± one cycle), queue
     cleared, writes silenced; cleared only by the first full read after recovery, `bus_ok` event after STATE; every
     STATE in between carries the missing bit in `missed_mask`.
  7. `test_native_executor_vectors.py`: JUMP equals the driver's `interpolate_trajectory` + `rad_to_command_tick` at
     every 10 ms sample within ≤ 1 tick for 2 000 seeded trajectories with in-band waypoints; PATH_DECEL and the `stop`
     family (every integer speed 0…2840 ticks/s, v = 0 and 1 tick/cycle included, the JUMP step) equal the Python
     reference exactly with no sanitizer report (FX-C4, §12 P38); `Append::test_relative_to_queue_base` — an APPEND
     with `start_at_us ≠ 0` or a time not after the last point is refused `time_order`, and two back-to-back messages of
     > 512 points stream without a gap or a jump (FX-C10).
  8. `TeleopWatchdog::test_latches_after_one_second_without_setpoint`, `Session::test_new_hello_keeps_latches`,
     `Commands::test_duplicate_cmd_id_reacked_not_reapplied` (revision 9, reviews FW-1, FW-R2, FW-R4, FW-5:
     the board remembers 32 ids, a new id never evicts a queued one and takes the oldest answered slot, `busy` takes
     no slot, `cmd_id` 0 is refused, a command queued in an older session is dropped unanswered), `Config::test_loosening_refused`,
     `Session::test_update_only_session_accepts_only_bootstrap_dfu_reboot` (FX-A2).
  9. `TraceReplay::test_sanitised_replay_identical`: every scenario's trace replays in the ASan/UBSan runner with
     identical outputs and no sanitizer report.
  10. The watchdog and mode rules settled for M18 (appendix protocol §2, §5.4, §5.5; §8.10), on the injected clock:
     `LinkWatchdog::test_only_heartbeats_feed_it` — a 3 s TRAJ; from t = 0.5 s the host sends a TRAJ APPEND every 0.2 s
     and no HEARTBEAT → PATH_DECEL and `link_lost` at t = 1.5 s (± 1 cycle), the later APPENDs ACKed `latched`;
     `SetpointMode::test_heartbeats_alone_hold_setpoint_for_15_s` — SETPOINT, 2 s of setpoints at 30 Hz, then 15 s of
     HEARTBEATs only at 20 Hz → no latch, mode SETPOINT throughout, every goal written during the gap equals the last
     setpoint's, and a new setpoint is the written goal in the next cycle; `SetpointMode::test_no_heartbeat_latches_
     even_while_setpoints_arrive` — HEARTBEATs stop at t while setpoints continue for 1.67 s → HOLD_COMMANDED, mode
     HOLD, `setpoint_lost` (`data[0]` = 1) at t + 1.0 s (± 1 cycle), later setpoints refused (`setpoint_refused`,
     rate-limited); `ModeSwitch::test_hold_and_reentry_change_no_goal` — SETPOINT → MODE HOLD → 10 s of heartbeats →
     MODE SETPOINT → a setpoint: no latch at any time, MODE SETPOINT is ACKed ok without CLEAR_LATCH, the goal is
     unchanged across both MODE frames, the new setpoint is the goal in its cycle; `TeleopWatchdog::
     test_heartbeats_do_not_feed_teleop` — TELEOP with heartbeats and no setpoint for 1.0 s → `teleop_lost`
     (`data[0]` = 2).
  11. `LinkStale` (FX-C5): a TRAJ or MODE SETPOINT right after HELLO with no HEARTBEAT of the session yet → `link_stale`;
     the first HEARTBEAT makes it accepted; a HEARTBEAT 1.0 s old → `link_stale` again; a re-HELLO during MOVING does
     not move the link watchdog's clock (the stop still comes 1.0 s after the last HEARTBEAT).
  12. `StopKey` (R4): an IO0 low for 2 cycles does nothing; for 3 cycles → in MOVING PATH_DECEL then HOLD, in TELEOP and
     SETPOINT HOLD at the commanded goal with mode HOLD and no other latch, in LIMP/HOLD the latch only; event
     `stop_key` once per press; `STOP_KEY` refuses TRAJ and MODE T/S with `latched`, allows ENERGISE and TORQUE_OFF;
     CLEAR_LATCH while IO0 still reads low → `stop_key_held`, after release → ok; nothing happens in PASSTHROUGH and
     UPDATE except STATE `flags` bit 5. `test_native_kernel_scenarios.py::LatchEndsMode::test_every_latch_ends_teleop_and_setpoint` (appendix protocol
     §5.5; independent check of revision 4): for each latch this WP's kernel can set in TELEOP or SETPOINT
     (`SERVO_TORQUE_LOST`, `BUS_FAULT`, `STOP_KEY`) the mode is HOLD in the same cycle with that latch's hold, no second
     latch is set, and the next SETPOINT is refused `latched` and changes no goal; B15 (`RUNAWAY`, `TRACKING_STOP`) and
     B16 (`COLLISION`) add their latches to the same test.
  13. `IdleTorqueOff` (R5): HOLD with heartbeats for 1 h (injected clock) → never torques off; heartbeats stop at t →
     no torque change until t + 300 s, then at t + 300 s (± 1 cycle) `SYNC_WRITE(40, 0)` to all six from the prebuilt
     payload, the read-back, belief off, state LIMP, latch `IDLE_TORQUE_OFF`, event `idle_torque_off` with the old mask;
     a HELLO without heartbeats does not restart the 300 s; a board booted with a torqued arm and no host torques off at
     boot + 300 s; the next successful ENERGISE clears the latch; a sim servo that ignores the first torque-off write
     gets exactly one repeat, and if it still reads 1 the event `torque_off_failed` follows. **Revision 9 (owner D1,
     decision Q1, reviews FW-R3, FW-R5, FW-R6; `test_native_kernel_fences.py`):** an ENERGISE without heartbeats
     after a torque-off is torqued off again 300 s after that ENERGISE; an ENERGISE before the first heartbeat of a
     silence that began limp is kept; a servo energised behind the board's back is switched off again with its own
     `idle_torque_off`; a servo that still reads 1 is asked again once per `T_IDLE_RETRY_US` (only it: the write,
     its read-back, the one repeat), with `torque_off_failed` again only when the set of refusing servos changes
     (a set that shrinks but stays non-empty included); a HEARTBEAT or an ENERGISE ends the retries and the next
     silence tries that servo again; a register-40 read-back that went unanswered is unknown, not off — the servo
     stays in the refusing set and the read mask until a read shows 0, so lost replies never make the health round
     fire the whole torque-off again.
  14. `TorqueReadBack` (FX-C7): a sim that drops one SYNC_WRITE(40, 0) → the read-back sees 1, the write is repeated
     once, the ACK is ok; dropping both → ACK `torque_off_failed` with the mask; a servo that reads 0 after ENERGISE's
     enable → `SERVO_TORQUE_LOST` in the same cycle, HOLD for the rest, never a re-write.
  15. `FlashRule` (FX-A3, FX-B5): with `flash_erase_ms = 400` injected, an NVS commit in idle HOLD and a 64-sector DFU
     do not trip the monitor rule, a hung bus task without a flash operation does at 200 ms — the rule is the pure
     `core/monitor.{h,c}` (`monitor_should_restart(bus_progress, flash_epoch, now, mode)`) that B09's link task calls,
     tested here with injected time over the cases of §12 P40; a flash write requested while MOVING/TELEOP/SETPOINT is
     deferred, never executed there.
  16. **The target generator (revision 6, MD1/MD2)**, `test_native_kernel_generator.py` on the injected clock:
     `RowInterpolation` — a SETPOINT row's written goal equals `div_round_half_away(q·10⁶ + v_ff·min(max(age, 0),
     span_us), 10⁶)` (clamped into `W_j`) at every cycle and is frozen after `span`, including every exact half (a
     case `v_ff·age ≡ 500 000 mod 10⁶` per sign); a rest frame and a TELEOP frame write `q`;
     `ArrivalOrder` — an older frame never replaces a newer one, and `age` counts from the link task's µs stamp;
     `ValidateFields` — every vector of the `setpoint_validate` family gets its verdict and rule (R0–R4), a refused frame
     is dropped, counted and raises `setpoint_refused` with the previous frame kept, and the 200 000-frame and 2 000-
     sequence fuzz of appendix protocol §5.4 finds no target or written goal outside `W_j` (over all six joints, the
     claw included — revision 8; appendix protocol §6.3);
     `ModeEntryNoMotion` — MODE TELEOP/SETPOINT entry writes exactly the held goal until the first frame (both builds).
  17. **The tracker (revision 6, MD6/MD8; `BP_TRACKER` builds):** the `tracker` vectors; C ↔ Python bit-equality;
     `TrackerSteps`; `RampNoLag`; `BrakeNoReturn` (from every v ≤ V: swing-back 0); `EdgeNoClamp` (the closed-loop
     fuzz: goal second difference ≤ A_s·h² + 2); the render-time `isqrt32_ok` assertion fails for a limit table beyond
     it; each mutant M-T1 … M-T5 of appendix protocol §6.4 fails ≥ 1 vector.
  18. **Revision 7**, `test_native_kernel_motion_r7.py`: `CoreFixedWidthTypes` (no `long`, `long long`, `short` or
     `unsigned long` token in any `core/*.{c,h}`; `size_t` only as an index); `FrameOutsideMode` (a SETPOINT in HOLD,
     MOVING or LIMP is dropped with `setpoint_refused` rule 5 and is not the newest frame after a later MODE
     SETPOINT, whose first cycle writes the held goal); `ReentryDiscardsFrame` (SETPOINT → MODE HOLD mid-row → MODE
     SETPOINT: the goal stays the held one until a new frame, never the old row's end); `TrackerScale` (in a
     `BP_TRACKER` build CONFIG 4 at 50 halves `V_j` and `A_j` from the next MODE entry on, never in the middle of a
     mode; a value above the current one → `config_loosen`, one outside 20…100 → `out_of_window`, an equal one a
     no-op; the stop limits
     `A_s`, `J_s` and R1's compiled `V_j` are unchanged; in a build without the tracker the key is accepted and
     changes nothing); `HelloFeatures` (HELLO_ACK `features` bit 0 equals the build's `BP_TRACKER`, every other bit 0
     outside an O8 build). The `stop`, `generator`, `setpoint_validate` and `tracker` families' hashes are written by
     the host runner in the form B09's `--qemu-vectors` compares (§12 P50).
- **failing test** `BootIsReadOnly::test_no_write_before_energise` (input above) and
  `SetpointMode::test_heartbeats_alone_hold_setpoint_for_15_s` (fails today: no kernel; under the appendix's first rule
  it would latch at +1.0 s into the gap, §12 P34), and `IdleTorqueOff::test_torque_off_300_s_after_the_last_heartbeat`
  (fails today: no kernel).
- **risk** high. **lenses** correctness, delivery, regression.

#### B09 — The kernel on the HAT; the HIL safety benches (B4, B5, B10, VR12/VR14 through the firmware)
- **summary.** Integrate `core/` into `hat_a/`: link task (core 0) decodes/validates and pushes commands into a
  static lock-free SPSC queue; bus task (core 1) runs the cycle and publishes its snapshots through a lock-free ring (as built: a double buffer would tear, `core/xcore.h`); TX "drop,
  never block"; no allocation, logging or flash access in bus-task translation units; flash writes only from the link
  task in the states appendix protocol §3.6 allows, each bracketed by `flash_epoch`; TWDT 1 s on the bus task and the link task (the latter: owner 2026-12-23, D-20261223-link-task-watchdog) plus the
  bus-cycle monitor in the link task, deciding with B08's pure `core/monitor.c` (bus progress per transaction, relaxed in
  PASSTHROUGH, UPDATE and across every flash operation; FX-B5) → `esp_restart` → adopt, hold, `RESTART_HOLD`; IO0 read
  in the bus task for the BOOT key (R4); the random `boot_id`; variants `prod`, `bench` and `diag`. HIL scripts
  `native/bench/b4_link_loss.py`, `b5_stall_smoothness.py`, `b10_seam.py`, `hil_checklist.py` (appendix proofs §2).
- **dependsOn** [B03, B08]. **externalGates** Phase-1 gate closed (RG-H1, B1, B2, B3, B7, B9 recorded and bars
  approved); owner bench: HIL checklist, B4 (on the `prod` image, reading `DIAG_STATE_RING`, FX-D4), B5, B10 on HAT #1
  with the V1 follower; **owner sign-off per ported guard** (edge refusal, seed, post-energise abort, command clamp +
  ceiling, register-40 rule, read-fail latch, extended EEPROM check, boot plausibility band, limp/fault refusals), of
  the link-loss behaviour (stop and hold, ≈ 1 s), of the BOOT-key stop (R4) and of the idle torque-off with the
  recorded limp fall (R5: RG-H1's long hold + the HIL item). **Revision 6 (MD4): the motion gates G-EXEC-V1** with
  their pass bars (appendix proofs §2.1) — **X1 first**, the precondition of every motion decision after it (MD5's
  `Acceleration` 254, MD6's `BP_TRACKER` switch), with X8 in the same session; then X2, X4, X5, X6, X9 and X10 on
  this package's `bench` image. The rest of the list is recorded where its inputs exist: X3 and X12 with B17 (they need
  a leader and the relay), X11 with B16, X7 on today's product now (MD14), not waiting for this package. The owner's
  sign-off of `Acceleration` 254 (MD5) and of switching the tracker on (MD6) cite these records.
- **layers** native-firmware (HAT), native-bench, tests. **files.may** `native/firmware/**`, `native/bench/b4_*`,
  `b5_*`, `b10_*`, `hil_checklist.py`, `robotis_ai_setup/tests/test_native_hat_a_*.py`. **files.mustNot**
  `COMMON_MUSTNOT`, `tools/**`, `native/armlink/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_hat_a_*.py' -v`;
  `native/firmware/hat_a/build.sh --variant prod --check-repro --map-check --qemu-vectors`; `… --variant bench
  --check-repro --bench-key <throwaway pub>`.
- **acceptance**
  1. `test_native_hat_a_static.py::BusTaskDoesNotAllocate` (FX-C15): the bus-task translation-unit list is **derived
     from the build** (every `core/*.c` from the component's source list, plus the HAL's bus file), never written by
     hand; a `core/*.c` that is not in the derived list fails the test; none of the units contains
     `malloc|calloc|realloc|free(|printf|ESP_LOG|nvs_|esp_flash|spi_flash|esp_partition_write|esp_ota_|vTaskDelay(`.
  2. The same core passes every B08 scenario in the host build (no `#ifdef ESP_PLATFORM` in `core/`).
  3. `test_native_hat_a_static.py::FlashOnlyFromTheLinkTask`: every call of `nvs_`, `esp_ota_`, `esp_partition_write`
     in `hat_a/main/` lies in the link task's units and between `flash_epoch_begin()`/`flash_epoch_end()`.
  4. External (records): HIL checklist all pass (incl. "unlock, idle 5 s, still unlocked" — the monitor does not fire
     in PASSTHROUGH, FX-B5; the BOOT key in each mode; DTR alone asserted by a test program → hold and latch, never
     motion; the idle torque-off after 300 s; an unsigned `diag` image boots and a DFU of an unsigned or foreign-signed
     image is refused, R2); B4 stop latency and distance within the approved bar, read from the `prod` image's state
     ring; B5 joint-error histogram under injected 500 ms stalls within the approved bar; B10 seam cases (VR6/VR14)
     behave as the driver; reset-during-motion holds (servos keep the last goal, `RESTART_HOLD` set, HELLO_ACK
     reports a new `boot_id`).
  5. External (records, revision 6): X1, X2, X4, X5, X6, X8, X9 and X10 of appendix proofs §2.1, each against its
     bar; X1's verdict (`vc`-like or `none`-like within ± 10 ms) and the refit of the simulator's servo model recorded
     before any register or tracker decision; `max_cycle_us` ≤ 3.0 ms per cycle (owner, D-20261223-bench-bars-cycle-and-stream) with the generator and, in a
     `BP_TRACKER` build, the tracker (X9).
  6. **Revision 7:** `build.sh --qemu-vectors` runs, besides B07a/B07's families, every integer family of B08 —
     `stop`, `generator`, `setpoint_validate`, and `tracker` in a `BP_TRACKER` build of the runner — and compares each
     hash with the host runner's; `test_native_hat_a_static.py::QemuCoversEveryIntegerFamily` fails if a family that
     the host runner writes is missing from `build.sh`'s list (B15 adds `runaway`, B16 `collision`, the latter
     compared within 1·10⁻⁴ N·m, not by hash); `PilotGate`'s `qemu_vectors: pass` therefore covers them (§12 P50 ran
     the generator, R4, PATH_DECEL and the tracker C port under the image's QEMU: equal to the host).
- **failing test** `BusTaskDoesNotAllocate` (input: the derived unit list; fails today: absent).
- **risk** high. **lenses** correctness, delivery, regression.

#### B10 — Signed update with rollback (no eFuses); the gated provisioning passthrough for servo swaps
- **summary.** Firmware: `dfu.{h,c}` (DFU_BEGIN/DATA/END/CONFIRM/REBOOT of appendix protocol §3.6: 512-byte chunks and a
  resume `detail` in 512-byte units, FX-A1; accepted only with **torque mask 0**, in LIMP, HOLD, PROVISION_FAULT,
  BUS_SILENT or MIXED_TORQUE — FX-C2, made stricter by revision 4's check: never under a held arm, an idle HOLD
  included; `OTA_WITH_SEQUENTIAL_WRITES`, FX-A3; chunk 0's `bp_image_desc_t` checked for
  magic, board, build number, variant (FX-A5, FX-B2) against the per-variant NVS `max_valid_build` and the NVS record of
  rolled-back builds (`dfu_rejected`, FX-C13); signature verified on `esp_ota_end` by the running app's own key (R2);
  PENDING_VERIFY → self-test → marked valid only on DFU_CONFIRM, FX-C16; UPDATE aborted after 30 s without a DFU frame
  or on a new HELLO, FX-C13; every flash write bracketed by `flash_epoch`), the update-only session of FX-A2,
  `passthrough.{h,c}` (PROV_CHALLENGE/UNLOCK accepted in LIMP **and** PROVISION_FAULT with every answering servo off,
  FX-C2; a true-random, counter-mixed, single-use, expiring nonce, FX-D2; raw r‖s ECDSA P-256 verified with PSA over
  `nonce‖mac‖counter‖"EDUBOTICS-PROVISION-V1"` against `keys/provision_authority_pub.pem`; PASSTHROUGH forwards one
  Feetech packet and returns the replies, with `timeout_ms` ≤ 500, FX-D1, and the register allowlist of the registers
  `provision()` writes, FX-C17; 10 min idle → reboot; PASSTHROUGH_END → reboot). **Scope (owner R1):** the passthrough
  serves a servo swap on an assembled kit; a new follower is provisioned over the HAT's own USB socket before SW1 is
  glued (B11's `KIT-ASSEMBLY.md`), with no firmware involved. Host: `native/armlink/edubotics_armlink/dfu.py` (image
  streaming with progress, per-type ACK deadlines and its own overall timeout `FW_UPDATE_TIMEOUT_S` = 120 s — never the
  2.0 s request timeout, FX-A3; offset resume; an update-only session whenever the firmware's protocol range no longer
  overlaps the app's, FX-A2; DFU_CONFIRM after it has checked the new build number, one STATE and a probe result no
  worse than before, FX-C16), `edubotics_boardproto/passthrough_client.py` (`BoardPassthroughBus` with `FeetechBus`'s
  method set: `ping`, `read`, `read_u16`, `write`, `sync_read` (emulated by per-id READ), `close`; the unlock signature
  comes from an injected `sign_challenge(bytes) -> DER` callable, which the client converts to raw r‖s with
  `sig_der_to_raw`, so the client never sees a key: the provisioning tool passes the host `openssl` one (B11), tests an
  in-memory `cryptography` one). Both host modules run over B13a's transport and board client. **The arm link's update
  surface** is added here too: the IPC ops `fw_update_begin`/`_data`/`_end`/`_confirm` (appendix protocol §3.8) in
  B14's `ipc.py` and `ArmLinkClient.firmware_update(image, sha256, build_number, progress_cb)` in B14's `client.py`
  (streamed, §8.3), both calling `dfu.py`; that is why this WP follows B14 (independent check of revision 4: as rev 3
  drew it, B13 and B14 could also write `dfu.py` and B14's `firmware_update` had nothing to call).
  **The pilot channel and the custody runbook (Q-B1, Q-B3).** `sign_release.sh` gains `--channel pilot`, the only
  way a `prod` image becomes a pilot firmware (the artefact spec C embeds, `B-FIRMWARE-ARTIFACT`): on top of B03's
  custody refusals it exits 3 **(a)** while no `native/bench/signoffs/OWNER-FW-CI-<n>.json` exists that parses with
  the sign-off schema (appendix proofs §1.3) and carries the owner's verbatim answer to "add a `native-firmware` job
  to `ci.yml` before the first pilot firmware?" (any decision satisfies the gate: it is asked, not presumed; D-B18),
  naming the gate in its message; **(b)** unless the image's `BUILD-MANIFEST.json` says variant `prod`, `repro:
  identical`, `map_check: pass`, `qemu_vectors: pass` (FX-B4), `key_kind: release`, and its `key` equals the fingerprint
  of the committed `release_pub.pem`, and the image's sha256 equals the manifest's; **(c)** unless `build_number`
  exceeds every `build_number` already in `native/firmware/releases/` (never downgrade, before any signing). It then
  writes `native/firmware/releases/<build_number>/SIGNED-MANIFEST.json` with exactly the keys of §8.11 (incl.
  `release_tag` `hat-a-fw-b<n>`, `asset_name` `edubotics-hat_a-prod-b<n>.bin`, `signed_size`, `key_sha256`) — the file
  spec C's `firmware.pin`, fetch check and allowlist are derived from — writes the signed binary as
  `native/firmware/hat_a/build/release/<asset_name>` (never committed) and prints the owner's one `gh release create`
  upload command for the public release channel (§8.11). Because host ECDSA signatures are randomised (§12 P43), the
  signed file is **kept** there until the owner confirms the upload (`sign_release.sh --upload-done <n>` deletes it;
  `--print-upload <n>` prints the command again; a second signing of the same build number stays refused by (c)), and
  `SIGNED-MANIFEST.json` names the one file that was uploaded (FX-D3). `native/KEYS.md` gains: signing a release
  (`--channel pilot` step by step: mount the medium, run, unmount), the bench key (made and discarded per bench
  session), provisioning through the board for a servo swap (`tools/feetech_provision.py --transport board
  --authority-key <medium path>`, B11), rotation by a signed update (§10), loss and compromise (§10), and what the keys
  protect: the update path of our own tools and the passthrough gate — never a USB attacker, who can re-flash any ESP32
  without secure boot (owner Q4, accepted).
- **dependsOn** [B09, B14] (FX-B6: the host modules need B13a's transport and board client, which B14 brings; the
  update surface lives in B14's `ipc.py` and `client.py`). **externalGates**
  `OWNER-KEYS` (moved here from B03, owner R2): the owner has generated the release key and the provisioning-authority
  key per `native/KEYS.md` and handed over the two public PEMs (Q-B3 = (a)); bench P7 with `bench` images signed with
  a bench key: 50 random power cuts during OTA never brick, a failing self-test rolls back, a rolled-back build is then
  refused; owner sign-off of the update path. `OWNER-FW-CI` is **not** a gate of this WP (it is asked at B18, before
  the first `--channel pilot` signing); this WP builds the refusal that enforces it. **The first release-signed update
  is not a gate of this WP either** (independent check of revision 4): a release signature exists only through
  `--channel pilot`, which this WP's own refusal holds until `OWNER-FW-CI`, so it is release gate `PILOT-FW-1` (§4,
  appendix proofs §2): the first pilot signing, one `prod` → `prod` update on the HAT with that signed image, its
  `SIGNED-MANIFEST.json` recorded with the unsigned reproducible hash, and the owner's upload.
- **layers** native-firmware, native-armlink (dfu helper), native-protocol (passthrough client), tests.
  **files.may** `native/firmware/**`, `native/KEYS.md`, `native/armlink/edubotics_armlink/dfu.py`,
  `native/armlink/edubotics_armlink/{ipc,client}.py` (the update ops and `firmware_update` only),
  `native/protocol/edubotics_boardproto/passthrough_client.py`, `native/protocol/edubotics_boardproto/fwcheck.py`,
  `native/devboard/**` (not `arm_cases.py`), `native/bench/p7_ota_power_cut.py`,
  `robotis_ai_setup/tests/test_native_dfu*.py`, `robotis_ai_setup/tests/test_native_passthrough*.py`,
  `robotis_ai_setup/tests/test_native_keys.py`, `robotis_ai_setup/tests/test_native_hat_a_signing.py`,
  `robotis_ai_setup/tests/test_native_fwcheck.py`, `robotis_ai_setup/tests/test_native_protocol_frozen.py` (the
  `FrozenAfterP7` part, once P7 is recorded), `native/protocol/FROZEN-DFU.json`.
  **files.mustNot** `COMMON_MUSTNOT`, `tools/**`, any private key anywhere, `native/bench/signoffs/**` (the build
  session writes a sign-off only from an explicit owner message, appendix proofs §1.3; this WP only reads them).
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_dfu*.py' -v`;
  `… -p 'test_native_passthrough*.py' -v`; `… -p 'test_native_keys.py' -v`; `… -p 'test_native_hat_a_signing.py' -v`;
  `… -p 'test_native_fwcheck.py' -v`;
  `build.sh --variant prod --check-repro --map-check --check-key --qemu-vectors`; `sign_release.sh --self-test`.
- **acceptance** (soft board with `flash_erase_ms = 400` injected, the datasheet maximum, FX-A3)
  1. `test_native_dfu.py`: `NeverDowngrade::test_lower_build_number_refused` (DFU_BEGIN with `build_number =
     current − 1` → ACK `downgrade`); `NeverDowngrade::test_dfu_from_provision_fault` (a PROVISION_FAULT board after
     TORQUE_OFF takes a newer image, FX-C2), the same from BUS_SILENT and MIXED_TORQUE; `States::test_refused_while_
     moving_or_teleop` (and in a HOLD with any servo torqued: `dfu_state`); `Transfer::test_offset_acks_and_resume` (drops after 1, 7, 13 and 511 chunks resume at exactly
     `512·k`; a chunk at a wrong offset gets `dfu_offset` with the exact `detail`, FX-A1); `Transfer::test_sha_mismatch_
     refused`; `Valid::test_marked_valid_only_after_confirm` (no DFU_CONFIRM → the next reset rolls back; DFU_CONFIRM
     before the self-test → `dfu_state`, FX-C16); `Rejected::test_rolled_back_build_is_refused_later` (FX-C13);
     `Variant::test_other_variant_refused_outside_bench` and the per-variant counter (a high bench build does not block
     the next prod build, FX-B2); `Abort::test_thirty_seconds_without_a_frame_and_new_hello_abort` (FX-C13);
     `Timing::test_update_completes_with_400_ms_erases` (the whole update through `dfu.py` finishes within
     `FW_UPDATE_TIMEOUT_S`, no ACK is late against its per-type deadline, the monitor never fires, FX-A3);
     `Session::firmware_two_behind_is_updated` (firmware speaking only N−2: `dfu.py` opens an update-only session at the
     firmware's `proto_max` and installs N, FX-A2); `test_native_dfu_client.py::Client::test_firmware_update_is_
     streamed` (through B14's client and IPC: progress callbacks in order, its own 120 s timeout, never
     `REQUEST_TIMEOUT_S`, and DFU_CONFIRM sent by the arm link only after the checks of the summary).
  2. `test_native_passthrough.py`: `Gate::test_refused_without_valid_signature`, `Gate::test_unlock_from_provision_fault`
     (FX-C2), `Gate::test_refused_with_a_torqued_servo` (`not_limp`), `Gate::test_challenge_single_use_and_expiry`
     (FX-D2), `Rules::test_torque_enable_one_refused`, `Rules::test_id_write_refused`, `Rules::test_sync_write_refused`,
     `Rules::test_baud_rate_and_goal_writes_refused` (FX-C17); the soft board, built by the test with an authority public
     key the test generated in memory (never the committed one), runs `tools/feetech_provision.provision(
     BoardPassthroughBus(...), …)` end to end on a **jigged sim arm with one factory-default servo swapped in** (the R1
     use) and on a factory-default jigged arm: the write log is non-empty, every write lies in the allowlist, the arm
     then passes the boot probe, and with `eeprom_commit_ms = 200` no passthrough times out at `timeout_ms` 500 (FX-D1);
     `Nonce::test_no_repeat_over_1000_challenges_and_20_resets` on the soft board (the real RNG is the HIL item).
  3. `test_native_keys.py` (B03's, extended): additionally `passthrough_client.py` and `dfu.py` contain no key
     loading (`load_pem_private_key`, `-sign`, `PRIVATE`), and no file under `native/firmware/releases/` is a binary.
  4. `test_native_hat_a_signing.py::PilotGate` (stubbed `openssl`/`docker` as in B03, the script run on a temporary
     copy of the tree): `test_pilot_refused_without_owner_fw_ci` — no `OWNER-FW-CI-*.json` → exit 3, the message names
     `OWNER-FW-CI`, no stub called; a well-formed sign-off with `decision` `rejected` → the gate passes (asked, not
     presumed); a malformed one → exit 3. `test_pilot_refused_unless_repro_map_and_qemu_passed` — each of `repro:
     not_checked`, `map_check: fail`, `map_check: not_checked`, `qemu_vectors: not_checked`, `qemu_vectors: fail`,
     variant `bench`, `key_kind: scratch` or `bench`, a foreign key fingerprint, an image sha256 differing from the
     manifest → exit 3, no stub called. `test_pilot_refused_on_a_lower_build` — `build_number` ≤ one already released →
     exit 3. `--channel bench` needs none of the three. `test_pilot_writes_the_manifest_C_reads` — on a passing input the
     script writes a manifest with exactly the §8.11 key set, `release_tag`/`asset_name` derived from `build_number`,
     `signed_size` = unsigned + 68, and the signed file under `build/release/<asset_name>`, which stays until
     `--upload-done` (FX-D3); `ReleasesLayout::test_every_committed_manifest` — every
     `native/firmware/releases/*/SIGNED-MANIFEST.json` has exactly that key set, its `build_number` equals its directory
     name, `key_sha256` equals the committed `release_pub.pem`'s, and nothing else lives under `releases/`;
     `test_native_fwcheck.py::Verify` — `edubotics_boardproto/fwcheck.py::verify_signed_image(data, manifest,
     release_pub_pem)` (stdlib + `cryptography`; the one implementation of §8.11's checks, which C7-01's build calls
     instead of writing its own) accepts an image the test signs with an in-memory key in the §8.11 layout and refuses
     each single deviation (one flipped image byte, one flipped signature byte, version word ≠ 0, a foreign key,
     `signed_size`/`signed_sha256`/`unsigned_sha256`/`key_sha256`/`board`/`variant`/`channel`/`protocol` mismatches, an
     image whose `bp_image_desc_t` build number differs from the manifest's);
     `sign_release.sh --self-test` additionally runs it on espsecure's real output (the replay of §12 P36/P43).
  5. External: P7 record (bench key); after P7, `FROZEN-DFU.json` written and `FrozenAfterP7` active (FX-A4). (The
     first owner-signed `prod` image and its `SIGNED-MANIFEST.json` are release gate `PILOT-FW-1`, after B18.)
- **failing test** `NeverDowngrade::test_lower_build_number_refused` (fails today: no DFU),
  `Gate::test_unlock_from_provision_fault` (fails under rev 3's LIMP-only rule), and
  `test_native_hat_a_signing.py::PilotGate::test_pilot_refused_without_owner_fw_ci` (input: a manifest that passes every
  other check, no sign-off file; asserts exit 3, the message names `OWNER-FW-CI`, the stub-call log is empty; fails
  today: no `--channel pilot`).
- **risk** high (update path, provisioning, secrets). **lenses** correctness, delivery, regression.

#### B11 — Provisioning tool: the board transport and the leader role
- **summary.** **How a kit is set up (owner R1).** A new follower is provisioned with today's adapter transport over
  the HAT's own servo USB-C socket, with SW1 still in the set-up ("USB → bus") position; then the firmware is flashed
  through the ESP32 socket by esptool — the current pilot release asset once one exists (`PILOT-FW-1`, after B18),
  before that the `prod` build of the current tree whose `BUILD-MANIFEST.json` says `repro: identical` and `map_check:
  pass` (B03's build; it carries the release public key of `OWNER-KEYS`, so every later update it takes is verified
  against the release key; the kit record names its build number, and every pilot must exceed it, or that kit refuses
  the pilot `downgrade`) — then SW1 is switched to the ESP32 position and glued, and the arm link's discovery must
  then report the board with a healthy probe. That procedure is `native/bench/KIT-ASSEMBLY.md` (English, run by EduBotics
  per kit; **no private key is needed, but the owner's two PUBLIC keys must be committed first** (corrected 2026-12-25,
  gate `OWNER-KEYS`): without them the `prod` build carries a scratch key whose private half nobody has, and such a kit
  takes no update and opens for no servo swap until it is flashed again over USB. The page and the kit check refuse an
  image whose `BUILD-MANIFEST.json` says another `key_kind` than `release`; the owner's own bench V1 may run a scratch-key
  image). `--transport board` is only for a **servo swap on an assembled kit**.
  Extend `tools/feetech_provision.py` without changing the follower/adapter byte stream:
  `--transport adapter|board` (board = `BoardPassthroughBus`; `--authority-key PATH` per Q-B3 / D-B19: the path must
  resolve, symlinks followed, outside the git work tree, the run is refused when `CI` or `GITHUB_ACTIONS` is set, and
  the path is used only as the argument of the host `openssl dgst -sha256 -sign` that signs the board's challenge
  (`sign_challenge` for `BoardPassthroughBus`; openssl prompts for the passphrase on the terminal) — never logged,
  copied or passed to a container; the DER it returns is converted to the raw r‖s that PROV_UNLOCK carries);
  `--role follower|leader`. **The leader role (Q-B2 = (a), structurally limp):**
  `servo_ids` 11–16, the leader spec of `native/protocol/arm_spec.py` (= the follower's windows and jig, deliberately:
  the O4 leader is zeroed on the follower's jig pose, owner 2026-12-12, §17), and
  **the same provisioning sequence as the follower with exactly one value changed**: `Max_Torque_Limit` (register 16)
  = `LEADER_MAX_TORQUE = 0` on all six servos, the claw included, where the follower writes `ARM_MAX_TORQUE` 800 /
  `GRIPPER_MAX_TORQUE` 150. `LEADER_MAX_TORQUE` is a module literal next to those two, under the same rule ("a safety
  floor must not be a casual command-line argument", the tool's own comment): no option sets it. Everything else as
  the follower: `Return_Delay 0`, `Response_Status_Level 1`, `Operating_Mode 0`, Phase bit 4 clear,
  `Angular_Resolution 1`, jig `Homing_Offset`, the designed windows, `Protection_Current` 310, `Overload_Torque` 80,
  `Lock 1`; `Torque_Enable` is only ever written 0, and RAM `Torque_Limit` (register 48) is never written (the servo
  copies register 16 into it at power-on, `feetech_bus.py`'s "R2-verify" comment, ASSUMPTION until LEADER-LIMP). The
  leader run ends with the German line „[OK] Leader-Arm provisioniert. Bitte das Netzteil des Leader-Arms einmal
  aus- und wieder einschalten, damit die Drehmomentgrenze 0 auch im Arbeitsspeicher gilt.“ (2026-12-12: the leader
  has its own 6 V supply, so the line names no voltage) (until that power cycle
  register 48 still holds the factory value, and the arm link's leader fingerprint refuses with `torque_limit_ram`,
  appendix protocol §6.5 — the power cycle is enforced, not just asked for). `--role leader` is refused with
  `--transport board` (a leader is provisioned on its own plain adapter) and when ids 1–6 answer (a follower), before
  any write. Subcommand `assign-id --from N --to M` (pings 1–20; exactly one servo must answer at N, else refuse;
  writes ID with Lock 0 → re-reads at M → Lock 1); a final read-back pass after `Lock = 1` of every provisioned
  register (register 16 included), stored in a new top-level `safety_readback` key, and a new top-level `role` key
  (both outside `record_checksum`, like `profile_id`; the per-servo `max_torque` already is inside it, so a leader's
  record checksum differs from a follower's of the same arm, §12 P28); fix the comment at `PROTECTION_CURRENT`
  (registers 34/35 untouched; 36 `Overload_Torque` IS written 80) and docstring step 7 (§11 C2–C3).
  `native/bench/leader_limp_check.py` (bench only, B02's `BenchBus`): the LEADER-LIMP bench of appendix proofs §2.
  **The O4 leader (owner, 2026-12-12; `LEADER-DESIGN-O4.md` revision 3, §9; §17).** The leader's servos are ST3215-C001
  on all six joints (owner: „note down for the leader only C001 servos"): 7.4 V class, operating 6–7.4 V (CONFIRMED,
  Feetech's C001 page), gear ratio 1:345 and Model_Number 777 PLAUSIBLE (not on that page; the sample ping confirms the
  model number), used only as position sensors, on their own Bus Servo Adapter (A) with their own 6 V supply; the role's sequence above is unchanged (it already makes the servo a sensor:
  `Max_Torque_Limit` 0, `Torque_Enable` only ever 0). Added to the leader role: **the supply-voltage refusal** — before
  any write the tool READs `Present_Voltage` (register 62, × 0.1 V) of every leader servo and refuses unless each lies
  in `LEADER_VOLTAGE_RANGE_DV` (50, 84), a literal in `native/protocol/arm_spec.py`, with a German sentence naming the
  follower's 12 V supply as the likely cause (a READ, so the byte stream of the follower role is untouched);
  **the voltage class**, only if the sample bench (`LEADER-SAMPLES`, appendix proofs §2: a C001 beside a follower 12 V
  part) shows a different factory `Max/Min_Voltage_Limit` (registers 14/15): a C001 is refused in the follower role
  (`--arm v1`) and a 12 V part in the leader role, before any write (that READ then joins acceptance 1's allowed READs).
  It matters more with C001, which shares the follower's housing and, PLAUSIBLY, its model number 777 and 1:345 gearing;
  if the registers are equal, the bus cannot tell them apart, only the leader's one dot colour, the id label and
  separate spares do, and the owner is told. `LEADER_ACCEPTED_MODELS` = {777} (C001's, PLAUSIBLE until the sample
  ping; no second V1 as leader is planned, so an STS3250 on the leader is refused); the record gains a top-level `leader_design` key (e.g.
  `"a"`) and each servo's model and firmware, outside `record_checksum` like `role`; `assign-id` gives each new servo
  its id 11–16 BEFORE assembly. New tests: `LeaderRole::test_leader_refused_on_a_12_volt_bus_before_any_write` (sim
  servos reading 12.0 V: refused, empty write log). There is no stand-in leader (owner: no second V1 for now): B11's
  bench session provisions the built O4 leader.
- **dependsOn** [B02, B06, B10]. **externalGates** `OWNER-KEYS` (its public halves for every kit, the private
  provisioning-authority key for `--transport board` only); one kit set up per
  `KIT-ASSEMBLY.md` (record: the probe after gluing is `ok`); the owner provisions the
  built O4 leader (`LEADER-DESIGN-O4.md`; no stand-in second V1, owner 2026-12-12) on its own plain adapter with its
  6 V supply at the bench and power-cycles it; the LEADER-LIMP record
  (registers 16 and 48 read 0 on all six after the power cycle; each joint moves freely by hand with `Torque_Enable 1`)
  and its sign-off. (Q-B2 itself is answered: (a), owner, 2026-11-25.)
- **layers** tools (provisioning), native-protocol, native-bench, tests. **files.may** `tools/feetech_provision.py`,
  `native/protocol/arm_spec.py`, `native/protocol/render.py`, generated files, `native/bench/leader_limp_check.py`,
  `native/bench/README.md` (its LEADER-LIMP section), `native/bench/KIT-ASSEMBLY.md`,
  `robotis_ai_setup/tests/test_native_provision_*.py`.
  **files.mustNot** `COMMON_MUSTNOT` (minus `tools/feetech_provision.py`), `robotis_ai_setup/tests/test_feetech_bus.py`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_feetech_*.py'` (must stay
  `Ran 324+ … OK` with today's provision tests unchanged); `… -p 'test_native_provision_*.py' -v`; full regression.
- **acceptance**
  1. Today's `TestProvisionEndToEnd` and `TestProvisionTool` pass unchanged; the follower/adapter write log of a sim
     provision equals the pre-change tool's write log plus only READs after re-lock.
  2. `test_native_provision_leader.py::LeaderRole::test_leader_is_provisioned_limp_with_ids_11_to_16`: on a
     `feetech_sim` arm with ids 11–16 at the simulator's factory defaults (`Max_Torque_Limit` 1000, appendix protocol
     §9.1 — never a fake whose register 16 starts at 0: today's `_ProvFakeBus` does, so a read-back alone would pass
     with no write, §12 P28), the write log holds exactly one WRITE `(16, 00 00)` per servo; every servo reads 0 at
     register 16 in `safety_readback` after `Lock = 1`, and Return_Delay 0, Response_Status_Level 1, Lock 1, mode 0,
     Phase bit 4 clear; the record says `role: "leader"` and `max_torque` 0 for all six; the write log holds no
     `Torque_Enable` value other than 0 and no write to register 48; a second run on the same arm writes nothing to
     register 16 (read-compare-skip, §12 P28).
  3. `LeaderRole::test_leader_stream_differs_from_the_follower_only_in_ids_and_register_16`: the same jigged sim arm
     provisioned as follower (ids 1–6) and as leader (ids 11–16) gives write logs that are equal after mapping id
     k ↔ k + 10, except the data of the register-16 writes (`00 00` vs `20 03` / `96 00`).
  4. `LeaderRole::test_max_torque_is_a_literal_not_an_option`: AST — `LEADER_MAX_TORQUE` is a module-level integer
     literal 0 in `tools/feetech_provision.py` and equals `native/protocol/arm_spec.py::LEADER_MAX_TORQUE`; no argparse
     option names `torque`.
  5. `RoleRefusals`: `--role leader --transport board` refused; `--role leader` on an adapter where ids 1–6 answer
     refused; both before any WRITE (empty write log).
  6. `AuthorityKey`: with `CI=true`, or a key path inside the work tree (also via a symlink), `--transport board` exits
     before any bus I/O; the key path appears in no output and in exactly one subprocess argv, the host `openssl dgst
     -sha256 -sign` (subprocess stubbed); the challenge DER it returns is what `PROV_UNLOCK` carries.
  7. `AssignId::test_refuses_with_zero_or_two_responders`; `BoardTransport::test_provision_via_softboard_passthrough`
     (a jigged sim arm with one factory servo swapped in, the simulator's EEPROM commit delay at 200 ms, the soft
     board's passthrough at `timeout_ms` 500: the swap provisions, the write log equals the adapter transport's for the
     same arm, FX-D1); `KitAssembly::test_runbook_names_every_step` (the runbook names SW1's two positions, the
     provisioning command, the esptool flash — of the current pilot release asset, the owner-signed `prod` binary of
     §8.11, once `PILOT-FW-1` has passed (a kit set up then runs exactly the released bytes), and until then of the
     reproducible `prod` build named by its `BUILD-MANIFEST.json` —, the gluing and the final discovery check).
  8. Delivery note (corrected 2026-12-25): a merge of this WP to `main` builds no image. `docker-publish.yml` had `tools/**`
     among its `paths` when this was written (§12 P18); since spec C's C4-00 it has no `push` trigger at all.
- **failing test** `LeaderRole::test_leader_is_provisioned_limp_with_ids_11_to_16` (input: 6 `feetech_sim` servos with
  ids 11–16, jigged, factory `Max_Torque_Limit` 1000; asserts the six `(16, 00 00)` writes, the read-back 0 and no
  `Torque_Enable` value but 0; fails today: no `--role`).
- **risk** high (provisioning safety EEPROM and the authority key; ask-first). **lenses** correctness, delivery, regression.

#### B12 — Bluetooth: transport and security design; radio-on loop jitter (bench variant only)
**Deferred (owner Q7, 2026-12-15):** built only if a radio requirement appears; `prod` stays radio-free, and B18 no
longer waits for it.
- **summary.** The design of appendix protocol §10 becomes `native/firmware/BLE-DESIGN.md`; the `bench` variant gains
  NimBLE (BLE 4.2): advertising (identify/status) and one GATT byte pipe carrying the same COBS frames, **no** security
  layer implementation and **no** control over BLE (STATE notify only, commands refused); `native/bench/b11_radio_jitter.py`
  (bus-cycle start-jitter histogram for 1 h with a phone connected and subscribed, plus an advertising-only run).
  `prod` stays radio-free (`--map-check`).
- **dependsOn** [B09]. **externalGates** owner bench B11; compliance consultant before any radio is enabled in a
  shipped build (owner Q7 — not this round).
- **layers** native-firmware (bench variant), native-bench, tests. **files.may** `native/firmware/**`,
  `native/bench/b11_*`, `robotis_ai_setup/tests/test_native_hat_a_*.py`. **files.mustNot** `COMMON_MUSTNOT`, `tools/**`, `native/armlink/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_hat_a_*.py' -v`;
  `build.sh --variant prod --map-check`; `build.sh --variant bench --check-repro --bench-key <throwaway pub>`.
- **acceptance** `test_native_hat_a_config.py::ProdHasNoRadio::test_prod_config_has_bt_disabled` (`CONFIG_BT_ENABLED`
  unset in `prod`, set only in `sdkconfig.defaults.bench`); `--map-check` on `prod` reports 0 radio sections; the bench
  firmware refuses every command arriving over BLE (`not_in_variant`); B11 record with p99 cycle-start jitter and
  missed cycles (proposed bar P2: p99 ≤ 0.5 ms, 0 missed in 1 h).
- **failing test** `ProdHasNoRadio::test_prod_config_has_bt_disabled` (fails today: files absent).
- **risk** medium (bench-only radio; `prod` fenced). **lenses** correctness, regression.

### Phase 3 — leader, teleop, new guards

#### B13a — Arm link I-a: serial transport and the board client (split out, FX-B6)
- **summary.** What B10's host `dfu.py` and `passthrough_client.py` need, so B10 no longer waits for all of B13:
  `native/armlink/edubotics_armlink/transport.py` (pyserial: `Serial()` → `dtr=False`, `rts=False` → `port=` →
  `open()`; exclusive; per-step baud (2 000 000 for the board, 1 000 000 for a Feetech bus); the one EN pulse of
  appendix protocol §4.2; reader thread; `socket://` URLs for dev; no pyserial import at module top) and
  `board_client.py`: HELLO with a fresh random nonce, version choice N/N−1, the update-only session (`host_kind 4`,
  FX-A2), the `schema_hash` check (`schema_mismatch`, FX-A8), `cmd_id` allocation, the **per-type ACK deadlines and
  re-send budgets** of `bp_schema.py` (FX-A3), a command whose ACK never came reported `busy` and never re-sent after a
  re-HELLO (FX-C14), STATE/HEALTH/EVENT decode with `arrival_mono_ns` = the transport's `time.monotonic_ns()` stamp of the read that
  completed the frame, taken right after that read returns and before anything is decoded (revision 9, review
  CI-21: the earliest point; frames of one read share its stamp, which `ClockMap`'s running minimum absorbs),
  `boot_id` tracking (a new `boot_id` → the `boot` event is delivered before the first sample of the new epoch,
  FX-A6), the **re-application of the client's CONFIG** after every new board session before anything else is
  forwarded (FX-E8, main spec §8.3), and board LOG text sanitised (every byte outside 0x20–0x7E → `?`, FX-G3 as widened in revision 9: 0x85 splits
  lines and 0x9B starts an escape sequence too). Everything
  runs against an injectable clock (FX-E3).
- **As built (revision 9; `board_client.py`'s module docstring is the normative text, §8.12 the seam).**
  `arrival_mono_ns` is the transport's stamp right after the read that completed the frame returns (review CI-21).
  After an accepted arm-link HELLO_ACK the client waits for ARM_SPEC (owner D6): a RECEIVED one with another hash ends
  the connect with `schema_mismatch` (in a running session too); a MISSING one (a STATE or HEALTH first, or none within
  `HELLO_REPLY_S` = 150 ms) PROBEs and HELLOs again, and `ARM_SPEC_MISSES` = 3 misses in a row per connect end it with
  `arm_spec_missing` (74, a sentence of its own, never the support sentence; reviews AL-R2/FW-R1, decision O5); events
  stay held meanwhile, and nothing is forwarded or sent before the match. No version in common → no HELLO; every
  re-HELLO PROBEs first. A session with no frame for `SILENCE_S` = `T_LINK` + 0.5 s (1.5 s) counts as lost unless a
  flash-class command is pending (review AL-2: above the board's own 1.0 s watchdog, so a host read stall the board
  survives never ends the session; DFU over an arm-link session relies on that exemption, and the provisioning
  passthrough uses `host_kind` 2, where the 100 Hz loop stops while unlocked). Requests during a reconnect or during the
  CONFIG re-application are refused `busy`, never queued. TRAJ and MODE TELEOP/SETPOINT wait for the session's first
  HEARTBEAT (`MOTION_HOLD_S` = 1 s, then `link_stale`; `busy` when another command is submitted behind them, review N5).
  Commands go out within `CMD_WINDOW` = 8 ids of the oldest unanswered one (review FW-1); STOP, TORQUE_OFF and MODE HOLD
  take the priority lane, older commands are fenced against a re-send behind them, and TRAJs are arbitrated by the
  motion epoch (§8.12). A `boot` is delivered for every `boot_id` the client has not seen, the first session's
  included (review AL-12; one made from HELLO_ACK carries `board_us` 0). Callbacks run on the feeding thread only
  (review AL-4); one writer per port (an AST fence). The 900 ms DFU_DATA case proves the client's 1 s class only (the
  soft board answers `not_in_variant` until B10). Unmeasured until S13: pyserial's real `PortBusy` texts and
  `exclusive=True` on Windows (POSIX-only by its documentation; a Windows open is exclusive anyway).
- **dependsOn** [B08] (the soft board). **externalGates** S13 results (driver binding, open behaviour) before Windows
  use.
- **layers** native-armlink (new), native-protocol, tests. **files.may** `native/armlink/edubotics_armlink/
  {__init__,transport,board_client,clock}.py`, `native/protocol/bp_schema.py`, `native/protocol/render.py`, generated
  files, `native/devboard/**` (not `arm_cases.py`), `robotis_ai_setup/tests/test_native_armlink_board_*.py`.
  **files.mustNot** `COMMON_MUSTNOT`, `tools/**`, `native/tests/**`, `native/firmware/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_armlink_board_*.py'
  -v`; full regression.
- **acceptance** (against the soft board, injected clock)
  1. `test_native_armlink_board_versions.py`: app N with firmware N−1 negotiates N−1; firmware N+1 (min N+1) →
     `app_too_old`; firmware N−2 → `firmware_too_old`, and an update-only session to it is still accepted (FX-A2); a
     HELLO_ACK whose `schema_hash` differs → `schema_mismatch`, no session (FX-A8).
  2. `test_native_armlink_board_acks.py`: a DFU_DATA ACKed after 900 ms is on time (1 s class); a CONFIG the soft board
     answers 150 ms late is re-sent once at 100 ms and accepted on that late ACK (an ACK matches its `cmd_id`, whichever
     send it answers; the duplicate is re-ACKed, never re-applied); a CONFIG the soft board never answers is sent four
     times, at 0, 100, 300 and 700 ms, and reported `busy` after 1 s (since 2026-12-27; `test_native_armlink_patience.py`); after a forced re-HELLO the unacknowledged TRAJ is reported `busy` and the
     soft board's log shows it was never sent again (FX-A3, FX-C14).
  3. `test_native_armlink_board_session.py`: a soft-board reset with a fresh `boot_id` → the client delivers `boot`
     before the first sample of the new epoch; CONFIG `collision_scope_add('setpoint')` set once before the reset is in
     force again after it before the first new sample (FX-A6, FX-E8); a board LOG with `\x1b[2J` and `\n` reaches the
     log file as one line with `?` (FX-G3).
- **failing test** `test_native_armlink_board_versions.py::UpdateOnly::test_firmware_two_behind_accepts_update_session`
  (fails today: no client).
- **risk** high (the board session is every later WP's contract). **lenses** correctness, delivery, regression.

#### B13 — Arm link I-b: port discovery, the read-only leader bus, the rail, codes → German
- **summary.** `native/armlink/edubotics_armlink/` on B13a's transport and board client:
  `discovery.py` (candidates = USB serial ports whose VID:PID ∈ `ARMLINK_USB_IDS` (initially `1A86:55D3`, B9/S13 may
  add); per port, appendix protocol §4.2 — revision 9, owner D3: Feetech PING of ids 11–16 and 1–6 at 1 Mbaud FIRST (a
  port that answers is a Feetech bus and is never PROBEd or pulsed), else PROBE at 2 Mbaud over ≥ 1 s with three
  attempts and one EN pulse; verdicts incl. `port_silent` for a CH343 port that answers neither — the HAT's other socket,
  FX-E6; **no leader is not an error** — follower `ok`, leader `absent`, and a re-scan for a leader every 2.0 s on ports
  the arm link does not own, owner R6), `edubotics_boardproto/convert.py` (rad↔tick with the arm spec's signs; the
  radian clamp to `JOINT_LIMITS_RAD` with subdivision at limit crossings; chunking into ≤ 60-point TRAJ frames with
  APPEND relative to the queue base, FX-C10), `leader_bus.py` (read-only: `ping`, `read`, `read_u16`, `sync_read`; one
  send function that refuses at run time every instruction byte but 0x01/0x02/0x82, FX-E5), `leader.py` (leader
  fingerprint per appendix protocol §6.5, incl. `leader_out_of_range`, FX-E10; sampling), `mapping.py` (interim
  identity map leader tick → follower radians; O4 table slot), `edubotics_boardproto/texts_de.py` (sentences per
  appendix protocol §4.3, the `displayed` flag of §4.1, FX-G5/FX-E7), and `rail.py` — the rail-message acceptance of
  §8.6: the driver's `_trajectory_cb` rules in the driver's order (`torque_off` → `bus_fault` → `unknown_joints` →
  `non_finite` → `empty_trajectory`, FX-C12), name matching, fill from the measured pose at receipt, HOME + claw 0.90
  before the first reading, a port of `interpolate_trajectory` (AST-lockstep with the driver) used to resample
  non-strictly-increasing or negative-time messages at 10 ms; strictly increasing ones go straight to JUMP (+ APPEND
  frames streamed against `queue_free`; every not-yet-sent APPEND of the previous message dropped when a new message
  arrives, FX-C10); a message whose IPC payload would exceed `IPC_MAX_PAYLOAD` is refused `traj_too_large` by the
  client before it is sent (FX-A7). **Revision 6 (MD1/MD2):** `convert.py` also turns a setpoint's slope (rad/s, per
  joint, with the arm spec's signs) into `v_ff` ticks/s and `span_s` into `span_us`; a setpoint without a slope is a
  rest frame (`v_ff` 0, `span_us` 0). **Revision 7 (driver parity, §11 C31–C32):** an engine setpoint is clamped
  exactly like every sample of today's driver (`_write_targets`: the radian clamp to `JOINT_LIMITS_RAD`, then
  `rad_to_command_tick`), which puts `q` inside `W_j`, so the board's R0 refuses only a corrupt frame and a policy
  action beyond a joint's limit moves the arm to the limit as today instead of being dropped; the slope is taken
  between the clamped row and its clamped successor (`q + v_ff·span`, clamped the same way). A slope the board would
  refuse — a non-finite value, `|v_ff| > V_j` (R1), a span outside 5–100 ms (R2, e.g. a model recorded below 10 fps:
  the recorder allows 1–60 fps), or a clamped row so near its band edge that `q + v_ff·(span + G)` leaves `W_j` (R4)
  — is **never dropped**: the row goes out as a rest frame at the clamped `q` (`v_ff` 0, `span_us` 0), counted
  `sp_slope_dropped` in `client.stats()` and `Health`. That is exactly the one-row-per-tick behaviour of spec C as
  written, so the row's position always arrives; only its interpolation is lost (MD1's 1-point rule applied to that
  row). The teleop relay applies the same check to its own `v_ff`. A `q` that is not six finite numbers sends
  nothing (counted `sp_invalid`; spec C ends the run before that, C4-09).
- **As built (revision 9; the module docstrings of `rail.py` and `discovery.py` are the normative text).**
  Discovery pings first (owner D3, appendix protocol §4.2); the leader link is `(device, bus)` with the read-only
  `LeaderBus` alone (owner D2). The rail: a message whose times strictly increase from t₀ ≥ 0 with no two points closer
  than one board cycle goes as its own waypoints (subdivided at radian-limit crossings); any other — t₀ < 0, an equal
  or decreasing pair, or points closer than 10 ms (the builder's rule; no producer is that close) — is the ported
  `interpolate_trajectory` sampled every 10 ms in one heap-based pass (review AL-3: 6 000 points in 0.01 s);
  `time_range` is judged on the largest point time; `traj_too_large` is decided in `rail.submit` (`client.py` is
  B14's). Streaming: the first frame a JUMP, APPENDs only after its `ok`, ONE APPEND in flight (review AL-1: a lost
  APPEND behind a later one made the board drive a straight line across the gap), against `queue_free`. A refused or
  `busy` frame ABORTS the message (`on_abort(cause)`, event `traj_aborted` 126, and one STOP HOLD_COMMANDED while the
  board is MOVING or STOPPING, re-sent while answered `busy`); a newer motion command from anyone ends it `superseded`
  (§8.12); a reconnect with a frame in flight aborts it (decision 20). Parity with the driver stays ≤ 1 tick (owner D4:
  integer waypoints on the wire; ≈ 30 000 fuzzed messages, 0 code mismatches, worst 1 tick; ≈ 1 300 end to end, worst
  1 tick). Choices the code fixed where this file was silent: the verdict order without a board is
  `unconverted_follower` → `port_busy` → `port_silent` → `no_board`; of several leaders the first wins; numbers in the
  sentences take German decimal commas; the ported `unknown_joints` sentence carries neither an umlaut nor a lint word
  and so does not classify as German (declared in the test).
- **dependsOn** [B13a]. **externalGates** S13 results (driver binding, open behaviour) before Windows use; **spec C
  delivers `native/tests/fixtures/rail_messages_v1.json`** (real rail messages: activation/home glides, manual home
  glide, `trajectory_builder` workflow chunks, chunked replays, single-point inference and holds; schema in §8.6) —
  acceptance 1 is not met until it is present and passing.
- **layers** native-armlink, native-protocol, tests. **files.may** `native/armlink/**` (except `teleop.py`,
  `ipc.py`, `client.py`, `__main__.py`, `dfu.py` (B10's) and B13a's four files), `native/protocol/edubotics_boardproto/{convert.py,texts_de.py}`,
  `native/protocol/bp_schema.py`, `native/protocol/render.py`, generated files, `native/devboard/**`,
  `robotis_ai_setup/tests/test_native_armlink_*.py`, `robotis_ai_setup/tests/test_native_texts_de.py`.
  **inputs (read-only)** `native/tests/fixtures/rail_messages_v1.json` (spec C's), the files named in
  `native/protocol/reference_paths.py`.
  **files.mustNot** `COMMON_MUSTNOT`, `tools/**`, `native/tests/**` (spec C owns it; B never edits the fixture).
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_armlink_*.py' -v`;
  `… -p 'test_native_texts_de.py' -v`; full regression.
- **acceptance**
  1. `test_native_armlink_traj.py::DriverParity`: for every message of spec C's fixture **and** B's 13 synthetic cases
     (§12 P25: first point > 0, single point at 1.5/fps, t₀ = 0, t₀ < 0, equal times, decreasing times, NaN position,
     NaN time, empty, unknown names only, OMX names, positions shorter than names, a reordered subset) plus a replay
     whose joint 2 exceeds 3.1416 rad by 0.2 rad mid-chunk and whose joint 4 crosses −1.9198: (a) the arm link drops
     exactly the messages the driver's AST-extracted `_trajectory_cb` drops, with the matching code, and leaves the
     running trajectory untouched; (b) for every accepted one, at every board cycle offset τ = k·10 ms up to
     max(tᵢ) + 1 s, the soft board's written goal equals the driver's `rad_to_command_tick(clamp(interpolate_trajectory(
     installed, τ)))` within ≤ 1 tick, the driver's `installed` coming from its own `_trajectory_cb` on the same message
     and the same measured pose (both sides take the fixture's positions as given, so the test holds on every
     platform; it never regenerates the fixture or compares its floats bit for bit — revision 7, seam SB3). Under `GITHUB_ACTIONS` a missing fixture fails the test; locally it skips with the reason.
     The reader takes exactly the shape of §8.6 (M14): a non-empty top-level array of objects with exactly the five
     keys, integer `sec`/`nanosec`, six finite `measured_q_at_receipt`, boolean `torque_on`; it ignores
     `rail_messages_v1.meta.json`; `DriverParity::test_fixture_shape_is_strict` fails (never skips, never coerces) on
     each deviation of §12 P33, and `test_fixture_covers_the_parity_kinds` fails unless one element has > 60 points,
     one exactly one point and one `torque_on: false`.
  2. `test_native_armlink_discovery.py` (injected clock): follower board found; leader adapter found; cables swapped →
     `follower_on_leader_port`/`leader_on_follower_bus`; all-silent board bus → `board_bus_silent`; plain adapter with
     ids 1–6 → `unconverted_follower`; two boards → `multiple_followers`; a port opened by another holder →
     `port_busy`; `bench` firmware → `bench_firmware` unless `--bench`; a board that answers PROBE only 700 ms after
     open is found (three attempts over ≥ 1 s); a board stuck silent is found after the one EN pulse; a CH343 port
     that answers neither PROBE nor PING → `port_silent` (FX-E6); a board and no leader → follower `ok`, leader
     `absent`, and a leader plugged 3 s later is found by the re-scan, event `leader_ok` (R6); the PROBE goes out at
     2 Mbaud and the PINGs at 1 Mbaud; **revision 7:** a board whose probe is `all_silent` plus a plain CH343 port on
     which ids 1–6 answer → `unconverted_follower` (SW1 still in the set-up position: the HAT's own servo socket then
     reaches the bus, P49), never `follower_on_leader_port`, which needs a board whose own bus answers and lacks one of its
     six or carries a leader; a board with its own six beside ids 1–6 on a plain port → `multiple_followers`.
  3. `test_native_armlink_fences.py::LeaderBusHasNoWritePath`: AST of `leader_bus.py`/`leader.py` references none of
     `INSTR_WRITE`, `INSTR_SYNC_WRITE`, `.write(`, `.sync_write(`, `build_packet(... INSTR_WRITE`; `leader_bus.py` has
     exactly one call that writes to its port, inside `_send`, whose first statement is the instruction allowlist;
     `LeaderBus._send` called with instruction byte 3 (WRITE) or 0x83 (SYNC_WRITE) raises before any byte is written —
     a mutant that drops the allowlist fails this test (FX-E5); `edubotics_armlink` imports neither
     `edubotics_devboard` nor `bench`; no `PROV_` message is referenced outside `passthrough_client.py`.
     **Revision 9 (owner D2; reviews AL-5, AL-R4, AL-R4b), `NothingElseReachesTheLeadersPort`:** the leader link
     is `(device, bus)` and carries no transport; every port write of the package is one of the named sends;
     `._transport` is used only as `self._transport` in a method of the class that owns it; no reflection
     (`getattr`/`setattr`/`vars`/`__dict__` with a computed or private name) reaches past the fence; only
     `discovery.py` calls `open_serial` or an injected opener; the reviews' three bypasses are listed and fail;
     `LeaderBus._send` also refuses an id above 253, a non-broadcast SYNC_READ and a 0xFF parameter byte. (An AST
     fence stops accidental and shortcut writes; a determined author can still write a port, e.g. with `os.write`.)
  4. `test_native_armlink_rail_order.py` (FX-C12): a message that is both torque-off-time and non-finite answers
     `torque_off`, one that is unknown-names and non-finite answers `unknown_joints` — the driver's order;
     `RailAppend::test_new_message_drops_pending_appends` (a message whose APPENDs wait for `queue_free` — revision 9: 2 000 points, because 300 points fit the
     512-point queue and never wait —, then a new message: none of the old APPENDs is sent, FX-C10); `RailSize::test_too_large_refused_before_sending` (a
     2 000-point message passes, one above `IPC_MAX_PAYLOAD` is refused `traj_too_large` client-side, the running
     trajectory continues; C's 150-point fixture entry passes, FX-A7).
  5. `test_native_texts_de.py`: every code whose `displayed` flag is set has a sentence, and the non-displayed codes of
     appendix protocol §4.1 (`empty_trajectory`, `traj_done`, `stop_done`, `probe_result`, `boot`, `leader_ok`,
     `ipc_overflow`, `ok`) have none (FX-G5); the German lint rules of `.github/scripts/german_detail_lint.py`
     (`TRANSLITERATIONS` before the language test; `GERMAN_CHARS`/`GERMAN_WORDS`) pass on every sentence; the ported
     sentences listed in appendix protocol §4.3 equal the driver's functions' output for the same inputs, `read_failed`
     equals `probe_bus`'s string without `({e})` (the cabling remedy kept, FX-E7), and `edge_at_boot`/`band` keep the
     self-healing tail.
  6. `test_native_armlink_leader.py::LeaderFingerprint` (structurally limp leader, D-B20, appendix protocol §6.5): a sim
     leader (ids 11–16) in the state B11 leaves after a power cycle (register 16 = 0, register 48 = 0, `Torque_Enable`
     0) passes; each single deviation is refused before PREPARE — register 16 = 1000 (factory) or 800 (a follower's
     value) → `leader_fingerprint` / `max_torque`; register 48 ≠ 0 (no power cycle since provisioning, or a foreign
     write) → `leader_fingerprint` / `torque_limit_ram`; `Torque_Enable` 1 → `leader_torqued`; mode, Phase bit 4,
     window, Return_Delay, Response_Status_Level → their fp codes (no `Lock` check: register 55 is RAM, FX-C9, finding
     11 of §14.2) — and in every case the leader's sim write
     log stays empty (the arm link never repairs a leader); a limp leader whose mapped joint 4 lies 0.5 rad beyond the
     follower's window → `leader_out_of_range` naming joint 4 (FX-E10).
  7. **Revision 7**, `test_native_armlink_setpoint_convert.py`: for 10⁵ seeded `(q, v_ff, span_s)` inside and beyond
     every joint's limits, the frame `convert.py` builds has `q` equal to the driver's `rad_to_command_tick(clamp(q))`
     (AST-loaded `_write_targets` arithmetic) and passes the Python reference of R0–R4 — every time; a 5 fps row
     (`span_s` 0.2), a slope beyond `V_j`, a non-finite `v_ff` and a row 3 ticks from a band edge moving outward each
     produce a rest frame at the clamped `q` and count `sp_slope_dropped`; joint 2 at 3.0 rad (beyond `W_j`'s tick
     3967, inside `JOINT_LIMITS_RAD`) yields tick 3967, never a refusal.
- **failing test** `DriverParity::test_replay_beyond_limits_within_one_tick` (fails today; the probe shows up to 157
  ticks without subdivision/per-cycle clamp, §12 P10) and `DriverParity::test_decreasing_times_follow_the_driver`
  (input points (0.2, 0.3 s), (0.3, 0.1 s), (0.4, 0.5 s): goals at τ = 0.1/0.3/0.4/0.5 s are 0.2/0.2/0.375/0.4 rad as
  the driver computes them, §12 P25 — a strictly-increasing-only client would refuse or reorder this message).
- **risk** high (wire contract; the rad↔tick seam). **lenses** correctness, delivery, regression.

#### B14 — Arm link II: teleop relay, sync-glide hook, engine-liveness gate, IPC server and process
- **summary.** `teleop.py` (relay thread: every 10 ms `leader_bus.sync_read(56, 2, 11..16)` → if all six: map →
  record the unclamped action → clamp → SETPOINT; MMCSS `"Pro Audio"` via `avrt` and process power-throttling opt-out
  on Windows (no-ops elsewhere) — revision 7 (seam SB1): `SetProcessInformation(ProcessPowerThrottling)` with
  `ControlMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED | PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION` and
  `StateMask = 0`, read back with `GetProcessInformation` and logged, because Windows classifies a descendant of a
  window-owning process by that window's visibility and the arm link descends from the app's window; teleop states OFF → PREPARED → ON → LOST; `teleop_on` requires a PREPARE within
  10 s, a follower STATE and a leader sample both ≤ 50 ms old, and |follower − mapped leader| within the handover bound (C1 below)
  (2026-12-24: every one of these ages counts from the earliest instant the reading can stem from, never from its arrival:
  the PREPARE's from its first question, the leader's from `request_mono_ns`, the STATE's by `board_us` on the PC's clock; and
  they are asked for once more in the lock hold that submits the MODE. **And the first setpoint is held to the same rule**, owner,
  2026-12-24, `docs/decisions/D-20261224-first-step-of-a-teleop-start.md`: after the board's answer both are judged again, and only
  the reading that passes is sent. **Right behind it goes MODE TELEOP once more, and nothing else until that is answered**: a board
  in TELEOP answers `ok` and changes nothing, and it looks at the newest setpoint again after every command it takes, so the answer
  says that the first setpoint has arrived. Without it, setpoints queue up on a way that stands still, and the board takes the
  newest of a cycle. Then both are judged a third time, and the reading that passes is sent in the hold that sets ON. `teleop_on`
  answers `ok` with that; else why (`teleop_not_synced`, `busy`, or what is not fresh within 0.25 s). It takes MODE TELEOP back
  with a MODE HOLD whose answer it waits for, or, when the board heard of the start only after it was given up, as soon as a STATE
  says TELEOP; and it leaves teleop PREPARED, so spec C's PREPARE + glide + `teleop_on` can follow at once. No later setpoint is
  judged: a far goal is executed as it is, Q10. One round trip more, about 8 ms)
  on all six joints (claw included; a PREPARE older than 10 s → `teleop_prepare_stale`, a fresh one beyond the bound →
  `teleop_not_synced`, FX-C12); no leader → `teleop_prepare` answers `leader_absent` at once without a bus read and
  `teleop_on` refuses it (owner R6); every latch ends TELEOP with `teleop_state` LOST and that latch's code
  (`collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key`, and `restart_hold` after a
  board restart; FX-C6 generalised, R4); no automatic resume ever), the engine-liveness gate of §8.5 (every `I_HEARTBEAT` → exactly
  one board HEARTBEAT, never one of its own; `ENGINE_SILENT_S = 1.0` measured on the arm link's clock at IPC receipt →
  stop the relay, **drop every `I_SETPOINT` until a fresh heartbeat**, `teleop_state` LOST with `engine_silent`; it
  sends **no STOP of its own** in any mode — the board's heartbeat watchdog latches `link_lost` / `teleop_lost` /
  `setpoint_lost` by mode, once and deterministically, D-B14),
  `ipc.py` (**the pre-connected pipe of D-B21, FX-E1**: `--ipc-handle <int>` wraps the inherited end — Windows a
  `PipeConnection`, POSIX a `Connection` over the socketpair fd; no `Listener`, no name, no authkey; the first valid
  `I_HELLO` within `IPC_HELLO_WAIT_S` = 120 s and every frame, once begun, complete within 2.0 s, else exit 4; one
  client per process; IPC messages of appendix protocol §3.8 with the u32-length IPC
  header; **one outbound sender thread with a bounded queue ≥ 5 s** that never blocks the readers or the relay and
  drops the oldest samples on overflow with an `ipc_overflow` event, FX-E4; a STATE with `missed_mask ≠ 0` is never
  forwarded as I_FOLLOWER but counted into I_HEALTH's `partial_samples`, FX-E2), `client.py` (`ArmLinkClient`, the
  engine-side API of §8.3, built by `from_handle(<int>)` or `from_connection(conn)`, incl. `traj(joint_names, points,
  …)` of §8.6 (the update surface — the `fw_update_*` ops and the streamed `firmware_update` — is added by B10, which
  follows this WP and alone owns `dfu.py`); one writer thread owns the send side; `heartbeat()`/`setpoint()`
  through latest-wins slots, never blocking, never raising, `REQUEST_TIMEOUT_S` 2.0 for requests, `armlink_gone` on
  EOF — the contract of §8.9; an injectable clock and an in-process transport for logic tests, FX-E3),
  `__main__.py` (process entry, §8.2). The stamps of §8.7: `arrival_mono_ns` as B13a takes it (the transport's stamp right after the read
  that completed the frame returns, before decoding; revision 9, review CI-21), `request_mono_ns`/`arrival_mono_ns` around each leader `sync_read`.
  **Revision 6 (MD1/MD6):** `ArmLinkClient.setpoint(q_rad, v_ff=None, span_s=0)` — backward compatible: the old
  one-argument call is a rest frame; with a slope it is one SETPOINT row of appendix protocol §3.2 (converted by
  B13's `convert.py`, same latest-wins slot, same never-block contract of §8.9). The relay's setpoint carries
  `span_us` 0 always, and a velocity only when the board reports `BP_TRACKER` on (revision 7: HELLO_ACK `features`
  bit 0, appendix protocol §3.1, re-read after every new board session): then `v_ff = 0.5·v_ff + 0.5·(q − q_prev)/Δt` (ticks/s) per 10 ms read —
  EMA 0.5, a compiled constant, re-tuned by X12 (0.25 halves the jitter at rest under 2-tick leader noise but costs
  1.5 mrad of train = run) — and the board extrapolates it for at most `H_TELE` = 30 ms before it brakes in place, so
  the relay keeps its 100 Hz; with the tracker off the relay sends `v_ff` 0 and the board writes the reading as it is.
  **Revision 9 (what round 1 built under B14; §8.12, §16).** Every TRAJ B14 sends — the sync glide's included —
  goes through the board client's motion epoch: the sync glide is a second TRAJ producer, submitted as a JUMP that
  opens its own epoch and so ends a rail message in flight `superseded`; no rule „no MODE or STOP while a rail message
  streams" is needed, and the earlier advice „build the rail before anyone keeps `client.submit`" and „one rail per
  client" is obsolete. `rail.on_abort` must not block and must not submit; after an abort a `traj_done` is an early
  end. `superseded` has no code and no sentence: B14 never passes it to `texts_de` and puts no displayed code on the IPC
  for it. `I_REQUEST traj` carries every position (appendix protocol §3.8: `n_pos` independent of `n_names`), and
  `traj` has the mode `replace` only (§8.3). B14's supervisor re-discovers a follower whose link ended `failed` (O3,
  §8.12). The arrival stamp is the transport's (review CI-21).
  **Revision 10 (owner N2, 2026-12-11; reviewer E's C1–C3, `VERIFY-DATA-E-robot.md` §5).** The architecture stays
  (relay in the arm link, latest-wins setpoints, clamp never refuse, the liveness gate, the sync glide as a second
  producer under the motion epoch); three changes:
  - **C1 — the handover bound follows TELEOP's register.** `teleop.py::handover_bound_rad(accel, tracker_on)` is the
    one rule: 0.30 rad while `accel` is 50 or `tracker_on`; 0.10 rad when `accel` is 254 and the tracker is off.
    It is TOTAL and fails strict (fix round): 0.30 rad only for `accel == 50` (an int) or `tracker_on is True`; every
    other input — 254, any other register value, a non-integer, `None`, an unknown features bit before the first
    HELLO_ACK — gives 0.10 rad, so no input ever loosens the bound.
    `accel` is `arm_spec.ACCELERATION_TELEOP` (the compiled table, which the `ARM_SPEC` hash proves equal on the
    board), `tracker_on` the session's HELLO_ACK `features` bit 0, re-read after every new board session. Why: with
    the tracker off TELEOP writes the leader reading at once, so the gap the glide left becomes one step — 0.30 rad
    on a light joint is ≈ 1.35 rad/s and 8 rad/s² at 50 but ≈ 2.60 rad/s and 36 rad/s² at 254, 0.10 rad at 254
    ≈ 1.24 rad/s (E's `handover_step.py` on the `vc` servo model, ASSUMPTION until X1). Every bound of the handover
    reads this one function: `teleop_on`'s check, PREPARE's `leader_out_of_range` (a leader outside the follower
    window by more than the bound can never be synced) and, in B17's conditional branch, the on-board MODE 3 check
    (appendix protocol §5.6, in ticks rounded down: 195 at 0.30 rad, 65 at 0.10 rad). Today every cell of appendix
    protocol §5.2 is 50, so the bound is 0.30 rad everywhere and nothing a student sees changes. E's alternative, a
    soft entry (the first 0.5 s of TELEOP written at `Acceleration` 50 — a firmware change), is the owner's choice at
    the sign-off that moves a TELEOP cell to 254 (MD5, OD-E6), not before.
  - **C2 — the leader's stillness.** (2026-12-24: "their time difference" below is the shortest the readings can be apart,
    mean `request` of the newest three − mean `arrival` of the oldest three, so the speed is never told too low.)
    `teleop_prepare()` reads the mapped leader 20 times at the relay's 10 ms period
    after its fingerprint reads (≈ 0.2 s; READ and SYNC_READ only, the leader-bus rule) and answers
    `TeleopPrep.leader_speed_rad_s`: per joint |mean of the newest three readings − mean of the oldest three| divided
    by their time difference (an end-to-end estimate: a leader at rest with uniform ±1-tick noise reads at most
    0.018 rad/s, with uniform ±2-tick noise up to 0.036 and with Gaussian σ 2 ticks up to 0.075, where consecutive
    differences would read 0.3 — the critic's simulation of this estimator, fix round), six floats; `None` without a
    leader (no read, as today). The engine plans the sync glide only from a still leader and repeats PREPARE + glide
    + `teleop_on` at most twice more on `teleop_not_synced` — its bar (0.05 rad/s), its wait (5 s) and its German
    hint are spec C's (C5-02); **the bar and the wait are ASSUMPTIONS until B17's X12** records this estimate for the
    real leader at rest on the table AND held still by a student's hand, and the owner signs the values. `I_REPLY`'s teleop_prepare
    payload gains `leader_speed f64[6]` (appendix protocol §3.8; NaN × 6 without a leader).
  - **C3 — the relay's clock.** `teleop.py` takes a tick source: `TimerTick` (every 10 ms on the PC's timer, the
    design so far) or `StateTick` (one leader read per board STATE received, i.e. on the board's own 100 Hz cycle,
    so a free-running PC timer cannot drift in phase against it and drop or double frames in the board's latest-wins
    inbox, E's m2). The compiled constant `RELAY_TICK = 'timer'` ships until B17's X12 run measures both (BC-4:
    10 min each, slowest laptop minimised, STATE at 100 Hz, IPC traffic on) and `O8.json` names the one that
    passes reviewer E's bar — p99 period error ≤ 2 ms AND at most 0.1 % of board cycles that receive 0 or 2 new
    frames; both pass → the timer stays; neither passes → the variant with the lower count of such cycles ships and
    the owner is told —; changing it is a one-line commit (OD-E4). `__main__` calls `sys.setswitchinterval(0.001)` and a clock of 1 ms on Windows (0.0005 until 2026-12-27: Windows waits for Python's lock in whole milliseconds, so half a one is none: every thread that wanted the lock asked again without a pause and filled a processor; tied to two of them such a program stood still up to 0.77 s, a hundred times in two minutes, C4-12b) before it
    starts any thread (CPython's 5 ms default lets the reader and IPC threads hold the GIL across a relay tick).
  Also written down (E's recommendations): a relay read in which any leader servo does not answer sends nothing — the
  board holds its last goal and the TELEOP stream watchdog (appendix protocol §5.5) latches `teleop_lost` after
  `T_STREAM` (1.0 s; a CONFIG may only tighten it); never a guessed setpoint. The recorded action is the UNCLAMPED mapped leader reading,
  as LeRobot itself records teleop: `lerobot_record.py::record_loop` sets `action_values = act_processed_teleop`
  BEFORE `robot_action_processor` and `robot.send_action`'s clip, in 0.5.1 and in 0.6.1 (CONFIRMED by reading both
  sources). Reviewer E's „LeRobot records the sent, clipped action" is not folded: it holds for no branch — 0.5.1's
  policy branch, too, records `robot_action_to_send` BEFORE `send_action`'s `max_relative_target` clip, and 0.6.1's
  `record_loop` has no policy branch at all (policies run in `lerobot-rollout`). Inference rows pass the same arm-link clamp as teleop setpoints, so training and run keep one convention
  (spec C's C5-01 owns the dataset seam).
  **Revision 11 (B14's verification, 2026-12-12; the coordinator decides residuals, owner rule).** What the first build
  got wrong and how the fix round answers it (no path moved the follower; the promises broke):
  - **The handover is one step** (MAJOR-1). `teleop_on` sets ON only if nothing changed teleop while its MODE TELEOP was
    on its way — a generation counter, checked with the state in one hold of the core's lock; a latch, a lost link or
    leader, or the engine's stop during that wait leaves teleop as it left it (`teleop_on` then answers the LOST code, or
    `busy`). Latch bits are judged against the bits at PREPARE, less every bit cleared since — never against a later
    STATE, which would take a latch that arrived meanwhile in. Test `HandoverRace` (the verifier's probe A).
  - **The stop class never waits** (MAJOR-2; B13a's priority lane, spec C's C6-01b). STOP, TORQUE_OFF, MODE HOLD and
    `teleop_off` are handled on receipt by the IPC reader: teleop ends OFF, the board command is submitted at once
    (never waiting), and only its answer is waited for (by the timers; the reply carries its request id, which the
    client matches). Each moves a **fence**: a motion request (`energise`, `traj`, MODE SETPOINT, `teleop_prepare`,
    `teleop_on`) the engine sent before it and that has not reached the board is answered and never sent — `busy`, a
    traj `ok` with `detail` 1 —, checked and submitted in one hold of the core's lock, so nothing the engine sent before
    a stop ever lands after it. `teleop_off` holds the board also while a `teleop_on`'s MODE TELEOP is on its way.
    Tests `PriorityLane` (each stop at the board within one 10 ms cycle of its receipt, behind a traj whose ACK is
    0, 50, 300 ms late or never comes, behind `teleop_prepare` and behind a MODE TELEOP) and `Fence`.
  - **Engine setpoints never in TELEOP** (MINOR-3). Dropped while teleop is PREPARED or ON, while a MODE TELEOP no STATE
    reflects yet is on its way, and while the newest STATE says TELEOP (after teleop ended the board stays in TELEOP until
    its stream watchdog latches); decided and sent in one lock hold, as the relay does. Test
    `EngineSetpointsAroundTeleop`.
  - **The process ends after its shutdown reply is written** (MINOR-7): the reply is queued before the process may end,
    and the outbound queue counts the body the sender holds (`Outbound.idle`). Test `Outbound`.
  - **The leader's seam** (the leader design review, O4 §6.3, B13's `mapping.py`; Rule §2). The follower's joint-2 and
    joint-3 windows end at tick 4095 (+π), where a limp V1 laid forward rests, and one tick further a single-turn servo
    reads 0. The map takes every reading as the representative nearest its window's centre: unchanged for every tick
    inside every window, and up to half a turn past either end it stays past THAT end — 0 on joint 2 is π plus one tick,
    never −π, which the relay sent as the shoulder's goal 0 in one step (a full backward sweep, unguarded against the
    camera tower) and the recorder kept as the action. Tests `Seam` (B13's module) and `RelayAtTheSeam`. **Owner
    decision A (2026-12-13)**: the map is STATELESS — every whole reading mapped on its own by the centre rule, a
    partial one never accepted — and a whole reading with a joint more than 10° past the follower's window
    (`teleop.LEADER_RANGE_MARGIN_TICKS`, 114 ticks; the leader's end stops sit at a window end + about 3°) ends PREPARED
    or ON LOST `leader_out_of_range` with that joint (on an arm-link `I_EVENT`; `I_TELEOP_STATE` has no detail),
    nothing sent for it, and PREPARE refuses such a reading among its 20 — run while PREPARED (spec C's PREPARE → sync
    glide → PREPARE) it ends that PREPARED LOST the same way, event included (round 3's verification, MINOR-1); up to
    10° the clamp holds the window end (tests `LeaderRange`, `RelayBothSigns`, the verifier's probes as relay tests).
    It replaces round 2's continuous map, which the final verification showed unsafe: the end stops span more than
    half a turn, so a flick during a stall slipped it by a turn, a run of partial reads swept the goal to the opposite
    end and one half-turn glitch poisoned the session, each silently with teleop ON. The jump rule
    the design review offers (a reading jumping more than 0.5 rad in 10 ms sends nothing) is NOT built: a new safety
    rule awaiting the owner (O4 Q4). **The B18 consequence** (round 3's verification): `I_TELEOP_STATE` freezes as
    {state, code}, so every LOST code whose sentence takes a parameter (`leader_out_of_range`, and the board's
    `collision`, `runaway_torque_off`, `tracking_stop`) must ride an `I_EVENT` of the same code that carries it, and
    spec C must show that event's sentence, because `client.sentence('leader_out_of_range')` without a joint renders
    `''`.
  - **A leader moving at the handover** (MINOR-6, not live at `Acceleration` 50): the bound is judged on the newest
    reading at `teleop_on`, so the first relayed setpoint may lie further away by the leader's travel meanwhile (0.314
    against 0.30 rad at 2 rad/s in the rig; up to v × 70 ms threaded). (2026-12-24: with the arm link's process standing still
    in that moment it was the travel of up to one second; the first setpoint is held to the bound since, see above, which is the
    re-check named next.)
    **Before any TELEOP cell moves to 254**, a
    board-side soft entry or a re-check of the first relayed setpoint against the newest STATE is required (OD-E6).
  - **`superseded`** (MINOR-8): a traj overtaken by a newer motion command, or fenced by a stop, answers `ok` with
    `detail` 1 — **not executed, no `traj_done` follows** — a stopgap of the dev IPC, because a code of its own would
    change the hashed schema and with it `native/firmware/core/generated/`. B18 gives it a non-displayed code (B18).
  - **Smaller:** every op layout lives in `ipc.py` (outside the firmware's hash); a reply's sentence parameters ride
    after its op payload as a `u16`-length JSON object; a PREPARE while ON is refused `bad_mode`; a board restart is
    LOST `link_lost`, then `restart_hold` once the new session's boot names it; EOF from the engine ends the process (exit
    0 after a session, 4 before one).
- **dependsOn** [B13]. **externalGates** S11 (timer primitive) and S13c (latency) results inform the relay loop
  primitive; the slow-laptop runs happen in B17.
- **layers** native-armlink, tests. **files.may** `native/armlink/**` (except `dfu.py`, B10's),
  `native/protocol/bp_schema.py`, `render.py`, generated files, `native/devboard/**`,
  `robotis_ai_setup/tests/test_native_armlink_*.py`. **files.mustNot** `COMMON_MUSTNOT`, `tools/**`,
  `native/firmware/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_armlink_*.py' -v`; full regression.
- **acceptance** (end-to-end: fake engine `ArmLinkClient` ↔ arm-link logic ↔ soft board ↔ sim follower; sim leader
  behind a `FakeSerial`; **injected clock and in-process transport** unless a test's class name says `RealProcess`,
  where bounds are loose — ± 200 ms, p99 only, never a max — and the tight numbers are S11's and the benches', FX-E3)
  1. `test_native_armlink_teleop.py::NoAutoResume::test_teleop_stays_off_after_link_returns`: relay stalled 1.2 s →
     board latches `teleop_lost`; relay resumes → the sim follower's goal registers do not change and
     `teleop_state == LOST` until PREPARE + a sync TRAJ + TELEOP_ON.
  2. `Proximity::test_refused_beyond_030_rad` (claw 0.35 rad apart → `teleop_not_synced`);
     `Proximity::test_stale_prepare` (PREPARE 10.5 s old → `teleop_prepare_stale`, FX-C12);
     `NoLeader::test_prepare_and_on_without_a_leader` (no leader adapter: `teleop_prepare` returns `leader_absent` with
     `leader_ok` false and no bus read, `teleop_on` refuses `leader_absent`, `energise`/`traj`/`setpoint` work, R6);
     `Latches::test_every_latch_ends_teleop` (each latch the kernel has at this WP during TELEOP — servo torque lost,
     bus fault, stop key — → mode HOLD, `teleop_state` LOST with that code, no `teleop_lost` latch on top, and the
     relay's next setpoint changes no goal; a board restart → LOST `restart_hold`; B15 and B16 add runaway, tracking
     stop and collision to it; FX-C6 generalised).
  3. `EngineSilence::test_hold_and_lost_after_one_second` (TELEOP and SETPOINT: heartbeats stop at t₀ → the board
     latches `teleop_lost` / `setpoint_lost` at t₀ + 1.0 s (± one cycle of the injected clock), the arm link sent no
     STOP frame, `teleop_state` LOST `engine_silent`, the sim follower's goal unchanged afterwards);
     `EngineSilence::test_setpoints_are_dropped_while_engine_silent` (the fake engine keeps sending `I_SETPOINT` at 30 Hz
     with no heartbeat: none reaches the board after 1.0 s); `EngineSilence::test_moving_is_left_to_the_board` (a
     running TRAJ: the arm link sends nothing, the board latches `link_lost` at 1.0 s and decelerates on the path);
     `Heartbeat::test_one_board_heartbeat_per_engine_heartbeat` (20 Hz in → 20 Hz out, 0 without input);
     `Heartbeat::test_gap_of_950ms_never_trips` (18 missed beats); `Heartbeat::test_setpoint_gap_of_15s_with_heartbeats`
     (SETPOINT, the fake engine sends heartbeats and no setpoint for 15 s → no latch, `teleop_state` untouched, the sim
     follower's goal registers unchanged); `EngineSilenceRealProcess::test_latch_within_loose_bound` (the same with the
     real process and pipe: the latch between 0.8 and 1.2 s).
  3a. `test_native_armlink_ipc.py` (FX-E1, POSIX in CI; the Windows leg is spike S11/S12): `Ipc::test_silent_peer_
     does_not_block` (a peer that holds the other end and never writes: the arm link exits 4 after `IPC_HELLO_WAIT_S`
     = 120 s of injected time; a peer that sends half a frame and stops: exit 4 after 2.0 s; nothing blocks meanwhile,
     the p04 pattern of REVIEW-B2 with the pre-connected pipe); `Ipc::test_nothing_to_connect_to`
     (the arm link opens no listener and creates no named pipe or socket path: the process's open files and the temp
     directory are unchanged); `Ipc::test_eof_when_the_engine_dies` (the engine end closed → `armlink` sees EOF, stops
     relaying, the board latches by mode); `Ipc::test_station_must_close_its_copies` (with the parent still holding both
     ends a dead child is never seen; with them closed the survivor sees EOF — §12 P41's finding kept as a test);
     `Ipc::test_second_client_refused` (a second `I_HELLO` on the same pipe → refused, the first session unchanged).
  3b. `test_native_armlink_stamps.py::BacklogSpacing`: with the engine-side client paused 3.0 s (injected), the
     follower samples it then receives map (unchanged `ClockMap`, `arrival = arrival_mono_ns`, `stamp = board_us`) to
     spacings within 10 ± 1 ms — the §8.7 mapping, the real `capture_timeline.ClockMap` loaded via `reference_paths`;
     `Outbound::test_six_second_pause` (FX-E4): with the engine paused 6 s the readers and the relay never block, the
     newest 5 s arrive in order with their spacing, the oldest second is dropped, counted in I_HEALTH's `ipc_dropped`,
     and exactly one `ipc_overflow` event is delivered; `Partial::test_partial_reads_are_not_delivered` (FX-E2): STATEs
     with servo 4 missing for 0.5 s reach the engine as no `on_follower` at all, and `on_health` reports their number
     in `partial_samples`; `Boot::test_new_boot_id_resets_and_orders` (a soft-board reset: `on_event(boot)` before the
     first sample with the new `boot_id`, FX-A6).
  3c. `test_native_armlink_client.py` (the §8.9 contract): `Client::test_heartbeat_never_blocks` — structural: a fake
     arm link that never reads, the pipe filled first, 2 000 `heartbeat()` calls all return `True`, the calling thread
     never touches the pipe and never waits on the writer's lock (asserted by instrumenting the lock and the
     connection), coalesced count reported; timing p99 ≤ 100 µs only (no max, FX-E3); `Client::test_setpoint_latest_wins`
     (writer blocked, 100 setpoints, then the pipe drains: exactly the newest one arrives); `Client::test_process_gone`
     (the arm-link end closed: `heartbeat()`/`setpoint()` return `False` from the next call on and on every later call,
     no exception reaches the caller, `on_link_state(…, 'armlink_gone')` exactly once, a request returns `armlink_gone`
     without waiting); `Client::test_heartbeat_swallows_internal_errors` (a writer whose send raises a foreign exception:
     `False`, counted, nothing raised). (`firmware_update`'s streamed test is B10's.)
  4. `RecordedAction::test_action_is_mapped_leader_before_clamp` (leader joint 2 at +3.30 rad equivalent: sample's
     `action_rad[1] == 3.30…`, written goal clamped).
  5. `LeaderNeverWritten::test_leader_sim_write_log_empty` after 60 s (injected) of teleop and every command.
  6. Suite time: `test_native_armlink_*` together take ≤ 90 s on CI's runner (recorded; part of the budget of
     §3). **Revision 11 (the coordinator's decision, 2026-12-12):** the 90 s apply to the arm-link LOGIC tests; the
     classes whose name says `RealProcess` are excluded and held to 120 s of their own, each total reported.
     `test_native_armlink_zz_suite_time.py` enforces both from the durations `unittest` records (Python ≥ 3.12; the
     last arm-link module in discover's order; a partial run is skipped). Measured: locally logic ≈ 41 s and
     RealProcess ≈ 30 s; main's CI run of 2026-12-12 took 76.9 s for B13's 228 arm-link tests that run in 22.7 s
     locally (×3.4), so the logic total (45 s here) is expected near 153 s on CI. **Decided (the coordinator,
     2026-12-12):** the logic budget is 160 s on CI (45 s × 3.4 ≈ 153 s, with a margin), the RealProcess classes keep
     their own ≤ 120 s; the way back under 90 s is a faster `feetech_sim` (B06's follow-up). **Round 2:** both are CPU
     time (the test process's `process_time` plus its reaped children), never wall time, which read 43.7–84.6 s for the
     same logic tests with the machine's load; the RealProcess bar is 60 s CPU (8.4 s here, ≈ 29 s expected on CI).
     **2026-12-24:** the logic budget is 320 s, twice the worst measured (Windows), as the owner's rule for bounds asks.
     **Round 3:** the wall total is reported beside them and held to a loose ceiling (`WALL_CEILING_S`, 3 × the wall
     measured here × 3.4), and a run that cannot be judged (no clock module, no clock record, a module missing) fails
     under GitHub Actions instead of skipping; the clock module runs first and the budget last (`ModuleOrder`).
     **2026-12-24:** CI runs a process per module; the partition script puts the clock on each, runs the arm-link modules
     with a processor core each (two processes on one read more CPU time for the same work) and the budget last.
  7. Revision 6 (MD1/MD2/MD6), `test_native_armlink_setpoint.py`: `setpoint(q)` reaches the soft board as a rest frame
     (`v_ff` 0, `span_us` 0) and `setpoint(q, v_ff, span_s=1/30)` as one row whose goals follow the generator; a slope
     beyond V_j, a span outside 5–100 ms or a row that R4 would refuse reaches the board as a rest frame at the clamped
     `q` (revision 7: never dropped, counted `sp_slope_dropped`), and a `q` beyond a joint's limit arrives clamped like
     the driver's, never refused; `I_SETPOINT` carries `v_ff` and `span_us` (appendix protocol §3.8); with
     `features` bit 0 clear the relay's setpoints carry `v_ff` 0, with it set the EMA-0.5 slope (and 0 for a frame the
     board's R1/R4 would refuse), `span_us` 0 in both; a board session that changes the bit (a firmware update)
     changes the relay's behaviour from the next frame on.
  8. Revision 7 (seam SB1), `test_native_armlink_throttling.py`: with a fake `kernel32`, the arm link calls
     `SetProcessInformation(ProcessPowerThrottling)` once with `Version` 1, `ControlMask` 0x1 | 0x4
     (`EXECUTION_SPEED` | `IGNORE_TIMER_RESOLUTION`) and `StateMask` 0, then reads both masks back with
     `GetProcessInformation` and logs them; a refused call or a read-back that differs is logged in English and the
     arm link runs on (spike S11 decides whether that is enough); off Windows nothing is called.
  9. Revision 7 (seam SB4), `test_native_armlink_energise_pullin.py`: on the soft board with the sim follower's claw
     30 ticks below its window, `energise()` answers `ok`, the follower samples after it carry contiguous `cycle`
     numbers (no pause across the ENERGISE), and they show the claw reaching its window and settling (two equal
     readings) within 1.0 s — exactly the samples a C-side settle wait (today's `_reading_after_pull_in`) needs.
  10. Revision 10 (C1), `Proximity::test_bound_follows_register`: with `ACCELERATION_TELEOP` 50 (today) and either
     `features` bit, the claw 0.29 rad from the mapped leader passes and 0.31 rad is refused `teleop_not_synced`;
     with the arm link's copy of `ACCELERATION_TELEOP` patched to 254 and bit 0 clear, 0.09 rad passes and 0.11 rad
     is refused; with 254 and bit 0 set, 0.29 rad passes; PREPARE's `leader_out_of_range` uses the same bound;
     `handover_bound_rad` answers 0.10 for `accel` 100, `50.0`, `"50"` and `None` and for `tracker_on` `1`, `None`
     (fix round: total, strict); an AST check finds the literals 0.30 and 0.10 in `teleop.py` only inside
     `handover_bound_rad`.
  11. Revision 10 (C2), `Stillness::test_prepare_reports_the_leader_speed`: a sim leader moving joint 2 at 0.20 rad/s
     with seeded uniform integer noise of −1, 0 or +1 tick on every joint and reading → `leader_speed_rad_s[1]`
     0.20 ± 0.02 and every other joint ≤ 0.02 (the estimator's maximum under that noise is 0.018 rad/s); a leader
     at rest with the same noise → every joint ≤ 0.02; no leader → `None` and no bus read; the 20 reads are READ or
     SYNC_READ frames only (`LeaderNeverWritten`'s log stays empty).
  12. Revision 10 (C3), `RelayTick::test_state_clocked_reads_once_per_state` (injected clock; the board's STATE at
     100 Hz with ±3 ms jitter and a 1 % drift against the PC timer, 10 s: `StateTick` makes exactly one leader read
     and at most one setpoint per STATE, none doubled and none missed; the same run with `TimerTick` reports its
     doubled and missed frames, recorded, not failed); `RelayTimingRealProcess::test_period_with_reader_and_sender_busy`
     (the real process and pipe, the soft board's STATE at 100 Hz, the engine side not reading for 2 s at a time so the
     outbound sender stays busy, 60 s per tick source: the p50/p99 of the relay period are recorded, and the test
     fails only beyond 50 ms — FX-E3's loose rule; the tight bars are S11's and X12/BC-4's);
     `Process::test_switch_interval_first` (AST: `sys.setswitchinterval(0.001)` is executed in `__main__.main`
     before the first `Thread.start`, and a child started through `__main__` reports 0.001);
     `Process::test_nobody_asks_for_a_turn_that_windows_cannot_wait_for`.
- **failing test** `NoAutoResume::test_teleop_stays_off_after_link_returns` and `Ipc::test_silent_peer_does_not_block`.
  Fail today: no arm link.
- **risk** high. **lenses** correctness, delivery, regression.

#### B15 — New continuous firmware guards: runaway (out-of-band) and tracking stop
- **summary.** Kernel additions per appendix protocol §7.1–§7.2, with the predicates rewritten in revision 4
  (FX-C1): **runaway** — a cycle is a candidate for a torqued joint whose `present` lies outside its band `[max(lo −
  400, 0), min(hi + 400, 4095)]` and that is either **armed** (it has been inside its band since its last off → on
  transition; a redundant ENERGISE of a torqued joint keeps the flag) or whose naive error runs the long way
  (`wrong_way(goal_eff, present, 2048)`, the driver's own predicate); **two consecutive candidate cycles** → `Torque_Enable
  0` to THAT joint from a prebuilt per-joint payload (read back, §5.3), latch `RUNAWAY`, HOLD_COMMANDED for the rest,
  event `runaway_torque_off`. Why each part (§12 P37, P47): the band alone, without a goal, is what catches a crossing
  whose goal lies near a window end (rev 3's `wrong_way(goal, present)` alone flagged 208 392 legal joint-4 pairs, and
  REVIEW-B2's "`wrong_way` and outside" missed crossings); the arming flag keeps a legal service-path energise from
  outside the band silent (parity with today's post-energise check); the `wrong_way` term catches an unarmed joint
  forced across the seam (the independent check's case: j1 energised at tick 3550 and pushed to tick 100); and the
  second cycle stops one corrupt reply that slips past the 8-bit Feetech checksum from switching a joint off. **Tracking stop** — `|e| > E_j` with the servo's own naive error `e = goal_eff −
  present` and `sign(e)·vel < P_MIN` for `N_TRACK` cycles while executing, teleop or setpoint → HOLD_MEASURED (with the
  hang of `bp_collision_hold`, appendix protocol §7.4), latch
  `TRACKING_STOP`. The bench-only damping release of rev 3 is **dropped** (owner R5 replaced it with the idle torque-off
  of B08; no `BP_FEATURE_IDLE_DAMPING`, no B8 bench). Thresholds are constants in `arm_spec.py` with a `source` record
  id (`test_native_arm_spec_sources.py`); the band T is the driver's `BOOT_POSITION_TOLERANCE_TICKS` (AST lockstep) unless
  the B10/VR6 records justify a smaller one at sign-off.
- **dependsOn** [B09]. **externalGates** B5/VR12/VR14 records → E_j, T_track proposal — **revision 6 (MD10): taken
  under the executor configuration that ships (appendix protocol §5.2's register table, `BP_TRACKER` on or off) and
  with X2's gravity offsets** (appendix protocol §7.2; a configuration change re-derives them); **owner sign-off** of
  the runaway guard and the tracking stop (Rule §2: new guards).
- **layers** native-firmware/core, native-protocol, tests. **files.may** `native/firmware/**`,
  `native/protocol/**` (no layout change of a frozen message), `native/protocol/vectors/**`,
  `robotis_ai_setup/tests/test_native_kernel_*.py`, `robotis_ai_setup/tests/test_native_guard_*.py`,
  `robotis_ai_setup/tests/test_native_arm_spec_*.py`, `robotis_ai_setup/tests/test_native_armlink_teleop.py` (its
  `Latches` class only). **files.mustNot** `COMMON_MUSTNOT`, `tools/**`, `native/armlink/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_kernel_*.py' -v`;
  `… -p 'test_native_guard_*.py' -v`; `… -p 'test_native_arm_spec_*.py' -v`; `… -p 'test_native_armlink_teleop.py' -v`.
- **acceptance**
  1. `test_native_guard_vectors.py::Runaway::test_no_trip_on_any_legal_state` — the `runaway` family (appendix protocol
     §6.3): every in-window (goal, present) pair of every joint (24 111 060 pairs) and every present inside each joint's
     band (1 341 600 states with in-window goals) never trips — including the joint-4 2504-tick jump 796 → 3300 — and
     a service-path energise from tick 40 on joint 2 never trips before or after the joint enters its band;
     `Runaway::test_legal_out_of_band_pull_ins_never_trip` — every start outside the band with every goal the driver's
     energise admits, pulled in at the profile's speed (P47: 940 cases, 0 trips).
  2. `Runaway::test_every_seam_crossing_trips_in_time` — every armed joint, both sides, 0.5 … 44.5 rad/s sampled at
     100 Hz: the trip comes no later than two cycles after the crossing (P47: 0 late of 72 crossings);
     `Runaway::test_unarmed_crossing_trips` (a joint energised outside its band and forced across the seam trips, P47:
     10 of 10); `Runaway::test_single_corrupt_sample_never_trips` (one out-of-band sample between in-band ones, every
     joint, armed or not: no trip, P47); out-of-register presents trip on two consecutive cycles.
  3. `test_native_kernel_guards.py::Runaway::test_forced_seam_crossing_torques_off_only_that_joint` (torqued holding
     arm; the sim forces joint 3 across 4095→0 by 200 ticks; within 2 cycles the write log shows `Torque_Enable 0` to id
     3 only and its read-back; STATE `torque_mask == 0x3B`; no other joint's goal changed);
     `Runaway::test_far_goal_in_teleop_and_setpoint` (a 2504-tick goal step on joint 4 in TELEOP and in SETPOINT,
     executed at the Acceleration-50 profile: no trip, owner Q10).
  4. `Tracking::test_far_goal_executed_does_not_trip` (a full joint-4 sweep at speed: 0 "no progress" cycles, P37);
     `Tracking::test_blocked_joint_stops_and_holds_measured`; B08's `LatchEndsMode` and B14's `Latches` extended to
     `RUNAWAY` and `TRACKING_STOP` (a trip in TELEOP and in SETPOINT → mode HOLD, the next setpoint refused `latched`,
     `teleop_state` LOST with that code).
  5. Mutants 14, 15, 16, 18, 19 of appendix protocol §6.4 each fail ≥ 1 vector (no arming rule; rev 3's `wrong_way`
     predicate alone; the wrapped tracking error; no `wrong_way` term; one candidate cycle).
  6. `Reg40::test_no_variant_writes_2` (every build variant, every scenario: no register-40 byte 2 on the bus; the
     damping release is gone).
- **failing test** `Runaway::test_no_trip_on_any_legal_state` (red under rev 3's predicate: 208 392 trips),
  `Runaway::test_unarmed_crossing_trips` (red under the band rule without the `wrong_way` term) and
  `Runaway::test_forced_seam_crossing_torques_off_only_that_joint`.
- **risk** high (new Rule §2 guards). **lenses** correctness, delivery, regression.
- **open idea (owner, 2026-11-29): §15 IDEA-B1 item 3** — a servo-response tracking stop in place of the fixed
  300-tick / 0.5 s rule. Recorded, not folded; decided with the owner before this package is built — since
  2026-12-02 (MD10) on bench data under the shipped executor (appendix protocol §7.2).

#### B16 — Gravity-compensated collision stop on the follower board (scope configurable; O10 decided 2026-12-11)
- **summary.** `gravity.{h,c}` (float32 port of `feetech_geometry.limp_gravity_torques` with the chain constants
  `_V1_J*` and `V1_LINK_MASSES`, generated into `bp_arm_spec.h`; torques τ2..τ4), `collision.{h,c}` per appendix
  protocol §7.4 (predicted load = a_j·τ_g,j + b_j·sign(ω)·[|ω| > ω0] + c_j·ω + d_j; residual threshold θ_j; debounce 15
  cycles; low-speed gate 0.05 rad/s; overload bit 0x20 backstop; settle 0.5 s after torque-on, mode entry and
  CLEAR_LATCH; joints 1–5, claw excluded); compiled scope default `{TELEOP}`; CONFIG may add `SETPOINT` and/or
  `PROGRAM`, never remove; trip → freeze the source, relax in place (the reading plus its hang, taken once more at
  +0.35 s; D-20261225-b16-hold-neither-presses-nor-sinks), latch `COLLISION` and event `collision` with joints and residuals (one name each, spec C uses them too;
  rev 3's „COLLISION_HOLD" is gone, FX-C12); in TELEOP/SETPOINT the trip sets mode HOLD with no second latch and the
  arm link reports `teleop_state` LOST `collision` (FX-C6). Python reference + vectors. Bench tools
  `native/bench/b6_collision.py` (load maps over poses × speeds, σ at rest and moving, contact force with a spring
  gauge, 30-min free-teleop soak; `Present_Current` (register 69) logged beside `Present_Load`, the better torque
  proxy for a later in-motion detector) and `b6_fit.py` (least-squares a,b,c,d per joint; θ_j = max(k·σ_j, floor)
  with k and floor proposed in the record).
- **dependsOn** [B14]. **externalGates** B6 bench (with the wrist camera mounted if O5 has delivered one, else
  re-run when it is mounted); **revision 6 (MD4): X11** — B6's soak and the fit `a,b,c,d,θ,ω0` run under the executor
  configuration that ships (appendix protocol §5.2's register table, `BP_TRACKER`), with B6's and this package's bars
  unchanged, and re-run on every change of that configuration (the residual has no inertial term and arms only at
  |ω| ≤ 0.05 rad/s; simulated, the acceleration it sees while armed in teleop is 6.8 rad/s² at Acc 50, 16.6 at Acc 254,
  29.1 with the tracker under `vc` — TELEOP is where the stop is on by default, O10); **owner sign-off of the collision
  stop and the O10 scope decision**.
  **Revision 10 — O10 decided (owner N7, 2026-12-11; its scope answered as M5 = (a) the same day; reviewer E's OD-E3;
  IDEA-B1 item 5):** the stop covers every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7) — programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides — so the
  compiled scope becomes **{TELEOP, PROGRAM}**. On the board PROGRAM is MOVING/STOPPING, which every rail message enters — whatever `purpose` the arm link tags a TRAJ with (`program`, `home`, the sync glide's) —, so the scope is keyed on the board's mode and covers every TRAJ. The generated constant
  `arm_spec.COLLISION_SCOPE_COMPILED`, today `('teleop',)`, becomes `('teleop', 'program')` in the first build after
  X11 has shown **0 false trips on all of them** (appendix proofs X11: 180 legs in seven classes, BC-6) and the
  owner has signed the stop with that record; compiled, so no PC can move the arm without it. Until
  then the default stays {TELEOP} and `COLLISION_SCOPE_ADD` may still add PROGRAM. **SETPOINT stays off** (not
  decided: reviewer E recommends it next — a trip there would end the run, R18 —, IDEA-B1 item 5 kept it off
  because a policy presses objects on purpose; trigger in §5). If the contact legs — the programs' grasps and
  descends, the hand-guided contact replays — cannot reach 0 false trips, the next option is a planned-contact window (the engine marks the end of a descend or a close as planned
  contact): a protocol addition, ask-first, not part of this package. Spec C's C5-03 handles a trip in PROGRAM.
- **layers** native-firmware/core, native-protocol, native-bench, tests. **files.may** `native/firmware/**`,
  `native/protocol/**` (no bootstrap layout change), `native/bench/b6_*`, `robotis_ai_setup/tests/test_native_collision*.py`,
  `robotis_ai_setup/tests/test_native_kernel_scenarios.py` (its `LatchEndsMode` class only),
  `robotis_ai_setup/tests/test_native_armlink_teleop.py` (its `Latches` class only).
  **files.mustNot** `COMMON_MUSTNOT`, `tools/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_collision*.py' -v`; full regression.
- **acceptance** `test_native_collision.py::GravityModel::test_c_matches_driver_limp_gravity_torques` (5 000 seeded
  poses + HOME + the observation pose: |τ_C − τ_py| ≤ 1·10⁻⁴ N·m on j2..j4; HOME gives (0.934, −2.211, −0.413) N·m,
  §12 P7); `Detector::test_contact_trips_within_150ms_in_teleop_only_by_default` (TELEOP: trip at cycle 15 ± 1;
  SETPOINT: no trip unless CONFIG adds it); `Detector::test_config_cannot_remove_teleop`; `Relax::test_it_holds_twice`;
  `Detector::test_settle_window_after_energise`; `Teleop::test_trip_sets_hold_and_no_teleop_lost` (FX-C6; with
  `SETPOINT` in scope the same in SETPOINT, the next setpoint refused `latched`; B08's `LatchEndsMode` and B14's
  `Latches` extended to `COLLISION`);
  `Names::test_latch_and_event_names_match_spec_c` (`COLLISION`, `collision`; FX-C12);
  revision 10 (N7): `Detector::test_program_scope_follows_the_compiled_constant` (with
  `COLLISION_SCOPE_COMPILED = ('teleop', 'program')` a contact in MOVING — for a TRAJ of every `purpose` the arm link
  sends (`program`, `home`, the sync glide's; owner M5 = (a)) — trips at cycle 15 ± 1, the path stops
  and relaxes in place, latch `COLLISION`, event `collision`; with today's `('teleop',)` the same contact in MOVING
  does not trip unless CONFIG added PROGRAM; SETPOINT never trips unless CONFIG adds it).
- **failing test** `GravityModel::test_c_matches_driver_limp_gravity_torques`.
- **risk** high (collision gating — ask-first). **lenses** correctness, delivery, regression.
- **open idea (owner, 2026-11-29): §15 IDEA-B1** — six upgrades of this detector (current as the signal, an inertia
  term, a servo-response tracking stop, lower torque caps, programs in scope, a per-kit fit). Recorded, not folded;
  each is decided with the owner, with the B6 data it names, before this package is built and before B18 freezes
  protocol 1.

#### B17 — V1 teleop lag, Windows soak, the O8 decision; the conditional on-board-teleop branch
- **summary.** `native/bench/b12_teleop_lag_v1.py` (records the arm link's leader samples and follower STATE on the
  slowest available Windows 11 laptop, app minimised; analysed by B02's `teleop_lag.py` → per-joint lag vs the OMX
  teleop-lag baseline OMX-LAG), `b13_windows_soak.py` (2 h: link stalls > 100 ms, COM disappearances, selective-suspend events, board
  `link_lost`/`teleop_lost` counts), the per-mode acceleration table, and `native/bench/decisions/O8.json`. **The
  acceleration rule (revision 6, MD5; it replaces revision 4's „teleop stays `Acceleration 50` unless the lag record
  needs more"):** 50 in every mode until X1 and X8 are in; then 254 in TELEOP and SETPOINT together if X1 finds a
  `vc`-like planner and X8 passes, with the owner's sign-off (D-B8 amended); otherwise 50 (appendix protocol §5.2).
  Revision 10 (owner OD-E6, 2026-12-11): and only once B14's C1 is in force and the chunk-join fix is in (F2: the shared `chunked_publish` starts every chunk after the first at the previous goal, on `main` for both products — built on `fix/dpr-motion-joins`, `d334791c`, not merged when this was written; spec C's C6-01b then sends one message per move in the app)
  — at 254 a join's goal jump becomes a 2.6× acceleration knock
  (reviewer E's D2: 10.5 against 4.0 rad/s²).
  Teleop at 254 with the tracker only after X1 and the owner's sign-off (MD6). This package's bench session also runs
  **X3** (replay parity: 10 teleop episodes, their actions replayed as inference rows through the cloud schedule) and
  **X12** (the real leader's noise at rest and moving, the relay's delivery jitter on the slowest laptop; revision 10, OD-E4: for both of B14's tick sources side by side, reviewer E's BC-4) with their
  bars (appendix proofs §2.1): X12 sets the relay's `v_ff` EMA and checks the 30 ms TELEOP rule, X3 re-derives the
  per-joint tracker limits from V1 recordings (MD8).
  **Conditional on the O8 trigger** (the V1 lag bar fails on the slow laptop and the owner confirms): firmware
  `BP_FEATURE_ONBOARD_TELEOP` per appendix protocol §5.6 (leader ids 11–16 on the HAT bus; 12-servo cycle; on-board
  mapping from the generated leader table; the write mask structurally excludes 11–16; the STATE extension block
  carries the leader positions and the mapped action with the same board stamp; the handover bound of B14's C1
  (0.30 rad while every cell is 50; revision 10) checked on board at MODE TELEOP_ONBOARD; revision 6: the goal is the mapped leader tick, and with `BP_TRACKER` on the tracker follows it
  with `v_t` = EMA 0.5 of the on-board `action_tick` differences and brakes after 3 failed leader reads, appendix
  protocol §5.6) and the arm-link switch (no leader COM port). **Since the owner's leader decisions of 2026-12-12
  (7.4 V class C001 leader servos, §17)** the leader's chain reaches the HAT's 12 V bus only through a leader bus cable with a
  small 12 V → 6 V step-down (≈ 1 A) in its power line, data and ground straight through, keyed or coloured at its
  HAT end (a plain servo cable from the leader to the HAT must never be used); the leader's adapter, USB cable and 6 V
  supply are then left out; the O8 runbook says „connect the leader only with the 12 V off", and B2d gains its O8
  variant (appendix proofs §2); `O8.json`'s cost column names the cable and its ≈ 0.2 A from the follower's supply
  (`LEADER-DESIGN-O4.md` §8.2). Which HAT connector takes the cable is read off the board at the bench.
- **dependsOn** [B02, B09, B14] (B09: V1-LAG and the conditional on-board teleop run on the HAT firmware, FX-B6).
  **externalGates** owner bench runs; the OMX teleop-lag baseline (OMX-LAG, B02) and the approved lag bar; the O8
  trigger confirmation; X1 and X8 recorded before any `Acceleration` cell moves (MD5); X3 and X12 (revision 6); the
  built O4 leader past its own benches (owner 2026-12-12: no stand-in second V1, so V1-LAG, X3 and X12 run on the
  leader of `LEADER-DESIGN-O4.md` once its build sequence §11.2 steps 1–7 are done; §17).
- **layers** native-bench, native-firmware (conditional), native-armlink (conditional), tests. **files.may**
  `native/bench/**`, `robotis_ai_setup/tests/test_native_bench_v1_lag.py` (revision 10, its failing test), and only if O8 triggers: `native/firmware/**`, `native/armlink/**`, `native/protocol/**`,
  `robotis_ai_setup/tests/test_native_onboard_teleop*.py`. **files.mustNot** `COMMON_MUSTNOT`, `tools/**`.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_bench_*.py' -v`; if
  triggered, `… -p 'test_native_onboard_teleop*.py' -v`.
- **acceptance** unconditional: lag and soak records with the approved bars and the O8 decision file. Conditional:
  `test_native_onboard_teleop.py::NeverWritesLeader::test_no_write_to_ids_11_to_16` (12-servo sim bus, 10 s of on-board
  teleop: no WRITE addressed to 11–16 and no SYNC_WRITE block for them); `Proximity::test_refused_beyond_030_rad`.
- **failing test** (revision 10: B02 already provides `test_native_bench_teleop_lag.py::KnownLag::test_recovers_37ms`,
  green since B02, so it cannot fail before this package) `test_native_bench_v1_lag.py::ArmLinkSamples::
  test_a_known_37ms_lag_from_arm_link_samples` (synthetic arm-link records — `I_LEADER` actions and `I_FOLLOWER`
  STATEs with their board and arrival stamps, the follower 37 ms behind the leader on every moving joint — folded by
  `b12_teleop_lag_v1.py` and analysed by B02's `teleop_lag.py`: 37 ± 1 ms per joint; fails today:
  `b12_teleop_lag_v1.py` absent); the conditional failing test above. Revision 10 (OD-E5): `O8.json`'s criteria
  name, beside the lag, on-board teleop's non-lag gains (one clock for leader and follower stamps, one CH343 port and
  adapter fewer) and its cost (a leader fault on the follower's bus).
- **risk** high. **lenses** correctness, delivery, regression.

#### B18 — Seam freeze: board protocol 1 and arm-link IPC 1
- **summary.** Set `BP_PROTOCOL_VERSION = 1` (the first frozen firmware announces `proto_min = 1`; nothing before it
  is ever accepted, FX-A4), `IPC_VERSION = 1`; render `native/protocol/FROZEN-1.json` (per message type: family, id,
  direction, field list with types and offsets, fixed/extensible, ACK deadline; the codes table with the `displayed`
  flag; the `schema_hash`; sha256 of each); `test_native_protocol_frozen.py` now has all three milestone parts active
  (`FrozenAtB01`, `FrozenAfterP7`, `FrozenAtB18`) and fails on any change of a v1 layout or code unless the version
  increments and v1 stays decodable (N−1); copy §8 of this spec to `native/SEAM.md` with the resulting numbers (STATE
  rate measured, bars); `codec_v1.json` kept forever; the `test_native_*` suite time measured on CI and recorded
  (§3's „≤ 6 minutes" is out of date, see there; FX-E3). **Revision 6 (MD2):** the frozen SETPOINT is the F 32 layout with `v_ff` and `span_us`
  (appendix protocol §3.2), and the board's report of its `BP_TRACKER` switch is part of the frozen schema, so the
  tracker can be switched on after X1 without a protocol version; a field missed here is added only as an append-only
  SETPOINT2 (a new type id) under the N / N−1 rule. **Revision 7:** HELLO_ACK `features` (bit 0 `BP_TRACKER`,
  bit 1 `BP_FEATURE_ONBOARD_TELEOP`; a bootstrap field, frozen with HELLO_ACK at B01),
  CONFIG key 4 `TRACKER_SCALE_PCT`, the `setpoint_refused` rule numbers (0–5) and `I_SETPOINT`'s slope fields are
  part of protocol 1 and IPC 1. **Revision 11 (B14's verification, MINOR-8):** before the freeze, split the schema
  hash: the board family alone in the board's hash, an IPC hash of its own carried in `I_HELLO` — then move B14's op
  layouts (`ipc.py`) and the sentence parameters into the IPC part, and give `superseded` (today `ok` with `detail` 1:
  not executed, no `traj_done` follows) a non-displayed code of its own; none of that may touch the firmware's
  generated files or its hash.
- **dependsOn** [B10, B11, B15, B16, B17] (B12 deferred, owner Q7 2026-12-15). **externalGates** Phase-2 and Phase-3 sign-offs recorded (ported guards,
  link loss, runaway, tracking, collision + O10, teleop lag/O8, update path, LEADER-LIMP).
  **releaseGate (not a merge gate) `OWNER-FW-CI`** (Q-B1, D-B18): when B18 merges — the protocol is then frozen and
  the next firmware step is a pilot image — the build session puts the question to the owner: "add a
  `native-firmware` job to `ci.yml` (container build with `--check-repro --map-check --check-key --qemu-vectors`, 10⁷ fuzz executions
  per run, the guard vectors under QEMU) before the first pilot firmware?" (FX-F4) and records the owner's verbatim
  answer as
  `native/bench/signoffs/OWNER-FW-CI-1.json` (appendix proofs §1.3). A yes becomes its own work package (an ask-first CI
  edit, never folded into this one); a no or a "later" keeps firmware builds local and on `spike/*` branches.
  `sign_release.sh --channel pilot` (B10) refuses until the file exists, so the first pilot firmware — spec C's
  `B-FIRMWARE-ARTIFACT` for a pilot — cannot be made without the question asked, while the seam freeze itself (spec
  C's `B-PROTOCOL-FREEZE`) never waits for it. The first pilot signing, the first release-signed `prod` → `prod` update
  on the HAT and the upload follow as release gate `PILOT-FW-1` (§4).
- **layers** native-protocol, native-armlink, tests. **files.may** `native/protocol/**`, `native/armlink/**`,
  `native/SEAM.md`, `native/firmware/core/generated/**`, `native/bench/signoffs/OWNER-FW-CI-*.json` (from the owner's
  message only), `robotis_ai_setup/tests/test_native_protocol_frozen.py`.
  **files.mustNot** `COMMON_MUSTNOT`, `tools/**`, `.github/**` (a `native-firmware` job is its own WP after a yes).
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_*.py'`; `python3 native/protocol/render.py --check`.
- **acceptance** `FrozenLayouts::test_v1_layouts_unchanged`; `NMinusOne::test_rule_is_documented_for_v2` (a v2 must
  keep v1 decodable; there is no v0 to accept, FX-A4); `native/SEAM.md` equals §8 with measured numbers filled in; the
  recorded suite time is within budget; the merge report puts the
  `OWNER-FW-CI` question to the owner (its answer, once given, is the only file this WP may add under
  `native/bench/signoffs/`; until then B10's `PilotGate` refusal holds).
- **failing test** `FrozenLayouts::test_v1_layouts_unchanged` (fails today: no FROZEN file).
- **risk** high (wire contract freeze). **lenses** correctness, delivery, regression.

#### B19 — Documentation
- **summary.** `CLAUDE.md`: topology rows for `native/`; a new section "The native arm kit (firmware + arm link)"
  stating the invariants of §6 in present tense with symbols — among them the restart latch, the BOOT-key stop, the
  idle torque-off after 300 s without a heartbeat (from the later of the last heartbeat and the last successful
  ENERGISE, revision 9), the out-of-band runaway rule, signatures on update only, the
  pre-connected IPC pipe; the corrections of §11 (C1, C3) applied; "Common commands"
  gains the native test commands, the firmware build and the fuzz run; "When to ask the user" gains: flashing a HAT,
  signing firmware and provisioning through the board (the owner does both with his offline keys; no agent ever holds
  or asks for a private key, `native/KEYS.md`), the PASSTHROUGH unlock, changing the idle torque-off time or the
  BOOT-key rule (Rule §2, owner R4/R5), moving the ESP-IDF line, any ci.yml job for `native/` (asked at `OWNER-FW-CI`).
  The new section also states: the leader is provisioned structurally limp (`Max_Torque_Limit 0`) and the arm link
  refuses one that is not; new kits are provisioned over USB before SW1 is glued (R1). `docs/CLAUDE-CHANGELOG.md`: dated
  narrative (2026-11-25 → completion, the owner answers Q-B1…Q-B4 and R1–R5, the revision-4 fold), measurements of §12
  and the bench records. `docs/KNOWN-ISSUES.md`:
  bench gate status (B1–B13, RG-H1, VR, LEADER-LIMP), spike results, open O4/O5/O8/O10, the `OWNER-FW-CI` answer,
  residuals of §6.2, the UNFENCED items.
- **dependsOn** [B18]. **externalGates** [].
- **layers** docs. **files.may** `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md`, `native/README.md`.
  **files.mustNot** everything else.
- **testCommands** `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_supabase_056.py' -v` and
  `… -p 'test_deploy_approval_gate.py' -v` (both read `CLAUDE.md`; the second needs `pyyaml`, as in CI) and full regression.
- **acceptance** every symbol named in the new CLAUDE.md section exists (grep); C1/C3 sentences replaced; no line
  numbers cited.
- **failing test** none (documentation).
- **risk** medium (it restates safety rules). **lenses** correctness, regression.

### 3.4 Spike branches (pre-approved pushes; no merge, tag or deploy)

- Branch names: `spike/platform-<yyyymmdd>-<n>`, `spike/stack-<yyyymmdd>-<n>`, `spike/sandbox-<yyyymmdd>-<n>`,
  `spike/all-<yyyymmdd>-<n>`. Each = `main`'s head once round 1 has merged (revision 9; before, the feature
  branch's head) + **one** commit that STAGES the draft: `python3 native/spikes/github/stage_workflow.py
  .github/workflows/windows-spikes.yml` writes a copy whose every `uses:` carries the repository's one current pin
  for that action, read from `.github/workflows/*.yml` (review CI-R2, decision 18: Dependabot updates only
  `.github/workflows`, so the draft's own SHAs go stale and never run as written); zizmor and actionlint run on the
  staged copy before the push (message `spike: enable the Windows spike workflow (never merge)`).
- No other workflow fires on a `spike/**` push (CONFIRMED by reading every trigger, §12 P17). Never open a PR from a
  spike branch (supabase-migrate.yml's `pull_request` jobs would wake).
- Pushing a workflow file needs a token with the `workflow` scope. Runner `windows-2025` (Windows Server, not Windows 11
  client: results are indicative; the school PC is authoritative). Private-repository minutes are billed (Windows ×2); revision 9: the repository is public on 2026-12-11, so the
  runs cost nothing — check the visibility before the push (decision 16).
- Results are copied by the build session from the artifacts (kept 3 days) into `native/spikes/results/github/` —
  revision 9: in a follow-up PR from `main` — and each spike branch is deleted once its artifact is downloaded.

---

## 4. Ordering summary

Dependency graph (an edge X←Y means Y merges before X; ids are names, not an order — B02 waits for B01 and B06, and
B10 for B14; revision 4 adds B07a and B13a and makes the hidden edges explicit, FX-B6; revision 8 adds B02←B01; the
graph is acyclic):

```
B01 ── B07a ─┬─ B03 ────────────┐
             └─ B07 ──┐         │
B06 ──────────────────┴─ B08 ───┴─ B09 ─┬─ B12
B01, B06 ── B02            │            ├─ B15
                           │            ├─ B10 ←─ B14       B11 ←─ B10, B02, B06
                           └─ B13a ─ B13 ─ B14 ─┬─ B16
                                                ├─ B17 ←─ B02, B09
                                                └─ B10
B04 ── B05          (B04 depends on nothing)
B10, B11, B15, B16, B17 ── B18 ── B19      (B12: deferred, owner Q7 2026-12-15)
```
Edge list (authoritative): B02←B01,B06; B03←B01,B07a; B05←B04; B07a←B01; B07←B07a; B08←B06,B07a,B07; B09←B03,B08;
B10←B09,B14; B11←B02,B06,B10; B12←B09; B13a←B08; B13←B13a; B14←B13; B15←B09; B16←B14; B17←B02,B09,B14;
B18←B10,B11,B15,B16,B17; B19←B18 (B12←B09 deferred). Roots: B01, B04, B06.
B01, B04 and B06 can start at once; B02 after B01 and B06 (B01's `reference_paths.py`, B06's shared arm cases) — its
X7 part (revision 7, MD14: measured on today's product now) after B01 alone, as a commit of its own —, B07a after B01. The Phase-1 gate
(records, approved bars, decided fixes of B02–B05) is an external gate of B09; nothing from B09 on is merged before it
closes. The owner's keys (`OWNER-KEYS`) gate B10 (owner R2: no key is needed for B03's unsigned `diag` flash);
`OWNER-FW-CI` gates the first pilot signing, not any merge. After it, release gate **`PILOT-FW-1`** (no WP, no merge):
the first `sign_release.sh --channel pilot`, one `prod` → `prod` update on the HAT with that release-signed image (the
first time the release key signs anything), the committed `SIGNED-MANIFEST.json` and the owner's upload — spec C's
`B-FIRMWARE-ARTIFACT`. **21 work packages.**

---

## 5. What this round does not do (and what would bring it in)

| Not done | Trigger |
|---|---|
| The engine, React changes, the System page, installers, the self-updater, signing of Windows binaries | Spec C |
| A custom board or carrier board (fuse, reverse-polarity protection, one USB socket, a status LED, a dedicated stop input) | **Before any sale** (FX-F3, owner at that gate): the HAT is fine for the pilot; the HAL boundary keeps a carrier cheap |
| A dedicated stop button | None for the pilot: the HAT's BOOT key is the stop-and-hold input (owner R4, in scope) |
| Enabling Bluetooth in a shipped build; the Noise session layer's implementation | B12 proofs + compliance review + owner |
| eFuse burning, secure boot, flash encryption | Never on the HAT (owner Q4) |
| Wi-Fi | Never (owner) |
| A per-cycle step-cap refusal of TRAJ | VR12/B5 shows `Goal_Speed`/`Acceleration` insufficient |
| `Acceleration` 254 in TELEOP/SETPOINT (revision 6) | X1 finds a `vc`-like planner and X8 passes; then the owner's sign-off (MD5); revision 10 (OD-E6): only after B14's C1 and the chunk-join fix (F2 in the shared `chunked_publish`, both products; spec C's C6-01b in the app) |
| The relay clocked by the board's STATE (`RELAY_TICK = 'state'`) — revision 10 | B17's X12/BC-4 shows the timer variant failing and the STATE-clocked one passing (OD-E4) |
| SETPOINT (Cloud-Inferenz) in the collision scope — revision 10 | the owner asks after PROGRAM has run without a false trip (O10's second half; reviewer E recommends it next, IDEA-B1 item 5 kept it off) |
| A planned-contact window in the collision detector — revision 10 | X11's contact legs (the programs' grasps and descends, the hand-guided contact replays) show false trips that the fit cannot remove (N7, M5); ask-first |
| The tracker switched on in a shipped build (built and verified in B08, off) | X1's rule (`none`-like → on; `vc`-like → on if E0 fails X4, else only with X12 ≤ 1 tick and a clean X11) and the owner's sign-off (MD6) |
| The tracker brake for MODE HOLD instead of HOLD_COMMANDED | X1 finds `none` and the owner prefers the softer stop (MD7) |
| A tempo cap near the tower, MOVING at `Acceleration` 254, or a dynamics term in the tower guard's allowance | X7 fails (MD14); each ask-first; MOVING at 254 also only after the chunk-join fix (revision 10, OD-E6: F2 in the shared `chunked_publish`), and with reviewer E's m5 in view: MOVING's points are a 30 fps quintic sampling that the board interpolates linearly at 100 Hz, so at 254 the commanded velocity steps every 33 ms — generate MOVING at 100 fps (or carry velocities) before that cell moves |
| A damped release (servo damping mode) in any variant, the B8 bench | Dropped (owner R5 replaced it by the idle torque-off). Trigger: the owner asks for a damped release again |
| On-board teleop | O8 trigger (B17) |
| A ci.yml job for `native/` (container firmware build, 10⁷–10⁸ fuzz) | Not now (Q-B1, conductor, 2026-11-25). The owner is asked again at release gate `OWNER-FW-CI` (when B18 merges) before the first pilot firmware, and `sign_release.sh --channel pilot` refuses until the answer is recorded; a yes is its own WP |
| An OMX train-and-run baseline (a paid managed training, Cloud-Inferenz trials) | Never this round (owner Q-B4 = skip). The V1's train-and-run success bar is the owner's judgement at the trial gate. Trigger: the owner asks for a measured comparison |
| The S14 WSL-export spike | Dropped with the data import (owner Q-C3). Trigger: Q-C3 reversed |
| A key-rotation release | Possible since R2 (the key lives in the app, §12 P42): a signed update carries the new key (§10). Trigger: a compromised key, or the owner's choice |
| The next ESP-IDF line | Before v6.1's end of support (≈ 2029-02) or a security fix v6.1 does not get: its own WP that re-runs §12 P42–P44 on the new digest |
| Espressif QEMU runs of the whole firmware image (the guard vectors already run under QEMU, FX-B4) | HIL turnaround becomes the bottleneck |
| HOME changes | RG-H1 → owner (D49); not in spec B |
| The lighter leader's mechanics (O4), the wrist camera (O5) | Design tasks; software needs listed in appendix proofs §4. O4 is decided (owner, 2026-12-12, `LEADER-DESIGN-O4.md`; §17): its CAD and springs are built outside this spec; O5's camera is chosen (the Innomaker U20CAM 720p), its mount is the owner's design |
| Changes to today's driver/WSL product | `release/2.41` (spec A) |
| iPad remote / BLE control | O1 + the Bluetooth track |

---

## 6. Invariants and their fences

### 6.1 Fenced
| Invariant | Fence |
|---|---|
| Boot writes nothing; the board never energises on its own | B08 `BootIsReadOnly` (CI) + HIL P5 (bench) |
| A boot that adopts a torqued arm latches `RESTART_HOLD`; nothing in flight moves the arm until the host clears it; the held goal is register 42 clamped into the window | B08 `BootIsReadOnly`, `Adopt` (CI) + HIL reset-during-motion |
| No goal write to a limp servo, except ENERGISE's seed (`Goal = Present` before the enable) | B08 `NoGoalToLimp` (CI) + HIL |
| No motion is started without a fresh heartbeat of the current session | B08 `LinkStale` (CI) |
| The BOOT key stops and holds in every mode that moves; the latch is cleared only by the host and never while the key is pressed | B08 `StopKey` (CI) + HIL |
| A torqued arm is switched off 300 s after the later of the last heartbeat and the last successful ENERGISE, never while heartbeats flow; a servo that refuses is asked again once a second (revision 9) | B08 `IdleTorqueOff` and `test_native_kernel_fences.py` (`IdleFromTheLaterOfHeartbeatAndEnergise`, `IdleRetryOncePerSecond`) (CI) + HIL + RG-H1 long hold (bench) |
| Every torque-off is read back and repeated once; a failure is reported, never silent | B08 `TorqueReadBack` (CI) |
| A stop never divides by zero; the stop distance stays within v²/(2A) + one cycle | B08 `test_native_executor_vectors.py` (the PATH_DECEL `stop` family, CI; the stop formula is B08's, not a ported guard) |
| Flash is written only in idle states; the monitor never restarts the chip because of a flash operation or in PASSTHROUGH/UPDATE | B08 `FlashRule`, B09 `FlashOnlyFromTheLinkTask` (CI) + HIL |
| The PC never writes the leader bus | B13 AST fence + B14 `LeaderNeverWritten` (CI) |
| Register 40 receives only {0,1} in every variant (never 2 or 128 anywhere) | B07a vectors + B15 `Reg40::test_no_variant_writes_2` |
| Every ported guard equals today's driver — on the host and on the board's CPU | B07a/B07 full-domain vectors (decoded values −32767…32767) + mutants, also `-funsigned-char`; `build.sh --qemu-vectors` (container; required by `PilotGate`); B08 choke-point bytes |
| The runaway guard never trips on a legal state and trips on every seam crossing in time | B15 `runaway` vectors + mutants 14–16, 18, 19 (CI) |
| The PROBE frame is not a Feetech packet | B01 golden bytes |
| No eFuse-burning option; no boot-time signature check (R2) | B03 config test |
| Never downgrade via DFU (per variant); a rolled-back build is never re-installed; another variant is refused | B10 tests |
| A roll-forward is installable from every fault state and from a firmware two protocol versions behind | B10 `NeverDowngrade::test_dfu_from_provision_fault`, `Session::firmware_two_behind_is_updated` |
| The passthrough admits exactly the provisioning tool's registers; its nonce never repeats; it unlocks in PROVISION_FAULT | B10 `Gate`, `Rules`, `Nonce` (CI) + HIL nonce run |
| No private key in the repo; no CI run signs or provisions | B03/B10 `test_native_keys.py` + `ci.yml::secret-scan` (gitleaks, full history) |
| A signing or provisioning key never leaves the owner's medium: refused under CI, refused inside the work tree, used only by the host `openssl`, never logged or handed to a container | B03 `test_native_hat_a_signing.py::Custody`, B11 `AuthorityKey` |
| No pilot firmware before the owner's CI answer; a pilot image is reproducible, radio-free, built with the committed key and newer than every release | B10 `test_native_hat_a_signing.py::PilotGate` |
| The committed release public key is the one compiled into the app, and the bootloader carries none (no boot verification, R2) | `build.sh --check-key` (local; recorded in `BUILD-MANIFEST.json`, checked by `PilotGate`) |
| The leader is provisioned structurally limp (`Max_Torque_Limit` 0 written, read back, never an option) | B11 `LeaderRole` (against the simulator's factory 1000) |
| A leader that is not limp (registers 16, 48, 40) is refused before PREPARE and never repaired | B13 `LeaderFingerprint` |
| A follower provisioned with the leader's value never boots | B07 `probe` vectors (`Max_Torque_Limit` 0 on each id → `max_torque`) |
| The arm link stops teleop on engine silence; teleop never auto-resumes | B14 tests |
| Nothing can connect to the arm link's IPC; a silent peer blocks nothing | B14 `Ipc` (POSIX, CI) + S11/S12 (Windows) |
| A follower sample with a missing servo never reaches the engine | B14 `Partial` (CI) |
| The arm link's outbound side never blocks its readers or the relay | B14 `Outbound` (CI) |
| The leader bus cannot send anything but PING/READ/SYNC_READ | B13 `LeaderBusHasNoWritePath` (AST + runtime) |
| The radian↔tick seam equals the driver within 1 tick; `traj` accepts exactly what the driver's `_trajectory_cb` accepts | B13 `DriverParity` (spec C's real rail fixture + 13 synthetic cases) |
| No board heartbeat without an engine heartbeat; setpoints dropped while the engine is silent | B14 `Heartbeat`, `EngineSilence` |
| Only HEARTBEATs feed the board's link watchdog; SETPOINT survives action gaps of any length while they flow and latches 1.0 s after they stop; TELEOP also needs the relay stream; MODE switches move nothing and set no latch | B08 `LinkWatchdog`, `SetpointMode`, `ModeSwitch`, `TeleopWatchdog` (soft board, CI) |
| `heartbeat()` / `setpoint()` never block or raise; a gone arm link answers `False` at once | B14 `test_native_armlink_client.py` (POSIX, CI); Windows by spike S11 |
| Revision 6: a SETPOINT is validated (R0–R4) before it replaces the current frame, no accepted target or written goal leaves `W_j`, the generator interpolates a row forward from its arrival stamp and never lets an older frame replace a newer one; with `BP_TRACKER` the tracker never swings back on a stale stream and its goal never steps at the band edge | B08 `RowInterpolation`, `ArrivalOrder`, `ValidateFields`, `ModeEntryNoMotion`, `BrakeNoReturn`, `EdgeNoClamp`, the `setpoint_validate`/`generator`/`tracker` vectors and mutants M-T1 … M-T5 |
| Revision 7: every integer family (ported guards, `stop`, `generator`, `setpoint_validate`, `tracker`, `runaway`) gives the host runner's hash on the board's CPU; `core/` uses only fixed-width integer types | B09 `QemuCoversEveryIntegerFamily`, B08 `CoreFixedWidthTypes` (CI) + `build.sh --qemu-vectors` (container; required by `PilotGate`) |
| Revision 7: an engine setpoint is clamped like the driver's `_write_targets` and never refused for a near-limit value; a slope the board would refuse becomes a rest frame, never a dropped row; a frame outside its mode, or from before a MODE entry, never moves the arm | B13 `test_native_armlink_setpoint_convert.py`, B14 acceptance 7, B08 `FrameOutsideMode`, `ReentryDiscardsFrame` (CI) |
| Revision 7: the teachers' tracker limit only tightens, changes nothing inside a mode, and never touches the stop limits | B08 `TrackerScale` (CI) |
| The rail fixture is read strictly in C's shape and covers APPEND, single-point and limp messages | B13 `DriverParity::test_fixture_shape_is_strict`, `test_fixture_covers_the_parity_kinds` |
| A pilot firmware C embeds is byte-identical to its manifest and verifies under the committed release key | B10 `ReleasesLayout`, `test_native_fwcheck.py` (CI); C7-01 calls `fwcheck` at build time |
| A backlog received after an engine stall keeps its spacing under the §8.7 mapping | B14 `BacklogSpacing` |
| Every B reader of a driver/tool file takes its path from `reference_paths.py` | B01 `test_native_reference_paths.py` |
| Generated files are current | `render.py --check` via B01 test |
| Protocol 1 never changes silently | B18 frozen test |
| Today's driver is untouched | `files.mustNot` + `test_feetech_*.py` unchanged |

### 6.2 Unfenced (named on purpose)
- **No radio code linked in `prod`**, **bit-identical rebuilds** and **the guard vectors on the board's CPU** are
  checked by `build.sh --map-check` / `--check-repro` / `--qemu-vectors`, which CI does not run (Q-B1: no container job
  before `OWNER-FW-CI`). They are fenced on the release
  path instead: `sign_release.sh --channel pilot` refuses an image whose `BUILD-MANIFEST.json` lacks a passed check
  (B10 `PilotGate`). Unfenced in CI; fenced at the one step every pilot image passes.
- **The leader's power-on copy 16 → 48** (`Torque_Limit` starts at `Max_Torque_Limit`) is a vendor behaviour the
  simulator only mirrors; LEADER-LIMP proves it on the real servo once, and B13's fingerprint re-reads register 48 at
  every PREPARE.
- **Bus-task timing** (no missed cycle, jitter) exists only on hardware (B1, B11 bench).
- **SW1 glued after provisioning (R1), XT60-only supply (the HAT's 5.5 × 2.5 mm DC jack and its screw terminal stay
  unused; the leader's Adapter (A) has a 5.5 × 2.1 mm jack and no XT60), inline fuse** are kit assembly facts
  (`KIT-ASSEMBLY.md`); firmware only names `board_bus_silent`, discovery `port_silent` / `unconverted_follower`.
  **The leader's own supply (owner, 2026-12-12; `LEADER-DESIGN-O4.md` §8.1)** is one too: a regulated 6 V 2 A supply
  with a 5.5 × 2.1 mm barrel plug, only into the leader adapter's jack (its screw terminal stays empty; jumper B =
  USB), so the follower's 12 V XT60 supply fits no leader input (that of a V1 on the plain
  adapter does: the same plug, 12 V); the HAT's own jack, which would loosely take the
  leader's plug, gets a blanking plug; both supplies are labelled with their board. Software sees a wrong leader
  supply only through the leader's `Present_Voltage` READs (B11's refusal, appendix protocol §6.5's `voltage`).
- **DTR/RTS behaviour on real Windows drivers** (S13b/B3) and **F3 goal-write auto-torque** (B7) are bench facts;
  the simulator only mirrors the recorded outcome.
- **The HAT's own circuits (revision 7, CONFIRMED by the Waveshare schematic and wiki, §12 P49)** are assembly facts no
  code can fence: the supply inputs XT60 (H1), the 5.5 × 2.5 mm jack (DC1) and a DG128 screw terminal (J1) are all
  fitted and wired in parallel to the servo rail, with no fuse and no reverse-polarity protection on the board (a
  reversed supply forward-biases the LL4148 across the rail; the buck's input has only an SMAJ26CA TVS; the wiki
  rates the input 9–25 V, "must match the servo voltage") — hence the kit's inline fuse and XT60-only rule; the
  RS-485 terminal (P1: A, B, the servo rail, GND) shares the bus TX and RX and must stay empty; the HAT must not sit
  on a Raspberry Pi or anything that drives the header's GPIO14/15, which are wired to the ESP32's UART0 (the host
  link) without a switch; the ESP32 is powered from either USB socket's VBUS as well as from the 12 V rail's buck,
  so with only USB plugged in the board runs and reports `board_bus_silent`, and with only 12 V it runs on without
  the PC (the watchdogs and the idle torque-off depend on exactly that); the RESET key (S2, EN) sits next to the
  BOOT key (S1, IO0) — a press of RESET reboots the board, which adopts the held arm and latches `RESTART_HOLD`
  (the HIL reset-during-motion item covers it); the only LEDs are the power LED and two RS-485 activity LEDs driven
  by the bus lines themselves.
- **The soft board and the simulator never ship**: B13 fences imports; spec C's packaging must exclude
  `edubotics_devboard` (spec C to fence).
- **Where a limp V1 falls after the idle torque-off (R5)** is not fenced: the owner accepted that it may fall back
  toward the tower; RG-H1's long hold records the fall from HOME, the observation pose and a far reach (appendix proofs
  §2). The board cannot plan a glide, and nothing on the board knows the tower.
- **The BOOT key's wiring** (IO0 to the key and the auto-program transistor only, plus two 10 kΩ pull-ups R2 and R6;
  the schematic's `CSI_MCLK` label on IO0 is a dangling net name) is CONFIRMED by the schematic (revision 7, P49) and
  proven once on the board by the HIL item; a foreign program asserting DTR alone reads as a press (a hold and a
  latch, never motion: DTR asserted with RTS released turns on VT2, which pulls IO0 low).
- **True randomness of the challenge nonce and `boot_id`** rests on `bootloader_random_enable()`; the HIL run (1 000
  challenges over 20 reboots) checks for repeats, not entropy.
- **Spec C's heartbeat is a 20 Hz timer in its own callback group on the main executor, gated on `_sensor_alive_mono`
  being < 0.25 s old, never from the default group or a free-running thread** (§8.5) — fenced in spec C; B fences only
  the arm-link half (B14). That arm-link and engine `time.monotonic_ns()` are one clock on **Windows** is S11's proof.

---

## 7. What this machine cannot prove (and which WPs depend on CI or hardware)

| Item | Why | WPs whose real proof is elsewhere |
|---|---|---|
| Anything on Windows (AppContainer, timers, MSMF, CH343 drivers, file semantics) | macOS host; no pwsh | B04, B05 (GitHub `windows-2025` + school PC), B13/B14 Windows parts (B17) |
| Anything on the robot (bus timing, F3, power, collision maps, link loss, the BOOT key, the idle torque-off and the limp fall, OTA power cuts) | no hardware access | B02, B03, B09, B10, B12, B15, B16, B17 (owner bench) |
| libFuzzer on macOS | Apple clang has no fuzzer runtime (§12 P13) | B01 fuzz runs in the Ubuntu container, locally or on a `spike/*` branch (no CI job, Q-B1) |
| amd64 firmware build reproducibility | arm64 host (the probe built on arm64; amd64 emulation here unprobed) | B03 (`build.sh` on an amd64 Linux host; no CI job before `OWNER-FW-CI`, Q-B1) |
| Signing with the owner's real keys | they never come near this machine (Q-B3) | B10 (R2: B03 needs none): only the owner's runs; CI proves the refusals and the DER conversion, `--self-test` the pipeline with throwaway keys |
| `python-tests` on Python 3.12 with CI's pins | local python3 is 3.14.5 | every WP (CI) |
| The server suite with xdist | `pytest-xdist` missing in the local env (§12 P4) | not used by spec B |

Per work package — what CI (or the local container) proves, and what only the bench or a Windows run proves:

| WP | Proven in CI / container | Proven only at the bench / on Windows |
|---|---|---|
| B01 | codecs, golden PROBE, robustness, vectors; fuzz in the container | — |
| B02 | bench code equals the driver's bytes on a fake bus; analyzers | every Phase-1 record (RG-H1, B2, B7, B9, VR, OMX-LAG) |
| B03 | config fences (no boot verification), diag read-only on the host core; boot id, update-only session, schema hash; signing custody refusals, DER conversion, key fence; image build + repro + map + key-in-app-only + QEMU vectors (container, local) | the unsigned diag flash; B1, B3, S13c on the HAT |
| B04 / B05 | workflow and harness fences | every spike (GitHub `windows-2025` + school PC) |
| B06 | simulator vs today's driver and tool | — (B7/B9 refine its defaults) |
| B07a / B07 | every ported guard equals the driver (full-domain vectors + mutants, host and `-funsigned-char`); QEMU vectors (container, local) | the owner's per-guard sign-off waits for B09's HIL |
| B08 | kernel scenarios against the simulator on injected time (restart latch, stop key, idle torque-off, read-back, flash rule); sanitised trace replay | — |
| B09 | static fences; host build of the same core | HIL checklist, B4, B5, B10 |
| B10 | DFU (512-B resume, fault-state installs, update-only session, confirm, rejected builds, variants, 400 ms erases) and passthrough (fault-state unlock, allowlist, nonce, commit delay); key fence; the pilot gate (`OWNER-FW-CI`, manifest checks incl. QEMU) | `OWNER-KEYS`; P7 power cuts on the HAT with bench-key images (the release-signed update is `PILOT-FW-1`, after B18) |
| B11 | tool byte stream unchanged; leader role (Max_Torque 0 written and read back) and board transport on the simulator/soft board | provisioning the built O4 leader (no stand-in second V1, owner 2026-12-12, §17); LEADER-LIMP |
| B12 | `prod` radio-free config | B11 radio jitter |
| B13a / B13 / B14 | board session, discovery, conversion parity, teleop rules, the pre-connected IPC, outbound queue, partial samples — on the soft board, injected time | Windows COM/driver behaviour and the handle-inheritance leg (S11–S13, B13 soak in B17) |
| B15 | runaway and tracking vectors and scenarios; no variant writes 2 | thresholds from B5/VR12/VR14 |
| B16 | gravity model equals the driver's; detector scenarios | B6 load maps, contact force, 30-min soak |
| B17 | lag analyzer; (conditional) no write to 11–16 | V1 lag on the slow laptop, B13 soak |
| B18 | frozen layouts | — (`OWNER-FW-CI` is a release gate, asked at the merge) |
| `PILOT-FW-1` (release gate) | `PilotGate` refusals, `fwcheck.verify_signed_image` | the first release signing, one release-signed `prod` → `prod` update on the HAT, the upload |

---

## 8. Seam contract for spec C

This section is the contract. It is copied to `native/SEAM.md` at B18 with measured numbers.

### 8.1 What is frozen when
| Milestone | Frozen | C may assume |
|---|---|---|
| B01 merged | The framing (COBS, CRC-32/ISO-HDLC, header) and PROBE, PROBE_ACK, HELLO (incl. `host_kind 4`, update-only), HELLO_ACK (incl. `boot_id`, `schema_hash`), HEARTBEAT, ERROR, ACK (FX-A4) | Discovery and the session handshake work against any later firmware |
| B10's P7 recorded | DFU_BEGIN/DATA (512-B chunks)/END/CONFIRM and REBOOT | Update works against any later firmware, also two protocol versions behind (update-only session) |
| B14 merged (B10 adds `firmware_update`) | `ArmLinkClient` method names and semantics of §8.3 (dev IPC version 0.x) | C can build engine step 1 against the soft board; regenerate on each B change |
| B18 merged | Board protocol 1, IPC 1, every code and its German sentence key | Append-only changes, version bumps for breaks; N/N−1 for the board, same-version for IPC |
| Release gate `PILOT-FW-1`: the first `sign_release.sh --channel pilot` (after B18 and `OWNER-FW-CI`), one `prod` → `prod` update on the HAT with that image, and the owner's upload | The pilot firmware: a `prod` image, its committed `native/firmware/releases/<build_number>/SIGNED-MANIFEST.json` and the asset `<asset_name>` in release `<release_tag>` of the public release channel (§8.11) | C's `B-FIRMWARE-ARTIFACT`: `firmware.pin` = that build number; fetch, verify and embed per §8.11; generate the sha256 allowlist from the manifest; no pilot image exists before the owner's CI answer (D-B18) |

### 8.2 Process boundary (revision 4: one pre-connected pipe, FX-E1, D-B21)
- **The station creates the channel.** It calls `multiprocessing.Pipe(duplex=True)` — on Windows CPython creates ONE
  named-pipe instance (`nMaxInstances` 1, `FILE_FLAG_FIRST_PIPE_INSTANCE`) and connects the second end at once (CPython
  3.13 `multiprocessing/connection.py::Pipe`, read 2026-11-29; a process that won the microsecond race would make the
  station's own connect fail, never be connected silently); on POSIX a `socketpair`. It starts the **arm link first**
  with one end, then the **robot tier** with the other, handing each end by handle inheritance (Windows: the handle made
  inheritable and listed in `STARTUPINFO.lpAttributeList['handle_list']` with `close_fds=True`; POSIX `pass_fds`), and
  then **closes both of its own copies** — with them open a dead peer is never seen (§12 P41). No pipe name, no
  listener, no authkey; nothing a third process can connect to; a silent peer costs the arm link its handshake
  deadline and nothing else (P41, against REVIEW-B2's p04 with a `Listener`). **The deadlines** (independent check of
  revision 4): the first `I_HELLO` within `IPC_HELLO_WAIT_S` = 120 s — the robot tier starts after the arm link and on
  a slow school PC its interpreter start and imports (rclpy, numpy) can take tens of seconds, and since nothing else can
  reach the pipe, waiting costs nothing — and a frame, once its header arrived, complete within 2.0 s.
- Entry: `python -I -m edubotics_armlink --ipc-handle <int> [--follower auto|<port>] [--leader auto|<port>]
  [--log-dir <dir>] [--bench]`. The engine side builds `ArmLinkClient.from_handle(<int>)`; the station's own short-lived
  client `ArmLinkClient.from_connection(conn)`. Stdout stays empty; logs are English, rotating, under `--log-dir`.
- Exit codes: 0 after `shutdown()`; 2 bad arguments; 3 the handle is not a usable pipe end; 4 no valid `I_HELLO`
  within `IPC_HELLO_WAIT_S` (120 s), or a begun frame not completed within 2.0 s. A crash is any other code; the board then latches `link_lost`/`teleop_lost`/`setpoint_lost` by mode
  within 1 s and holds (and switches torque off 300 s after the later of the last heartbeat and the last successful
  ENERGISE, R5 as reworded by D1).
- The arm link owns both COM ports exclusively and runs its own threads (two readers, the relay, the IPC reader, ONE
  outbound sender with its bounded queue, FX-E4). It sets its own Windows scheduling (MMCSS for the relay thread,
  power-throttling opt-out for the process: both bits of B14, state 0, read back — revision 7, seam SB1).
- **One engine client per arm-link process; a new client needs a new pair.** The station restarts the arm link and the
  robot tier as a pair (C4-09 acceptance 4c). A scan with the robot tier down, and spec C's R7 fallback (the robot tier
  dead or hung at „Stoppen" / app close: read the fall direction, ask the tower question, torque off), use a
  short-lived arm-link process paired with the station itself; for a hung robot tier the station first ends the
  running arm-link process (the board holds; it latches by mode 1.0 s later, idle HOLD latches nothing) and then starts
  the short-lived one. The board keeps its latches across sessions and processes.

### 8.3 Engine-side API (`edubotics_armlink.client.ArmLinkClient`)
All radians are in follower joint order `joint1..joint5, RL_joint`. Every call returns `Result(ok, code, detail,
sentence_de)` unless noted; `code` is a stable snake_case name from `edubotics_boardproto.codes`; `sentence_de` comes
from `texts_de.sentence(code, **params)`.

**`stops` (2026-12-27, B11; appendix protocol §2):** `energise`, `traj`, `mode`, `clear_latch` and `teleop_on` take a keyword `stops`,
the board's count of its own stops out of the `FollowerSample` the caller judged. Another number than the board's: nothing is done,
`stopped_since`. Left out, it is the newest sample's, which is right for a program that judges and asks in one thread and for nobody
else: the engine's interface (`link_iface.ArmLink`) has it as a required argument, and a test reads `native/engine` for the default.

| Method | Semantics |
|---|---|
| `from_handle(n)` / `from_connection(conn)` | Build the client on the inherited pipe end (§8.2) |
| `connect(timeout_s=5.0)` | IPC handshake (version must equal). The arm link waits at most `IPC_HELLO_WAIT_S` = 120 s for the first `I_HELLO` (§8.2); `timeout_s` bounds only the engine's own wait for the answer |
| `heartbeat(sensor_age_s)` → `bool` | The engine's liveness proof, **§8.5 is the contract**: 20 Hz from a timer in its own callback group, sent only while the sensor loop is fresh. **Never blocks and never raises (§8.9)**: `True` = handed to the client's writer, `False` = the arm link is gone. Each heartbeat that reaches the arm link makes it forward exactly one board HEARTBEAT; silence ≥ 1.0 s ⇒ the board's heartbeat watchdog latches (`link_lost` / `teleop_lost` / `setpoint_lost` by mode) and the arm link stops relaying |
| `energise()` | Board ENERGISE (clear queue → seed → torque → verify), exactly today's `set_torque(True)`. Refusal codes: **physical** `edge`, `wrongway` (never retried; the sentence asks the student to move the joint — the driver's `PHYSICAL_TORQUE_REFUSALS`); **retryable** `read` (the seed read; the driver's `'read'` before any write), `read_after_energise` (the driver's `'read'` after the enable; torque already dropped), `not_probed`, `busy`; **waiting** `provision_fault` (`detail` = the probe sub-code; its sentence is that sub-code's) and `bad_mode` (PASSTHROUGH/UPDATE). **Boot-energise rule (FX-C12, FX-E7):** the engine energises by itself (motionless) once at robot-tier start and once more each time the board's probe heals (`kernel_state` PROVISION_FAULT/BUS_SILENT → LIMP) until the student's first activation, retrying the retryable codes 3 × 1.0 s (`BOOT_TORQUE_ON_ATTEMPTS`, `BOOT_TORQUE_ON_RETRY_S`); after `idle_torque_off` it does not energise by itself. A successful ENERGISE clears `RUNAWAY`, `SERVO_TORQUE_LOST`, `IDLE_TORQUE_OFF` |
| `torque_off(mask=0x3F)` | Always executed. This is also "hand-guide on" |
| `traj(joint_names, points, *, mode, purpose)` with `mode` ∈ {`replace`} (revision 9, review CI-21: the arm link implements `replace` only — the rail's JUMP — and no producer needs a splice or an append; `from_current` and `append` are dropped from the API until one does, and the board's FROM_CURRENT and APPEND flags keep their meaning on the wire) | A rail message exactly as today's `/leader/joint_trajectory`: `joint_names` (any order, any subset), `points = [(t_s, positions), …]` with `t_s = time_from_start.sec + nanosec·1e-9` and `positions` aligned to `joint_names` (may be shorter). **Accepted is exactly what today's V1 driver's `_trajectory_cb` accepts, §8.6**: any finite times (first point > 0, = 0 or < 0, equal or decreasing ones included), missing joints filled from the measured pose at receipt. `replace` reproduces the driver's goal function within 1 tick at every board cycle. Refusals (nothing sent, the running trajectory continues — as in the driver): `non_finite`, `unknown_joints`, `empty_trajectory`, in the driver's order `torque_off` → `bus_fault` → `unknown_joints` → `non_finite` → `empty_trajectory` (FX-C12); plus `time_range` (span > 4 294 s, a deliberate deviation), `traj_too_large` (the encoded message exceeds `IPC_MAX_PAYLOAD` = 1 MiB, refused before sending, FX-A7) and the board's `torque_off`/`bus_fault`/`latched`/`link_stale`/`bad_mode`. A new `traj` drops every unsent APPEND frame of the previous one (FX-C10). Returns after the board ACK of the first frame; `traj_done` arrives as an event |
| `setpoint(q_rad, v_ff=None, span_s=0)` → `bool` | Only in mode `setpoint` (Cloud-Inferenz). Same non-blocking contract as `heartbeat` (§8.9): a latest-wins slot, never queued behind another setpoint. No reply; a refusal arrives as an event. **Revision 6 (MD1/MD2):** `q_rad` is the row the board executes now; `v_ff` (rad/s, follower joint order) and `span_s` the slope to the next row and the time to it — the board interpolates forward `q + v_ff·min(age, span)` from the frame's arrival stamp (appendix protocol §5.4); without them (the old one-argument call) the setpoint is a rest frame, `goal = q`. **Revision 7:** `q` (and the successor `q + v_ff·span`) is clamped exactly like today's driver clamps every sample (`JOINT_LIMITS_RAD`, then `rad_to_command_tick`), so a policy action beyond a joint's limit moves the arm to the limit and is never refused; a slope the board's R1–R4 would refuse (beyond V_j, a span outside 5–100 ms — a model recorded below 10 fps —, a row whose extrapolation would leave `W_j`) is sent as a rest frame at the clamped `q`, never dropped (counted `sp_slope_dropped`). The board's own R0–R4 still refuse a corrupt frame. A far goal is executed as is (Q10, kept while `BP_TRACKER` is off; with the tracker switched on after X1 it is executed through the tracker's limits, MD6). Gaps between setpoints of any length are legal while heartbeats flow (§8.10) |
| `mode(m)`, `m` ∈ {`hold`, `setpoint`} | `teleop` is entered only via `teleop_on()`. Entering and leaving change no goal and set no latch; `setpoint` is refused `latched` after a latch until `clear_latch` (§8.10), and `link_stale` before the first heartbeat of the session. **Every latch set while in `setpoint` or teleop ends that mode** (`collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `stop_key`, `bus_fault`, the watchdogs' own): the board is in HOLD in that cycle with the hold the latch defines, later setpoints are refused `latched`, and in teleop the arm link reports `on_teleop_state(LOST, <that code>)` (appendix protocol §5.5; independent check of revision 4) |
| `stop(kind)`, `kind` ∈ {`path`, `hold`, `hold_measured`} | `path` decelerates along the remaining trajectory; `hold` keeps the commanded goal; `hold_measured` sets goal := measured plus the hang of what the arm carries (appendix protocol §7.4); in `setpoint`/teleop any stop also returns the board to HOLD (no latch) |
| `clear_latch({'collision','link_lost','teleop_lost','setpoint_lost','tracking_stop','runaway','servo_torque_lost','restart_hold','stop_key','idle_torque_off'})` | Clears latched stop states to HOLD; never moves. `stop_key` is refused `stop_key_held` while the BOOT key is still pressed. `runaway`, `servo_torque_lost` and `idle_torque_off` also clear on the next successful `energise()`; `bus_fault` clears itself on the first full read and has no key |
| `config_tighten(key, value)` | `collision_scope_add` ({'setpoint','program'}), `link_timeout_ms` (200–1000), `teleop_timeout_ms` (200–1000), and — revision 7, the teachers' limit of MD8 — `tracker_scale_pct` (20–100, default 100: scales every joint's tracker `V_j` and `A_j` for TELEOP and SETPOINT from the next MODE entry on; never the stop limits, never R1; with `features` bit 0 clear it is accepted and has no effect, so C shows the control only when the bit is set); loosening → `config_loosen`, a value outside the key's range → `out_of_window`. **Sent once per client:** the arm link remembers the tightest value per key and re-applies all of them after every new board session (every HELLO, so after every board boot) before it forwards the next sample or accepts the next request (FX-E8; spec C need not re-send after `boot`). A re-send of an equal value is a no-op (ACK `ok`, nothing changes; appendix protocol §3.2) |
| `teleop_prepare()` → `TeleopPrep(follower_q, leader_action_q, follower_age_s, leader_age_s, leader_ok, code, leader_speed_rad_s)` | Snapshot for the engine's sync-glide planning (floor ladder + tower guard are the engine's). **No leader** (every V1 today, owner R6): returns at once, reads nothing, `leader_action_q = None`, `leader_age_s = None`, `leader_ok = False`, `code = 'leader_absent'`, `leader_speed_rad_s = None`. A mapped leader joint beyond the follower's window by more than the handover bound (B14 C1; 0.30 rad while every cell is 50) → `leader_out_of_range` (FX-E10); a leader that is not limp → `leader_fingerprint` / `leader_torqued`. Revision 10 (B14 C2): `leader_speed_rad_s` is the leader's speed per joint over 20 reads at 10 ms after the fingerprint reads (end to end, see B14), so a PREPARE with a leader takes ≈ 0.2 s more |
| `teleop_on()` | Requires a PREPARE ≤ 10 s ago (else `teleop_prepare_stale`) and abs(follower − mapped leader) within the handover bound on all six joints (claw included; else `teleop_not_synced`); revision 10 (B14 C1): the bound is 0.30 rad while TELEOP's `Acceleration` is 50 or the tracker is on, 0.10 rad at 254 without the tracker; `leader_absent` without a leader. Since 2026-12-24 the first setpoint is held to the same: `ok` means that it arrived and the arm follows. Starts the relay |
| `teleop_off()` | Relay stops; board HOLD |
| `firmware_info()` → `FirmwareInfo` | HELLO_ACK fields (variant, version, build_number, git sha, chip rev, MAC, reset reason, boot count, `boot_id`, ota_state, servos + fingerprint, and — revision 7 — `features`: bit 0 = the board's tracker is compiled on, the one place C learns it, e.g. to show the teachers' limit and to stamp a dataset, MD9) |
| `firmware_update(image, sha256, build_number, progress_cb)` | **Streamed** (FX-A3): progress callbacks, per-type ACK deadlines, its own overall timeout `FW_UPDATE_TIMEOUT_S` = 120 s (worst case ≈ 33 s, §12 P39) — never `REQUEST_TIMEOUT_S`, never on the heartbeat group. Opens an update-only session when the firmware's protocol range no longer overlaps (FX-A2), sends DFU_CONFIRM itself after checking the new build number, one STATE and a probe no worse than before (FX-C16), and reports `dfu_rejected` for a build that already rolled back on this board (FX-C13). Preconditions enforced by the board: **torque mask 0** in LIMP, HOLD, PROVISION_FAULT, BUS_SILENT or MIXED_TORQUE (FX-C2; revision 4's check made it stricter than FX-C2's "idle HOLD": DFU_BEGIN is refused `dfu_state` while any servo is torqued, so an install never runs under a held arm), and by the arm link (not teleop). Consent and "arm laid down" (then `torque_off()`) are the engine's. Added by B10 (which owns `dfu.py`) |
| `read_state_ring()` → list of snapshots | The board's last 10 s of compact state (every variant, read-only, FX-D4): what the board did during a short absence, e.g. while the robot tier restarted. An event older than 10 s — the idle torque-off comes 300 s after the PC left — is known from its latch (`latch_mask`), never from the ring |
| `shutdown()` | Teleop off, ports closed, no torque change |

Callbacks (on the client's reader thread; must not block — copy and queue): `on_follower(FollowerSample)` 100 Hz
(**only for samples in which every servo answered**: a board STATE with `missed_mask ≠ 0` is never delivered — the
driver publishes nothing in such a tick — and is counted in `Health.partial_samples` and `client.stats()`, FX-E2)
(`board_us`, `arrival_mono_ns`, `boot_id`, `cycle`, `kernel_state`, `mode`, `torque_mask`, `latch_mask` (u16), `flags`, `q_rad`,
`dq_rad_s`, `load_frac` (signed, ±1.0 = ±100 % PWM, sign per joint convention as today's `JointState.effort`),
`goal_tick`, `goal_rad`, `status_bits`, `missed_mask`, `last_cmd_id`, `queue_free`, `stops`); `on_leader(LeaderSample)` ≈ 100 Hz
while teleop is PREPARED or ON (`request_mono_ns`, `arrival_mono_ns`, `seq`, `ok_mask`, `leader_tick`, `action_rad` =
**the mapped leader reading before any clamp — the recorded action**, `status_bits`); `on_health(Health)` 10 Hz
(incl. `partial_samples`, `ipc_dropped`);
`on_event(Event)`; `on_link_state(follower, leader, code)`; `on_teleop_state(state, code)` where state ∈
{OFF, PREPARED, ON, LOST} — **the authoritative "teleop is on" for every engine gate**; LOST carries the cause
(`teleop_lost`, `link_lost`, `engine_silent`, `collision`, `stop_key`, `restart_hold`, `leader_lost`). `on_event(boot)`
is delivered before the first sample of a new `boot_id`.

### 8.4 What C may assume / must do
- C may assume: every sample is stamped **at its source, outside the engine** — follower samples carry `board_us`
  (board read completion, monotonic, 64-bit, `cycle` counter for gaps; the epoch restarts on a board reboot, announced
  by EVENT `boot` before the first sample of the new epoch and by a new random `boot_id` in every sample — never by
  `boot_count` or the reset reason, which an EN-pin reset does not change reliably, FX-A6) **and** `arrival_mono_ns`, the transport's stamp of the read that
  completed the frame, taken right after that read returns and before anything is decoded (revision 9, CI-21); leader samples carry the arm link's `request_mono_ns` and `arrival_mono_ns`. Both PC
  stamps are `time.monotonic_ns()` of the arm-link process, the same clock as the engine's `time.monotonic()` (one
  system-wide clock: CONFIRMED on macOS, §12 P26; on Windows QPC, proven by spike S11). So a backlog the engine
  receives late after its own stall keeps its true spacing (§8.7 gives the mapping both specs use). The board writes
  the target generator's goal for the newest setpoint each cycle and buffers nothing beyond that one frame in
  setpoint/teleop mode (revision 6: a row carries its successor's slope, MD1); `traj(mode='replace')` reproduces today's
  V1 driver goal stream within 1 tick at every board cycle; every refusal has a code and a German sentence
  (revision 9: `superseded`, the board client's answer to a frame a newer motion command overtook, is no refusal —
  no code, no sentence, never shown; §8.12); the arm
  link never writes the leader bus; an engine setpoint is clamped like the driver's samples and its row always
  reaches the board (revision 7: a slope the board would refuse is sent as a rest frame); a follower sample with a
  missing servo is never delivered (FX-E2); the board
  holds (never torques off) on link loss, and torques off on its own only after a runaway, a post-energise fault, or
  **300 s after the later of the last heartbeat and the last successful ENERGISE while torqued** (owner R5 as
  reworded by D1; a servo that refuses is asked again once a second; the arm then falls limp where it is); a board restart that
  adopts a torqued arm latches `RESTART_HOLD`, and the BOOT key stops and holds and latches `STOP_KEY` (R4) — the
  engine clears those only inside the student's activation.
- **After `energise()` answers `ok`, the samples keep flowing (revision 7, seam SB4).** ENERGISE runs inside one bus
  cycle (appendix protocol §5.3) and STATE goes out in every cycle of a session (§5.2 step 6), so the samples never
  pause across it. A joint the seed left outside its window is pulled in by the servo's own goal clamp at the seed's
  `Goal_Speed` 200 (steps/s; a claw 300 ticks out takes about 1.5 s), and the following samples show that movement.
  A C-side wait for the readings to settle — today's `FeetechArmNode._reading_after_pull_in`, which spec C's C4-09
  calls with an adapter doing one arm-link read per poll — therefore converges as on today's driver (B14 acceptance 9).
- **The leader** the arm link accepts is provisioned by the owner with `tools/feetech_provision.py --role leader` on
  its own plain adapter: ids 11–16, the follower's sequence with `Max_Torque_Limit = 0` on all six servos (owner Q-B2:
  structurally limp, D-B20), then power-cycled. Before every PREPARE the arm link reads registers 16, 48 and 40 of
  all six and refuses — never repairs — a leader that is not limp: `leader_fingerprint` with `fp_code` `max_torque`
  or `torque_limit_ram` (the latter also right after provisioning until the power cycle), or `leader_torqued`; each
  has its German sentence in `texts_de.py`. C never provisions, writes or "fixes" the leader; its UI shows the
  sentence (the remedy of `torque_limit_ram` and `leader_torqued` is a power cycle of the leader's own supply — 6 V
  on a barrel plug since the owner's decision of 2026-12-12, §17). With the O4 leader's first build the fingerprint
  also refuses `leader_fingerprint` / `voltage` when a servo's `Present_Voltage` lies outside 5.0–8.4 V (the leader on
  the wrong supply, or a dying one; one more READ per servo, at PREPARE only; appendix protocol §6.5).
- **The firmware image** C embeds for a pilot is the one `sign_release.sh --channel pilot` produced, identified by its
  `SIGNED-MANIFEST.json` and fetched and verified as §8.11 says; every image the arm link **installs** by DFU on a
  school kit is signed by the owner's offline release key (D-B12, Q-B3). What **boots** is not checked (owner R2:
  verification on update only, no secure boot): an image flashed by esptool boots whatever it is, which is why a kit
  is set up with a known build (B11's `KIT-ASSEMBLY.md`) and C never flashes by esptool.
  The key custody of all three owner keys — firmware release, provisioning authority, and C's own update-manifest key
  (C7-02, `OWNER-UPDATE-KEY`) — is one text, `native/KEYS.md` (B03 writes it with a section reserved for C7-02's
  manifest-signing procedure; C fills that section, B owns the rest).
- **A new follower** reaches the app already provisioned: EduBotics provisions it over the HAT's own USB socket before
  SW1 is glued (owner R1); the board passthrough is only for a later servo swap and has no path from the student app.
- C must: send `heartbeat()` exactly as §8.5 says; send each CONFIG once per client (§8.3); plan every glide (activation, sync, recovery, "Ablegen") through
  its floor ladder and tower guard; own every German composition beyond the code sentences; gate the PLAN §2.4 set on
  `on_teleop_state`; exclude `edubotics_devboard` and `native/bench` from every shipped package; never call
  `firmware_update` with an image not in its allowlist of signed hashes (generated from a `SIGNED-MANIFEST.json`);
  never downgrade; never hold, request or store a private key (signing is the owner's, by hand).
- Error ownership: spec B owns the code table and `texts_de.py`; C may add sentences only for its own codes.
- Health: `on_health` per servo voltage (0.1 V), temperature (°C), current (raw × 6.5 mA), status bits; events
  `health_warn` (rate-limited 1 per 5 s per servo) with proposed thresholds 60 °C, 1.5 A for 10 s, 10.8 V (owner
  approves at RG-H1/B2).
- Versioning: the app embeds exactly one firmware image and its protocol N; firmware speaks N and N−1; HELLO_ACK
  `app_too_old` → C shows „App aktualisieren“; `firmware_too_old` → C offers the update.

### 8.5 The heartbeat (M4, settled with spec C)
**What it proves.** One heartbeat = "the engine's executor dispatched a callback just now **and** the engine's sensor
path ingested within the last 0.25 s" — i.e. the engine can both *see* the arm and *act* (a Stopp, a refusal, the next
chunk). Either one dead ⇒ no heartbeat. The board has one watchdog and cannot tell which half died; it does not need
to: both mean "stop and hold".

**Source (C's proposal, confirmed).** A 20 Hz timer (period 50 ms) in a `MutuallyExclusiveCallbackGroup` of its own on
the main executor, the pattern today's node already uses for its 1 Hz ROS heartbeat (`_heartbeat_cb_group`, created
precisely so "a long-blocking callback on the node's default group … can no longer stall the 1 Hz tick"). The callback
sends `heartbeat(sensor_age_s)` only if `time.monotonic() − _sensor_alive_mono < HB_SENSOR_FRESH_S = 0.25 s`; else it
sends nothing. Never from the default group: it serialises `/task/command`, `/workflow/start`, `/workflow/stop`,
`/calibration/start`, `/huggingface/control`, `/workshop/mark_destination` …, and `/workflow/start` holds it across
the program-start torque assert `_set_follower_torque(True)` in `_launch_workflow` — up to 2.0 s `wait_for_service` +
0.2 s hold settle + 3.0 s call ≈ 5.2 s — and then across `WorkflowManager.start`'s `_start_gate` (the mat check,
`_workflow_start_gate` → `program_start_gate`) (CONFIRMED by reading, §12 P24). Never from a free-running non-executor thread: today's
`_sensor_loop` docstring records exactly that failure class ("thread dead, heartbeat still ticking"). (Correction to
C's premise: the HF whoami wait is not on the default group — `/register_hf_user` and `/get_registered_hf_user` run on
`_hf_cb_group`, a `ReentrantCallbackGroup` — but the conclusion stands.)

**Why 0.25 s for the sensor gate.** `_sensor_loop` stamps `_sensor_alive_mono` before every `spin_once(timeout_sec=0.1)`,
so a healthy loop's age stays ≤ 0.1 s plus one guarded callback; `signal_status.INGEST_ALIVE_S` (1.0 s) would double
the detection bound.

**Numbers.**
| Quantity | Value |
|---|---|
| Heartbeat period | 50 ms (20 Hz) |
| Board heartbeat (link) watchdog `T_LINK`, fed by HEARTBEAT frames only, in MOVING, STOPPING, TELEOP and SETPOINT | 1 000 ms = 20 periods; a gap of 1 000 ms trips, a gap ≤ 950 ms (18 missed beats) never does |
| Arm link `ENGINE_SILENT_S` (measured at IPC receipt on its own clock) | 1.0 s (stops the relay, drops setpoints; sends no STOP) |
| Board stream watchdog `T_STREAM` (TELEOP only, fed by the relay's setpoints) | 1.0 s; SETPOINT has none (§8.10) |
| Worst detection after the sensor loop stops | ≤ 0.25 + 1.0 + transport (≈ 0.003) + one board cycle (0.01) ≈ 1.27 s |
| Worst detection after the executor stops dispatching | ≤ 1.0 + 0.003 + 0.01 ≈ 1.02 s |
| Board HEARTBEAT traffic | 20 frames/s × 16 B on the wire = 320 B/s (FX-A9) |
| Idle torque-off `T_IDLE_TORQUE_OFF` (R5), fed by HEARTBEATs of any session | 300 s |
The engine must therefore never starve the heartbeat group for ≥ 0.95 s (every executor thread blocked, or one GIL hold
that long); spec C fences its thread budget.

**What happens when only one side is alive.**
| Alive | Dead | Board / arm link reaction |
|---|---|---|
| Executor | Sensor loop | No heartbeat → the board, 1.0 s after the last one, whatever chunks or setpoints the executor still sends: MOVING → PATH_DECEL + `LINK_LOST`; TELEOP → HOLD + `TELEOP_LOST`; SETPOINT → HOLD + `SETPOINT_LOST`. The arm link stops the relay, **stops forwarding `I_SETPOINT`**, `teleop_state` LOST (`engine_silent`), and sends no STOP of its own. Idle HOLD/LIMP: nothing moves, nothing latches |
| Sensor loop | Executor (or a ≥ 1 s GIL hold) | Same as above (no heartbeat) |
| Engine | Arm-link process | Board gets no frames: the same latches by mode after 1.0 s; the engine's `heartbeat()` returns `False` and `on_link_state` reports `armlink_gone` (§8.9) |
| Arm link + engine | Board (reset) | Servos hold their last goal; the board reboots read-only, adopts (held goal = register 42 clamped into the window) and latches `RESTART_HOLD`; EVENT `boot` (reset reason, adopted mask) after the next HELLO_ACK, a new `boot_id` in every sample; the arm link re-applies the client's CONFIG |
| — | PC gone for good (app crash, USB pulled, laptop asleep) | The latches above by mode after 1.0 s; **300 s after the last heartbeat (revision 9: after the later of the last heartbeat and the last successful ENERGISE) the board switches torque off and the arm falls limp where it is** (R5, D1; latch `IDLE_TORQUE_OFF`, which a returning engine reads from STATE) |
Recovery is never automatic: a latch needs `clear_latch` (the engine sends it only inside the student's activation),
teleop needs PREPARE + sync glide + `teleop_on`. The BOOT key on the board stops and holds in any of these states (R4).

### 8.6 What `traj` accepts (M2, proven against the driver)
`FeetechArmNode._trajectory_cb` (run by AST on 13 messages, §12 P25) accepts and evaluates exactly this, and the arm
link (`edubotics_armlink/rail.py`, B13) reproduces it:
1. **Dropped, the running trajectory continues**: torque believed off (`torque_off`), bus fault latched (`bus_fault`),
   any non-finite time or position in any point (`non_finite`, the whole message), no name in `joint_names` known
   (`unknown_joints`), no points at all (`empty_trajectory` — silently, like the driver; not displayed).
2. **Names**: matched by name; positions beyond `len(positions)` and unnamed joints are filled from the measured pose
   at receipt (the driver's `_last_positions`; HOME + claw 0.90 before the first reading). OMX names (`gripper_joint_1`)
   leave the claw at its measured value.
3. **Times**: taken as given. The goal at τ after receipt is the driver's `interpolate_trajectory`: τ ≤ t₀ → point 0;
   τ ≥ t_last → the last point; else the first segment with tᵢ ≤ τ ≤ tᵢ₊₁ (a non-increasing pair jumps). So a first
   point at t > 0 (every `build_segment`/`build_linear_segment` chunk, the 1.5/fps inference point, the 0.05/0.25 s
   holds) is applied at once and held until its time; t₀ < 0 starts mid-segment (τ = 0 gives 0.25 for points
   (−0.5 s, 0.2), (0.5 s, 0.3)).
4. **Mapping to the board**: strictly increasing times with t₀ ≥ 0 → board TRAJ `JUMP` (t_us = round(t·10⁶), first
   frame JUMP, further frames APPEND, streamed while `queue_free` allows); anything else (t₀ < 0, an equal or
   decreasing pair, a µs rounding collision) → the ported `interpolate_trajectory` sampled at τ = k·10 ms up to
   max(tᵢ) + 10 ms → JUMP. Radian clamp to `JOINT_LIMITS_RAD` with subdivision at the crossing, `rad_to_tick`, the
   board's per-cycle command clamp. Deviation: a span beyond 4 294 s (u32 µs) is refused `time_range` (the driver
   would accept it; no producer comes close — replays are capped at `MAX_TRAJECTORY_SPAN_S` 600 s, rail messages are
   ≤ ~1.2 s chunks).
5. **Time base**: the driver starts its clock in its callback; the board at the applying cycle. Parity is defined at
   equal offsets from each side's own start; the start lag itself (IPC + USB + ≤ 1 cycle) is measured by S13c/B5.
The test input is spec C's fixture `native/tests/fixtures/rail_messages_v1.json` (owned by C, read-only for B) plus
B's 13 synthetic cases of §12 P25. **Revision 7 (seam SB3):** the fixture's floats are exact only on Linux x86-64 glibc,
where C4-0R writes and checks it (the C library's `pow` differs in the last bit on macOS, and Windows' CRT was not
measured); `DriverParity` therefore takes the fixture's positions as INPUTS, computes the driver's side on the same
machine from the same values and compares within 1 tick — it never recomputes the fixture's quintic samples on macOS or
Windows and compares them bit for bit.

**The fixture's shape — what B13's `DriverParity` reader takes (M14, confirmed 2026-11-25 against C4-0R; §12 P33).**
Exactly C's shape; C changes nothing:
- the file is UTF-8 JSON whose top level is a **non-empty array**; one array element = one rail message, in the order
  the producers emitted them (the reader keeps that order; formatting and whitespace are free — `json.load`);
- every element is an object with **exactly** the five keys `producer` (non-empty string, any value — B does not
  police C's producer list), `joint_names` (array of strings), `points` (array, possibly empty), `measured_q_at_receipt`
  (exactly six finite numbers, radians, in the driver's `JOINT_NAMES` order `joint1 … joint5, RL_joint`) and
  `torque_on` (a JSON boolean, not 0/1);
- every point is an object with exactly `positions` (array of numbers; finite or not is the parity's business, not
  the reader's) and `time_from_start` = `{"sec": int ≥ 0, "nanosec": int in [0, 10⁹)}` — integers, not floats, as
  `builtin_interfaces/Duration` carries them; the reader rebuilds `t_s = sec + nanosec·1e-9` exactly as the driver does;
- `rail_messages_v1.meta.json` is **not read** by B (provenance is C's).
Any deviation — an object at the top level, a sixth key (e.g. provenance inline), a missing key, float seconds,
`nanosec` ≥ 10⁹, five measured values, `torque_on` as 1 — **fails** the test with the entry index and the reason; it
never skips or coerces (under `GITHUB_ACTIONS` a missing file fails too; locally it skips with the reason). Run per
element: the driver's AST-extracted `_trajectory_cb` with `_last_positions = measured_q_at_receipt` and `_torque_on =
torque_on`, against `rail.py` + the soft board with the sim arm placed at `measured_q_at_receipt`. The reader also
requires that the fixture exercises what the parity must cover — at least one element with more than 60 points (the
APPEND path), one with exactly one point, and one with `torque_on: false` — and fails, naming the missing kind, if not.
C's sample of six real entries (`scratch/architect-C/probes/rail_fixture_sample.json`) passes this reader and the
driver installs every one of them (30/30/25/15/1/150 points); its `torque_on: false` copy is dropped (§12 P33).

### 8.7 Clock mapping of the board sources (M9, settled with spec C)
Today's `ClockMap` (`WINDOW_S 2.0`, `MAX_LAG_S 0.5`) fed with the **engine's receipt time** collapses a backlog: after an
engine stall of 0.8 s the backlog's spacing falls to 0 ms (error up to 0.3 s), after 1.5 s up to 1.0 s. Lifting only
the lag clamp (C5-01 as proposed) keeps the spacing up to 1.5 s but **not beyond `WINDOW_S`**: after a 3.0 s stall the
window, pruned by arrival time, holds only burst samples and the spacing collapses again (0–0.79 ms) — §12 P27, the real
class. Agreed mapping instead:
- **Follower state**: unchanged `ClockMap`, `arrival = arrival_mono_ns / 1e9` (the arm link's decode time), `stamp =
  board_us / 1e6`. Spacing 9.98–10.01 ms after stalls of 0.3–3.0 s, error spread 0.02 ms (§12 P27). **Reset rule
  (FX-A6):** replace that source's `ClockMap` with a fresh one on (a) a sample whose `boot_id` differs from the
  previous sample's, (b) a sample whose `board_us` is lower than the previous one's, (c) `on_link_state` reporting the
  follower leave `ok` and return (a new board session). Never on `boot_count` (an EN-pin reset reads
  `ESP_RST_POWERON` and RTC_NOINIT survives only software restarts on the ESP32). The arm link guarantees that
  `on_event(boot)` arrives before the first sample of a new `boot_id`.
- **Leader action**: `t = (request_mono_ns + arrival_mono_ns) / 2e9` — already the engine's clock; no mapping, no clamp.
  (Today's back-dating of an unstamped leader inside a delivery burst is not needed: the arm link's stamps are not bursts.)
- The recorded action's time is the leader sample's (PLAN §3 item 2); the engine's receipt time is used for neither
  source. C5-01 may still lift the lag clamp for these two sources (harmless); it is not what keeps the spacing.
- **Today's observation rule (revision 7; release 2.41.6, `capture_timeline.py::observation_at`, `GridSampler`).** The
  recorder and the inference path now take, at each decision instant `g`, every source's newest sample at or before
  `g`; the leader is back-dated inside a delivery burst only when `leader_stamped` is false. The arm link's leader
  samples are stamped at their source, so spec C passes `leader_stamped=True` for them (C5-01 does); the follower
  goes through the unchanged `ClockMap` as above. Nothing in this section changed: 2.41.6 left `ClockMap` and
  `SourceHistory` byte for byte as they were and removed only the camera pair picker of `communicator.py`.
- Residual: a stall of the **arm-link** process itself delays its own stamps. The relay thread is small and MMCSS-boosted;
  B17's soak measures arm-link stalls.

### 8.8 Paths spec C will move (M6)
C7-06 later moves `robotis_ai_setup/docker/open_manipulator/feetech_arm_node.py` (and with it, presumably,
`feetech_bus.py`, `feetech_geometry.py`). Every B test, generator and bench tool that reads those reference files by path
(B01, B02, B06, B07, B08, B11, B13, B16) takes the path from **one** constant module, `native/protocol/reference_paths.py`
(`DRIVER_NODE`, `DRIVER_BUS`, `DRIVER_GEOMETRY`, `PROVISION_TOOL`, `CAPTURE_TIMELINE`), so C7-06 changes one file;
`test_native_reference_paths.py` fails if a listed path does not exist, and an AST fence fails if any other B module
spells one of those paths itself. Outside B's reach, C7-06 also has to carry: `tools/feetech_provision.py`, which puts
`robotis_ai_setup/docker/open_manipulator` on `sys.path` itself to import `feetech_bus` (B11 keeps that line), and
today's `robotis_ai_setup/tests/test_feetech_*.py` and `test_activation_agent.py`, which read the driver directory by
path (`_DOCKER` in `test_feetech_bus.py`).

### 8.9 `heartbeat()` and `setpoint()` never block their caller (M19)
Both run on the engine's executor (the heartbeat in its own group, §8.5; the Cloud-Inferenz tick's setpoints on the
node's group), and `multiprocessing.connection.Connection.send_bytes` **blocks** once the peer stops reading: on this
macOS host after 585 heartbeat-sized frames (8 190 bytes) to an `AF_UNIX` peer that never reads (§12 P35). A blocking
heartbeat would stall exactly the group whose silence the board measures. Contract of `ArmLinkClient`:
- **One writer thread owns the connection's send side.** No public method writes to the pipe on its caller's thread.
  `heartbeat()` and `setpoint()` put their frame in a **single-slot, latest-wins mailbox** (one each) and wake the
  writer; the lock around a slot is held for the assignment only, never across I/O. The writer sends, in this order,
  the pending heartbeat, the pending setpoint, then queued requests. A slot overwritten before it was sent counts
  `hb_coalesced` / `sp_coalesced` (`client.stats()`); a setpoint is never queued behind an older one (R-5).
- **Return value, no exceptions.** `heartbeat(sensor_age_s) -> bool` and `setpoint(q) -> bool`: `True` = handed to the
  writer (not "delivered"), `False` = the link is down; any internal error is caught, counted and answered `False` —
  nothing ever propagates into the engine's timer callback (an uncaught exception in a callback ends today's node,
  CLAUDE.md). The call does no allocation beyond its frame and no logging. Measured with the contract in miniature
  (§12 P35): with the writer blocked on a full pipe, 2 000 calls took p50 1.5 µs, p99 1.7 µs, max 57 µs, all `True`
  (1 999 coalesced). Bound the client keeps: p99 ≤ 100 µs, max ≤ 1 ms.
- **Pipe full** (the arm link stopped reading): `heartbeat()` keeps returning `True` at once; only the newest
  heartbeat waits in the slot. Nothing reaches the board meanwhile, so the board's heartbeat watchdog latches after
  1.0 s — correct, because an arm link that does not read is not relaying either. When the pipe drains, the one
  pending heartbeat goes out; the latch stays until `clear_latch`.
- **Process gone** (EOF, `BrokenPipeError`, `OSError` on send or receive): the writer marks the link down; from then
  on `heartbeat()`/`setpoint()` return `False` at once (§12 P35: the first `False` 5.4 ms after the peer was killed,
  199 of 200 calls `False`, the remaining one `True` because it was handed over before the writer learned of the death;
  max call time 18 µs); `on_link_state(follower=absent, leader=absent, code='armlink_gone')` is called once (code 69,
  appendix protocol §4); request methods return `Result(ok=False, code='armlink_gone')` without waiting. The client
  never restarts the process (the station does, R-11) and a new process needs a new `ArmLinkClient` on a new pipe pair
  (§8.2).
- **Request methods** (`energise`, `traj`, `mode`, `stop`, …) do wait for their `I_REPLY`, bounded by
  `REQUEST_TIMEOUT_S` = 2.0 s (the arm link's own patience for a RAM command is 1 s, appendix protocol §3.4);
  on timeout `Result(ok=False, code='busy')`. They belong on C's ordinary groups, never on the heartbeat group.
  `firmware_update` is the one exception: streamed, with its own 120 s timeout (§8.3).
- C's adapter may still count `False` returns; it needs no second drop layer (C's R-14 is met by the client).
- Windows: a pipe connection's `send_bytes` blocking on a full pipe is PLAUSIBLE (overlapped `WriteFile` + wait);
  spike S11 measures `heartbeat()` call time with a peer that does not read, on the school PC and on GitHub's runner,
  over an end handed down by handle inheritance (§8.2). The arm link's own outbound side has the same rule: one sender
  thread with a bounded queue of ≥ 5 s, never a blocking write from a reader or the relay (FX-E4; a raw send to a peer
  that stops reading blocks after ≈ 8 KB, 0.4 s of follower samples, §12 P41).

### 8.10 SETPOINT across Cloud-Inferenz's action gaps (M18)
Today's Cloud-Inferenz tick publishes nothing while its action queue is empty — `_cloud_inference_tick` publishes only
`if r.action is not None` — and the arm holds its last commanded pose; a run ends only after `stall_end_s` (≤ 15 s,
`cloud_schedule.STALL_END_S_MAX`) without an adopted plan (read in the code). The appendix as first written would
latch `setpoint_lost` 1.0 s into every such gap, and C's workaround (leave SETPOINT with `mode('hold')` after 0.5 s,
re-enter on the next action) would have tripped too: nothing restarted the stream clock on re-entry, so the first
cycle after `mode('setpoint')` saw a setpoint 10 s old and latched (reference model, §12 P34). **Settled:**
- **SETPOINT has no stream watchdog; the heartbeat watchdog guards it.** While heartbeats arrive, SETPOINT holds the
  last setpoint's goal for any length of gap, torque on, no latch (P34: 10 s gap → no latch, goal unchanged, the next
  setpoint applied in its cycle). When the heartbeats stop, the board latches `setpoint_lost` (HOLD_COMMANDED, mode
  HOLD) 1.0 s after the last one, **even if setpoints keep arriving** (P34: a dead sensor loop with 1.67 s of queued
  actions latches at +1.0 s; a watchdog fed by any frame would have waited until +2.67 s). TELEOP keeps a stream
  watchdog on the relay's setpoints as well (P34: heartbeats alone → `teleop_lost` 1.0 s after the last setpoint).
- **So C needs no mode dance:** stay in `setpoint` for the whole run and leave with `mode('hold')` when the run ends.
  If C does leave and re-enter (C4-09 as written), that is correct too: `mode('hold')` from SETPOINT is HOLD_COMMANDED —
  the last commanded goal is kept, torque stays on, no latch, nothing new is written; `mode('setpoint')` from HOLD needs
  no `clear_latch` (none is set) and writes exactly the held goal until the first new setpoint, so neither switch moves
  the arm; the first setpoint after it is executed as any setpoint is (a far one as is, owner Q10, kept while
  `BP_TRACKER` is off, MD6 — the cloud schedule
  adopts after a hold only a chunk planned from an observation sent after the hold began, so it starts from the pose
  the arm holds). Either way: zero motion caused by the switch (P34: no goal change at either MODE frame).
- **After a latch** (`setpoint_lost` because the engine or the arm link went silent ≥ 1.0 s), `mode('setpoint')` is
  refused `latched` until `clear_latch({'setpoint_lost'})`; clearing never moves. **The latch ends the cloud run**
  (owner decision M18 follow-up, confirmed 2026-11-25, `SPEC-DECISIONS.md`; FX-E11): spec C's C4-09 ends it through the
  one idempotent `_end_inference` with a German sentence and never clears the latch on its own; the student must
  activate again.
- Fenced in B08 (`SetpointMode`, `ModeSwitch`, `LinkWatchdog`) on the soft board; the board-level timing is HIL.

### 8.11 The pilot firmware artefact: where it lives, how C fetches it, what `firmware.pin` names (M20)
- **In the repository** (committed, B10): `native/firmware/releases/<build_number>/SIGNED-MANIFEST.json` and nothing
  else under `releases/<build_number>/` — no binary is ever committed. Exact keys (`test_native_hat_a_signing.py::
  ReleasesLayout`): `schema` = `"edubotics-firmware-manifest/1"`, `board` = `"hat_a"`, `variant` = `"prod"`, `channel` =
  `"pilot"`, `build_number` (int, = the directory name), `protocol` (int N, the board protocol it speaks; N−1 too),
  `fw_version` (string), `commit` (40 hex), `unsigned_sha256` (= `BUILD-MANIFEST.json`'s reproducible app hash),
  `signed_sha256`, `signed_size` (= unsigned size + 68), `signature_scheme` = `"esp-ecdsa-p256-v1"`, `key_sha256` (sha256
  of the DER of the committed `native/firmware/keys/release_pub.pem`), `release_tag` = `"hat-a-fw-b<build_number>"`,
  `asset_name` = `"edubotics-hat_a-prod-b<build_number>.bin"`.
- **The binary** is a release asset in the **public release channel** — the repository the `.exe` and the Pi tarball
  already go to, `${{ vars.RELEASES_REPO || github.repository }}`, which `version-preflight` proves public (a private
  repository's assets answer 404 anonymously): release `release_tag`, asset `asset_name`, byte-identical to
  `signed_sha256`. `sign_release.sh --channel pilot` writes the signed file as
  `native/firmware/hat_a/build/release/<asset_name>` (gitignored) next to the manifest it commits and prints the one
  upload command; **the owner uploads** it with his own GitHub login (`gh release create <release_tag> --repo <channel>
  --latest=false --title "HAT (A) firmware b<build_number>" <file>`; no CI secret, no workflow — Q-B3, and writing the
  release repository is an owner action, CLAUDE.md). The tag `hat-a-fw-b…` matches no trigger (`release.yml` fires on
  `v*.*.*` only; nothing reads `releases/latest` — §12 P36), so it starts no release and advertises nothing.
- **How C's build fetches and checks it** (C7-01): URL = `https://github.com/<channel>/releases/download/<release_tag>/
  <asset_name>`, derived only from the channel the build already uses and the manifest's two fields (SA-01's rule; no
  free URL for a tagged build); anonymous GET. Then, before embedding, B's `edubotics_boardproto.fwcheck.
  verify_signed_image` (B10) checks: size = `signed_size`; sha256 = `signed_sha256`;
  sha256 of all but the last 68 bytes = `unsigned_sha256`; the last 68 bytes are a little-endian u32 `0` and a 64-byte
  big-endian r‖s, an ECDSA-P256-SHA256 signature over all preceding bytes that verifies under the committed
  `release_pub.pem`, whose sha256 equals `key_sha256` (§12 P36: espsecure's V1 block is exactly that); `board`,
  `variant`, `channel` as above and `protocol` = the app's N. Any mismatch fails the build. An **untagged** development
  build may take the bytes from a local file instead (C's switch) — checked identically.
- **What `firmware.pin` names:** exactly `none` or the decimal `build_number` (e.g. `7`): it selects
  `native/firmware/releases/7/SIGNED-MANIFEST.json` from the same checkout, and everything else is derived from that
  manifest. A tagged build with `none`, with a number whose manifest is absent, or with an asset that fails a check is
  refused (C's rule, unchanged). C's allowlist of firmware hashes (C7-02) is generated from the same manifest.

### 8.12 The board client's motion epoch, the priority lane and the re-send fence (revision 9; built in B13a/B13)

The normative text is the module docstring of `native/armlink/edubotics_armlink/board_client.py` („The priority lane",
„Motion epochs") and of `rail.py` („Another motion command ends the message", „The STOP an aborted or superseded message
owes") at `41d44ded`; this section is the contract B14 and spec C build on (reviews AL-R5 … AL-R8, decisions 20, 21).

- **One arbitration point for every producer of motion.** `opens_motion_epoch(name, fields)`: every MODE, STOP,
  TORQUE_OFF and TRAJ JUMP (a TRAJ without the APPEND flag), from any caller, opens a new epoch at its `submit`, under
  the client's lock. `Pending.epoch` names the epoch a command opened or was submitted in; `client.motion_epoch` is
  the current one. Opening an epoch answers every TRAJ of an older epoch that is still unanswered, written or not,
  `superseded`: it is never written, or never sent again, and its late ACK is ignored. `submit(name, fields, epoch=e)`
  with an `e` that is no longer current answers `superseded` at once and allocates no `cmd_id`: the rail submits its
  APPENDs with its message's epoch, and its owed STOP with the epoch that decision was taken in.
- **`motion_taken_over(epoch)`**: True once a later STOP, TORQUE_OFF or MODE HOLD was submitted (each stops the board
  itself) or a later MODE or JUMP was answered `ok`; None while such a later MODE or JUMP is unanswered; False when
  every later one was refused or lost, or there is none. The rail drops the STOP an aborted or superseded message owes
  only on True, waits on None and keeps it owed on False (review AL-R8: a MODE the board refuses `bad_mode` while the
  message still runs must not cancel the STOP).
- **`superseded` is not a code.** It is the client's answer to a frame that a newer motion command overtook: no number
  in `bp_schema`, no sentence in `texts_de`, never shown. A rail message that ends `superseded` reports nothing
  (`on_abort` is not called; `last_end` and `stats["superseded"]` say so): a student's own Stopp is never a
  `traj_aborted`. B14 must not pass it to `texts_de` or put a displayed code on the IPC for it; if the engine ever needs
  to learn of it, B14 numbers a NOT displayed arm-link code in 50–99 for it.
- **The priority lane** (decision 21). STOP, TORQUE_OFF and MODE HOLD (`priority_kind`) never wait behind
  `CMD_WINDOW`: each answers every command queued before it and not yet written `busy` (it is the latest intent, so
  nothing submitted before it reaches the board after it) and is written at once, unless one of its kind is still
  unanswered (then it queues like any command). So at most `CMD_WINDOW` + 3 = 11 ids are unanswered: below the board's
  16-command queue and inside its 32-id memory, which never evicts a queued id and keeps at least 16 answered ones
  (appendix protocol §2), so a re-send still finds its stored result.
- **The re-send fence** (review AL-R7, reachable before this revision with a single producer). Once a priority command
  is written, every older unanswered command that is not itself a STOP, TORQUE_OFF or MODE HOLD is `fenced`: never sent
  again, it ends `busy` (its fate unknown) at its deadline unless its ACK arrives first. A lost ENERGISE therefore never
  lands after the TORQUE_OFF, and a lost JUMP never runs after the STOP. A lost STOP, TORQUE_OFF or MODE HOLD may still
  be re-sent behind a later one: those only stop. Defense in depth on the board (a later firmware package, ask-first;
  trigger: B17's soak or the owner): refuse a non-duplicate command older than the newest applied STOP, TORQUE_OFF or
  MODE HOLD.
- **A reconnect with a frame in flight ends the message and never resumes it** (decision 20). The client answers that
  frame `busy`; the rail aborts (`traj_aborted`, and one STOP HOLD_COMMANDED while the board is MOVING or STOPPING). The
  board's STATE `last_cmd_id` is set for every ANSWERED command, refused ones included (measured: an APPEND refused
  `time_order` moves it), so it cannot tell an applied frame from a refused one, and streaming on behind a refused
  APPEND would drive the straight line across the gap that one APPEND in flight exists to prevent (review AL-1).
  Trigger to revisit: B17's soak shows such aborts more than rarely (e.g. > 1 per hour of motion); then a
  `last_cmd_result` field in STATE before B18's freeze, and a resume only on a proven `ok`.
- **What B14 builds on.** (a) The sync glide's TRAJ is a second TRAJ producer: a JUMP that opens its own epoch and so
  ends a rail message in flight `superseded`; a reference to `submit` taken early and a second rail are arbitrated
  alike. (b) `rail.on_abort` runs on whichever thread found the abort, outside the rail's locks, must not block and
  must not submit; after an abort a `traj_done` is an early end. (c) `superseded` as above. (d) The client's callbacks
  run on its feeding thread only; a waiting call (`connect`, `command`, `config_tighten`, `pump`) raises
  `RuntimeError` inside one (review AL-4). (e) **O3:** a follower link whose port raised — the client's phase `failed`,
  link `lost`/`no_board`: the cable unplugged, or a write blocked past `WRITE_TIMEOUT_S` = 0.5 s — is terminal in the
  client; B14's supervisor re-runs follower discovery every 2.0 s while a follower is configured, by discovery's own
  rules (2026-12-24: a board whose servos are silent is taken as well, since it probes them again by itself; it passes over
  the port the leader has at that moment; a port that answered a PING is never pulsed; a board that reset on the way comes back under `RESTART_HOLD`,
  which the student clears by activating). (f) **O4:** after `schema_mismatch` or `arm_spec_missing` the board's
  session stays open and it keeps sending STATEs; there is no end-session message, because motion needs a HEARTBEAT of
  the current session (`link_stale`), a refused client sends none, the next PROBE/HELLO replaces the session, and R5
  covers a torqued arm. (g) Nothing in `native/armlink` renders HELLO_ACK's `probe_code` or the `fp_*` fields yet:
  B14 composes those sentences (`texts_de._provision_fault`); `fp_read` is the RAW register word, so a negative `band`
  reading arrives as e.g. 32773 and must be sign-magnitude decoded first (for `edge_at_boot` raw = decoded; review
  VERIFY-R1-firmware §3).

---

## 9. Ask-first items touched (CLAUDE.md "When to ask the user") and their status

| Item | Where | Pre-approved? |
|---|---|---|
| Feetech torque-on guards and edge ceilings (porting to firmware, the extended EEPROM check) | B07–B09 | In principle (PLAN §2.4, Phase 2 "every driver guard and the full EEPROM check"); **owner sign-off per guard after vectors + HIL** (B09 gate) |
| New firmware guards: runaway (out-of-band, rev 4), tracking stop | B15 | In principle (PLAN §2.4); thresholds + **sign-off after bench** |
| The BOOT key as a stop-and-hold input | B08, B09 | **Pre-approved: owner R4, 2026-11-28**; sign-off after the HIL item |
| Torque off after 300 s without a heartbeat (the arm falls limp where it is) — revision 9: 300 s after the later of the last heartbeat and the last successful ENERGISE (owner D1, 2026-12-08); a servo that refuses is asked again once a second (decision Q1) and an unanswered register-40 read-back counts as unknown, not off (review FW-R5) | B08, B09 | **Pre-approved: owner R5, 2026-11-28** (Rule §2; replaces the damped release; the owner accepts a fall toward the tower); sign-off after RG-H1's long hold + the HIL item; the 300 s value is a compiled constant — changing it is ask-first |
| Ordering of stops in the arm link: the priority lane for STOP, TORQUE_OFF and MODE HOLD, the re-send fence, the motion epoch (§8.12) | B13a, B13 (built, revision 9) | Decided (decisions 20, 21; reviews AL-R5 … AL-R8): no motion is added, a stop only arrives earlier and an older command can no longer land after it; listed for awareness |
| A board whose arm spec differs from the app's is refused (`ARM_SPEC`, `schema_mismatch`; `arm_spec_missing` after three misses) | B08, B13a (built) | **Approved: owner D6, 2026-12-08** — a refusal, never a motion |
| A boot that adopts a torqued arm latches `RESTART_HOLD` | B08 | Architect correction of the review (FX-C3b): it adds a refusal, never a motion; listed for the owner's B09 sign-off |
| `link_stale` — no TRAJ or MODE TELEOP/SETPOINT without a heartbeat of the current session younger than `T_LINK` | B08 | Architect correction of the review (FX-C5): adds a refusal, never a motion; listed for the owner's B09 sign-off (revision 8) |
| Collision gating (a V1 collision stop) and its scope | B16 | In principle; **O10 decided 2026-12-11 (N7; scope M5 = (a)): {TELEOP, PROGRAM}, i.e. every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7) (programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides), compiled in once X11 shows 0 false trips on all of them (180 legs, BC-6); SETPOINT stays off.** The stop itself still needs the owner's sign-off on B6's and X11's records |
| The teleop handover bound tied to TELEOP's register, the leader-stillness rule and the retries (B14 C1, C2; spec C C5-02) | B14 | **Decided: owner N2, 2026-12-11** — a stricter refusal at 254, never a motion; 0.30 rad unchanged while every cell is 50 |
| Damping mode writes | none | **Dropped** (owner R5 replaced the damped release; register 40 takes {0, 1} in every variant) |
| Link-loss behaviour | B08/B09 | Decided (PLAN §2.4); sign-off after B4 |
| The board's row interpolation (the target generator) and SETPOINT's `v_ff`/`span_us` with R0–R4 | B08, B13, B14 | **Decided: owner MD1/MD2, 2026-12-02** — no Rule §2 change (it keeps Q10 and D-B8; listed for awareness, PLAN §2.5's wording changed) |
| `Acceleration` 254 in TELEOP/SETPOINT | B17 (appendix protocol §5.2) | **Conditional, owner MD5:** only after X1 (`vc`-like) and X8 pass, with the owner's sign-off on their records; changing any cell of the per-mode table is ask-first. **Revision 10 (OD-E6):** in addition only once B14's C1 is in force and the chunk-join fix (F2 in the shared `chunked_publish`) is in |
| Switching the tracker on (`BP_TRACKER`: TELEOP and SETPOINT together; it overturns Q10 there) | B08 (built and verified, off) | **Conditional, owner MD6:** only by X1's rule (with X4, X11, X12) and the owner's sign-off; until then every shipped build has it off |
| The tower guard against servo dynamics (X7) | today's product (appendix proofs §2.1) | **Measure, not stop (owner MD14):** no change before X7; if it fails, a tempo cap near the tower, MOVING at `Acceleration` 254 or a dynamics term in the guard's allowance — each ask-first (the last a Rule §2 change) |
| V1 HOME | none (RG-H1 measures) | Not touched |
| Flashing HATs; esptool on the bench | B03, B09, B10, B11 | Owner flashes (PLAN §2.1 "EduBotics flashes every HAT"); `diag`/`bench` images unsigned by esptool, pilot images owner-signed (owner R2, D-B12) |
| Provisioning safety EEPROM (leader role, `Max_Torque_Limit` 0) | B11 | **Pre-approved: owner Q-B2 = (a), 2026-11-25.** Leader ids/Return_Delay decided (PLAN §2.1); LEADER-LIMP proves it on the real servos |
| How new followers are provisioned | B11 (`KIT-ASSEMBLY.md`) | **Answered: owner R1, 2026-11-28** — over the HAT's USB socket before SW1 is glued; the passthrough only for swaps |
| The ESP-IDF line | B03 (D-B3) | **Answered: owner R3** — the newest in-service line (v6.1.1 pinned); moving it later is ask-first |
| Editing CI/CD config | spike workflow on `spike/**` only; no ci.yml change | Spike runs pre-approved; **no ci.yml edit (conductor, Q-B1, 2026-11-25)**; a `native-firmware` job is asked again at `OWNER-FW-CI` (when B18 merges) and would be its own WP |
| Production secrets (firmware release key, provisioning-authority key; spec C's update-manifest key) | B10, B11 | **Answered: owner Q-B3 = (a), 2026-11-25** — the owner generates and holds all three offline on an encrypted medium, signs and provisions locally; no CI secret; no agent creates, receives or holds a private key (gate `OWNER-KEYS` is the owner's action, at B10 since R2); the bench key is a session key the owner makes and discards at the bench |
| Paid checks | none | **None: the OMX train-and-run baseline is skipped (owner Q-B4, 2026-11-25)**; no training hours, no Cloud-Inferenz trials, no RunPod spend in spec B |
| `git push` | build session pushes `spike/*` only | Pre-approved for spike branches; no merge/tag/deploy |
| Renaming files other layers reference | none | — |

---

## 10. Rollback

- Repository: every WP except B11 adds files under `native/` and `robotis_ai_setup/tests/test_native_*` only → `git revert`
  of the WP. B11's tool change keeps the follower/adapter byte stream identical (acceptance 1) → `git revert` restores it.
- Firmware: the app never downgrades (owner Q25) — a bad firmware is fixed by **roll-forward** (build N+1 with the
  change reverted). A firmware that fails its self-test reverts automatically on the next reset (IDF rollback). On the
  bench, `esptool` over the ROM bootloader always recovers (no secure download mode).
- A guard that false-refuses in the field: the arm link shows its sentence; the owner ships a roll-forward with the
  constant corrected; there is deliberately no field switch (D-B10).
- **A false refusal in the field** — e.g. the fingerprint refuses a pilot arm — leaves the board in PROVISION_FAULT,
  BUS_SILENT or MIXED_TORQUE at worst; the roll-forward installs from there (FX-C2) and from a firmware two protocol
  versions behind (update-only session, FX-A2). A build that ends its own trial three times (self-test, crash, watchdog) is
  refused from then on (`dfu_rejected`); the next build number is not.
- **The idle torque-off (R5) and the BOOT key (R4)** have no field switch (D-B10); a wrong constant is a roll-forward.
- **Keys** (`native/KEYS.md`). Since owner R2 the release public key sits in the **app only** (§12 P42), so it can be
  rotated over the air: release N, signed with the old key, carries the new key; once it is confirmed on a board,
  later updates need the new key (never-downgrade keeps a board from going back to an image that trusts the old one).
  *Release key lost* (every copy): no further update can be signed for boards running images that trust it; recovery is
  an `esptool` re-flash over USB of an app built with a new key — always possible, since no eFuse is burnt (D-B12) — per
  board, by EduBotics or a service visit. *Release key compromised*: rotate by a signed update while the key is still
  yours; until a board has taken it, the app's own sha256 allowlist (spec C) still refuses a foreign image on the update
  path, and a person with the USB cable could re-flash any board anyway (owner Q4, accepted). *Provisioning-authority
  key lost or compromised*: a roll-forward firmware with a new authority public key, signed with the release key and
  delivered over the normal update path; only servo swaps on assembled kits wait for it (new kits need no key, R1).
  *Bench key*: a session key; lose it and make a new one. A second encrypted copy of each owner key, stored apart, turns
  "lost" into a non-event (recommended; the owner decides).
- **ESP-IDF line (R3)**: a later line is a roll-forward too (its own WP re-runs §12 P42–P44); the bootloader flashed at
  kit assembly stays in the field, which is why the line was chosen in Service.
- Spike branches: delete the branch; nothing reaches `main`.

---

## 11. Code-truth corrections

| # | Claim (where) | Code | Evidence |
|---|---|---|---|
| C1 | `CLAUDE.md` (v1_studio): "`/joint_states` is created only after the boot probe succeeds: ping 1..6 (id 7 silent) …" | `FeetechArmNode.probe_bus` pings only `SERVO_IDS` 1–6; "id 7 silent" is asserted only by the scan prober `identify_arm.identify_feetech` (`feetech_bus_length` up to `FEETECH_MAX_ID` = 7) | CONFIRMED by reading |
| C2 | `tools/feetech_provision.py` comment at `PROTECTION_CURRENT`: "factory sustained-overload protection (addr 34/35/36, untouched)" | `provision` step 6 writes `REG_OVERLOAD_TORQUE` (36) = 80 | CONFIRMED (VERIFICATION C10 holds) |
| C3 | `tools/feetech_provision.py` docstring step 7 "Re-lock (Lock = 1), read EVERY register back and VERIFY"; `CLAUDE.md` "re-lock → read-back verify" | Each register is read back right after its own write (`_write_verify_u8/_u16`), before the re-lock; after `Lock = 1` only Lock is read back; the record stores `max_torque` but no other safety value | CONFIRMED by reading |
| C4 | Research 02 §6.9/§10, FINDINGS: shared executor vectors "need no tolerance" | True only between in-band waypoints (≤ 1 tick vs today's radian interpolation); today's per-sample clamp vs a waypoint-only clamp differs by up to 157 ticks on band-crossing segments | CONFIRMED (§12 P10) |
| C5 | Research 02 §7.4: "j2 ≥ 50 % in 18 % of samples" | 29.2 % with uniform sampling within the joint limits and the box-model above-table filter (121 330 poses); the 83 % maximum and HOME's 19/45/14 % reproduce | CONFIRMED (§12 P7); the fraction depends on sampling |
| C6 | Research 02 §6.3: "task watchdog on bus_task at 100–200 ms" | `CONFIG_ESP_TASK_WDT_TIMEOUT_S` is whole seconds; a sub-second bound needs the firmware's own cycle monitor (B09) | PLAUSIBLE (Kconfig type), probe set 1 s |
| C7 | Research 02 §6.1 "ESP-IDF pinned v5.x LTS" | Espressif's policy states 30-month support per release (12 months Service, 18 Maintenance) without an LTS label; pinned v6.1.1 since revision 4 (D-B3, owner R3) | CONFIRMED (`SUPPORT_POLICY.md`, §12 P46) |
| C8 | Research 02 §3.6 B1 pass bar "p99 ≤ 5 ms with 12 servos" | The one-bus 12-servo topology is superseded (two buses); B1 is re-defined for the 6-servo follower bus (appendix proofs) | Decision record |
| C9 | Dispatch test matrix: server suite `-n auto --dist loadfile` | `pytest: error: unrecognized arguments: -n` in the local `lerobot` env (`pytest-xdist` not installed) | CONFIRMED (§12 P4) |
| C10 | `identify_arm.py` constants `LEADER_IDS = 1..6`, `FOLLOWER_IDS = 11..16` | These are the OMX's Dynamixel ids — the reverse of the V1 plan (follower 1–6, leader 11–16). Never reuse them for the V1 | CONFIRMED by reading |
| C12 | Spec C's C5-01: lifting `ClockMap.MAX_LAG_S` for the two board sources keeps a stalled engine's backlog spacing | It does up to a stall of `WINDOW_S` (2.0 s) only: the deque is pruned by **arrival** time, so after a 3.0 s stall the window holds only burst samples and the spacing collapses to 0–0.79 ms. Feeding the unchanged `ClockMap` the arm link's `arrival_mono_ns` keeps 9.98–10.01 ms for every stall | CONFIRMED with the real class (§12 P27) |
| C13 | Spec C's premise "the HF whoami wait blocks the default group" | `/register_hf_user` and `/get_registered_hf_user` run on `_hf_cb_group` (Reentrant), isolated for exactly that reason (comment in `_init_ros_service`); the default group still blocks ≈ 5.2 s in `/workflow/start` (`_set_follower_torque(True)`) and across the mat-check start gate | CONFIRMED by reading (§12 P24) |
| C14 | This spec's first §8.3: "`traj` points have t from 0, strictly increasing" | Wrong against the driver: every `build_segment`/`build_linear_segment` chunk starts at t = dt > 0, inference points sit at 1.5/fps, holds at 0.05/0.25 s, and `_trajectory_cb` also installs t₀ ≤ 0 and equal/decreasing times; §8.6 now states the driver's rule | CONFIRMED (§12 P25) |
| C11 | Local baseline of `robotis_ai_setup` suite vs CLAUDE.md "Ran 3390" | Here: `Ran 3218 … FAILED (errors=10, skipped=92)`; 9 errors `No module named 'yaml'`, 1 `IsADirectoryError` because `test_supabase_058.OneMarker` walks gitignored `docs/plans/**` and another plan's scratch holds a directory named `ver_one_robotis_ai_setup_gui_app_constants.py` | CONFIRMED (§12 P5) — a test walking gitignored scratch is fragile; spec B forbids `*.py` directory names in its scratch and `native/` |
| C15 | This spec's earlier B10: "owner creates and keeps the release-signing key" as a gate of the update WP, and `sign_release.sh` with `espsecure.py sign_data --keyfile` | The verification key is compiled into the **bootloader** as well as the app, so every image that boots on a HAT — B03's first `diag` flash included — needs the owner's signature (gate `OWNER-KEYS` moves to B03), the release key cannot be rotated over the air, and `espsecure`'s `--keyfile` refuses a passphrase-protected PEM, so signing goes through the host `openssl` and espsecure's pre-calculated-signature path (D-B19) | CONFIRMED (§12 P29, P30) Superseded by owner R2 in revision 4: the key now lives in the app only (C26). |
| C16 | An implied premise of the earlier B11 acceptance ("ends with `Max_Torque_Limit` per Q-B2") | Today's `_ProvFakeBus` (`test_feetech_bus.py`) starts every register at 0, so register 16 already reads the leader's value 0 before any write; a read-back test passes with the write deleted. B11 now asserts the write itself against the simulator's factory 1000 | CONFIRMED (§12 P28) |
| C17 | PLAN §5 "Pass bars" (train-and-run success rate measured on today's OMX); PLAN Phase 1 "OMX baselines (teleop lag, success rate)" and "spikes S1–S5, S7–S14"; spec C's `TRIAL-PASSED` ("success rate against the OMX baseline") | Amended by the owner (Q-B4, Q-C3): there is no OMX success-rate baseline — the V1's train-and-run bar is the owner's judgement at the trial gate — and no S14. Spec C's `TRIAL-PASSED` wording needs the same change | Decision record (`SPEC-DECISIONS.md`) |
| C18 | This spec's appendix §2/§5.5 as first written: the link watchdog fed by "the last valid frame of the session", and §8.5's table "executor alive, sensor loop dead → MOVING: `LINK_LOST` after 1.0 s" | The two disagreed: a TRAJ chunk or a queued setpoint the executor still sends would have fed the watchdog, so a dead sensor loop was caught only 1.0 s after the arm link stopped forwarding (+2.67 s in the reference model instead of +1.0 s). Now only HEARTBEATs feed it, in MOVING, STOPPING, TELEOP and SETPOINT | CONFIRMED with the reference model (§12 P34) |
| C19 | This spec's appendix §5.5 as first written: SETPOINT's stream watchdog fed by setpoints, and "re-entering needs CLEAR_LATCH then MODE"; nothing said when the stream clock starts on MODE entry | Against today's Cloud-Inferenz (`_cloud_inference_tick` publishes only when there is an action; holds up to `stall_end_s` 15 s are legitimate) every gap > 1.0 s latched `setpoint_lost`, and spec C's leave-and-re-enter workaround latched at the re-entry cycle. SETPOINT now has no stream watchdog (§8.10) | CONFIRMED by reading the tick + the reference model (§12 P34) |
| C20 | This spec's rev 3 appendix §7.1: the continuous runaway guard "cannot fire in normal motion" | `wrong_way_joints(goal, present, 2048)` is true on 208 392 legal in-window pairs of joint 4 (window 796–3300 = 2504 ticks) and on 167 086 legal band pull-ins | CONFIRMED (§12 P37; REVIEW-B F-01, REVIEW-B2 N2) |
| C21 | Rev 3 appendix §3.6: the build number in "`project_name`'s companion field `BP_BUILD_NUMBER`" | `esp_app_desc_t` has no such field; a custom description in `.rodata_custom_desc` at offset 288 works on v6.1.1 **only with `-u <symbol>`** (without it the linker drops it) | CONFIRMED (§12 P42; REVIEW-B F-12) |
| C22 | Rev 3 HELLO_ACK `boot_count` (RTC_NOINIT) as the reboot signal; §8.7 "reset when `boot_count` changes" | On the ESP32 an EN-pin reset reports `ESP_RST_POWERON` and RTC_NOINIT keeps its value only across software restarts | CONFIRMED by the IDF headers (REVIEW-B2 §3.1, `dl/esp_system_v55.h`); `boot_id` replaces it |
| C23 | Rev 3 appendix §6.2: `Lock` (55) checked as a provisioning fact | `feetech_bus.REG_LOCK = 55  # RAM`; power-on value 1 | CONFIRMED by reading (REVIEW-B F-11) |
| C24 | Rev 3 §4.3: `read_failed` reworded to „… muss neu provisioniert werden." | The driver's `probe_bus` string is a cabling verdict („EEPROM-Kontrolle fehlgeschlagen ({e}) — Verkabelung prüfen und erneut versuchen.") | CONFIRMED by reading (`feetech_arm_node.py::FeetechArmNode.probe_bus`) |
| C25 | Rev 3 appendix §8: "two signings give the identical file" | True only for espsecure's own key-file signing; the host-openssl path of D-B19 gives a different signature each time | CONFIRMED (§12 P43: two signatures' sha256 differ) |
| C26 | Rev 3 D-B12/§12 P30: the verification key in "bootloader and app" | Only with `…_ON_BOOT_…`; with verification on update only (R2) the PEM is in the app (1 hit) and not in the bootloader (0) | CONFIRMED (§12 P42); revision 9: the shipped build compiles the raw X‖Y instead (1 hit / 0, §16 row 1) |
| C27 | REVIEW-B2's FX-C1 wording: runaway ⇔ `wrong_way(goal, present)` **and** present outside the band | Misses seam crossings whose goal lies near a window end (naive error < 2048): at 44.5 rad/s 285 of 2048 legal goals untripped on j2/j3's upper side, all 2048 on their lower side | CONFIRMED (§12 P37); folded instead: outside the band ∧ (armed ∨ `wrong_way`) on two consecutive cycles (appendix protocol §7.1, §12 P47) — the band catches the near-end crossings, `wrong_way` the unarmed ones |
| C28 | The driver's `_trajectory_cb` refusal order | `torque_off` → `bus_fault` → no known name → any non-finite value (whole message) → no points | CONFIRMED by reading (`feetech_arm_node.py::FeetechArmNode._trajectory_cb`) |
| C29 | REVIEW-B2's provisioning-register list (FX-C17) | `tools/feetech_provision.provision` writes exactly 7, 8, 9–12, 16–17, 18, 28–29, 30, 31–32, 33, 36, 40 (= 0), 55 (Lock 0 un-awaited and verified, Lock 1) | CONFIRMED by reading the tool's `_write_verify_*` and `bus.write` calls |
| C30 | This spec's header (revisions 4–6): "the driver, bus, geometry, activation agent, provisioning tool and `capture_timeline.py` are byte-identical" | True for all but `capture_timeline.py` since release 2.41.6 (`11bea706`, WP-3a: `observation_at`, `GridSampler`); `ClockMap` and `SourceHistory`, the parts B reads, are unchanged; `communicator.py` lost the camera pair picker (`50d2d166`) | CONFIRMED (§12 P48) |
| C31 | Appendix protocol §5.4 rule R0 "`q_j ∈ W_j` (today's check)" | Today's driver never refuses an inference sample: `_write_targets` clamps every sample to `JOINT_LIMITS_RAD` and then `rad_to_command_tick`; revision 4 refused only outside the EEPROM window, revision 6 outside `W_j` (window ∩ [128, 3967]). Nothing clamped an engine setpoint before the board, so a policy row beyond a joint's limit, or in ticks 3968–4095 of joints 2/3, would have been dropped instead of moving the arm to the limit. Fixed: the arm link clamps (B13, §8.3) | CONFIRMED by reading (§12 P54) |
| C32 | R2 (`5 000 ≤ span_us ≤ 100 000`) and spec C's C4-09 "a span the board's R2 refuses is refused by the bridge: nothing is sent" | The recorder allows 1–60 fps (`utils/recordTaskInfo.js::FPS_LIMITS`), so a V1 model trained below 10 fps runs with rows 111 ms–1 s apart and every 2-point message would be dropped: the arm would move only at the rest frames that end each queue. Fixed on B's side: such a row goes out as a rest frame (B13, §8.3); C's side is a seam item | CONFIRMED by reading (P54) |
| C33 | Appendix proofs X7 (revision 6): "encoders at 100 Hz through `TowerGuard.margins`" on today's driver | Today's driver reads and publishes at `LOOP_HZ` 50 and owns its bus; X7 samples `/joint_states` at 50 Hz and interpolates to 10 ms, reporting the bound | CONFIRMED by reading (P54) |
| C34 | B9 "READ regs 0–70"; X1/X2/X10 as written; research §1.1 "position loop (P 32, D 32, I 0)" | The STS table has registers past 70 that decide what X1 measures — 84 `Maximum_Velocity_Limit`, 85 `Maximum_Acceleration`, 86 `Acceleration_Multiplier` ("in effect when acceleration is 0", i.e. X1's `Acceleration 0` ramps) — and 21–27 (P, D, I, `Minimum_Startup_Force`, CW/CCW dead zone) that X2 and X10 measure; LeRobot 0.5.1 writes `Maximum_Acceleration` 254, `Acceleration` 254 and P 16 on its SO followers, so the SO-100 data the research fitted were most likely recorded at P 16 (PLAUSIBLE: the datasets do not record it). B9 now dumps 0–86, X1/X2/X10 record those registers, X2 also measures at P 16 | CONFIRMED (LeRobot 0.5.1 `motors/feetech/tables.py`, `feetech.py::configure_motors`, `so_follower.py::configure`, read in the server image, §12 P53) |
| C35 | Appendix protocol §3.8 `I_SETPOINT` = `seq u32, q f64[6]` (revision 6) | `setpoint(q, v_ff, span_s)` had no IPC field for the slope; `I_SETPOINT` now carries `v_ff f64[6]` and `span_us u32` | CONFIRMED by reading |
| C36 | Appendix protocol §4.2: a plain port on which ids 1–6 answer "if a board was already found → `follower_on_leader_port`" | With SW1 still in the set-up position the HAT's ESP32 port answers PROBE but its bus is `all_silent`, while the HAT's own servo socket (U1) reaches ids 1–6: the rule reported swapped cables. Now `unconverted_follower` (its sentence names SW1) whenever the found board's bus is silent | CONFIRMED by the schematic (P49) |
| C37 | B08/appendix §5.4 (revision 6): the generator's goal is "`round(q + v_ff·min(age, span)/10⁶)`" | The rounding was unnamed and the research simulates it with `np.round` (half to even) on floats; the integer port needs `div_round_half_away(q·10⁶ + v_ff·min(max(age,0), span_us), 10⁶)` in `int64_t` — a `long` version is equal on the host and differs in 138 458 of 200 000 cases on the ESP32 | CONFIRMED (P50) |

---

## 12. Probes run (command → observed)

P1. `git rev-parse HEAD; git status --porcelain; git branch --show-current` → `66382d27…`, clean, `main`.
P2. `cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_feetech_*.py'` → `Ran 324 tests in 62.4s OK`
(python3 3.14.5). `-p 'test_activation_agent.py'` → `Ran 60 … OK`; `-p 'test_collision_detector.py'` → `Ran 27 … OK`.
P3. Driver/provision/scan/geometry read in full where load-bearing (`probe_bus`, `_seed_goal_from_present_locked`,
`_verify_after_energise_locked`, `set_torque`, `_trajectory_cb`, `_read_tick`, `_write_targets`, `provision`,
`identify_feetech`, `limp_gravity_torques`, `collision_detector`, `ClockMap`).
P4. `/opt/miniconda3/envs/lerobot/bin/python -m pytest test/test_feetech_goal_edge_ceiling.py test/test_v1_ik.py
test/test_arm_geometry_v1.py -q -n 8` → `unrecognized arguments: -n 8`; without `-n` → `54 passed, 33 warnings in 9.00s`.
P5. Full `python3 -m unittest discover -s tests` (robotis_ai_setup) → `Ran 3218 tests in 252.9s FAILED (errors=10,
skipped=92)`, causes as C11, 0 failures.
P6. `scratch/architect-B/bus_timing.py` (framing from `feetech_bus.build_packet`) → follower 6, L=6 + 7 B write:
1.58/1.76/2.06/2.36/4.46 ms at t_turn 20/50/100/150/500 µs; L=15: 2.12/2.30/2.60/2.90/5.00; leader read-only L=2:
0.76/0.94/1.24/1.54/3.64; L=6: 1.00/1.18/1.48/1.78/3.88; duty at 100 Hz 21.2–26.0 %; today's sync-read deadline 140 ms.
P7. `scratch/architect-B/gravity_duty.py` → HOME τ2..4 = (0.934, −2.211, −0.413) N·m = 19/45/14 % of stall (4.90/4.90/2.94);
observation pose (−2.350, 0.560, −0.348) = 48/11/12 %; 121 330 above-table random poses: max 83/45/14 %, j2 ≥ 50 % in 29.2 %.
P8. `scratch/architect-B/vector_probe.py` → vectors generated from the AST-loaded driver in 0.06 s: edge 16 384, clamp
16 384, wrong-way 209 088 (1/16 grid), CRC+COBS 2 000; a C11 port under ASan+UBSan: `243856 cases, 0 mismatches`.
Mutants: `naive>=th` → **0 mismatches (missed)**; `d<=m` → 6; `4096-m` → 259.
P9. Full error domain wrong-way (73 719 cases, thresholds {0,1,401,2047,2048,2049,3000,4094,4095}) → C port 0 mismatches;
`naive>=th` mutant → 8 mismatches (caught).
P10. Interpolation parity: 760 000 samples, in-band waypoints → max |driver − kernel| = 1 tick; waypoints allowed to
cross the clamp band → 157 ticks.
P11. `feetech_bus.position_limit_window` for the V1 limits → sign +1 `[(1024,3072),(2048,4095),(2048,4095),(796,3300),
(1024,3072),(2048,3072)]`, sign −1 `[(1024,3072),(0,2048),(0,2048),(796,3300),(1024,3072),(1024,2048)]`.
P12. PROBE frame for the pinned layout → `00 03 01 01 01 02 04 09 45 44 42 50 7d a4 df f2 00`, no `0xFF`.
P13. `cc -fsanitize=fuzzer,address` on macOS → `libclang_rt.fuzzer_osx.a not found`; in `espressif/idf:v5.5.6` (Ubuntu
24.04) after `apt-get install clang` (18.1.3): a COBS/frame fuzzer → `Done 2000000 runs in 5 second(s)`, no finding.
P14. `docker pull espressif/idf:v5.5.6` → index `sha256:bf72fe7a…cac84` (amd64 `851f136a…cfb3`, arm64 `26776964…c112`);
`scratch/architect-B/idf_probe` (UART0 2 Mbaud, UART1 1 Mbaud pins 19/18, esp_timer ISR, ECDSA verify via mbedTLS) built
twice at different paths → app `9a0130ea…8495` ×2, bootloader `3e66aa39…f64f` ×2 (bit-identical); app 262 132 B (87 % of
a 0x1E0000 slot free), bootloader 23 472 B; resolved `CONFIG_ESP32_REV_MIN=0`, rollback y, anti-rollback unset,
flash encryption unset, BT unset, `CONFIG_SECURE_SIGNED_APPS_ECDSA_SCHEME=y`; map file: 0 linked sections from
libnet80211/libpp/libcoexist/libbtdm/libwpa (387 for the UART driver lib); no `/work/` path in the binary;
esptool/espsecure 4.12.0. (The throwaway signing key was deleted after the probe.)
P15. Docker Hub tags `espressif/idf`: v5.5.6 (2026-10-16), v6.0.3, v6.1.1 (2026-11-13); web search: v6.0 brings mbedTLS 4/PSA
and Picolibc; Espressif's 2026 flyer: 30-month support per release.
P16. Draft `windows-spikes.yml` (scratch) → `zizmor --min-severity low`: "No findings"; `actionlint`: exit 0. (zizmor's
online audits were not run.)
P17. Triggers of all nine workflows read: only `push` to `main` (ci, docker-publish, W2, W3), tags (release), `pull_request`
(supabase-migrate), dispatch/call (W6, trainer, W5) — nothing fires on `spike/**`.
P18. `docker-publish.yml` `on.push.paths` includes `tools/**` (and `robotis_ai_setup/docker/**`, `physical_ai_tools/**`).
P19. `test_licence_headers.py`: `ROOTS = [physical_ai_tools, open_manipulator, robotis_ai_setup, tools]`, `.c` not in
`EXTENSIONS`; `ci.yml::powershell-encoding` scans only `robotis_ai_setup` and `physical_ai_tools`.
P20. `.gitignore` has no rule for `native/`; `git check-ignore` of `native/...` → not ignored.
P21. `capture_timeline.ClockMap`: `WINDOW_S = 2.0`, `MAX_LAG_S = 0.5`.
P22. `git status --porcelain` at the end → see the returned `treeCheck`.
P23. Same probe project with `CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES=n` + `CONFIG_SECURE_BOOT_VERIFICATION_KEY` (a
throwaway public key) → `build_exit=0`, app 262 064 B; `espsecure.py sign_data --version 1` → "Signed 262064 bytes";
`espsecure.py verify_signature --version 1` → "Signature is valid"; signing twice → identical sha256 (`fa96c0a7…`).
The throwaway key was deleted.
P24. Read `physical_ai_server.py`: `_init_ros_service` service table (default group: `/task/command`, `/workflow/start`,
`/workflow/stop`, `/calibration/start`, `/huggingface/control`, `/workshop/mark_destination`, …; HF services on
`_hf_cb_group` = Reentrant), `_set_follower_torque` (`wait_for_service(timeout_sec=2.0)`, `_TORQUE_ON_HOLD_SETTLE_S` 0.2,
3.0 s call deadline), `_launch_workflow` (one `_set_follower_torque(True)` then `manager.start` → `_start_gate` =
`_workflow_start_gate` → `program_start_gate`), `_heartbeat_cb_group` (1 Hz heartbeat on its own group "so a
long-blocking callback on the node's default group … can no longer stall" it), `_sensor_loop` (stamps
`_sensor_alive_mono` before every `spin_once(timeout_sec=0.1)`; docstring: "thread dead, heartbeat still ticking"),
`main()` `MultiThreadedExecutor(num_threads=8)`, `signal_status.INGEST_ALIVE_S = 1.0`.
P25. `scratch/architect-B/rail_acceptance_probe.py` (the driver's `_trajectory_cb` + `interpolate_trajectory` extracted by
AST, 13 messages): installed — first point t > 0, single point 0.05 s, t₀ = 0, t₀ = −0.5 s (goal at receipt 0.25),
equal times, decreasing times, OMX names (claw kept at measured 0.9), positions shorter than names (rest from measured),
reordered subset; dropped with the running trajectory kept — NaN position, NaN time (`nicht-endliche Werte`), unknown
names (`ohne bekannte Gelenknamen`), empty points (silently), torque off (`Drehmoment ist aus`). Decreasing-times
evaluator for (0.2, 0.3 s), (0.3, 0.1 s), (0.4, 0.5 s): τ 0.0/0.1/0.2/0.3 → 0.2, 0.4 → 0.375, 0.5 → 0.4. Read the
producers: `build_segment`/`build_linear_segment` first sample at t = dt; `chunked_publish` re-bases each chunk;
`DataConverter` single point at `1.5·10⁹/fps` ns; `collision_monitor` relax hold 0.25 s.
P26. `scratch/architect-B/xproc_monotonic_probe.py`: 2 000 round trips, a child's `time.monotonic_ns()` lay outside the
parent's [send, receive] bracket 0 times (rtt p50 12.0 µs, p99 16.1 µs; `mach_absolute_time`, macOS only).
P27. `scratch/architect-B/clockmap_backlog_probe.py` with the real `capture_timeline.ClockMap`, 100 Hz board stamps,
engine stall S then a 5 ms burst: today's input (engine receipt) — S 0.3 s spacing kept; 0.8 s → 0.00–10.00 ms, error
spread 301.6 ms; 1.5 s → 1 001.6 ms; 3.0 s → 0.00–0.79 ms, 2 989 ms. `MAX_LAG_S = inf` — kept up to 1.5 s, collapsed at
3.0 s (0.00–0.79 ms). Arm-link arrival used directly — 9.01–10.94 ms. Unchanged `ClockMap` fed the arm-link arrival —
9.98–10.01 ms, spread 0.02 ms at every S.
P28. `scratch/architect-B/leader_max_torque_probe.py` (today's `tools/feetech_provision.py` unmodified, the suite's own
`_ProvFakeBus`, only `ARM_MAX_TORQUE`/`GRIPPER_MAX_TORQUE` patched to 0 and an in-memory spec with ids 11–16): the fake's
register 16 reads **0 before any write**; seeded with the factory 1000, the leader run writes `(16, 00 00)` once per
servo, reads back 0 on all six, writes `Torque_Enable` only as 0, records `max_torque` 0 ×6; the record checksum
differs from the same entries with 800/150 (`max_torque` is inside `record_checksum`); a second run writes nothing to
register 16 (read-compare-skip). The record has no `role` key today.
P29. In `espressif/idf@sha256:bf72fe7a…` (espsecure 4.12.0), throwaway keys only, deleted after: `sign_data --version 1
--keyfile <plain PEM>` → "Signed 4096 bytes"; `--keyfile <aes256 passphrase-protected PEM>` → "A fatal error occurred:
Incorrect ECDSA private key specified"; host-style `openssl dgst -sha256 -sign <passphrase PEM>` → DER → raw 64-byte
r‖s, then `sign_data --version 1 --pub-key pub.pem --signature sig.raw` → "Signed 4096 bytes"; `verify_signature
--version 1` with the matching public key → "Signature is valid", with another key → "Signature is not valid"; a DER
signature passed directly is refused ("expected 64 bytes long, provided string is 71"); signed file = data + 68 bytes. On
this macOS host, outside any container: `/opt/miniconda3/bin/openssl` (OpenSSL 3.5.6) and `/usr/bin/openssl`
(LibreSSL 3.3.6) both sign with a passphrase-protected EC PEM (`dgst -sha256 -sign -passin`), and both signatures,
converted to r‖s, assemble and verify "Signature is valid" in the pinned container (only the public PEM, the image
and the signature were mounted). All throwaway keys were deleted.
P30. The `idf_probe` project rebuilt (in the session scratchpad) with `CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES=n` and
`CONFIG_SECURE_BOOT_VERIFICATION_KEY` = a throwaway public PEM → `build_exit=0`; `pub.pem.S`
(`signature_verification_key_bin`) is generated in **both** the app build and `build/bootloader/`; the PEM text is
found in `bootloader.bin` (offset 1 360) and in the app `bp_probe.bin` (offset 34 348); the raw X‖Y and the DER are
in neither (the key is embedded as PEM text — `--check-key` greps the PEM). **Revision 9 (B03's spec correction):**
that finding describes the build this probe made, not a working one: ESP-IDF v6.1.1's run-time verifier
(`esp_secure_boot_verify_ecdsa_signature_block`) takes the key as the raw 64-byte X‖Y
(`SIGNATURE_VERIFICATION_KEYLEN` 64) and refuses a PEM, so B03 compiles the raw X‖Y, links the verifier with
`-u esp_secure_boot_verify_ecdsa_signature_block` and `--check-key` counts the raw key (1× in the app, 0× in the
bootloader; main file B03, appendix protocol §8).
P31. After the edits of 2026-11-25: `grep -n -i -E "train.and.run|train_and_run|OMX-T&R|S14|s14_" SPEC-B-*.md` →
only lines that say they are dropped or skipped: the header, §0, §1.1, B02's summary, B04's summary, §5, §9, §11 C17,
this probe, §13, and the appendix proofs' introduction and §3.3 note; no `acceptance`, `externalGates`, `failing test`,
script name, record-schema gate or bench-table row names them (the `gate` enum lists `OMX-LAG` and `LEADER-LIMP`, no
train-and-run gate).
P32. `git grep -l "PRIVATE KEY"` → `robotis_ai_setup/tests/test_phone_camera.py` (two dummy RSA PEM lines with
`# gitleaks:allow`), `robotis_ai_setup/pi_agent/phone_camera.py` and its test, `gui/app/phone_cert.py`,
`gui/app/scripts/new_phone_cert.ps1`; nothing under `tools/`. So the key fence scans `native/`, `tools/` and B's own
test files only, and builds its needle at run time.
P33. `scratch/architect-B/rail_fixture_reader_probe.py <repo> scratch/architect-C/probes/rail_fixture_sample.json` (C's
file read only): top level `list` of 6; the strict reader of §8.6 accepts it; the driver's AST-extracted
`_trajectory_cb` with `_last_positions = measured_q_at_receipt` installs 30/30/25/15/1/150 points (`workflow_chunk` ×2,
`replay_chunk` ×2, `inference_point`, `activation_home`; `joint_names` equal the driver's `JOINT_NAMES`
`['joint1' … 'joint5', 'RL_joint']`); a `torque_on: false` copy is dropped; refused: an object at the top level, a sixth
key, a missing `torque_on`, float `time_from_start`, `nanosec` = 10⁹, five measured values, `torque_on` = 1.
P34. `scratch/architect-B/setpoint_mode_model_probe.py`: a cycle-level reference model of appendix §5 under three rules
— OLD (SETPOINT stream watchdog fed by setpoints, no clock restart on MODE entry), ANY (fed by any frame), HB (the
settled rule: heartbeats only; TELEOP keeps its stream rule; MODE entry restarts the stream clock and keeps the goal).
After 2 s of 30 Hz setpoints: 10 s gap with heartbeats — OLD latches `SETPOINT_LOST` at 3.0 s, ANY/HB none, goal held,
the next setpoint applied at 12.0 s; C's dance (MODE HOLD at +0.5 s, MODE SETPOINT 30 ms before the next action) — OLD
latches at the re-entry cycle 11.97 s, ANY/HB none and no goal change at either MODE frame; the same with a late MODE
HOLD (+1.1 s) — OLD latches at 3.0 s and refuses the re-entry `latched`, ANY/HB none; engine dead — all latch at
3.0 s; sensor loop dead at 2.0 s while 1.67 s of queued setpoints play — OLD and ANY latch at 4.67 s, HB at 3.0 s and
refuses the late setpoints; TELEOP with heartbeats only — `TELEOP_LOST` 1.0 s after the last setpoint. Read in the code:
`_cloud_inference_tick` calls `publish_action` only `if r.action is not None`; `cloud_schedule.STALL_END_S_MAX = 15.0`.
P35. `scratch/architect-B/heartbeat_nonblocking_probe.py` (macOS, `AF_UNIX`, Python 3.13): raw `send_bytes` to a peer
that never reads stopped returning after 585 heartbeat-sized frames (8 190 B) — it blocks; the §8.9 mailbox client on
that full pipe: 2 000 `heartbeat()` calls p50 1.5 µs, p99 1.7 µs, max 57.4 µs, all `True`, 1 999 coalesced; peer killed
(SIGKILL): first `False` after 5.4 ms, 199/200 calls `False`, max call 18 µs, no exception reached the caller. (Under
`spawn` the authkey must be passed to the child, not re-derived — the arm link's stdin authkey of §8.2 did exactly that;
revision 4 removed the authkey with the listener, P41.)
P36. In `espressif/idf@sha256:bf72fe7a…`: a 262 064-byte image signed with `espsecure.py sign_data --version 1` (throwaway
key, deleted) → +68 bytes, the unsigned bytes an unchanged prefix, the block = little-endian u32 `0` + 64-byte r‖s
big-endian that verifies over the prefix (`ecdsa`, SHA-256; read as two little-endian halves it fails). Consistent with
P14/P23: the IDF-signed app was 262 132 B, the unsigned 262 064 B. `release.yml` triggers on tags `v*.*.*` only; `git grep
"releases/latest"` and `make_latest|--latest` in `.github/` find nothing.

**Revision 4 probes (2026-11-28/29, all under `docs/plans/2026-11-20-native-app-firmware/scratch/fold-B/`;
`PYTHONDONTWRITEBYTECODE=1`; outputs saved beside each script as `*.out`/`*.log`).** P14, P23, P29, P30 and P36 above
are the v5.5.6 results of revisions 1–3, kept for history; P42–P44 replace them for the pinned v6.1.1.
P37. `p_runaway.py` (today's driver through the suite's own `_load_node_functions`; windows from
`position_limit_window`; band = `BOOT_POSITION_TOLERANCE_TICKS` 400) → windows
`[(1024,3072),(2048,4095),(2048,4095),(796,3300),(1024,3072),(2048,3072)]`; (a) 24 111 060 in-window (goal, present)
pairs, stride 1: rev 3's `wrong_way` trips **208 392 (all joint 4)**, REVIEW-B2's FX-C1 wording 0, the rev 4 band rule
0; the inline predicate equals the driver's on 200 000 random pairs (0 mismatches); (b) 1 341 600 band pull-in states:
rev 4 0, rev 3 167 086; (c) 70 seam crossings (every joint, both sides, 0.5/2/5/10/20/44.5 rad/s, 100 Hz samples):
rev 4 trips every one no later than one cycle after the crossing (on j1/j4/j5/claw while still on the near side; the
smallest band-to-seam gap is 396 ticks ≈ 61 rad/s in one cycle), FX-C1's wording leaves up to 285 of 2048 legal goals
untripped at the first sample past the seam on j2/j3's upper side and all 2048 on their lower side; (d) the joint-4
sweep 796 → 3300 at the Acceleration-50 profile (139 cycles): rev 3 runaway trips, rev 4 not; tracking with rev 3's
wrapped error has 42 consecutive "no progress" cycles (N_TRACK 50), with the naive error 0; (e) out-of-register
presents −32767, −1, 32767 trip (and 4096 once the band is clipped to the register, as folded).
P38. `p_stop.py` (rev 4 PATH_DECEL in integers) → v ∈ {0, 1, 50, 99} ticks/s measure 0 (one tick per cycle = 100
ticks/s resolution) → HOLD at once; v 100 → T_stop 20 ms, 2 cycles; v 2840 (28 ticks/cycle) → 0.56 s, 56 cycles,
794.6 ticks (≤ bound 835); 5 000 → 1.0 s; 20 000 and 204 800 (a JUMP step) → capped 2.0 s; the step
`ceil(65536·dt/T_stop)` stays in 1…65536; over every integer speed 0…2840 the distance never exceeds
`v²/(2A) + v·dt` (largest difference 0); rev 3's literal `ceil(v/A)` is 0 for v = 0 (division by zero) and 1 s for
2840, not the stated 0.568 s.
P39. `p_dfu.py` → rev 3 (960-B chunks, detail = offset/1024): the resume offset differs from `bytes_written` at 281 of
299 drop points; rev 4 (512-B chunks, detail = offset/512): 0 of 3 999; a u16 detail addresses 32.0 MiB ≥ the
1.875 MiB slot; DFU_DATA payload 522 B, ≤ 536 B on the wire; stop-and-wait update of a 262 132-B image: typical
6.0 s, slow 13.4 s, worst 32.6 s (64 sector erases at the W25Q32FV maximum of 400 ms) → `FW_UPDATE_TIMEOUT_S` 120 s,
per-chunk deadline 1 s.
P40. `p_monitor.py` (a model of the rev 4 monitor rule, 50 ms sampling) → a healthy loop, a silent-bus boot probe
(12 ms per transaction), an NVS commit with one 400 ms erase in idle HOLD and a DFU with 64 such erases: no reset; a
hung bus task without flash: reset 200 ms after its last progress (1 200 ms); a hang right after a flash operation:
reset 200 ms after it (1 600 ms). TWDT 1 s > the longest single flash operation (400 ms).
P41. `p_ipc.py` (POSIX leg of the pre-connected pipe; `multiprocessing.Pipe()` + `subprocess` `pass_fds`), Python
3.13.13 and 3.12 (`p_ipc_py312.out`), identical results: two children talk, the arm link sees EOF 0.7 ms (3.12: 1.5 ms)
after the engine exits; a **silent peer** costs the arm link exactly its handshake deadline (exit 4 after 2.00 s, the
deadline the probe was given; revision 4 sets 120 s for the first `I_HELLO` and keeps 2 s for a begun frame, §8.2) and
blocks nothing; an end has no address (anonymous socketpair); with the station's copies left open the arm link is still
blocked 1.5 s after the engine exited (no EOF) — with them closed a SIGKILLed engine is seen in 9.4 ms (8.6 ms); a raw
sender to a peer that never reads stops after 40 frames of 200 B (8 KB, 0.4 s of 100 Hz samples). CPython 3.13's
`multiprocessing/connection.py::Pipe` read for Windows: `CreateNamedPipe(…, FILE_FLAG_FIRST_PIPE_INSTANCE, …, 1, …)`
then `CreateFile` of the second end and `ConnectNamedPipe` at once.
P42. ESP-IDF **v6.1.1**: `docker buildx imagetools inspect espressif/idf:v6.1.1` → index
`sha256:2b4f966c37eaedc19542b0637a5f850b2eff9478d8e858192aa0073d92c2dc91` (amd64 `sha256:e5b767c6…f05c`, arm64
`sha256:4cdef32c…3a9d`); GitHub releases: v6.1 2026-08-27, v6.1.1 2026-11-16 (v6.2 not released); pulled by digest
(arm64 host), the probe project `idf61_probe/` (UART0 2 Mbaud, UART1 1 Mbaud pins 19/18, esp_timer ISR, IO0 read, PSA
`psa_verify_message` over a raw r‖s, `bootloader_random_enable`/`esp_fill_random`/`esp_random`, NVS commit,
`esp_ota_begin(…, OTA_WITH_SEQUENTIAL_WRITES, …)`, `.rodata_custom_desc`, `PROJECT_VER "b7-prod"`; sdkconfig with
`SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT=y`, ON_BOOT unset, `BUILD_SIGNED_BINARIES=n`, a throwaway verification key)
built at `/work_a` and `/build/other/path` → `build_exit=0` both; app `5cf474a8…a4c4` ×2, bootloader `def54747…591c` ×2
(bit-identical); app 262 064 B, bootloader 18 528 B; resolved `CONFIG_ESP32_REV_MIN=0`, rollback y, anti-rollback
unset, flash encryption unset, BT unset, `SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT=y`, `# …ON_BOOT… is not set`; map: 0
linked sections from libnet80211/libpp/libcoexist/libbtdm/libwpa/libphy; the verification key's PEM text **1× in the
app, 0× in the bootloader** (revision 9: in the build B03 ships, the raw X‖Y, same counts — the
PEM build would have refused every signed update; P42's note); `esp_app_desc_t` magic `abcd5432`, version `b7-prod` at offset 48; the custom description
**absent** at offset 288 until the main component linked with `-u bp_image_desc`, then `EDBD`, build 7, variant 1 at
288 (`idf611_probe.log`); esptool 5.6.0 (`espsecure.py` a deprecated alias of `espsecure`). (Round 1 found the same
v6.1.1 build needed PSA instead of `mbedtls/ecdsa.h`; confirmed — the probe uses PSA.)
P43. External signing on v6.1.1, throwaway keys in the session scratchpad (deleted): host `openssl dgst -sha256 -sign`
with an aes256 passphrase PEM → DER → raw r‖s (stdlib) → `espsecure.py sign_data --version 1 --pub-key pub.pem
--signature sig.raw` → "Pre-calculated signatures found… Signed 262064 bytes"; `verify_signature` with the matching
key → "Signature is valid.", with another key → "Signature is not valid."; signed = unsigned + 68, prefix unchanged,
version word 0 (P36's layout holds); two host signatures of one file have different sha256 (`e21f30ea…` /
`28d49157…`).
P44. Guard vectors under QEMU on v6.1.1: review-B's `qemu_vectors_main.c` built as an esp32 app, merged flash image,
`qemu-system-xtensa -machine esp32` (`/opt/esp/tools/qemu-xtensa/esp_develop_9.2.2_20260417/…`) → `REVB
wrong_way=a74cf697 edge=d8708429 clamp=fc67559b char_min=0 sizeof_long=4`, equal to the driver's hashes
(`qemu_vectors_expected.py`, `equal: True`); the macOS host build gives the same hashes with signed `char` / 8-byte
`long` and with `-funsigned-char` (`qemu611.log`). The image was removed afterwards; `espressif/idf:v5.5.6` (pulled by
an earlier round) was left.
P45. Sizes recomputed for revision 4 (field sums, header 6 + CRC 4, COBS + 1, delimiter 1): STATE payload 83 B (the
u16 latch mask) → 95 B on the wire, 4.75 % of 2 Mbaud at 100 Hz; HEARTBEAT 16 B, 320 B/s at 20 Hz; HELLO_ACK E 171;
PROV_UNLOCK F 68; DFU_DATA ≤ 522 B payload; DIAG_STATE_RING_ITEM 37 B × 1 000 = 37 KB of RAM; I_FOLLOWER +4 (boot id)
+1 (latch mask).
P46. Read: `tools/feetech_provision.py::provision` writes registers 7, 8, 9–12, 16–17, 18, 28–29, 30, 31–32, 33, 36,
40 (only 0), 55 (C29); `feetech_arm_node.py::_trajectory_cb`'s refusal order (C28); `probe_bus`'s read-failure, band
and boot-edge strings (`self_healing=True` because its probe loop retries; C24); `BOOT_TORQUE_ON_ATTEMPTS` 3,
`BOOT_TORQUE_ON_RETRY_S` 1.0, `PHYSICAL_TORQUE_REFUSALS` = (`edge`, `wrongway`); ESP-IDF `SUPPORT_POLICY.md` (12
months Service, 18 months Maintenance, "Using an 'In Service' version is recommended when starting a new project").
P47. `p_runaway2.py` (the final rule after the independent check: torqued ∧ outside the band ∧ (armed ∨
`wrong_way(goal_eff, present, 2048)`) on two consecutive samples; armed set the first cycle inside the band after an
off → on transition and kept through a redundant ENERGISE) → (a) 289 780 in-band states with in-window goals (stride
3 × 37; inside the band no cycle is a candidate, so P37's full-domain counts carry over): 0 trips; (b) 940 legal
service-path energises from outside the band (start every 9 ticks, every goal the driver admits, pulled in at 200
ticks/s): 0 trips; (c) 72 seam crossings of armed joints (every joint, both sides, 0.5 … 44.5 rad/s, 100 Hz): 0 later
than two cycles after the crossing; (d) 10 unarmed joints (energised outside the band) forced across the seam: 10
tripped; (e) single corrupt out-of-band samples between in-band ones: 0 trips. The band rule of the first fold without
the `wrong_way` term leaves (d) untripped.

**Revision 7 probes (2026-12-02, final verification; scripts kept under `verify-b/`, larger outputs in the session
scratchpad `verify-spec-b/`; the report is `VERIFY-B-2026-12-02.md`).**
P48. `git log --oneline 2fe3c4c8..7822a590 -- <file>` for every reference file: `feetech_arm_node.py`, `feetech_bus.py`,
`feetech_geometry.py`, `activation_agent.py`, `scene_split.py`, `tools/feetech_provision.py`, `cloud_schedule.py` — no
commit; `capture_timeline.py` — `11bea706` (adds `observation_at`, `GridSampler`; a diff shows only additions, `ClockMap`
with `WINDOW_S 2.0` / `MAX_LAG_S 0.5` and `SourceHistory` unchanged); `communicator.py` — `50d2d166` (pair picker
removed); `physical_ai_server.py` — four commits (record rule, lens step, shutdown race), none in what B reads.
P49. The HAT (A): the Waveshare wiki page `Bus_Servo_Driver_HAT_(A)` (read 2026-12-02: ESP32-WROOM-32, two Type-C
ports, onboard TTL and RS-485 servo interfaces, input 9–25 V "must match the servo voltage", XT60 and 5.5 × 2.5 mm DC
jack, a Wi-Fi demo, the factory "servo transparent transmission" firmware; the wiki names no switch, key or LED, but the
board does: on the maker's photo, product page `bus-servo-driver-hat-a.htm`, "What's On Board", looked at 2026-12-25, the
USB socket next to the yellow XT60 plug is printed "Bus Servo" (U1), the outer one "ESP32-USB" (U2), each word on its
socket's side towards the plug; SW1 "ESP32" at one end and "USB" at the other; the keys "EN" and "BOOT"; the LEDs "TXD",
"RXD", "PWR". The owner's own board is compared once, page 1 of the sittings) and its
schematic `Bus_Servo_Driver_HAT_(A)_Sch.pdf` (Altium, 2024-04-27, sha256 `b204cd1f…8c3d`, rendered at 600 dpi and read
net by net, its text layer cross-checked by `pdftotext`): M1 ESP-WROOM-32; U2 CH343P on `Type_C2` → `U0RX`/`U0TX`, its
DTR/RTS → VT1/VT2 (S8050) → `#EN`/`IO0` with the classic table (RTS alone → EN low, DTR alone → IO0 low, both or
neither → nothing); U1 CH343P on `Type_C1`, TXD/RXD = `USB_TXD_485`/`USB_RXD_485`, DTR/RTS not connected; SW1 a
double-pole switch: common `Bus_TXD`/`Bus_RXD` to `IO19`/`IO18` in one position and to `USB_TXD_485`/`USB_RXD_485` in the
other (IO18 and IO19 occur nowhere else); TTL bus: Q1 (MMBT3906) on `U1TXD` → `TXEN` → U4 SN74LVC1G126 (drive while TX
low) and U6 SN74LVC1G125 (receive while TX high), `DATA` pulled up by R11 10 kΩ; RS-485: U5 SP3485EN on `TXD_485` (=
`Bus_TXD`) with fail-safe bias R18/R19 4.7 kΩ and a fixed 120 Ω termination, `Bus_RXD` = U8 SN74LVC1G08 (`U1RXD` AND
`RXD_485`); keys S1 on `IO0` (R2 10 kΩ, plus R6 10 kΩ at the module; the `CSI_MCLK` label on IO0 occurs once, i.e.
dangling) and S2 on `#EN` (R1 10 kΩ, C2 100 nF); power: H1 XT60PW-M-2P, DC1 DC005 5.5 × 2.5 mm, J1 DG128-2P all on the
servo rail (net `24V`), J2 not fitted, D10 LL4148 across the rail, SMAJ26CA at the buck input, MP9447 buck → `VDD5V`
→ D2, USB VBUS → D1, both into `5V` → SGM2212 3.3 V LDO; no fuse on the rail (F1/F2 are on the RS-485 lines); LEDs:
LED3 power, LED1/LED2 on `RXD_485`/`TXD_485`; the Pi header's GPIO14/15 = `P_TX`/`P_RX` = `U0RX`/`U0TX`.
P50. `verify-b/motion_qemu/` (the E0 generator `div_round_half_away(q·10⁶ + v_ff·min(max(age,0), span), 10⁶)`, R4, the
PATH_DECEL stop of appendix protocol §5.4 for every speed 0…2840 and 5 000/20 000/204 800 ticks/s, and the research's
tracker C port `bp_track2.c` verbatim with the MD8 per-joint limits and the `W_j` bands, 200 000 / 200 000 / 2 844 /
360 000 cases, FNV-1a hashed): host `cc -std=c11 -O1 -fsanitize=address,undefined` (and `-funsigned-char`) → `gen=83151b28
r4=91a852a3 stop=ded800d9 track=6d56cdcc`, no sanitizer report; the same source built for esp32 in
`espressif/idf:v5.5.6` (local, toolchain esp-14.2.0_20260121; the pinned v6.1.1 image had been removed after P44 — C11
fixed-width integer semantics do not depend on the line, and B09's run on the pinned image is the binding one)
and run under its `qemu-system-xtensa` → **identical hashes** (`char` unsigned, `sizeof(long)` 4); a variant computing
`q·10⁶ + v_ff·age` in `long` → equal to the `int64_t` hash on the host, **different in 138 458 of 200 000 cases on the
ESP32**.
P51. The research's `sim/setpoint_validate.py` re-run with its venv → output byte-identical to
`sim/out/setpoint_validate.json` (critic case refused R1, `isqrt32` true); `sim/c/bp_track2.c` rebuilt and
`check_c_port2.py` → 360 000 joint-cycles, 0 mismatches, largest goal step 29 ticks, 0 outside the band (192 ns per
6-joint cycle on this host).
P52. The MD8 table in Q8 per cycle (V capped at 2840 ticks/s): largest isqrt radicand 606 600 393 = 28 % of 2³¹
(joint 2's band edge); the C check's adversarial set 3 reaches 2 018 448 953 (94 %) — `isqrt32_ok` matters for a
re-derived table (X3), not for MD8's.
P53. In `ghcr.io/svendanilborodun/physical-ai-server-opi:2.41.2` (LeRobot 0.5.1): `motors/feetech/feetech.py::
configure_motors` writes `Return_Delay_Time` 0, `Maximum_Acceleration` 254 (protocol 0) and `Acceleration` 254;
`robots/so_follower/so_follower.py::configure` writes `P_Coefficient` 16 ("to avoid shakiness (Default is 32)"), I 0,
D 32; `tables.py` lists for STS `P/D/I_Coefficient` 21–23, `Minimum_Startup_Force` 24, `CW/CCW_Dead_Zone` 26/27,
`Goal_Position_2` 71, and the factory registers 80–86 (`Maximum_Velocity_Limit` 84, `Maximum_Acceleration` 85,
`Acceleration_Multiplier` 86 "in effect when acceleration is 0").
P54. Read: `feetech_arm_node.py` `LOOP_HZ = 50.0`, `_read_loop`/`_write_loop` at that period, `_write_targets` clamping
every sample (`JOINT_LIMITS_RAD`, then `rad_to_command_tick`); `physical_ai_manager/src/utils/recordTaskInfo.js`
`FPS_LIMITS = [1, 60]` and `components/Record/TaskCard.jsx` `min 1 max 60`; today's `_cloud_inference_tick` publishes
one point at `int(1.5e9/fps)` only `if r.action is not None`; `cloud_schedule.Schedule` has no `next_row` yet (spec C's
C5-07).
P55. `docker buildx imagetools inspect espressif/idf:v6.1.1` → index `sha256:2b4f966c…dc91`, amd64 `e5b767c6…f05c`
(unchanged since P42); `v6.1.2`, `v6.1.3`, `v6.2`, `v6.2.0`: not found on Docker Hub (2026-12-02).
P56. Recomputed: the golden PROBE wire bytes `00 03 01 01 01 02 04 09 45 44 42 50 7d a4 df f2 00` (CRC `0xf2dfa47d`, no
`0xFF` byte), `crc32("123456789") = 0xcbf43926`; on-wire sizes HEARTBEAT 16, STATE 95, SETPOINT F 32 44 (F 16 was 28),
HEALTH 78 (payload 66), HELLO_ACK 183 → 187 with `features`, ACK 20, DFU_DATA 536 B; TELEOP host → board 4.7 kB/s
(SETPOINT 4.4 + HEARTBEAT 0.32), board → host ≈ 10.3 kB/s (STATE 9.5 + HEALTH 0.78): 2.4 % and 5.2 % of 2 Mbaud.
P57. `scratch/architect-B/bus_timing.py` re-run → identical to P6 (1.58/1.76/2.06/2.36/4.46 ms; 14 + 6 × 12 + 56 bytes).
P58. Read spec C: C4-09's inference branch drops a refused slope ("nothing is sent"); C5-01 passes `leader_stamped`;
C4-0R's schema equals B13's reader; the native app keeps „Umgebung starten" (so the ported driver sentences that say
„die Umgebung neu starten" stay true); no spec-C text reads a tracker switch.

P59 (revision 10). Read `5040a007` (B02, `feat/native-r2-b02`): `x7_analyze.py`'s module docstring (a new leg begins
at the first message whose arm points leave the previous leg's line or run back along it) and
`test_native_bench_x7.py::ExecutedEqualToCommanded::test_zero_within_the_line_step` (`sweep` ≤ 0.5 mm, `d_min` in
[−0.2, 0.7] mm, `d_min_1ms` 0 ± 0.2 mm); `test_native_bench_teleop_lag.py::KnownLag::test_recovers_37ms` exists there.
Read `5db0deb5` (B05): `pipes.py::global_path` and `::container_paths` (the broker's named-object path and
`\\.\pipe\LOCAL\<name>` from inside). Read `native/protocol/arm_spec.py` at round 1 (`41d44ded`):
`ACCELERATION_TELEOP = ACCELERATION_SETPOINT = ACCELERATION_MOVING = 50`, so C1's bound is 0.30 rad today. Read
`lerobot_record.py::record_loop` in LeRobot 0.5.1 and 0.6.1: the teleop branch records `act_processed_teleop`
before the robot processor and `send_action`; 0.5.1's policy branch records the robot processor's output, also
before `send_action`'s clip; 0.6.1 has no policy branch (B14's recorded-action note).

---

## 13. Owner questions — answered 2026-11-25 (`SPEC-DECISIONS.md`)

- **Q-B1 — CI for `native/`** → *(conductor)* no `ci.yml` edit now; `native/` is proven through `robotis_ai_setup/tests`
  inside today's `python-tests` job; firmware container builds and long fuzz runs stay local or on `spike/*` branches.
  **The owner is asked again before the first pilot firmware**: release gate `OWNER-FW-CI` (asked when B18 merges), enforced by
  `sign_release.sh --channel pilot`, which refuses until the answer is recorded (D-B18, B10 `PilotGate`).
- **Q-B2 — Leader servos `Max_Torque_Limit = 0`** → *(owner)* (a), the leader is structurally limp: B11 provisions 0
  on ids 11–16 and B13 refuses a leader that is not limp (D-B20); LEADER-LIMP proves it on the real servos.
- **Q-B3 — Key custody** → *(owner)* (a): the owner holds the firmware release-signing key and the
  provisioning-authority key offline on an encrypted medium and signs and provisions locally; no CI secret. Spec C's
  app update-manifest key (C7-02, Q-C4) is held the same way. One custody text, `native/KEYS.md` (B03, B10); signing
  through the host `openssl` (D-B19); gate `OWNER-KEYS` was at B03 while every image that booted had to be signed;
  since owner R2 (verification on update only) it is at B10.
- **Q-B4 — OMX train-and-run baseline** → *(owner)* skip: no paid OMX training and no Cloud-Inferenz trials; the V1's
  train-and-run success bar is the owner's judgement at the trial gate; the OMX teleop-lag baseline (no spend) stays.

**Answered 2026-11-28 (review round, `SPEC-DECISIONS.md` R1–R5):** R1 new followers provisioned over the HAT's USB
socket before SW1 is glued; R2 signature checked on update only; R3 the newest in-service ESP-IDF line (v6.1.1); R4
the BOOT key stops and holds; R5 torque off after 5 minutes without a heartbeat (the limp fall accepted). Folded as §1.1
lists.

**Answered 2026-12-06** (`SPEC-DECISIONS.md` „Final verification answers"): O-V1 (P 32 stays; P 16 is decided with X2's
and X8's records, a provisioning change, ask-first), O-V2 (= spec C's OQ-C5: a malformed inference message ends the run
— spec C's C4-09), O-V3 (R2 keeps 5–100 ms; rows of a model below 10 fps go out as rest frames), O-V4 (register 85
decided with X1's record, ask-first), O-V5 (one `tracker_scale_pct`, as specified). Each is the default this spec
already carries; no text changes (revision 8).

No genuine fork of spec B is open. Left at their gates (not asked now): the carrier board before any sale (FX-F3) and
the content of the `OWNER-FW-CI` job (FX-F4, named in D-B18); the second encrypted key copy (§10) is a recommendation
the owner decides when he creates the keys. The open questions this fold raises for the owner are in §14.3.

---

## 14. Revision 4 (2026-11-28): review fold

Sources: `REVIEW-B2.md` §5 (58 fixes, both rounds deduplicated), `SPEC-DECISIONS.md` R1–R5 (and R6 at the seam). The
seam terms spec C uses are in `scratch/fold-seam.md`, which says exactly what §8 says. "appx P" = appendix protocol,
"appx R" = appendix proofs.

### 14.1 Every fix → where it was folded
| Fix | Folded into | Status |
|---|---|---|
| FX-A1 | appx P §3.6 (512-B chunks, detail = offset/512), B01 acc 10, B10 acc 1, §12 P39 | done |
| FX-A2 | appx P §2 (update-only session, `host_kind 4`), §3.1, B01, B03 acc 10, B13a, B10 acc 1, §8.1, §8.3 | done |
| FX-A3 | appx P §3.4 (per-type ACK deadlines), §3.6 (sequential OTA, flash only in idle states), §5.2; B01 acc 11, B08 acc 15, B10 acc 1 (400 ms erases), B13a; §8.3/§8.9 (`firmware_update` streamed, 120 s); §12 P39, P40 | done |
| FX-A4 | appx P §2 (freeze schedule, `proto_min = 1`), B01 acc 9, B10 (`FROZEN-DFU.json`), B18, §8.1 | done |
| FX-A5 | appx P §3.6 (`bp_image_desc_t` at offset 288 with `-u bp_image_desc`; `PROJECT_VER`), B03, B10; §11 C21; §12 P42 | done (custom description chosen: typed build number and variant; the `-u` flag is the probe's finding) |
| FX-A6 | appx P §2, §3.1 (`boot_id`), §3.8 (I_FOLLOWER), B03 (B3 counts by `boot_id`), B13a, B14 acc 3b; §8.3, §8.4, §8.7 (reset rule); §11 C22 | done |
| FX-A7 | appx P §3.8 (IPC header `len u32`, `IPC_MAX_PAYLOAD` 1 MiB, `traj_too_large`), B01 acc 13, B13 acc 4, §8.3 | done (u32 length chosen over 65 535: no producer is refused, the bound stays explicit) |
| FX-A8 | appx P §2, §3.1 (`schema_hash` in HELLO_ACK), B01 acc 12, B13a acc 1, appx P §4.2 | deviation: in HELLO_ACK only (PROBE_ACK stays the minimal frozen discovery reply) and refused in **every** build, not only dev builds — after B18 a mismatch is impossible by construction, before it a refusal is always right |
| FX-A9 | D-B4, §8.5 table, appx P §1, §12 P45 (16 B heartbeat, 95 B STATE after the u16 latch mask) | done |
| FX-B1 | D-B12, appx P §8, B03 (no key, unsigned `diag`), B10 (`OWNER-KEYS`), §9, §10, `native/KEYS.md`; §11 C26; §12 P42 | done (owner R2) |
| FX-B2 | D-B11, appx P §3.6 (variant check, per-variant counter), B10 acc 1 | done |
| FX-B3 | D-B3 (v6.1.1 pinned by digest), appx P §8, §12 P42–P44 (every dependent probe re-run) | done (owner R3) |
| FX-B4 | D-B15, appx P §6.4, §8 (`--qemu-vectors`, `-funsigned-char`), B03, B07a, B07, B10 `PilotGate`, §6.1; §12 P44 | done |
| FX-B5 | appx P §3.5, §5.1, §5.2 (progress per transaction, flash epoch, relaxed in PASSTHROUGH/UPDATE), B08 acc 15 (`core/monitor.c`), B09; §12 P40 | done |
| FX-B6 | §4 (graph + edge list), B07a, B13a (new), B03 ← B07a, B04 ← nothing, B08 ← B06/B07a/B07, B10 ← B14 (revision 4's check: B13a in the first fold), B17 ← B09, B07 acceptance names only its families | done, with a deviation: the 12-arm fixture module is B06's (`arm_cases.py`), not B02's, so B08 never waits for B02's bench records |
| FX-C1 | appx P §7.1 (runaway), §7.2 (tracking), §6.3/§6.4 (families, mutants 14–19), B15; §11 C20, C27; §12 P37, P47 | **deviation**: runaway ⇔ torqued ∧ present outside `[lo−400, hi+400]` ∧ (armed ∨ `wrong_way(goal_eff, present)`) on two consecutive cycles — REVIEW-B2's "`wrong_way` **and** outside the band" misses crossings whose goal lies near a window end (P37), so the band carries the test and `wrong_way` only widens it to unarmed joints; the arming flag keeps the legal service-path energise silent; the second cycle absorbs a corrupt reply (P47). Tracking uses the naive error as specified. Sign-off at B15 as planned (open question O-R4-1) |
| FX-C2 | appx P §3.5 (PROV_* in LIMP and PROVISION_FAULT; missing and duplicate servos), §3.6 (DFU in PROVISION_FAULT/BUS_SILENT/MIXED_TORQUE after torque-off), §5.1 table; B10 summary and acc 1–2; §8.3 `firmware_update`; D-B10 | **deviation (stricter)**: DFU_BEGIN needs torque mask 0 in every state, HOLD included (FX-C2 allowed an idle HOLD, i.e. an install under a held arm); the passthrough part shrinks to servo swaps (owner R1) — the acceptance runs on a jigged sim arm with one factory servo swapped in |
| FX-C3a | appx P §5.1 (register 42 read and window-clamped), B03, B08 acc 2 | done |
| FX-C3b | appx P §5.1, §4.1 (latch `RESTART_HOLD`, event `restart_hold`), B08 acc 1, §8.4, §8.5; D-B22 | **deviation**: its own latch and sentence instead of `LINK_LOST` with `data[0] = 3` (the latch mask grew to u16 anyway) |
| FX-C4 | appx P §5.4 (T_stop in µs, `max(dt, …)`, cap 2 s, v = 0 → HOLD), §6.3 `stop`, mutant 17, B08 acc 7; §12 P38 | done |
| FX-C5 | appx P §2, §5.5 (`link_stale`), B08 acc 11, §8.3 | deviation (stricter): `last_hb` is not reset by a HELLO (a re-HELLO mid-motion must not extend the motion), and motion needs a HEARTBEAT of the current session |
| FX-C6 | appx P §5.5 (every latch), §7.4, B08 acc 12 (`LatchEndsMode`), B14 acc 2, B15 acc 4, B16, §8.3 `mode` | done, generalised by revision 4's check: every latch set in TELEOP or SETPOINT ends the mode, not only a collision |
| FX-C7 | appx P §5.2, §5.3, B08 acc 14 | done, refined: a torque-OFF is read back and repeated once (→ `torque_off_failed`); a torque-ON that reads 0 becomes `SERVO_TORQUE_LOST` at once (the brown-out rule), never re-written |
| FX-C8 | appx P §6.3 (decoded −32767…32767), D-B15, B07a, B07 | done |
| FX-C9 | appx P §6.2, §6.5 (no `Lock`, also not in the leader fingerprint; `Return_Delay` after B9; Phase byte per model), §4.1 (214 retired), B07a; §11 C23 | done (drop chosen) |
| FX-C10 | appx P §3.2, §5.4 (APPEND relative to the queue base, `start_at_us` 0), B08 acc 7, B13 acc 4, §8.3 | done |
| FX-C11 | appx P §5.3, B08 acc 4, §6.1 | done (PLAN §2.4's wording is the owner's file; the exception is stated here) |
| FX-C12 | appx P §4.1, §7.4 (`COLLISION`/`collision`), B08 acc 3 (`read` vs `read_after_energise`), B14 (`teleop_prepare_stale` used), B13 acc 4 (refusal order), appx P §5.4 ("last HEARTBEAT"), §8.3 (physical vs retryable); §11 C28; seam file §5 | done |
| FX-C13 | appx P §3.6 (30 s abort, new HELLO aborts, `dfu_rejected`), B10 acc 1 | done |
| FX-C14 | appx P §2, §3.4, B13a acc 2 | done |
| FX-C15 | B09 acc 1 (unit list derived from the build) | done |
| FX-C16 | appx P §3.6 (`DFU_CONFIRM` 0x24), B10, §8.3 | done |
| FX-C17 | appx P §3.5 (register allowlist), B07a acc 3, B10 acc 2; §11 C29 | done |
| FX-D1 | appx P §3.5 (`timeout_ms` ≤ 500), §9.2 (commit delay), B06 acc 5, B10 acc 2, B11 acc 7 | done |
| FX-D2 | appx P §3.5 (true-random nonce, NVS counter, single use, 60 s expiry), B10 acc 2, HIL | done |
| FX-D3 | appx P §8, B10 (`--upload-done`, `--print-upload`), D-B19; §11 C25 | done (keep the signed file; `-sigopt nonce-type:1` is not in macOS's LibreSSL) |
| FX-D4 | appx P §3.7 (`DIAG_STATE_RING` in every variant), B09, appx R B4, §8.3 `read_state_ring` | done (ring in `prod` chosen: B4 signs off on `prod`, and a robot tier back within 10 s can read what the board did meanwhile; an older event — the idle torque-off at 300 s — is known from its latch, never from the 10 s ring) |
| FX-D5 | appx P §3.5, D-B13, B10, B11 (`KIT-ASSEMBLY.md`), §8.4, §9 | done (owner R1) |
| FX-E1 | D-B21, appx P §3.8, §8.2, B14 acc 3a, B04 (Windows leg), seam file §1; §12 P41 | done (pre-connected pipe chosen) |
| FX-E2 | appx P §3.8, §5.2, B14 acc 3b, §8.3, §8.4, seam file §3 | done |
| FX-E3 | §3 notation (clock, budget), B08, B13a, B14 acceptance, B18 | done |
| FX-E4 | appx P §3.8 (one sender, bounded queue, `ipc_overflow`), B14 acc 3b, §8.9 | done |
| FX-E5 | D-B17, appx P §6.5, B13 acc 3 | done |
| FX-E6 | appx P §4.2 (bauds, three PROBEs over ≥ 1 s, one EN pulse, `port_silent`), §4.3, B13 acc 2 | done |
| FX-E7 | appx P §4.3 (`read_failed` keeps the cabling remedy; `edge_at_boot`/`band` self-healing), §8.3 boot-energise rule, seam file §9 | done (C energises on a probe heal, so the self-healing wording stays true) |
| FX-E8 | §8.3 `config_tighten`, B13a acc 3, seam file §4 | **deviation**: the arm link re-applies the client's CONFIG after every new board session instead of the engine re-sending it — one place, no engine bookkeeping |
| FX-E9 | B05 acc 1 (`severity`), appx R §3.3 S5 | done |
| FX-E10 | appx P §4.3, §6.5 (`leader_out_of_range`), B13 acc 6, §8.3 | done |
| FX-E11 | §8.10 | done |
| FX-F1 | appx P §5.5 (idle torque-off), §7.3 (damping dropped), B08 acc 13, B09, §6.2, §8.4, §8.5, appx R RG-H1/HIL | done (owner R5) |
| FX-F2 | appx P §5.2, §5.5 (BOOT key), B08 acc 12, B09, §8.3–§8.5 | done (owner R4) |
| FX-F3 | §5 (carrier board before any sale) | not folded as work — left at its gate by the owner (`SPEC-DECISIONS.md`), recorded in §5 |
| FX-F4 | D-B18 (job content named), B18's question | done (the answer stays at gate `OWNER-FW-CI`) |
| FX-G1 | appx P §5.6 (195 ticks), D-B7 ("157" a sample) | done |
| FX-G2 | header (base `2fe3c4c8`), D-B5 (#4207), §6.2 (jacks, screw terminal), appx P §10 (no LED), B02/B06 (12 arms enumerated), appx R HIL ("no PROBE_ACK") | done |
| FX-G3 | appx P §3.3 (LOG sanitised), B13a | done |
| FX-G4 | §3 notation (Python ≥ 3.12) | done |
| FX-G5 | appx P §4.1 (`displayed` flag and list), §4.3, B13 acc 5, seam file §10 | done |

Count: **58 of 58 folded** — 49 as written (where the fix offered alternatives, the choice and its reason are in the
row; FX-C6 is folded as written and widened), 8 with a deviation (FX-A8, FX-B6, FX-C1, FX-C2, FX-C3b,
FX-C5, FX-C7, FX-E8), and FX-F3 recorded at its gate as the owner decided (no work this round).

### 14.2 Defects and improvements this fold found (neither review round named them)
1. **FX-C1's own predicate misses seam crossings** with a goal near a window end (P37, C27) → the band carries the test.
2. **A band rule without an arming condition would false-trip** on a legal service-path energise from outside the band
   (the driver allows j2/j3 down to tick 40) → `armed_j`.
3. **The custom app description is dropped by the linker** unless the component links with `-u <symbol>` (P42, C21).
4. **The band and boot-edge sentences promise a self-healing start** („… startet dann von selbst weiter"), true in the
   native product only if the engine energises again when the board's probe heals → the boot-energise rule of §8.3.
5. **The pre-connected pipe needs the station to close its copies** — otherwise a dead child is never noticed (P41),
   now a B14 test and a seam rule.
6. **B08 would have waited for B02's bench records** if it took the 12 arms from B02 → `arm_cases.py` is B06's.
7. **A DER parser in the firmware is avoidable attack surface**: PROV_UNLOCK carries raw r‖s, which PSA needs anyway; the
   host converts with the stdlib parser it already has.
8. **A HELLO must not reset the link watchdog's clock** (a mid-motion re-HELLO would extend the motion by up to 1 s).
9. **Verification on update only makes a bench key possible**: `bench` images carry a session key, so no bench image can
   pass a school HAT's signature check (a stronger D-B11 than either round asked for).
10. **The idle torque-off also covers fault states with adopted torque** (PROVISION_FAULT, MIXED_TORQUE).
11. **The leader fingerprint checked `Lock` too** (the same RAM register as FX-C9) → dropped there as well.
12. **esptool 5.6.0 renamed the tools** (`espsecure.py` is a deprecated alias of `espsecure`): `sign_release.sh` calls
    `espsecure` and accepts both (P42).

Found by the fold's independent check (one read-only sub-agent, effort xhigh) and verified here before folding:

13. **The first fold's runaway band rule missed an unarmed joint forced across the seam** (energised outside its band,
    never armed: j1 at tick 3550 pushed to tick 100) and would switch a joint off on one corrupt reply → the
    `wrong_way` term for unarmed joints and two consecutive cycles (appendix protocol §7.1, B15, mutants 18–19, P47).
14. **The first release-signed update could not happen inside B10**: B10's own pilot refusal holds every release
    signature until `OWNER-FW-CI`, asked at B18 → release gate `PILOT-FW-1` after B18 (§4); KIT-ASSEMBLY flashes the
    reproducible `prod` build until a pilot exists, and the first pilot must exceed every kit's build number.
15. **A 2 s first-`I_HELLO` deadline would kill the arm link** while a slow school PC still starts the robot tier
    (interpreter start, rclpy/numpy imports) → `IPC_HELLO_WAIT_S` = 120 s for the first `I_HELLO`, 2 s for a begun
    frame (§8.2, seam change 1).
16. **DFU in an idle HOLD installs under a held arm** → torque mask 0 in every state (FX-C2 made stricter, seam
    change 2).
17. **B10's update surface lived in B14's files without the edge, and `dfu.py` was writable by B13, B14 and B10** →
    B10←B14, `dfu.py` B10's alone, `firmware_update` and its streamed test in B10 (§4).
18. **"A latch ends TELEOP" was stated for three latches only** → every latch ends TELEOP and SETPOINT (appendix
    protocol §5.5, B08/B14/B15/B16 tests, seam change 5).
19. **The 10 s state ring cannot hold the idle torque-off** (it comes 300 s after the PC left) → the latch is the
    source; `read_state_ring` documents what it can and cannot explain (seam change 6).
20. **`clear_latch` had no key for `runaway` and `servo_torque_lost`** although both latches clear by CLEAR_LATCH (seam
    change 3).
21. **The idle torque-off judged only the believed torque mask**, so a servo energised behind the board's back stayed
    torqued forever → "believed or last read `Torque_Enable 1`" (seam change 4).
22. Smaller: an equal CONFIG re-send is a no-op (appendix protocol §3.2); B13a's ACK-timing test matched the re-send
    rule wrongly (a late ACK matches its `cmd_id`); a `diag` HAT takes a `prod` image over DFU only in a bench session;
    §8.4 said "every image that boots is signed" (with verification on update only, what boots is not checked); the
    schema hash of a frozen version is its FROZEN file's, and an update-only session is exempt; stale texts (B13's
    leader `Lock` check, the `empty_trajectory` exemption sentence, §6.1's stop-vector owner).

### 14.3 Open questions for the owner (safe default folded; nothing waits on them before B15's sign-off)
- **O-R4-1 — ANSWERED 2026-11-29 (`SPEC-DECISIONS.md` R16): the owner chose the wider rule below; B15's bench
  sign-off still applies.** (Rule §2, at B15's sign-off) The folded runaway guard switches a joint off when, for two consecutive
  cycles, it lies more than 400 ticks (≈ 35°) beyond its window while torqued, and it has been inside the band since it
  was energised or its naive error runs the long way — a superset of "would run the wrong way across the seam", which
  is what the owner approved. The probes show it never trips on a legal state (incl. every legal energise from outside
  the band and single corrupt replies) and catches every crossing within two cycles, armed or not; the narrower
  variant (only when the naive error also points the long way) misses crossings. Default folded: the wider rule. The
  owner confirms or narrows it when he signs off the guard.
- **O-R4-2 (information, no answer needed):** the bench damping capability (register-40 value 2, `DIAG_DAMP`, the B8
  bench) is removed because R5 removed its only purpose; bringing it back is a one-line trigger in §5.

### 14.4 What changed elsewhere in this file
Header (base, revision, 21 WPs), §0, D-B3/D-B4/D-B5/D-B7/D-B10–D-B19 and the new D-B21/D-B22, §1.1 (R1–R6), §2, §3
notation, B01–B19 with B07a and B13a, §4, §5, §6, §7, §8.1–§8.10, §9, §10, §11 C20–C29, §12 P37–P47, §13. After the
independent check (findings 13–22 of §14.2): §4 (release gate `PILOT-FW-1`, B10←B14), B03/B08/B10/B11/B13/B13a/
B14/B15/B16, §6.1, §7, §8.1–§8.4, §12 P41/P47, R2's row; the seam file `scratch/fold-seam.md` lists the seven changed
terms at its top (old → new). Both
appendices carry the matching changes (appendix protocol: §2, §3.1–§3.8, §4.1–§4.3, §5.1–§5.6, §6.2–§6.5, §7, §8,
§9.2–§9.3, §10; appendix proofs: RG-H1, B4, B8, HIL, P7, S5, S11, KIT-ASSEMBLY and the new PILOT-FW-1).

---

## 15. Ideas to take up when B is built (recorded 2026-11-29, not folded)

Owner, 2026-11-29: „Include this as a idea in B which will be taken care of when we are at B." Nothing in this
section changes a work package, a gate or a number of revision 4. Each idea is decided when its package comes up: the
build conductor brings it to the owner with the bench data the idea names; a yes is a Rule §2 change (ask-first) and is
folded into the package at that point. Every idea is decided before B18 freezes protocol 1.

### IDEA-B1 — Collision detection beyond the stall residual

**Why.** B16's detector (appendix protocol §7.4) has the right architecture — on the board, 100 Hz, gravity-compensated,
a latched hold in place, proven with a force gauge and a zero-false-trip soak — but it is the least capable model-based
detector. Its limits: the 0.05 rad/s gate fires only once the arm has stalled, never on an impact while moving; its
signal is `Present_Load`, the servo's PWM duty, which also climbs with speed and supply voltage, not its current; the
compiled scope is teleop only, so programs, jog, home glides, replay and Cloud-Inferenz have no collision stop; the
claw is excluded; the parameters are fitted once per design, not per kit. Background: Haddadin, De Luca, Albu-Schäffer,
*Robot Collisions* (IEEE T-RO 2017) — model-based residuals and the momentum observer; Mamedov & Mikhel (Frontiers in
Robotics and AI, 2020) — on a UR10e the accuracy of the identified model mattered more than the observer chosen.

| # | Idea | What it changes | Evidence needed before deciding | Lands in |
|---|---|---|---|---|
| 1 | Current as the signal | The per-cycle `SYNC_READ(56, 6 B)` becomes `SYNC_READ(56, 15 B)`, so `Present_Current` (69) of every servo is read every cycle (ESTIMATE ≈ +0.5 ms of the 10 ms cycle: 54 more bytes at 1 Mbaud, no extra turnaround); the residual is fitted on current, with load as a cross-check. **Recorded since 2026-12-25, not used: the bench image alone reads and sends it (`DIAG_CURRENTS`), so B6's maps can hold it; the product's image goes on with 6 B until B1 has measured the longer read** | B6 already logs current beside load; B1's bus timing with the longer read | B16, appendix protocol §5.2/§7.4, B03/B09 cycle budget |
| 2 | Inertia term and a speed-dependent threshold | A momentum-observer-style inertia term (the 5-joint M(q) is cheap in float32) lets the hard 0.05 rad/s gate become a threshold that grows with speed, so an impact while moving is caught. The gate is never dropped without the inertia term (every acceleration would trip) | B6 gains moving-impact runs (spring-gauge contacts at 3 speeds) and the 30-min soak repeated with the gate replaced | B16, appendix protocol §7.4, appendix proofs B6 |
| 3 | Servo-response tracking stop | B15's fixed rule (300 ticks ≈ 26° of lag for 0.5 s) is replaced by a model of the servo's own position loop (goal, `Goal_Speed` 2840, `Acceleration` 50, its lag) that trips on a speed-dependent deviation within ≈ 100 ms; it covers programs and inference, where the collision stop is off by default. **Revision 6 note (owner 2026-12-02, MD10):** evaluated on bench data under the executor that ships — the register is 50 until X1 and may become 254 in TELEOP/SETPOINT (MD5), and the model must use the planner X1 identifies; it needs a goal that does not race far ahead of the arm, which the tracker gives (goal − arm 60 / 45 ticks at normal timing, 124 / 82 at a far start, simulated) and the board generator at `Acceleration` 254 at normal timing too (120 / 92; 326 at a far start); the simulated figures ignore gravity offsets (X2) | B5/VR12 records; the model fitted per servo model (777, 2825); X1, X2 | B15, appendix protocol §7.2 |
| 4 | Lower torque caps where gravity allows | Inherent force limiting in every mode, without any detection: a per-joint `Max_Torque_Limit` below 800 on joint 1 (base) and joint 5 (wrist roll), possibly joint 4; the claw's value finished by VR5 | Per-joint torque budgets (peak current in fast teleop and in programs) from B6 and RG-H1. The provisioning tool, `arm_spec.py` and §6.2's exact-equality fingerprint move together | B11, B07a, `arm_spec.py` |
| 5 | Programs in scope (**decided 2026-12-11, owner N7 with M5 = (a): every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7), after X11's 180 legs show 0 false trips; B16 revision 10**) | The compiled scope becomes {TELEOP, PROGRAM}; SETPOINT (Cloud-Inferenz) stays off, because a policy presses objects on purpose and Rule §2 runs inference raw | B6's soak run with typical Roboter Studio programs (grasps; a Position taught touching the table): 0 false trips | O10 (owner), B16, spec C C5-03's mode table |
| 6 | A fit per kit | A short fit run at kit assembly re-fits each kit's offsets d and friction b (gears differ from servo to servo) and stores them on the board | The spread of a, b, c, d across at least two arms in B6; where the per-kit values live (NVS, signed record) | B11 (`KIT-ASSEMBLY.md`), B16 |

**Item 2, what it would take and what it could break (2026-12-25; decided after B6's `touch`, with its numbers in hand).** What the gate costs is now known
(appendix protocol §7.4): an arm that is led does not stall on a contact, so the stop trips when the leader rests.
- *The signal.* `Present_Load` is the PWM duty, and a servo that lags pushes harder: goal − reading runs up with speed whether or not anything is met. The
  model's b and c hold a steady speed; a start, a stop and a turn they do not. Current against speed is the cleaner signal (item 1); B6 records it
  ten times a second, too slowly to judge with.
- *The model.* Either a threshold that grows with speed, if the maps allow it, or the inertia term, with an acceleration taken from readings 10 ms apart or
  from the commanded path.
- *The number that decides.* `b6_fit.py` prints, from every load map and every quiet half hour, the θ each joint would need up to 0.3, 1 and 5 rad/s not to trip with
  nothing touched. Up to about twice today's θ a threshold by speed is enough; far above it the stop would see a moving contact no sooner than today, and items 1
  and 2 are needed together. `touch` says what there is to win: the peak at each speed, and how long the residual had been beyond θ before the trip (`looked_away_ms`).
- *The false stops it could bring.* The start and end of every glide; a quick turn of the leader (friction changes its sign at once); what the claw carries; gears
  that are stiff in the morning; a dip of the supply. Each ends teleoperation and discards the take being recorded, and a take that presses on something on purpose
  would trip it too. So the half hour of B6 and X11's 180 legs have to be done again with it.

**Not proposed:** a learning-based detector (not verifiable as a safety function today); external sensing such as a
sensor skin (new hardware).

**Constraint.** Ideas 1, 2 and 6 can change what STATE, HEALTH or CONFIG carry, so they are decided before B18;
after the freeze each costs a protocol version (N / N−1).


### IDEA-B2 — LeRobot's SO-101 leader recipe as the default leader design (O4) (recorded 2026-11-30)

**Why.** O4 asks for a lighter leader that turns easily by hand; appendix proofs §4.1 lists what its design must hand
to software (servo model, zero, direction, gear ratio, travel window, claw table). LeRobot's SO-101 already ships such
a leader: the same Feetech STS3215 servo family as the V1's follower, with gentler gear ratios on some joints, mapped
to the follower one-to-one in calibrated joint space („the same position values when they are in the same physical
position", LeRobot `docs/source/so101.mdx`; `docs/specs/2026-11-30-dataset-fidelity/PROPOSAL.md` §6 O4). That is
the shape B13's `mapping.py` O4 slot already expects.

**What it would change.** O4's default design: STS3215 servos with SO-101's gearing on the V1 leader's geometry
(`LEADER_ACCEPTED_MODELS` = 777); `mapping.py`'s O4 row = identity in calibrated joint space (per-joint offset and
sign from one jig pose, ratio 1) plus a two-point (closed, open) claw map onto the follower's commanded band; the
recorded action stays follower joint radians. The interim (a second V1 provisioned `--role leader`) is unchanged.

**To check before deciding.** (1) `PLAN.md` wants **12 V** leader servos; SO-101's leader uses the low-voltage
variants — a 12 V variant with that gearing must exist, or the owner changes the row. (2) Ratio 1 holds only if the
encoder reads the output shaft (PLAUSIBLE for the STS3215, unproven here): measure 4096 ticks per output turn on
each gearing. (3) LEADER-LIMP repeated on each gearing (`Max_Torque_Limit 0` = no output). (4) The gentler gearing
backdrives under gravity; whether the leader then needs no holding at rest is a bench question.

**When it is decided.** When O4's mechanical design starts, before B11 provisions the leader role and B13 fixes the
`mapping.py` table, and in any case before B18. The owner raised it on 2026-11-29 and left recording it to the
conductor on 2026-11-30.

**Adopted 2026-12-12 (owner O4; `LEADER-DESIGN-O4.md` revision 3; §17), with four deviations.** (a) The servos are
position sensors only — torque off forever, as Q-B2's structurally limp leader already required. (b) One variant on
every joint, the owner's ST3215-C001 — SO-101's own shoulder part, 7.4 V class (CONFIRMED, Feetech's page), PLAUSIBLY
1:345 — instead of SO-101's per-joint gearing; check (1)'s 12 V question is answered by a 7.4 V part with its own 6 V
supply on a barrel plug; PLAN's „12 V" row is changed. 1:345 is the stiffest gearing, so LEADER-FEEL judges the base,
wrist and claw (the owner decides on a fail; removing the gears, SO-100's method, is his option). (c) Two
zero-free-length springs carry the weight (shoulder ≈ 0.65 N·m, elbow ≈ 0.81 N·m through a belt; an overhead spring
reel the fallback); C001's friction may let LEADER-STAY shrink them. (d) The claw map is the identity (the follower's
claw mechanics copied), the general two-point form's special case. Check (2): Feetech gives C001 a 12-bit encoder,
4096 per 360°, and an STS3215's resolution is specified at the output (C044's 0.088° per count), so ratio 1 holds
(PLAUSIBLE for C001) — the sample bench measures 4096 ticks per output turn. Check (3): LEADER-LIMP runs on C001 in the
sample bench and on the built leader. Check (4): the springs carry the weight; LEADER-STAY proves the friction holds
the residual. The interim (a second V1 provisioned `--role leader`) is
dropped: the owner wants no stand-in for now.

---

## 16. Revision 9 (2026-12-11): round 1 as built — every place where the code and this specification differed

Built at `feat/native-round1` `41d44ded`; verified by `VERIFY-R1-firmware.md`, `VERIFY-R1-armlink.md`,
`VERIFY-R1-ci-seams.md` and their re-checks; the builders' notes are in `BUILD-LOG-round1.md`. „Followed" names the
side this revision takes; „code" means the specification now says what the code does.

| # | Where | This file said | The code does | Followed |
|---|---|---|---|---|
| 1 | B03, appendix protocol §8, §12 P42, §11 C26 | the verification key compiled as PEM text; `--check-key` greps the PEM | the raw 64-byte X‖Y (`tools/fwbuild.py::key_raw`); ESP-IDF v6.1.1's verifier refuses any other length at run time, so a PEM builds and then refuses every signed update; `-u esp_secure_boot_verify_ecdsa_signature_block` keeps the verifier and the key; `--check-key` finds the raw key 1× in the app, 0× in the bootloader. P42 and C26 stay as the history of a PEM build | code (it binds B10) |
| 2 | B03 | `espsecure sign_data` / `verify_signature` | `sign-data` / `verify-signature` (esptool 5.6.0); `sign_release.sh --channel pilot` exits 64 (B10's) | code |
| 3 | B03, appendix protocol §3.7 (DIAG_RESULT) | a histogram of 32 bins × 50 µs (0–1.6 ms) | 32 bins × 250 µs (0–8 ms, the last bin open-ended; `BP_DIAG_HIST_BIN_US`), p50/p99/max exact; SYNC_READ replies attributed by the id they carry, as the driver does | code |
| 4 | B03 | — | the boot probe stops reading a servo at its first failed read (six silent servos would take 1.12 s > the 1 s watchdog); FW-4: a flag, never filed under the next register | code |
| 5 | B03 | — | in `diag`, ENERGISE, DFU_* and REBOOT answer `not_in_variant` | code |
| 6 | B03, B12, appendix protocol §8 | `bench`: `CONFIG_BT_ENABLED=y` | `bench` is built with `MINIMAL_BUILD`, which has no `bt` component: B12 must add it | code; B12 adds it |
| 7 | B07a, appendix protocol §6.2 | `Return_Delay`'s CHECK compiled out (the register still read) | register 7 is not read at all (`BP_FP_NOT_READ`, FW-4), like today's driver | code |
| 8 | B07a | — | a failed model read is reported `model`, as the driver does (not `read_failed`); §6.2's checks run after the driver's whole six-servo verdict | code |
| 9 | B07a | the per-model Phase byte compared once B9 recorded it | the renderer refuses it and the C `#error`s until B9 records it | code |
| 10 | B07a/B07 | the boot band and edge rules twice until B07 | ONE implementation (the fingerprint uses the public guard functions; probe hash unchanged) | code |
| 11 | B07a, appendix protocol §6.1 | the driver's comment „a tolerance ≥ 4096 disables the band check" | the driver's code still refuses over-range readings up to 32767; ported as the code, pinned by a test | code |
| 12 | B07 | one vector line per case | runs of identical results (one line per case is ≈ 10 MB); the runner refuses a gap or an overlap; `tools/fwbuild.py` embeds every guard vector file, but no committed tool runs the KERNEL families on the ESP32 yet (a reviewer's own QEMU project does, 0 mismatches) | code; B09 adds the kernel families |
| 13 | B06 acceptance 5 | a 200 ms commit within a 0.2 s budget succeeds | impossible in a faithful simulator (turnaround + wire time): 199 ms passes, 200 ms fails | code (review AL-11) |
| 14 | B06 | case 6 „joint 3 at 4090 wraps to 5" on a limp arm | refused `edge` on a limp arm; the wrong-way case uses an energised arm | code |
| 15 | B06 | overload protection only | overcurrent (registers 28/38) and overheat (13) unload per the factory register 44 (review AL-9; on a provisioned V1 overload always trips first, so only overheat drops a servo by itself — an ASSUMPTION until B9) | code |
| 16 | B08, appendix protocol §2 | the last 16 `(cmd_id, result)` | 32; a new id takes a free or the OLDEST answered slot, never a queued one; `busy` takes none (FW-1, FW-R2) | code |
| 17 | B08, appendix protocol §2 | `cmd_id ≠ 0` (unenforced) | `cmd_id` 0 fails the decoders' bad-value check: ERROR `bad_length`, no ACK; the Python encoder refuses it (FW-5) | code |
| 18 | B08, appendix protocol §2 | „no command crosses a session" (the client's rule) | the board enforces it too: a command still queued from an older session is dropped unanswered at a HELLO (FW-R4) | code |
| 19 | B08, appendix protocol §5.2 | `bus_progress` counted by the kernel | ONE counter in `core/busio.c` for every transaction of every caller, the probe included, and once per tick (FW-3) | code |
| 20 | B08, appendix protocol §5.4 | HOLD_MEASURED: goal := measured (since D-20261225-b16-hold-neither-presses-nor-sinks plus its hang) | a joint whose servo is missing keeps its commanded goal (FW-6) | code |
| 21 | B08, B01 | the bootstrap freeze pins layouts | it pins the codes those layouts carry and `kernel_state` too (FW-7) | code |
| 22 | B08 | `render.py` | one pass after an `arm_spec.py` change, X3's re-derivation included (FW-8) | code |
| 23 | B08, appendix protocol §5.5, §9 | 300 s after the last heartbeat; (builder: once per silence) | D1's reference, the 1 s retry, FW-R5's unknown read-back | code (owner D1) |
| 24 | B08 | an edge-parked boot refused `edge` | probe code `edge_at_boot` → PROVISION_FAULT, ENERGISE answers `provision_fault` detail 208, re-probed every 1 s; the sentence is the driver's edge sentence with the self-healing tail — the driver's behaviour | code |
| 25 | B08 | — | a partial torque mask reads MIXED_TORQUE; the idle reference at boot is the first tick; `setpoint_refused` with rule 5 carries `data[2]` = `latched` or `bad_mode`, the first refusal at once, then once a second | code |
| 26 | B08 | — | the health thresholds 60 °C, 1.5 A for 10 s, 10.8 V are PROPOSED | open: B09 sign-off |
| 27 | B08 (FW-10) | — | the live SYNC_READ uses the driver-equal parser; after a corrupt reply the remaining servos are re-read one by one (≈ 1.3 ms a cycle; all six silent 6.9 ms; the ENERGISE cycle 4.3 ms, one 10.3 ms overrun at a 250 µs servo turnaround) | code; B09 measures the turnaround |
| 28 | B08, appendix protocol §3.3 (owner D6) | — | ARM_SPEC 0x48; the hash covers 90 constants (`b72e8c4423901dcb` at `41d44ded`) | code |
| 29 | appendix protocol §4.1 | `traj_aborted` pending | 126 `traj_aborted`, 74 `arm_spec_missing` | code |
| 30 | C4-0R (spec C) | 2 ulp off Linux; exact = Linux with FMA+AVX2 | decided by the result; `max(2·ulp, 1e-12 rad)`; exactness required only under `EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE=1` | code (owner D5) |
| 31 | B13a, B14, §8.4 | the arrival stamp „first in the reader" / „after decoding" | right after the read that completed the frame returns, before decoding | code (review CI-21) |
| 32 | B13a, appendix protocol §3.3 | LOG: bytes < 0x20 and 0x7F → `?` | every byte outside 0x20–0x7E | code |
| 33 | B13a | „CONFIG in force before the first new sample" | only the link order guarantees it (a STATE's `board_us` is the cycle's read time, ≈ 0.4 ms before the ACK) | code |
| 34 | B13a | — | `SILENCE_S` = 1.5 s, flash commands exempt (review AL-2) | code |
| 35 | B13a | `boot` only for a new `boot_id` after the first session | the first session too (`board_us` 0 when made from HELLO_ACK); spec C's bridge treats a `boot` before its first sample as an attach | code (review AL-12) |
| 36 | B13a | a missing ARM_SPEC refused like a wrong one | re-PROBE; three misses per connect → `arm_spec_missing` | code (decision O5) |
| 37 | B13a, appendix protocol §3.4 | a re-send is „safe by the duplicate rule" | only with the window, the lane, the fence and the epoch of §8.12 | code |
| 38 | B13, appendix protocol §4.2 | PROBE first, then PING | PING first | code (owner D3) |
| 39 | B13 | the leader link with the raw transport | the read-only bus alone; only `discovery.py` opens a port; the fence of acceptance 3 | code (owner D2) |
| 40 | B13 | APPENDs streamed against `queue_free` (four in flight) | one in flight; abort + STOP; `superseded` | code (reviews AL-1, AL-R6) |
| 41 | B13 | strictly increasing messages go as they are | also resampled when two points are closer than 10 ms; one heap pass | code |
| 42 | B13 acceptance 4 | a 300-point message waits for `queue_free` | it fits the 512-point queue and never waits; the test uses 2 000 points | code |
| 43 | B13 acceptance 6 | `Return_Delay` → its fp code | only once B9 sets `RETURN_DELAY_CHECKED` | code |
| 44 | §8.3 | `traj` modes `replace`, `from_current`, `append` | `replace` only (the rail's JUMP) | code (review CI-21) |
| 45 | appendix protocol §3.8 | `n_pos ≤ n_names` | every position is carried and checked (the driver refuses a non-finite position at any index) | code (review CI-21) |
| 46 | appendix protocol §4.3 | `traj_too_large`: „… zu viele Punkte." | „… zu viele Punkte für die Übertragung." | code |
| 47 | B04 acceptance 1 | the draft's SHA equals the repository's pin | the draft names actions the repository pins exactly once; the staged copy carries the pins (review CI-R2) | code |
| 48 | B04 acceptance 2 | CRLF in the index | impossible under `eol=crlf`: the attribute, CRLF in the working tree, LF in the index, the BOM in the blob | code |
| 49 | B04 | `-LogonType Password -RunLevel Limited` | `Register-ScheduledTask -User/-Password -RunLevel Limited` | code |
| 50 | §3.4 | spike branches from the feature branch, the draft copied with `cp` | from `main` once round 1 merged, staged by `stage_workflow.py` | code (decisions 16, 18) |
| 51 | B09 sign-off (§9) | — | the extended fingerprint refusals and the guards G3–G7 wait for the owner's B09 sign-off, as do RESTART_HOLD, link loss, `link_stale`, the BOOT key, the idle torque-off with its retry, the health thresholds and the tracker | open: B09 |

Not settled by round 1 (the owner's or a later package's): the real bus (turnaround, SYNC_READ tail-break, register 7,
the 2 Mbaud CH343 link's frame-loss rate that drives AL-1, AL-R2 and decision 20) — B09 and S13; whether a real STS
servo ever leaves `Torque_Enable` 0 unapplied while answering reads (the input of the idle retry) — B9; GitHub's x86-64
runner reproducing the rail fixture bit for bit — the python-tests job proves it at the round's merge.

---

## 17. The O4 leader, the boards and the wrist camera folded (owner, 2026-12-12)

Source: `DECISIONS-R1.md` („Owner answers 2026-12-12 (evening)") and `LEADER-DESIGN-O4.md` revision 2, which the
owner decided the same day; `SPEC-DECISIONS.md` „Owner decisions 2026-12-12 (leader, boards, wrist camera)". This
fold is not numbered as a revision of its own: B14's fix round carries revision 11 on its branch
(`feat/native-r2-b14`), and this section stays out of the places that branch edits (the header, B14, B18's notes,
OD-E6, B06's notes, §3.4's S11 notes, B14's acceptance 6), so the two merge without a conflict.

**What was decided.** O4: the leader's servos are Feetech STS3215 used only as position sensors (torque off
forever) — ST3215-C001 on all six (owner: „note down for the leader only C001 servos"; `LEADER-DESIGN-O4.md` revision
3 supersedes revision 2's C044/C046): 7.4 V class, operating 6–7.4 V (CONFIRMED, Feetech's C001 page), 1:345 and
Model 777 PLAUSIBLE (the sample ping confirms the model number), the feel of its 1:345 judged by LEADER-FEEL —, two zero-free-length springs carry the arm's weight, the zero is the follower's jig pose and the mapping the
identity (nothing stored per kit), no calibration step (spec C's read-only „Leader prüfen“), no glitch rule until the
LEADER-GLITCH bench, no stand-in second V1 for now. The leader has its own regulated 6 V 2 A supply on a 5.5 × 2.1 mm
barrel plug into its own Bus Servo Adapter (A), never XT60. Boards: the follower on the HAT (A) with our firmware,
the leader on the Adapter (A) (USB serial; jumper B = USB; its own USB port; the PC only reads it, only the
provisioning tool writes it). O5: the wrist camera is the Innomaker U20CAM 720p, its mount the owner's design.

**Where it is folded.**
- §2's tree (`arm_spec.py` carries the O4 leader); B11 (the windows and jig are the follower's deliberately; the
  provisioning end line names the leader's own supply; the O4 paragraph: the supply-voltage refusal before any write,
  the voltage-class check if the sample bench shows one, `LEADER_ACCEPTED_MODELS` = {777}, `leader_design` and the
  per-servo model and firmware in the record, `assign-id` before assembly, the new test; externalGates: the built O4
  leader, no stand-in); §5's O4/O5 row; §6.2 (the leader's supply as a kit assembly fact); §7's B11 row; §8.4 (the
  remedy names the leader's own supply; the `voltage` fingerprint code); §15 IDEA-B2 (adopted, its four deviations and
  checks); B17 (it waits for the built leader; the O8 leader bus cable with its 12 V → 6 V step-down).
- Appendix protocol: §4.3 (the leader sentences name the leader's own supply, the `voltage` sentence), §5.6 (the
  on-board table's unwrap and the step-down cable), §6.5 (`{777}`, the follower windows deliberately, the `voltage`
  check).
- Appendix proofs: §1.1's gate list; §2 (B2d with the 6 V supply and its O8 variant; LEADER-LIMP on the built
  leader; the new rows LEADER-SAMPLES (≈ 1 h, 2 × C001 beside a follower 12 V part), LEADER-MASS, LEADER-BALANCE, LEADER-FEEL, LEADER-STAY (released, it
  stays), LEADER-MAP (mapping accuracy against the follower), LEADER-SEAM (the seam in teleop), LEADER-GLITCH (2 h,
  a record) and VR1/VR3 on ids 11–16); §2.1 X11's sync glides on the built leader; §4.1 (O4 delivered, no interim);
  §4.2 (O5's camera chosen).

**The seam (rollover) fix** — `mapping.py` reads each leader tick relative to its window's centre, so a few ticks past
an end count as „at the end" (owner: option 1) — is B14's fix round's and is documented in B14 on its branch; this
section only references it. The same rule in the on-board table if O8 triggers (appendix protocol §5.6).

**What lands with the leader's first build, not before** (`LEADER-DESIGN-O4.md` §10.1): `LEADER_ACCEPTED_MODELS` =
{777} and `LEADER_VOLTAGE_RANGE_DV` (50, 84) in `arm_spec.py` — both are constants ARM_SPEC's hash covers (owner D6),
so the change goes with a render and a firmware build like every `arm_spec.py` change —; the `voltage` READ in
`leader.py` (a follow-up of B13, which is built) and its probe sub-code, which must be numbered before B18 freezes
protocol 1 (the 200–219 range has 219 free); the sentences of appendix protocol §4.3's note in `texts_de.py`; B11's
voltage refusal and record keys. Built since: the models and the
range in `arm_spec.py` and B11's refusal (2026-12-22), the sentences (2026-12-25). Not yet: the `voltage` READ in
`leader.py`, its sub-code and its sentence.
