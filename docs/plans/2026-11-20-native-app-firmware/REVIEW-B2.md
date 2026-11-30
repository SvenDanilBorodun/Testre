# REVIEW-B2 — second, zero-trust review of spec B (2026-11-28)

Reviewer: second round, Opus 5.5. Read-only on the repository. Reviewed against the committed code: the
driver, bus, geometry, activation agent, provisioning tool and `capture_timeline.py` are byte-identical at
`da5cda9b` and at today's `970c181b` (branch `fix/2.41.2-tower-camera-probe`, `git diff --stat da5cda9b HEAD`
touches none of them; the 2.41.2 release edits are camera/version/doc files spec B does not depend on). No
finding below depends on the 2.41.2 change. Probes: `scratch/review-B2/` (`p01`…`p04`, `dl/`).
`PYTHONDONTWRITEBYTECODE=1` was set in the environment for every run; `git status --porcelain` stayed empty.

Sub-agent: one was spawned at effort xhigh for the research slice; it was terminated by the platform with an
API rate-limit error before it did any work. Nothing of it is used. The research slice was done by me, with
fewer sources than briefed (stated per item).

Labels: **CONFIRMED** (observed: command + output, or file::symbol, or a primary source quoted),
**PLAUSIBLE** (argued), **REFUTED**.

---

## 1. Verdict

Spec B's architecture is right and most of it is carefully proven: a small safety kernel next to the servos, a
portable C core held to today's driver by full-domain vectors and mutants, a heartbeat that proves the deciding
process (not a pipe), stop-and-hold on link loss, the arm link as its own process. Every number I recomputed holds
(golden PROBE, CRC, layout sizes, bus time, T_stop, gravity at HOME, partitions, the ClockMap backlog result), and
today's driver suite still passes (`Ran 324 … OK`).

It is **not ready to code as written**. Round 1 found the two blockers (the joint-4 runaway false trip, F-01; the
passthrough that cannot be unlocked on an unprovisioned arm, F-02) and I confirm both independently. This round adds
**five update- and recovery-path defects round 1 did not see**, each of which would ship a firmware that cannot be
fixed in the field or resumes motion by itself: the DFU resume field cannot express its own resume point (N3, a
frozen layout), the bus monitor resets the board 200 ms after a passthrough unlock (N5), a firmware two protocol
versions behind can never be updated (N6), a board reset adopts a held arm without a latch so the next chunk moves it
(N7), and no DFU is possible in `PROVISION_FAULT`/`BUS_SILENT`, which breaks the roll-forward D-B10 relies on (N1,
extending F-02); plus the link-loss bench that cannot run on `prod` (N12). Of round 1's 32 findings I confirm 28,
correct 4 (none refuted). The consolidated list (§5) has 58 fixes: 2 blockers, 15 majors, 33 minors, 8 nits; the 9 of
Group A change what B01 freezes and so come first. Three questions go to the owner and one to the conductor (§5.0).

---

## 2. Pass 1 (written before REVIEW-B.md was opened; only two table typos fixed afterwards)

### P1.0 What I checked, briefly
- Port fidelity: inventoried every constant, guard, refusal, retry and German sentence of
  `feetech_arm_node.py` (constants 101–1007, `probe_bus`, `_seed_goal_from_present_locked`,
  `_verify_after_energise_locked`, `set_torque`, `_torque_cb`, `_trajectory_cb`, `boot_energise`,
  `run_home`, `_read_tick`, `_write_loop`, `_write_targets`, `shutdown`), `feetech_bus.py` (whole),
  `feetech_geometry.limp_gravity_torques`, `tools/feetech_provision.py` (whole `provision`),
  `activation_agent.py` constants, `safety/collision_detector.py` / `collision_monitor.py` constants,
  `capture_timeline.ClockMap`; then compared spec B's catalogue §6.1, kernel §5, executor §5.4, watchdogs §5.5,
  boot §5.1, fingerprint §6.2/§6.5 and the provisioning sequence §3.5 / B11 against it.
- Ran: today's `test_feetech_*.py` → `Ran 324 tests … OK`, `test_activation_agent.py` → `Ran 60 … OK`
  (CONFIRMED, spec P2 holds); the architect's `clockmap_backlog_probe.py` against the real `capture_timeline.py`
  → mapper D (unchanged `ClockMap` fed the arm link's arrival) 9.98–10.01 ms at every stall, mapper A collapses
  (CONFIRMED, spec P27 holds); my own probes p01–p04 below.
- Recomputed: golden PROBE frame and CRC (p02), every fixed/minimum layout size of appendix §3, frame sizes,
  bus wire time, T_stop / 807-tick bound, gravity at HOME, partition offsets, the 73 719 vector count, the
  decreasing-times parity example.
- Walked every kernel state × command × latch of appendix §5 (table in P1.3).
- Seam: spec C §3.1–§3.2, §12.2, C4-0R (shape), C4-09, C5-02, C5-03, C5-04, C7-02; SPEC-DECISIONS M2–M20.
- Research (primary sources): Espressif RNG, OTA, Kconfig and support-policy pages and the release API;
  CPython 3.13 `multiprocessing/connection.py`; Microsoft's named-pipe security page; the Winbond W25Q32FV
  datasheet; ROBOTIS' Dynamixel bus-watchdog description.

### P1.1 Numbers that check out (CONFIRMED unless noted)
| Claim | Re-derivation |
|---|---|
| Golden PROBE `00 03 01 01 01 02 04 09 45 44 42 50 7d a4 df f2 00`, no `0xFF`; `crc32("123456789") = 0xCBF43926` | p02 reproduces both |
| Layout sizes PROBE_ACK 18, HELLO_ACK 159, ACK 8, ERROR 8, TRAJ 16+16n (n = 60 → 976 ≤ 1024), SETPOINT 16, CONFIG 10, STATE 82, HEALTH 66, EVENT 32, DFU_DATA 970, PASSTHROUGH_REPLY ≤ 608 | summed field by field |
| STATE ≈ 92 B framed, < 5 % of 2 Mbaud | 94 B on the wire incl. COBS + delimiter (p02) → 94 kbit/s = 4.7 % |
| Follower bus cycle 1.58–2.06 ms | my arithmetic: request 14 B + 6 × 12 B replies + 56 B write = 142 B = 1.42 ms + 6 turnarounds → 1.54–2.02 ms (PLAUSIBLE equal within rounding) |
| T_stop 0.568 s and ≤ 807 ticks at 2840 ticks/s, A_STOP 5000 ticks/s² (Acceleration 50 × 100) | 2840/5000 = 0.568; 2840 × 0.568 / 2 = 806.6 |
| HOME gravity (0.934, −2.211, −0.413) N·m | `feetech_geometry.limp_gravity_torques([0,0.64,0.64,0,0])` → `(0.93357…, −2.21111…, −0.41317…)` |
| Windows at sign +1 `[(1024,3072),(2048,4095),(2048,4095),(796,3300),(1024,3072),(2048,3072)]` | p01 (`fb.position_limit_window`) |
| 73 719 wrong-way cases | 8 191 × 9 |
| Decreasing-times example 0.2/0.2/0.375/0.4 rad | walked `interpolate_trajectory` by hand |
| Partition table fits 4 MB | pt 0x10000, nvs 0x11000–0x17000, otadata –0x19000, phy –0x1A000, ota_0 0x20000–0x200000, ota_1 0x200000–0x3E0000 |
| Architect probes P26, P27, P29, P30, P36 | P27 re-run (above); the others not re-run (Docker images, keys) — taken as PLAUSIBLE |
| ESP-IDF v5.5 support ends ≈ 2028-01 | CONFIRMED: v5.5 published 2025-07-21 (GitHub release API), 30 months (SUPPORT_POLICY.md) → 2028-01-21 |

### P1.2 Findings

Severity: **blocker** = must change before the WP is coded (the spec contradicts itself or a frozen layout is
wrong); **major** = a safety, data or update-path defect a WP would build as written; **minor** = a gap or
ambiguity with a clear fix; **nit**.

#### N1 — blocker — A follower that is not provisioned can never be provisioned through the board, and a false fingerprint refusal can never be fixed by DFU
- **Where.** Appendix protocol §5.1 (“Fingerprint failure → `PROVISION_FAULT` with the adopted mask (only
  TORQUE_OFF allowed)”), §3.5 (“UNLOCK only from LIMP …”), §3.6 (“BEGIN only in LIMP or idle HOLD”); B10
  acceptance 2 (“runs `tools/feetech_provision.provision(BoardPassthroughBus(...), …)` end to end on a sim arm”),
  B11 `--transport board`; D-B10 (“a guard that false-refuses is fixed by a roll-forward release”).
- **Claim / evidence.** CONFIRMED by reading. A factory-fresh or re-provisioning-due follower fails the window
  fingerprint (B06 acceptance 1 itself proves the driver's probe refuses a factory sim arm with
  „EEPROM-Positionsgrenzen“), so the board boots into `PROVISION_FAULT`; there only TORQUE_OFF is accepted,
  PROV_CHALLENGE/UNLOCK require `LIMP`, and DFU_BEGIN requires `LIMP`/idle `HOLD`. `BUS_SILENT` and
  `MIXED_TORQUE` refuse DFU too. With SW1 glued (PLAN §2.1) the board passthrough is the only provisioning path for
  a mounted follower.
- **Why it matters.** The first provisioning of every new follower and every re-provisioning (RMA servo, changed
  window) is impossible as specified; B10 acceptance 2 cannot pass against B10's own rules (a coder will loosen a
  rule silently). And the D-B10 promise breaks exactly where it is needed: a roll-forward that fixes a false
  `PROVISION_FAULT` (e.g. one of §6.2's six new exact-equality checks on a pilot arm) cannot be installed by the
  app — only `esptool` over USB.
- **Fix.** §5.1/§3.5/§3.6: PROV_CHALLENGE/UNLOCK accepted in `LIMP` **and** `PROVISION_FAULT`, always with the
  board-read check that every answering servo reads `Torque_Enable 0` (a torqued `PROVISION_FAULT` arm first gets
  TORQUE_OFF); DFU_BEGIN accepted in `LIMP`, idle `HOLD`, `PROVISION_FAULT` (mask 0), `BUS_SILENT` and
  `MIXED_TORQUE` after TORQUE_OFF. B10 acceptance 2 names the factory sim arm; add
  `Gate::test_unlock_from_provision_fault` and `NeverDowngrade::test_dfu_from_provision_fault`. No owner decision.

#### N2 — major — The new runaway guard torques off joint 4 on a legal far goal; the tracking stop's wrapped error points the wrong way on joint 4 (and at exactly 2048 on joints 1/5)
- **Where.** Appendix §7.1 (runaway = `wrong_way(effective_goal, present, 2048)` every cycle; “Cannot fire in
  normal motion”), §7.2 (`e' = ((goal_eff − present + 2048) mod 4096) − 2048`, progress = `sign(e')·vel`), B15
  acceptance `Runaway::test_no_false_positive_on_vectors` (“the B07 wrong-way domain”).
- **Evidence.** CONFIRMED, `scratch/review-B2/p01_wide_window_guards.py`: joint 4's EEPROM window is 796–3300 =
  **2504 ticks**. Over in-window (goal, present) pairs at stride 4 the driver's own `wrong_way_joints(…, 2048)` is
  TRUE on 13 110 pairs, all servo 4 (e.g. goal 3300, present 796, naive 2504 → flagged). For the same full sweep
  `e' = −1592` while the servo's naive loop drives +2504, so `progress` is negative for the whole move (≈ 0.9 s at
  2840 ticks/s) → `tracking_stop` after 0.5 s. Joints 1 and 5 (span exactly 2048) flip sign at 2048.
  The driver's justification for `wrong_way` holds only for its post-energise use, where the goal is the seed (≈
  present); a continuous use with real goals is a different predicate. Owner Q10 makes far goals legal (teleop
  after a PC stall, Cloud-Inferenz setpoints, the first point of a JUMP is applied at once).
- **Why it matters.** A runaway trip torques joint 4 off (the wrist and claw drop) on a commanded move the owner
  approved, and the tracking stop freezes it; B15's false-positive test uses the error-only domain, so it cannot
  see per-joint windows and stays green.
- **Fix.** §7.1: runaway ⇔ `present_j` lies outside `[lo_j − T, hi_j + T]` (the joint has left its window, which
  for every V1 window means it crossed or approached the seam) **and** `wrong_way(goal, present)`; `T` from VR6/B10
  (proposal 64 ticks); drop the “cannot fire” sentence. §7.2: `e = goal_eff − present` (the servo's own naive
  error; both lie in the window), progress = `sign(e)·vel`. B15: vectors over each joint's window × in-window goals
  × velocities (must never trip) plus seam-crossing cases (must trip); mutant “wrapped error in §7.2” must fail.
  Needs the owner's guard sign-off anyway (B15 gate); no new decision.

#### N3 — major — The DFU resume field cannot express the resume point (frozen at B01)
- **Where.** Appendix §3.6: “DATA must arrive at offset = bytes_written (else ACK `dfu_offset` with `detail` =
  expected offset / 1024; the host resumes there)”; DFU_DATA `len ≤ 960`; §2: DFU_* and ACK are bootstrap
  layouts frozen at B01 forever.
- **Evidence.** CONFIRMED by arithmetic: after k chunks of 960 B, `bytes_written = 960k`, `detail =
  ⌊960k/1024⌋`, and the host's resume offset `1024·detail ≠ 960k` unless k is a multiple of 16; the board refuses
  that offset again with the same detail. `esp_ota_write` cannot rewind.
- **Fix (before B01 freezes the layouts).** Either DATA chunks are a fixed 512 B (except the last) and `detail` =
  offset / 512 (≤ 32 MB), or a DFU-specific reply carries `expected_offset u32`. B10 `Transfer::test_offset_acks_and_resume`
  must resume after a drop at a non-multiple-of-1024 offset.

#### N4 — major — DFU and flash timing are incompatible with the ACK rule, the request timeout and the bus monitor
- **Where.** Appendix §3.4 (every command ACKed in the applying cycle; the arm link waits 100 ms, re-sends twice,
  then `busy` and drops the link), §3.6, §5.2 (200 ms bus monitor “not in UPDATE”), main §8.9
  (`REQUEST_TIMEOUT_S` 2.0 s for every request method, `firmware_update` included), B10 (“`max_valid_build`
  written only then” = at the first HELLO).
- **Evidence.** CONFIRMED: Espressif OTA API — `esp_ota_begin` “The specified partition is erased to the specified
  image size” (a ≈ 262 KB image = 64 sectors or 4 blocks up front); Winbond W25Q32FV datasheet: 4 KB sector erase
  typ 45–100 ms, **max 400 ms**; 64 KB block erase typ 150 ms, max 2 s (`scratch/review-B2/dl/w25q32fv.txt`
  lines 4448–4458). On the classic ESP32 a flash erase/write disables the cache for both cores, so an NVS commit in
  the link task stalls the bus task too (PLAUSIBLE, ESP-IDF flash-concurrency design).
- **Why it matters.** DFU_BEGIN cannot be ACKed within 300 ms → `busy` → link dropped → every update fails;
  a whole `firmware_update` (≈ 260 KB at 2 Mbaud with per-chunk ACKs, plus erases) cannot finish inside 2.0 s;
  the `max_valid_build` NVS write after HELLO can stall the 100 Hz loop past the 200 ms monitor and reset the
  board.
- **Fix.** §3.4: DFU_* (and PROV_*) are exempt from the 100 ms rule with their own budgets (BEGIN ≥ the
  partition-erase worst case or erase incrementally with `OTA_WITH_SEQUENTIAL_WRITES`; DATA ≥ 2 × max sector
  erase; END ≥ the signature check); `firmware_update` is a streamed operation with progress and its own
  timeout, not a 2.0 s request. Kernel invariant: no flash write outside `LIMP`/idle `HOLD`/`UPDATE`, and the bus
  monitor is relaxed for the duration of every flash operation. B10 test with an injected 400 ms erase.

#### N5 — major — The bus monitor resets the chip in PASSTHROUGH (and is marginal during the boot probe)
- **Where.** §3.5 “The 100 Hz loop is stopped while unlocked”; §5.2 / B09 “restarts the chip if the cycle counter
  stalls 200 ms (not in UPDATE)”; §5.1 boot probe “ping 1..16 (12 ms each, bounded 200 ms)”, re-probe every 1 s.
- **Evidence.** CONFIRMED by reading: PASSTHROUGH is not exempt, so 200 ms after a successful UNLOCK the monitor
  restarts the board (provisioning impossible on the HAT; the host build has no monitor, so only HIL would show
  it). A silent bus costs 16 × 12 ms = 192 ms per probe, 8 ms under the bound.
- **Fix.** Monitor “progress” = a counter the bus task advances per bus transaction (or per state step), and the
  monitor is relaxed in PASSTHROUGH, UPDATE and during a flash operation; boot probe budget stated against it.
  HIL checklist item “unlock, idle 5 s, still unlocked”.

#### N6 — major — No path to update a firmware whose protocol range no longer overlaps the app's
- **Where.** §2 (HELLO picks “the highest version both support”; frames before HELLO other than PROBE/HELLO →
  `ERROR session`), B13 acceptance 4 (firmware N−2 → `firmware_too_old`), §8.4 (“`firmware_too_old` → C offers
  the update”).
- **Evidence.** CONFIRMED by reading: with no common protocol there is no session, and DFU needs one. A HAT that
  sat in a cupboard over two protocol bumps can therefore only be re-flashed by `esptool`. The bootstrap layouts
  (HELLO, DFU_*, ACK) are frozen, so a fix needs no new message.
- **Fix.** §2: the host may open an **update-only session** with `proto` = the firmware's `proto_max` and
  `host_kind` 4 (update); in such a session only bootstrap/DFU/REBOOT types are sent and accepted. B13 test
  `firmware_two_behind_is_updated`.

#### N7 — major — After a board reset the kernel adopts a held arm with no latch, so motion can resume by itself
- **Where.** §5.1 (“All Torque_Enable 1 → belief on, HOLD (adopted; servos keep their goals)”; TRAJ accepted in
  HOLD with full torque and no latch); §8.5 last row (“Board (reset) … reboots read-only and adopts; EVENT boot”);
  “Recovery is never automatic” (§8.5).
- **Evidence.** CONFIRMED by reading: no latch is set at boot, and nothing in the board refuses the next TRAJ chunk
  of a program that was running when the TWDT, the 200 ms monitor, a port-open reset (B3) or an ESP32 brown-out
  restarted the chip. Spec C's C4-09 sets its activation state to `failed` on the `boot` event — a fence on the
  engine side only, racing the next rail message. Also: the boot probe reads `Present_Position` but not
  `Goal_Position`, so “the held goal” (needed by MODE entry §5.4, FROM_CURRENT, STATE `goal`) is undefined after
  adoption.
- **Fix.** §5.1: a boot that adopts any torqued servo sets the `LINK_LOST` latch with cause `data[0] = 3`
  (“board restarted”), cleared only by CLEAR_LATCH (so the engine's activate decides); held goal after adoption :=
  measured position (the seed rule, without a write). B08 `BootIsReadOnly` additionally asserts the latch and
  that a TRAJ before CLEAR_LATCH is refused `latched`.

#### N8 — major — PATH_DECEL divides by zero and its T_stop unit is ambiguous
- **Where.** Appendix §5.4: `T_stop = ceil(max_j |v_j| / A_STOP)`, “rate r falls by `ceil(65536·dt/T_stop)` per
  cycle”.
- **Evidence.** CONFIRMED by reading: `v_j` is the per-cycle goal difference; it is 0 in every dwell (equal
  waypoints, a hold segment, the 0.25 s collision-relax hold, a slow move whose goal did not change this cycle, the
  first cycle). Then `T_stop = 0` and the rate step divides by zero — on Xtensa an `IntegerDivideByZero` exception
  → panic → reset (PLAUSIBLE; host build UB). Read in seconds, `ceil` gives 1 s or 2 s, contradicting the stated
  0.568 s.
- **Fix.** `T_stop_us = max(dt_us, ceil(max_j|v_j|·10⁶ / A_STOP))`, capped 2 000 000; `max_j|v_j| = 0` → HOLD at
  once with `stop_done`. Stop vector family must include v = 0 and v = 1 tick/cycle.

#### N9 — major — The provisioning challenge nonce is pseudo-random in the `prod` build
- **Where.** §3.5 PROV_CHALLENGE_ACK `nonce u8[32] (from esp_fill_random)`; D-B13.
- **Evidence.** CONFIRMED (Espressif, ESP-IDF v5.5 ESP32 Random Number Generation): true random only while
  Wi-Fi/BT is enabled, `bootloader_random_enable()` is active, or the 2nd-stage bootloader runs; “If none of the
  above conditions are true, the output of the RNG should be considered as pseudo-random only.” `prod` has no
  radio (B12 `--map-check`).
- **Why it matters.** A predictable or repeating nonce lets one captured UNLOCK (made for this board's MAC at a
  bench or service visit) be replayed later; the gate's whole purpose (D-B13) is lost.
- **Fix.** Generate the nonce with `bootloader_random_enable()` around `esp_fill_random` (no ADC/I2S user in this
  firmware; disable after), mix in an NVS-persisted challenge counter incremented before each challenge, one
  UNLOCK attempt per CHALLENGE (the nonce dies with the attempt). HIL: 1 000 challenges across 20 reboots, no repeat.

#### N10 — major — The IPC listener can be held forever by any peer that connects and stays silent
- **Where.** B14 `ipc.py` (`multiprocessing.connection.Listener`, AF_PIPE/AF_UNIX, authkey, one client); §8.2.
- **Evidence.** CONFIRMED. CPython 3.13 `connection.py`: `PipeListener._new_handle` calls `CreateNamedPipe(…,
  PIPE_TYPE_MESSAGE|PIPE_READMODE_MESSAGE|PIPE_WAIT, PIPE_UNLIMITED_INSTANCES, …, NULL)` — default security, no
  `PIPE_REJECT_REMOTE_CLIENTS`; `Listener.accept()` runs `deliver_challenge` with no timeout. Microsoft: the default
  pipe DACL grants “read access to members of the Everyone group and the anonymous account”. Probe
  `scratch/review-B2/p04_accept_dos.py` (AF_UNIX, same `accept()` code): a raw socket that connects and never
  answers kept `accept()` blocked for the whole 5 s and the real `Client` never got through; closing it made
  `accept()` raise `EOFError`.
- **Why it matters.** Any process of the student's own account (outside the AppContainer: anything they run), and
  on Windows another account or — with the Server service reachable — an authenticated network user with read
  access, can stop the engine from ever connecting to the arm link. Integrity holds (the authkey), availability
  does not. Pipe names are enumerable (`\\.\pipe\`), so the random name is no defence; S5 even lists
  `enumerate_pipes`.
- **Fix.** The arm link creates its pipe itself (ctypes, the SDDL pattern B05's `pipes.py` already uses): DACL =
  the logon SID of the session only, `PIPE_REJECT_REMOTE_CLIENTS`, first-instance; accept in a loop with a
  handshake deadline (≤ 2 s) per connection, a failed peer dropped and counted. Tests: `Ipc::test_silent_peer_does_not_block`
  (POSIX in CI) and the Windows leg in S11/S12.

#### N11 — major (design) — Boot-time signature verification costs key rotation and the Phase-1 flash, and Espressif advises against it
- **Where.** D-B12, §8 (`CONFIG_SECURE_SIGNED_ON_BOOT_NO_SECURE_BOOT=y`), B03 gate `OWNER-KEYS` (every image that
  boots needs the owner's signature), §10 (rotation = USB re-flash).
- **Evidence.** CONFIRMED (ESP-IDF v5.5 Kconfig reference): `SECURE_SIGNED_ON_BOOT_NO_SECURE_BOOT` — “this option
  doesn't add significant security by itself … most users will want to leave it disabled”; its default is off
  with the ECDSA scheme. `SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT` — “still adds significant security against
  network-based attackers … preventing spoofing of OTA updates”. Without secure boot a USB attacker re-flashes the
  bootloader anyway (owner Q4 accepted).
- **Why it matters.** Turning boot verification on buys nothing against the accepted threat, but (a) puts the key
  in the bootloader, which OTA never rewrites, so the release key can never be rotated over the air; (b) makes the
  owner's offline key a precondition of every Phase-1 `diag` flash (OWNER-KEYS gates B03's first bench run).
- **Fix.** `SIGNED_ON_UPDATE` only (keep ECDSA, rollback, NVS never-downgrade); the app verifies every OTA image;
  a rotation ships as image N signed with the old key carrying the new key. `diag`/`bench` images flashed by
  `esptool` need no signature; the pilot gate is unchanged. Needs a re-probe of P30 (key location) on v5.5.6. Tell
  the owner (it changes the OWNER-KEYS timing); no owner decision of PLAN changes.

#### N12 — major — The link-loss bench (B4) cannot run on the firmware it is meant to sign off
- **Where.** Appendix proofs B4 (“the `bench` firmware keeps the last 1 000 compact snapshots … `DIAG_STATE_RING`
  … Runs on: HAT `prod` + V1”); appendix protocol §3.7 (`DIAG_STATE_RING` in `bench`, `diag` only; `prod` answers
  `not_in_variant`); B09 sign-off of “the link-loss behaviour”.
- **Fix.** Either the state ring (read-only RAM, no write path) is in `prod` as well, or B4 runs on `bench` and a
  short `prod` confirmation uses 60 fps video + STATE after reconnect. State which, in both appendices.

#### N13 — minor — The passthrough admits far more than the provisioning sequence
- **Where.** §3.5 (“These rules admit exactly the ordered sequence of `tools/feetech_provision.provision`”).
- **Evidence.** CONFIRMED by reading: allowed is any PING/READ/WRITE except writes to register 5 and register-40
  values ≠ 0. That admits `Baud_Rate` (6) — a wrong value drops the servo off the 1 Mbaud bus — and goal writes
  41–47, which may auto-energise a limp servo (F3, B7). `provision` writes only 7, 8, 9–12, 16–17, 18, 28–29, 30,
  31–32, 33, 36, 40 (value 0) and 55 (read in `tools/feetech_provision.py::provision`).
- **Fix.** A register allowlist exactly equal to that set (40 only with 0), tested against the real tool's write
  log on the soft board.

#### N14 — minor — The IPC payload bound is unstated
- §3.8 reuses `header ‖ payload ‖ crc32` with `len u16`; if `frame.py`'s `BP_MAX_PAYLOAD = 1024` applies, C's own
  fixture entry of 150 points (≈ 8.6 KB as `f64`) cannot cross. **Fix.** `IPC_MAX_PAYLOAD = 65 535` (or a u32
  length for IPC), and `traj` refuses a message beyond it with its own code before sending.

#### N15 — minor — Arm link → engine buffering is unspecified
- R-1 (spec C) asks for nothing lost over a 2 s engine stall, B14 3b pauses the client 3 s, but a pipe holds ≈ 8 KB
  (CPython `BUFSIZE` 8192; spec P35) ≈ 0.35 s of I_FOLLOWER + I_LEADER + I_HEALTH. If the arm link's sender blocks,
  a design that shares a thread with the board reader or the relay stops relaying. **Fix.** One sender thread with
  a bounded in-process queue sized ≥ 5 s, never blocking the readers or the relay; overflow → drop oldest + an
  `I_EVENT` (or close with `armlink_gone`); test it.

#### N16 — minor — APPEND's time base and replacement of pending APPENDs
- §5.4 stores absolute times but does not say what an APPEND frame's `t_us` is relative to (the JUMP's base, or
  the APPEND frame's own `start_at_us`, whose “0 = the applying cycle” would shift the trajectory). Nor that a new
  rail message must cancel APPEND frames of the previous one still waiting for `queue_free`. **Fix.** APPEND: `t_us`
  relative to the queue's base, `start_at_us` must be 0 (else `bad_length`/`time_order`); the arm link drops
  unsent APPENDs on every new `traj`.

#### N17 — minor — Two German remedies are wrong
- `read_failed` is listed under “reworded … replace the tail with „Bitte EduBotics kontaktieren: der Arm muss neu
  provisioniert werden.“” — the driver's sentence is a cabling verdict (`probe_bus`: „EEPROM-Kontrolle
  fehlgeschlagen ({e}) — Verkabelung prüfen und erneut versuchen.“); only `({e})` must go. `edge_at_boot` ports
  `self_healing=True` („Die Umgebung startet dann von selbst weiter.“), which is true in the native product only if
  C energises by itself when the board's re-probe heals; otherwise use `self_healing=False`. Coordinate with C.

#### N18 — minor — The leader-bus fence is a name fence
- B13 acceptance 3 bans `INSTR_WRITE`, `.write(` … in `leader_bus.py`: a literal `3` passes it, and the bus must
  write its own PING/READ request bytes to the port. **Fix.** One send function whose first statement refuses any
  instruction byte ∉ {0x01, 0x02, 0x82} (runtime, like `assert_safe_torque_enable`) + an AST check that it is the
  only send site; keep the import fences.

#### N19 — minor — Hidden dependencies in the WP graph
- B10's host `dfu.py` and `passthrough_client.py` need a serial transport/board client that only B13 builds (B10
  and B13 are parallel branches of §4); B17's V1-LAG bench and conditional on-board teleop run on the HAT firmware
  (B09) but B17 depends only on B02/B14. **Fix.** B10 → B13 (or B10 owns a minimal transport), B17 → B09.

#### N20 — minor — Two CI timing bounds will flake
- B14 3c `heartbeat()` max ≤ 1 ms over 2 000 calls (a GIL switch interval is 5 ms; shared 2-vCPU runners), and
  B14 3 “± 20 ms” latch timing end to end with real processes. **Fix.** Assert the structural property (no pipe I/O
  on the caller's thread; the call never waits on the writer lock) plus a p99 bound; put the 1.0 s latch timing on
  B08's injected clock, keep a loose (± 200 ms) end-to-end check.

#### N21 — minor — Names that disagree across the seam and inside B
- B16 summary says latch `COLLISION_HOLD`, appendix §5.1 `COLLISION`; spec C C5-03 uses `COLLISION_HOLD` and an
  event `collision_stop`, B's event is `collision` (110). `teleop_prepare_stale` (65) exists but `teleop_on` answers
  `teleop_not_synced` for a stale PREPARE. §5.4's stop bound still says “last-valid-frame + 1.0 s” although C18
  says only HEARTBEATs count. **Fix.** One name each; tell C.

#### N22 — minor — `NoGoalToLimp` contradicts ENERGISE's seed
- B08 acceptance 3: “after TORQUE_OFF(mask 0x04) and any command mix, no SYNC_WRITE block for id 3 reaches
  registers 41–47” — ENERGISE seeds `Goal = Present` on all six before `Torque_Enable` (the driver's rule). Exclude
  ENERGISE's seed explicitly; PLAN §2.4's “never writes a goal to a limp servo” has that one exception.

#### N23 — minor — Refusal-code mapping and the engine's retry rule
- The driver returns kind `'read'` for both the seed read and the post-energise read; spec B splits them (`read`,
  `read_after_energise`). B08 acceptance 2's “read→read” must say which; §8.3 should state that `edge` and
  `wrongway` are the physical (no-retry) refusals (`PHYSICAL_TORQUE_REFUSALS`) and every other refusal takes the
  engine's 3 × 1 s retry.

#### N24 — minor — A board reboot is not visible in the follower stream itself
- C resets its `ClockMap` on EVENT `boot`; I_FOLLOWER carries no `boot_count`, and the order of I_EVENT(boot)
  before the first sample of the new epoch is not stated. **Fix.** Add `boot_count u32` to I_FOLLOWER (cheap), or
  state the ordering guarantee and test it.

#### N25 — minor — CONFIG is lost at a board reboot
- CONFIG is “reset at boot”; C5-03 sends `collision_scope_add` only at robot-tier start. After a reboot a widened
  scope is silently the compiled default. **Fix.** §8.3: the engine re-sends every CONFIG after `boot`; or the
  board refuses MODE/TRAJ until CONFIG is re-confirmed. Tell C.

#### N26 — minor — UPDATE has no exit for a vanished host, and a failing build is re-offered forever
- No idle timeout in UPDATE, no rule for a new HELLO during UPDATE, and an image that rolls back leaves
  `max_valid_build` unchanged, so the app offers the same build at every start. **Fix.** UPDATE aborts after 30 s
  without a DFU frame or on a new HELLO; the board records a rolled-back build in NVS and answers `dfu_rejected` for
  it.

#### N27 — minor — An energised hold has no end when the PC is gone
- Idle HOLD with no heartbeat is “no action” (§5.5, §8.5): after an app crash or a pulled USB cable the arm holds
  torque indefinitely (servos have no watchdog). RG-H1 measures 15 min. **Fix.** Name it in §6.2 as a residual and
  extend RG-H1 to a long hold (e.g. 2 h); whether the board releases after a long idle hold is the owner's existing
  damping question (PLAN §2.4) — ask it with B8's data.

#### N28 — minor (design) — The pinned ESP-IDF is past its service phase
- CONFIRMED: v5.5 initial release 2025-07-21; Espressif: 12 months service then 18 months maintenance, “Not
  recommended for new projects”, “If starting a new project, use the latest stable release”; v6.0 released
  2026-03-20. **Fix.** Re-run the architect's P14/P23/P29/P30/P36 probes on v6.0.x/v6.1.x before B03 and pin the
  newest that passes; if staying on v5.5.6, record the reason and the migration WP before 2028-01-21.

#### N29 — minor — Heartbeat state at session start
- `last_hb` before the first HEARTBEAT is undefined; a TRAJ accepted while heartbeats are already stale starts a
  motion the next cycle aborts with a latch. **Fix.** `last_hb := HELLO time`; TRAJ/MODE refused `link_stale` when
  `now − last_hb ≥ T_LINK`.

#### N30 — minor — What a collision trip does to TELEOP
- §7.4 freezes the source but does not say whether the mode stays TELEOP (its stream watchdog would add
  `teleop_lost`) or whether the arm link reports `teleop_state LOST` (C's gates read it as “teleop is on”). **Fix.**
  Trip → mode HOLD (no second latch), arm link `teleop_state` LOST with code `collision`.

#### N31 — minor — Build numbers are one space across variants
- `max_valid_build` counts every image that ran, `bench`/`diag` included; a HAT that ever ran a high-numbered
  bench image refuses later pilot images. **Fix.** DFU refuses an image whose variant differs from the running one
  unless `host_kind` = bench, and the never-downgrade counter is per variant; or bench numbers live in a separate
  range.

#### N32 — minor — Discovery details
- The per-step baud (2 Mbaud for PROBE, 1 Mbaud for PING) is not stated; a board that just reset (ROM + bootloader
  signature check + 200 ms probe) misses the 150 ms PROBE window. My bit-level probe
  (`scratch/review-B2/p03_baud_cross.py`) shows a PROBE at 2 Mbaud never yields `FF FF` at a 1 Mbaud receiver and a
  1 Mbaud PING yields no `0x00` at 2 Mbaud, so cross-talk is harmless (PLAUSIBLE model of an 8N1 receiver).
  **Fix.** State the bauds and a 3-attempt PROBE retry over ≥ 1 s.

#### N33 — minor — `BusTaskDoesNotAllocate` trusts an author-written list
- The unit list `BUS_TASK_UNITS` is declared by the same WP; an omitted unit escapes. **Fix.** Derive it from the
  component's sources (every `core/*.c` + the HAL's bus file) and fail on a core file not listed. (Flash access
  stalls core 1 regardless — N4.)

#### N34 — minor — No command may cross a session
- After three lost ACKs the arm link re-HELLOs; the duplicate memory is per session. A TRAJ re-sent in the new
  session restarts the motion from its first point. **Fix.** §3.4: a command whose ACK never came is reported
  `busy` and never re-sent after a new HELLO.

#### Nits
- n1 HEARTBEAT is 16 B on the wire (320 B/s), STATE 94 B (§8.5 table, D-B4).
- n2 0.30 rad = 195.6 ticks; the board's 196-tick check (§5.6) is 0.0007 rad looser than the PC's.
- n3 “12 simulated arms” (B02 acc 1, B08 acc 2) are not enumerated (five cases named).
- n4 HIL “the board stays in its bootloader and says so” — with `BOOTLOADER_LOG_LEVEL_NONE` nothing is said; the
  observable is “no PROBE_ACK”.
- n5 LOG text from the board should be stripped of control characters before it reaches the log file.
- n6 §8.10 still calls the end of a cloud run after `setpoint_lost` “C's decision”; the owner confirmed it on
  2026-11-25 (SPEC-DECISIONS M18 follow-up).
- n7 CI runs the tests on Python 3.12, the app ships 3.13; state the floor for `native/` code.
- n8 Most event codes (`traj_done`, `stop_done`, `probe_result`, …) are not displayed; mark them like
  `empty_trajectory` so the “every code has a sentence” rule does not invent text.

### P1.3 State-machine walk (kernel_state × command), with the findings it produced
| State | ENERGISE | TORQUE_OFF | TRAJ | MODE T/S | MODE HOLD | STOP | CLEAR_LATCH | DFU_BEGIN | PROV_* | Dead end / gap |
|---|---|---|---|---|---|---|---|---|---|---|
| BOOT_PROBING | `not_probed` | ok | refused | refused | refused | refused | ok | refused | refused | probe ≈ 192 ms vs 200 ms monitor (N5) |
| BUS_SILENT | `not_probed` | ok | refused | refused | refused | refused | ok | **refused** | refused | DFU impossible (N1) |
| PROVISION_FAULT | `provision_fault` | ok | refused | refused | refused | refused | ok | **refused** | **refused** | cannot be provisioned or updated (N1) |
| MIXED_TORQUE | ok | ok | refused | refused | refused | refused | ok | refused | refused | DFU needs TORQUE_OFF first (N1 note) |
| LIMP | ok | ok | `torque_off` | `torque_off` | refused | refused | ok | ok | ok | — |
| HOLD (adopted) | re-seed | ok | **accepted, no latch** | ok | no-op | ok | ok | ok (idle) | refused | auto-resume after reset; held goal undefined (N7) |
| HOLD | re-seed | ok | ok | ok | no-op | ok | ok | ok | refused | TRAJ with stale heartbeat (N29) |
| MOVING | re-seed (stops) | ok | replace | `bad_mode`? (unstated) | unstated | ok | ok | refused | refused | PATH_DECEL v = 0 (N8) |
| STOPPING | unstated | ok | ok | unstated | unstated | ok | ok | refused | refused | ENERGISE/MODE in STOPPING not listed |
| TELEOP | `bad_mode` (unstated) | ok | `bad_mode` | — | HOLD_CMD | → HOLD | ok | refused | refused | collision trip: mode unstated (N30) |
| SETPOINT | `bad_mode` (unstated) | ok | `bad_mode` | — | HOLD_CMD | → HOLD | ok | refused | refused | — |
| PASSTHROUGH | refused | “always” vs loop stopped | refused | refused | refused | refused | — | refused | ok | monitor reset (N5); TORQUE_OFF semantics with the loop stopped unstated |
| UPDATE | refused | “always” | refused | refused | refused | refused | — | `dfu_state` | refused | no exit for a lost host (N26); ACK timing (N4) |
Every “unstated” cell needs one word in §5.1; I found no state from which a correct command sequence reaches
every other state except PROVISION_FAULT/BUS_SILENT (N1) and UPDATE without a host (N26).

### P1.4 Design judgement (pass 1; merged with round 1 in §4)
| Decision | Verdict | Reason (source) |
|---|---|---|
| D-B1 `native/` | best | additive, no path filter fires (P17 read) |
| D-B2 tests in `robotis_ai_setup/tests` | acceptable | the only CI-without-edit route (Q-B1); costs: no firmware build/fuzz in CI until OWNER-FW-CI |
| D-B3 ESP-IDF v5.5.6 | should change or justify | in maintenance since 2026-07-21; vendor: in-service for new projects (N28) |
| D-B4 2 Mbaud / 1 Mbaud | acceptable | exact divisor, 4.7 % load; S13c decides |
| D-B5 100 Hz, SR every cycle, health round-robin | best | ≈ 2 ms of 10 ms; the 50 Hz cap was usbipd (driver docstring line 58) |
| D-B6 replace semantics default | best | parity first, opt-in fixes measured |
| D-B7 per-cycle clamp + subdivision | best | reproduces clamp(interp) exactly |
| D-B8 no step-cap refusal | acceptable | parity; trigger stated |
| D-B9 no sign override | best | signs are provisioning facts |
| D-B10 no wire switch | best — but N1 must hold for the roll-forward it relies on |
| D-B11 variants | best — add N31 |
| D-B12 signed apps, boot + update verification | should change | boot verification: no security per Espressif, blocks rotation and Phase-1 flashes (N11) |
| D-B13 ECDSA challenge | acceptable — needs a real nonce (N9) |
| D-B14 heartbeat-only watchdog, relayed per engine heartbeat | best | matches Dynamixel's bus watchdog (stop, goals frozen until cleared); proves liveness of the deciding process, not of a pipe |
| D-B15 full-domain vectors + mutants | best — extend the domain per joint window (N2) |
| D-B16 one German table | best |
| D-B17 leader bus without write | acceptable — make it a runtime allowlist (N18) |
| D-B18 pilot signing refuses before OWNER-FW-CI | acceptable | procedural; it cannot verify who wrote the sign-off file |
| D-B19 host openssl + espsecure pre-calculated signature | best | no key in a container; verified by the architect's P29 |
| D-B20 leader structurally limp | acceptable | belt and braces over `Torque_Enable 0`; LEADER-LIMP has a decided fallback |
| Owner: no eFuses / no secure boot | acceptable for the pilot | a USB attacker re-flashes anything; the CRA review must look again before sale |
| Owner: link loss → stop and hold | best | a backdriving arm falls when disarmed (ODrive/Klipper disarm); Dynamixel's bus watchdog also stops and holds |
| Owner: far goal executed as is | acceptable | LeRobot/OMX do it; the new guards must not contradict it (N2) |
| Owner: teleop through the PC | acceptable | O8 fallback decided; B17 measures |
| Owner: no stop button | acceptable for the pilot | name it for the compliance consultant (machinery rules), not B's scope |
| PATH_DECEL on link loss vs freezing the goal | acceptable | stays on the planned, guard-checked path; must fix N8 |
| COBS + CRC-32 framing | best | self-synchronising, cannot alias a Feetech packet (p02/p03), fuzzable |

---

## 3. Pass 2 — adjudication of round 1 (`REVIEW-B.md`)

Read after pass 1 was on disk. I re-ran or re-read what each verdict needs; recorded outputs of round 1 were not
taken as evidence unless I say so.

### 3.1 Corrections to my own pass 1
| Pass-1 item | Correction | Why |
|---|---|---|
| N2 (runaway / tracking) | severity major → **blocker** (= F-01); tracking part narrowed | Round 1's definition (built as written gives a wrong product) fits. The tracking stop's wrong-sign phase lasts only until the naive error falls below 2048 (456 ticks on a full joint-4 sweep, ≈ 0.43 s at the Acceleration-50 profile: ½·5000·t² = 456), 0.07 s short of `N_TRACK` 0.5 s — so the tracking false trip is PLAUSIBLE for a slowed or loaded joint, not certain; the runaway false trip is CONFIRMED |
| N7 (adoption) | held goal := **window-clamped register 42**, not the measured position | Writing measured as the goal would let a gravity-loaded joint sag; round 1 F-03's fix is better, with my correction that raw ≠ effective right after a seed of a joint resting outside its window (the seed is exempt from the window), so the kernel must clamp register 42 into the window |
| N9 (nonce) | major → **minor** (= F-15) | The gate's purpose is to keep the app and accidents out; a USB attacker re-flashes the board anyway (owner Q4), so predictability costs little |
| N20 (timing tests) | minor → **major** (= F-07) | The flaky tests would sit in `python-tests`, which gates every merge to `main` and with it W2/W3 deploys |
| N24 (`boot_count` in I_FOLLOWER) | use a **random `boot_id`**, not `boot_count` | F-14: on the ESP32 an EN-pin reset reports `ESP_RST_POWERON` (`esp_system.h`: `ESP_RST_EXT … not applicable for ESP32`, CONFIRMED, `scratch/review-B2/dl/esp_system_v55.h`) and `RTC_NOINIT_ATTR` keeps its value only “after restart or during a deep sleep” (`esp_attr.h`, CONFIRMED) |

### 3.2 Round-1 findings
| R1 | Severity R1 → final | Verdict | My evidence |
|---|---|---|---|
| F-01 runaway joint 4 | blocker → **blocker** | CONFIRMED | p01: 13 110 in-window pairs flagged, all servo 4; same as my N2 |
| F-02 passthrough not unlockable | blocker → **blocker**, extended | CONFIRMED + extended | Read §3.5/§5.1; my N1 adds: DFU is refused in `PROVISION_FAULT`/`BUS_SILENT` too, so a roll-forward cannot fix a false fingerprint refusal |
| F-03 held goal undefined | major → **major** | CORRECTED (fix) | Boot read list has no register 42 (read). Fix needs the window clamp (raw ≠ effective after a seed out of window: `_seed_goal_from_present_locked` writes `max(0, min(4095, tick))`, not the window) |
| F-04 partial reads delivered | major → **major** | CONFIRMED (I missed it) | `_read_tick`: “A browned-out servo must NEVER feed a frozen angle into the IK — publish NOTHING this tick”; spec B §8.3/§8.4 silent; STATE always sent |
| F-05 host-only guard proof | major → **major** | CONFIRMED in principle, not re-run | Xtensa's unsigned `char` / 4-byte `long` vs the macOS host is PLAUSIBLE (round 1's QEMU output not re-run); the proof claim of §6.1 rests on the host ABI only (read) |
| F-06 named-pipe IPC | major → **major** | CONFIRMED | CPython 3.13 source (NULL security, no `PIPE_REJECT_REMOTE_CLIENTS`, no handshake timeout), Microsoft default DACL (Everyone read), p04: a silent peer blocks `accept()` — same as my N10. Round 1's preferred fix (a pre-connected pipe handed to both children) is the simpler one |
| F-07 wall-clock tests in CI | major → **major** | CONFIRMED | B14 acc 1/3/3c bounds read; = my N20 (raised) |
| F-08 ACK/request deadlines vs flash | major → **major** | CORRECTED (numbers) | Same as my N4. Flash numbers from a datasheet instead of the sub-agent's: W25Q32FV 4 KB erase typ 45–100 ms, **max 400 ms**; 64 KB block max 2 s (`dl/w25q32fv.txt` 4448–4458); `esp_ota_begin` erases the image size up front (Espressif OTA page) |
| F-09 passthrough timeout too short | major → **major** | CONFIRMED (I missed it) | `tools/feetech_provision.py::main`: EEPROM commits “~tens of ms … bench-observed”, `FeetechBus(args.port, timeout_s=0.2)`; §3.5 `timeout_us u16 (≤ 50 000)` cannot express 200 ms |
| F-10 hidden dependencies | major → **major**, extended | CONFIRMED + extended | B03's HELLO_ACK fingerprint needs B07's codec (read); B07 acc 1 names B08/B13 families (read); B08 uses B02's arms; B10 needs B13's transport (my N19); B04 → B03 unnecessary. I add **B17 → B09** (V1-LAG and on-board teleop run on HAT firmware) |
| F-11 `Lock` is SRAM | minor → **minor** | CONFIRMED | `feetech_bus.py`: `REG_LOCK = 55  # RAM`; vendor table not re-fetched |
| F-12 no build-number field | minor → **minor** | CONFIRMED | `esp_app_desc.h` v5.5.1 struct (magic, secure_version, version[32], project_name[32], … reserv2[18]) has no build field (`dl/esp_app_desc_v55.h`) |
| F-13 flash writes vs monitor | minor → **minor** (folded into major FX-A3) | CONFIRMED | Same as the NVS half of my N4 |
| F-14 reset detection | minor → **minor** | CONFIRMED | `esp_system.h`, `esp_attr.h` (above); changes my N24 |
| F-15 pseudo-random nonce | minor → **minor** | CONFIRMED | Espressif RNG page (v5.5, ESP32) quoted in N9 |
| F-16 discovery dead ends | minor → **minor** | CONFIRMED (a), PLAUSIBLE (b) | Waveshare wiki: “Type-C × 2”, one for “controlling the serial bus servos directly” (my fetch); ROM-download entry by a foreign DTR/RTS sequence is PLAUSIBLE |
| F-17 `torque_off_failed` has no producer | minor → **minor** | CONFIRMED (I missed it) | §4.1 code 33; §5.3 TORQUE_OFF is an unacknowledged SYNC_WRITE; §5.5 “believed off but reads 1 → event only” |
| F-18 domains stop at 0..4095 | minor → **minor** | CONFIRMED by reading | `edge_parked_joints` comment (“A negative or over-range tick … also trips this”); `wrong_way_joints` docstring (negative present → abort) |
| F-19 DFU frozen too early; “v0” | minor → **minor** | CONFIRMED; N3 shows the cost | A wrong DFU field (N3) would be frozen forever at B01 |
| F-20 signatures are randomised | minor → **minor** | CONFIRMED in kind | OpenSSL ECDSA uses a random nonce unless asked otherwise; appendix §8's “two signings give the identical file” comes from espsecure's own signing (P23), not the host path of D-B19 |
| F-21 S5 pipe enumeration | minor → **minor** | PLAUSIBLE | Enumeration is information, not access; with F-06 it is the reason a random name is no defence |
| F-22 first motion before a heartbeat | minor → **minor** | CONFIRMED | = my N29 |
| F-23 PATH_DECEL unit, v = 0 | minor → **major** | CORRECTED (severity) | = my N8: v = 0 occurs in every dwell, so the literal formula divides by zero on the link-loss path (on Xtensa a panic → reset, PLAUSIBLE) |
| F-24 names across the seam | minor → **minor** | CONFIRMED | = my N21/N23; adds the refusal order of `_trajectory_cb` (torque_off → bus_fault → names → non-finite → empty), CONFIRMED by reading |
| N-1 sizes | nit | CONFIRMED | p02: 16 B heartbeat, 94 B STATE |
| N-2 196 ticks | nit | CONFIRMED | 0.30/(2π/4096) = 195.57 |
| N-3 157 is a sample | nit | CONFIRMED in kind | the bound is the design (subdivision), not the number |
| N-4 #4207 retries the whole sync-read | nit | PLAUSIBLE | not re-checked; the driver comment at `FIRMWARE_SUSPECT_VERSIONS` speaks of bounded retries (read) |
| N-5 base header | nit | CONFIRMED | HEAD now `970c181b`; nothing spec B reads changed |
| N-6 jacks / screw terminal | nit | CONFIRMED (HAT), PLAUSIBLE (adapter) | wiki: “XT60, 5.5×2.5 mm DC” |
| N-7 leader outside range | nit | CONFIRMED by reading | the sentences give no remedy for a leader outside the follower's window |
| N-8 no LED | nit | PLAUSIBLE | the wiki names no LED |

Totals: 32 round-1 findings — **28 confirmed, 4 corrected (F-03 fix, F-05 evidence level, F-08 numbers, F-23
severity), 0 refuted.**

### 3.3 Round-1 design verdicts where I differ or add evidence
| Item | Round 1 | Final | Reason |
|---|---|---|---|
| D-B2 tests location | should change (small) | **acceptable** | Two homes is a maintenance cost, but `robotis_ai_setup/tests` survives C7-06 (only the WSL stack goes) and Q-B1 forbids a CI edit; adopt the bridge idea only if C7-06 moves `tests/` |
| D-B3 ESP-IDF | should change | **should change** (agree) | CONFIRMED v5.5 2025-07-21 → maintenance since 2026-07-21; v6.0 2026-03-20 (GitHub API); round 1's v6.1.1 build (one PSA change) not re-run — PLAUSIBLE |
| D-B11 variants | acceptable | **acceptable** (I had best) | A release-signed bench image is a valid DFU payload (round 1) and shares the downgrade counter (my N31) |
| D-B12 verify at boot | should change | **should change** (agree) | Espressif Kconfig help, quoted in N11 (CONFIRMED by my fetch of the v5.5 Kconfig reference) |
| D-B13 passthrough | acceptable | **acceptable**, owner alternative | The HAT's USB-mode socket reaches the bus (wiki, CONFIRMED), so provisioning before SW1 is glued needs no firmware path; the passthrough is then for post-assembly swaps only (owner, Q6) |
| D-B14 heartbeat-only | best | **best** (agree) | Dynamixel's bus watchdog stops and freezes goals until cleared (my fetch); spec B is stricter: only the engine's heartbeat counts |
| D-B17 leader without write | best | **acceptable** | The AST name fence is bypassed by a numeric instruction literal (N18); a runtime allowlist makes it structural |
| D-B19 signing path | acceptable | **acceptable** (I had best) | Custody is right; the determinism claim is wrong (F-20) |
| B09 monitor | acceptable (“optional, TWDT takes ms”) | **acceptable** | Keep it only with N5's exemptions; otherwise the TWDT with a millisecond timeout suffices |
| B10 confirm at first HELLO | acceptable (“weak”) | **should change** (small) | A firmware that answers HELLO but cannot move is then final; an explicit `DFU_CONFIRM` after the host checked build number, probe and one STATE is the usual pattern (FX-C16) |
| B16 collision model | acceptable (+ log `Present_Current`) | **acceptable** | Agree; record register 69 in B6 |
| Owner: no stop button | acceptable (BOOT key idea) | **acceptable**, owner option | The BOOT key read at runtime as “stop and hold” is a zero-cost option to put to the owner (FX-F2); PLAUSIBLE (schematic not read by me) |
| Owner: damping only on the bench | acceptable | **acceptable**, residual named | = my N27 (FX-F1) |

### 3.4 Who found what
- **Round 1 found, I missed in pass 1:** F-04 (partial reads), F-05 (target ABI), F-09 (passthrough timeout), most
  of F-10 (B03↔B07, B07's acceptance scope, B08↔B02, B04↔B03), F-11 (`Lock`), F-12 (build-number field), F-14
  (reset reason / RTC), F-16 (a) (two sockets), F-17 (no torque-off read-back), F-18 (out-of-range domain), F-19
  (freeze timing), F-20 (signature determinism), F-21 (S5), the explicit DFU confirm, and the owner alternatives
  (provision before gluing, BOOT key).
- **I found, round 1 missed:** N3 (DFU resume field cannot express the resume point — a frozen-layout bug), N5 (bus
  monitor resets the board in PASSTHROUGH), N6 (no update path two protocol versions behind), N7 (no latch after a
  board reset — motion resumes by itself), N12 (B4 needs a diagnostic `prod` does not have), the DFU half of N1,
  N13's register list as the allowlist, N14 (IPC payload bound), N15 (arm-link outbound buffering), N16 (APPEND time
  base), N17 (two wrong German remedies), N18 (leader fence bypass), B17 → B09 in N19, N22 (`NoGoalToLimp` vs the
  seed), N25 (CONFIG lost at reboot), N26 (UPDATE without a host; failing build re-offered forever), N30 (collision
  in TELEOP), N31 (cross-variant build numbers), N33 (`BUS_TASK_UNITS` list), N34 (no command across sessions).
- **Both:** runaway/tracking (F-01/N2), passthrough unlock (F-02/N1), IPC (F-06/N10), timing tests (F-07/N20),
  flash/ACK budgets (F-08/F-13/N4), nonce (F-15/N9), first heartbeat (F-22/N29), PATH_DECEL (F-23/N8), names
  (F-24/N21), D-B3, D-B12, the passthrough allowlist.

---

## 4. Design judgement (both rounds merged, final verdict)

| Decision | Final | Reason in one line | Source |
|---|---|---|---|
| D-B1 `native/` | best | additive, no deploy filter fires | workflow triggers read (both rounds) |
| D-B2 tests in `robotis_ai_setup/tests` | acceptable | only CI-without-edit route; costs no firmware CI | Q-B1; §3.3 |
| D-B3 ESP-IDF v5.5.6 | **should change** | maintenance phase; start on the in-service line (or justify) | GitHub API, SUPPORT_POLICY.md |
| D-B4 2/1 Mbaud | acceptable | exact divisors, 4.7 % load; S13c decides | p02 |
| D-B5 100 Hz loop | best | ≈ 2 ms of 10 ms; 50 Hz was a usbipd limit | driver docstring line 58 |
| D-B6 replace semantics | best | parity before improvements | `_trajectory_cb` |
| D-B7 per-cycle clamp + subdivision | best | reproduces clamp(interp) | P10, round 1 `interp_probe` |
| D-B8 no step cap | acceptable | parity; trigger stated | `_write_targets` |
| D-B9 no sign override | best | signs are provisioning facts | `_parse_signs` comment |
| D-B10 no wire switch | best, **conditional on FX-C2** | the roll-forward it relies on must be installable | N1 |
| D-B11 variants | acceptable | add the cross-variant DFU rule | N31, round 1 |
| D-B12 boot + update verification | **should change** | boot verification adds no security without secure boot, blocks key rotation and Phase-1 flashes | Espressif Kconfig help |
| D-B13 ECDSA challenge passthrough | acceptable | fix state (C2), timeout (D1), allowlist (C17), nonce (D2); owner alternative D5 | §3.5 |
| D-B14 heartbeat-only watchdog | best | proves the deciding process alive; Dynamixel-style stop and hold | ROBOTIS e-manual |
| D-B15 full-domain vectors + mutants | best, with gaps | add per-joint windows (C1), out-of-range values (C8), target ABI (B4) | p01, F-05, F-18 |
| D-B16 one German table | best | Rule §1, lockstep | — |
| D-B17 leader bus without write | acceptable | make it a runtime allowlist | N18 |
| D-B18 pilot refusal before OWNER-FW-CI | acceptable | procedural; a CI job should exist before the first pilot image | Q-B1 |
| D-B19 host openssl signing | acceptable | right custody; fix the determinism claim | F-20 |
| D-B20 leader structurally limp | acceptable | second layer over `Torque_Enable 0`; LEADER-LIMP fallback decided | round 1 vendor table |
| Framing COBS + CRC-32 | best | self-synchronising, cannot alias Feetech | p02, p03 |
| ACK rule 100 ms × 3 | **should change** | per-type deadlines for flash commands | FX-A3 |
| Boot read-only + adopt | best, **with FX-C3a/b** | a reset never moves or drops the arm — once the held goal is known and a latch is set | N7, F-03 |
| Torque choke point | best | line-by-line equal to `set_torque(True)` (both rounds) | driver read |
| Executor | best | int64, ≤ 1 tick | P10 |
| PATH_DECEL | acceptable, **fix FX-C4** | stays on the planned path | N8 |
| SETPOINT without stream watchdog | best | matches the cloud tick's legitimate 15 s holds | `_cloud_inference_tick` |
| Read-fail latch + one per-id retry | acceptable | parity plus a retry; deliver no partial samples (FX-E2) | `_read_tick` |
| Brown-out via round-robin READ 40 | best | closes a documented driver residual; add read-back (C7) | — |
| Runaway / tracking guards | principle acceptable, **predicates should change** | FX-C1 | p01 |
| Collision residual | acceptable | right terms; fit current too | round 1 |
| Extended EEPROM fingerprint | acceptable | drop `Lock` (C9) | F-11 |
| Never-downgrade NVS counter | acceptable | per variant (B2) | — |
| Own DFU with A/B rollback | acceptable | fix A1, A3, C13, C16 | N3, N4, N26 |
| IPC `multiprocessing.connection` named pipe | **should change** | FX-E1 | CPython source, MS docs, p04 |
| Clock mapping §8.7 | best | re-run: 9.98–10.01 ms after 0.3–3.0 s stalls | `clockmap_backlog_probe.py` |
| Bench records + sign-off files | best | provenance for every safety number | appendix proofs §1 |
| Owner: kernel on the MCU, planning on the PC | best | the stop works when the PC freezes | both rounds |
| Owner: HAT (A) final | acceptable for the pilot | weak points named (two sockets, no fuse/LED) | wiki |
| Owner: leader on a plain adapter, PC relay | acceptable | measured by B17, fallback decided | — |
| Owner: far goal executed as is | acceptable | the new guards must respect it (C1) | LeRobot `max_relative_target = None` (round 1) |
| Owner: link loss → stop and hold | best | a backdriving arm falls when disarmed | Dynamixel; ODrive/Klipper disarm |
| Owner: runaway → that joint off | acceptable | only with a sound predicate (C1) | — |
| Owner: no stop button | acceptable for the pilot | BOOT-key option (F2); consultant | — |
| Owner: no eFuses | acceptable for the pilot | protects the update path only; CRA review before sale | Espressif Kconfig |
| Owner: never downgrade, N/N−1 | best, **with FX-A2** | needs the update-only session | N6 |
| Owner: damping only on the bench | acceptable, residual named | FX-F1 | — |
| Owner: Q-B2/Q-B3/Q-B4 | acceptable | — | — |
| Conductor: Q-B1 no CI job yet | acceptable until the first pilot image | add container build, repro, map check and QEMU vectors then | F4 |

---

## 5. Consolidated fix list for spec B (both rounds, deduplicated)

Order = what must be settled before which code. “Owner?” = needs an owner decision first (else the architect
corrects the spec). Every proof is a test or record that fails today and passes only with the fix.

### 5.0 Owner and conductor questions (ask before the group they gate)
- **FX-D5** (owner, amends Q6, before B10): provision followers through the HAT's USB-mode socket before SW1 is
  glued (no firmware path, no authority key), and keep the board passthrough only for post-assembly servo swaps — or
  keep the passthrough as the only path (then FX-C2, D1, C17, D2 are all required).
- **FX-F1** (owner, Rule §2, at B8): what `prod` does with an energised arm the PC has abandoned for a long time.
- **FX-F2** (owner, amends Q3, before B09): read the HAT's BOOT key (IO0) at runtime as “stop and hold”.
- **FX-B3** (conductor, before B03): the ESP-IDF line. **FX-B1** is an architect correction but changes when the
  owner's key is first needed (OWNER-KEYS moves from B03 to B10): tell the owner.

### 5.1 Group A — before B01 (what B01 freezes)
| ID | Sev | Source | Where | Exact change | Owner? | Proof |
|---|---|---|---|---|---|---|
| FX-A1 | major | N3 | appx §3.6 | DFU_DATA chunks are fixed 512 B (last shorter), `detail` = expected offset / 512; or a DFU_STATUS reply with `expected_offset u32` | no | `Transfer::test_offset_acks_and_resume` drops at 960·k and resumes; codec vector |
| FX-A2 | major | N6 | appx §2, §3.1 | `host_kind 4` = update-only session at the firmware's `proto_max`; only bootstrap, DFU_*, REBOOT accepted in it | no | B13 `firmware_two_behind_is_updated` on the soft board |
| FX-A3 | major | N4, F-08, F-13 | appx §3.4, §3.6, §5.2; main §8.3, §8.9 | per-type ACK deadlines in `bp_schema` (DFU_BEGIN/END ≥ 5 s, DFU_DATA ≥ 1 s, PROV_UNLOCK ≥ 1 s, PASSTHROUGH ≥ its own timeout); `OTA_WITH_SEQUENTIAL_WRITES`; `firmware_update` streamed with progress and its own timeout, outside `REQUEST_TIMEOUT_S`; no flash write outside LIMP / idle HOLD / UPDATE (valid mark and `max_valid_build` only there); bus monitor relaxed for every flash op | no | soft board injects 400 ms per sector erase (datasheet max); B10 update passes; HIL P7 |
| FX-A4 | minor | F-19 | §8.1, appx §2 | freeze PROBE/PROBE_ACK/HELLO/HELLO_ACK/HEARTBEAT/ERROR/ACK at B01, DFU_* after P7, all at B18; first frozen firmware `proto_min = 1`; drop `NMinusOne::…v0…` | no | `test_native_protocol_frozen.py` per milestone |
| FX-A5 | minor | F-12 | appx §3.6 | build number in `PROJECT_VER` (`"b<n>"`) or a custom app description at a fixed offset; DFU checks it | no | `fwcheck` + B10 read it from a real build |
| FX-A6 | minor | F-14, N24 | appx §3.1 HELLO_ACK, §3.8 I_FOLLOWER; main §8.4, §8.7; B3 | add `boot_id u32` (random per boot) to HELLO_ACK and I_FOLLOWER; ClockMap reset on a new `boot_id`, a `board_us` that went back, or a new HELLO; B3 counts resets by `uptime_ms` | no | B08 reset scenario; tell C (C4-09 `state.py`) |
| FX-A7 | minor | N14 | appx §3.8 | `IPC_MAX_PAYLOAD` (65 535, or a u32 IPC length); BP_MAX_PAYLOAD is serial only; a larger `traj` refused with its own code before sending | no | B14 test with C's 150-point entry and a 2 000-point message |
| FX-A8 | minor | R1 B01 row | appx §3.1 | a hash of the rendered schema in PROBE_ACK/HELLO_ACK; mismatch refused in dev builds | no | B13 versions test |
| FX-A9 | nit | N-1 | main §8.5, D-B4 | 16 B heartbeat (320 B/s), 94 B STATE | no | — |

### 5.2 Group B — before B03 (toolchain, signing, firmware skeleton, graph)
| ID | Sev | Source | Where | Exact change | Owner? | Proof |
|---|---|---|---|---|---|---|
| FX-B1 | major | N11, D-B12 | D-B12, appx §8, B03, §10, KEYS | `SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT` only (no ON_BOOT); key in the app, rotatable by a signed update; `diag`/`bench` flashed unsigned by esptool or with a dev key; OWNER-KEYS gates B10 | inform | re-run P30 (key location with ON_BOOT off); HIL: unsigned diag boots, DFU of an unsigned or foreign-signed image refused |
| FX-B2 | minor | N31, D-B11 | appx §3.6 | DFU refuses an image of another variant unless `host_kind` bench; never-downgrade counter per variant | no | B10 test |
| FX-B3 | minor | N28, D-B3 | D-B3 | pin the newest in-service ESP-IDF line that passes P14/P23/P29/P30/P36 (round 1 built v6.1.1 with one PSA change), or record why v5.5.6 and a migration WP before 2028-01-21 | conductor | re-run probes on the chosen digest |
| FX-B4 | major | F-05 | D-B15, B07, B09, §6.1 | `build.sh --qemu-vectors`: the vector runner built for esp32, full-domain hashes compared under the image's QEMU; host core also built with `-funsigned-char`; result in BUILD-MANIFEST, required by PilotGate | no | recorded hashes equal to the driver's |
| FX-B5 | major | N5 | appx §3.5, §5.1, §5.2; B09 | the monitor counts bus-task progress per transaction, is relaxed in PASSTHROUGH, UPDATE and flash ops; boot probe budget stated against it | no | monitor logic unit test with injected time; HIL “unlock, idle 5 s” |
| FX-B6 | major | F-10, N19 | §4, B03, B04, B07, B08, B10, B17 | B07a (bus codec, register-40 rule, fingerprint) before B03; B07 acceptance names only its families; the 12-arm fixture module shared (B02) and listed; B13a (transport + board client) before B10; B04 depends on nothing (S13b/c stay B03's); B17 → B09 | no | the graph and each `files.may` |

### 5.3 Group C — before B07/B08 (kernel and guards)
| ID | Sev | Source | Where | Exact change | Owner? | Proof |
|---|---|---|---|---|---|---|
| FX-C1 | blocker | F-01, N2 | appx §7.1, §7.2; B15 | runaway ⇔ `wrong_way(goal, present)` **and** present outside `[lo − T, hi + T]` (or threshold `max(2048, width_j + band)`); tracking error = `goal_eff − present` (naive); delete “cannot fire in normal motion” | sign-off at B15 (as planned) | vectors: every in-window (goal, present) of every joint never trips; joint-4 2504-tick jump in TELEOP and SETPOINT; seam crossings trip; mutant “wrapped error” fails |
| FX-C2 | blocker | F-02, N1 | appx §3.5, §3.6, §5.1; B10, B11 | PROV_* in LIMP **and** PROVISION_FAULT (every answering servo `Torque_Enable 0`; rules for a missing servo and a duplicate id); DFU_BEGIN in LIMP, idle HOLD, PROVISION_FAULT (mask 0), BUS_SILENT, MIXED_TORQUE after TORQUE_OFF | no | B10 on a jigged factory sim arm with a non-empty write log; `Gate::test_unlock_from_provision_fault`; `NeverDowngrade::test_dfu_from_provision_fault` |
| FX-C3a | major | F-03 | appx §5.1, §5.4 | adoption reads register 42 of every torqued servo; held goal = clamp(42, window); MODE, FROM_CURRENT and the continuous guards only once known | no | B08 `Adopt::` (reset mid-trajectory → MODE SETPOINT → B15 guards silent) |
| FX-C3b | major | N7 | appx §5.1, main §8.5 | a boot that adopts any torqued servo latches `LINK_LOST` (`data[0] = 3`, board restarted) until CLEAR_LATCH | no | `BootIsReadOnly` asserts the latch and a refused TRAJ |
| FX-C4 | major | N8, F-23 | appx §5.4 | `T_stop_us = max(dt_us, ceil(max_j|v_j|·10⁶/A_STOP))`, cap 2 000 000; `max_j|v_j| = 0` → HOLD at once + `stop_done` | no | stop vectors with v ∈ {0, 1 tick/cycle, cap} under UBSan |
| FX-C5 | minor | F-22, N29 | appx §5.5 | `last_hb := HELLO time`; TRAJ and MODE TELEOP/SETPOINT refused `link_stale` while `now − last_hb ≥ T_LINK` | no | B08 |
| FX-C6 | minor | N30 | appx §7.4; §8.3 | collision trip → mode HOLD, no second latch; arm link `teleop_state` LOST, code `collision` | no | B16 + B14 |
| FX-C7 | minor | F-17 | appx §5.3, §5.5 | read register 40 back in the cycle of every `Torque_Enable` write, repeat once, then `torque_off_failed` | no | sim drops one SYNC_WRITE |
| FX-C8 | minor | F-18 | appx §6.3 | domains include decoded values −32767…32767 for `edge`, `wrong_way`, `band` | no | vectors |
| FX-C9 | minor | F-11 | appx §6.2 | drop `Lock` from the fingerprint (or its own power-cycle sentence); `Return_Delay` check after B9 reads register 7; Phase compared per model | no | B07 `probe` family |
| FX-C10 | minor | N16 | appx §5.4; B13 | APPEND `t_us` relative to the queue base, `start_at_us` must be 0; the arm link drops unsent APPENDs on every new `traj` | no | B13 parity with > 512-point messages arriving back to back |
| FX-C11 | minor | N22 | B08 acc 3; PLAN §2.4 note | `NoGoalToLimp` excludes ENERGISE's seed, stated as the one exception | no | — |
| FX-C12 | minor | N21, N23, F-24 | B16, appx §4.1, §5.4, §8.3 | latch `COLLISION`, event `collision` (tell C: C5-03 says `COLLISION_HOLD` / `collision_stop`); driver `read` → `read` (seed) / `read_after_energise`; `teleop_prepare_stale` used or deleted; refusal order of §8.6; §5.4 “last HEARTBEAT”; physical refusals {edge, wrongway} vs retryable | no | lockstep test of names |
| FX-C13 | minor | N26 | appx §3.6 | UPDATE aborts after 30 s without a DFU frame or on a new HELLO; a rolled-back build stored in NVS and refused `dfu_rejected` | no | B10 |
| FX-C14 | minor | N34 | appx §3.4 | a command whose ACK never came is reported `busy` and never re-sent after a new HELLO | no | B13 |
| FX-C15 | minor | N33 | B09 acc 1 | the bus-task unit list derived from the build; a `core/*.c` missing from it fails | no | — |
| FX-C16 | minor | R1 B10 row | appx §3.6 | explicit `DFU_CONFIRM` from the host after it checked build number, probe and one STATE, instead of “the first HELLO” | no | `Valid::test_marked_valid_only_after_confirm` |
| FX-C17 | minor | N13, R1 | appx §3.5 | passthrough register allowlist = the registers `provision()` writes (7, 8, 9–12, 16–17, 18, 28–29, 30, 31–32, 33, 36, 40 = 0, 55) | no | the real tool's write log through the soft board passes; a Baud_Rate or goal write is refused |

### 5.4 Group D — before B10/B11 (update, provisioning, benches)
| ID | Sev | Source | Where | Exact change | Owner? | Proof |
|---|---|---|---|---|---|---|
| FX-D1 | major | F-09 | appx §3.5 | `timeout_ms u16 (≤ 500)`; the simulator delays EEPROM-write replies while `Lock = 0` | no | B11 board-transport provisioning with a 40 ms commit delay |
| FX-D2 | minor | F-15, N9 | appx §3.5 | nonce from `esp_fill_random` inside `bootloader_random_enable()`/`disable()`, mixed with an NVS counter; one UNLOCK per CHALLENGE; expiry | no | HIL: 1 000 challenges over 20 reboots, no repeat |
| FX-D3 | minor | F-20 | appx §8; B10 | delete “two signings give the identical file” for the host path; keep the signed file next to the manifest until the upload is confirmed (or `-sigopt nonce-type:1`) | no | `--self-test` |
| FX-D4 | major | N12 | appx proofs B4; appx §3.7 | `DIAG_STATE_RING` (read-only RAM) also in `prod`, or B4 on `bench` plus a `prod` confirmation by video and STATE after reconnect | no | B4 record |
| FX-D5 | minor | R1 §4.3 | PLAN Q6, B10/B11 | see §5.0 | **owner** | — |

### 5.5 Group E — before B13/B14 (arm link, IPC, seam)
| ID | Sev | Source | Where | Exact change | Owner? | Proof |
|---|---|---|---|---|---|---|
| FX-E1 | major | F-06, N10 | main §8.2, appx §3.8, B14 | preferred: the station creates one pre-connected pipe (`multiprocessing.Pipe()`) and hands an end to each child (no name, no listener); else the arm link creates its pipe with a logon-SID-only DACL, `PIPE_REJECT_REMOTE_CLIENTS`, one instance, an accept loop with a ≤ 2 s handshake deadline | no | `Ipc::test_silent_peer_does_not_block` (p04 pattern, POSIX in CI); Windows leg in S11/S12 |
| FX-E2 | major | F-04 | main §8.3, §8.4 | a sample with `missed_mask ≠ 0` is not delivered as `on_follower` (counted, reported) | no | B14 test; tell C (C4-09) |
| FX-E3 | major | F-07, N20 | B08 acc 9, B14 acc 1/3/3c | injectable clock and in-process transport for logic tests; real-time bounds loose in CI (± 200 ms, p99 only); tight numbers proven by S11 and the bench; a time budget for `test_native_*` | no | suite time measured |
| FX-E4 | minor | N15 | main §8.2, §8.3 | one outbound sender with a bounded queue ≥ 5 s that never blocks the readers or the relay; overflow policy stated | no | B14 3b with a 6 s pause |
| FX-E5 | minor | N18 | B13 acc 3 | the leader bus refuses any instruction ∉ {0x01, 0x02, 0x82} at its single send site (runtime) + AST check of that site | no | a literal-3 mutant fails |
| FX-E6 | minor | F-16, N32 | appx §4.2, §4.3 | verdict and sentence for a silent CH343 port (“the other socket”); one EN pulse to leave ROM download mode; baud per step; PROBE retried over ≥ 1 s | no | B13 discovery cases |
| FX-E7 | minor | N17 | appx §4.3 | `read_failed` keeps the cabling remedy (only `({e})` goes); `edge_at_boot` uses `self_healing=False` unless C energises by itself | no | lockstep sentences |
| FX-E8 | minor | N25 | main §8.3 | CONFIG is re-sent by the engine after every `boot` (tell C: C5-03 sends it only at robot-tier start) | no | C-side test |
| FX-E9 | minor | F-21 | appx proofs S5 | pipe enumeration recorded as information, not escalated | no | — |
| FX-E10 | nit | N-7 | appx §4.3 | a sentence for a leader outside the follower's window | no | — |
| FX-E11 | nit | n6 | main §8.10 | record the owner's M18 decision (the latch ends the cloud run) | no | — |

### 5.6 Group F — residuals, options, remaining nits
| ID | Sev | Source | Where | Change | Owner? |
|---|---|---|---|---|---|
| FX-F1 | minor | N27, R1 §4.5 | §6.2, appx proofs RG-H1 | name the indefinite energised hold; extend RG-H1 to a long hold | **owner** (policy) |
| FX-F2 | minor | R1 §4.4 | PLAN Q3 | BOOT key as a runtime stop input | **owner** |
| FX-F3 | minor | R1 §4.6 | §5 | before any sale: fuse, reverse polarity, one USB socket, LED — weigh a carrier board | owner (later) |
| FX-F4 | minor | R1 §4.7, Q-B1 | §5, D-B18 | ask OWNER-FW-CI with the job content: container build, repro, map check, QEMU vectors (FX-B4) | owner (at its gate) |
| FX-G1 | nit | N-2, N-3 | appx §5.6, D-B7 | 195 ticks; “157” is a sample | no |
| FX-G2 | nit | N-4, N-5, N-6, N-8, n3, n4 | D-B5 note, header, PLAN §2.1, appx §10, B02 acc 1, HIL row | #4207 retries the whole read; base commit; jacks and screw terminal; no LED; enumerate the 12 arms; HIL observable “no PROBE_ACK” | no |
| FX-G3 | nit | n5 | B13 | strip control characters from board LOG text | no |
| FX-G4 | nit | n7 | §3 notation | state the Python floor of `native/` (CI 3.12, ship 3.13) | no |
| FX-G5 | nit | n8 | appx §4.1, B13 acc 5 | mark the non-displayed codes (`traj_done`, `stop_done`, `probe_result`, …) | no |

Counts: **2 blocker, 15 major, 33 minor, 8 nit (58).** Group A (9) changes what B01 freezes and comes first; Group
B (6) before the first firmware skeleton.

---

## 6. Coverage and what could not be verified

### 6.1 Coverage (every section, WP and appendix row)
| Part | Status | Findings |
|---|---|---|
| Main header, §0, §1.1 | checked | N-5 |
| D-B1 … D-B20 | checked, verdict each (§4) | N11, N28, N31, N18, F-20 |
| §2 architecture | checked | — |
| B01 | checked; golden bytes, CRC, sizes re-run (p02) | A1–A9, N14 |
| B02 | checked | F-10 (12 arms), n3 |
| B03 | checked | N11, N28, F-10, F-14, B4 |
| B04 | checked | F-10 (B04 ← B03), F-21 |
| B05 | checked | F-21 |
| B06 | checked (factory sim refusal read) | F-09 (commit delay), N1 |
| B07 | checked; guards run (p01) | F-01/N2, F-05, F-10, F-18, C9 |
| B08 | checked; state walk P1.3 | N7, F-03, N8, N22, N29, F-07 |
| B09 | checked | N5, N33, F-13, F-05 |
| B10 | checked | N1, N3, N4, N6, N26, N31, F-12, F-19, F-20, C16 |
| B11 | checked (tool read in full) | F-02, F-09, N13 |
| B12 | checked | N-8 |
| B13 | checked; P25 example walked | N16, N17, N18, N24, N32, N34, F-04, F-16 |
| B14 | checked; IPC probe p04 | N10/F-06, N15, N20/F-07, F-04 |
| B15 | checked | F-01/N2 |
| B16 | checked; gravity re-run | N30, F-24 |
| B17 | checked | N19 (B17 → B09) |
| B18 | checked | F-19 |
| B19 | checked | — |
| §3.4 spike branches | checked (triggers read in P17 by both rounds) | — |
| §4 graph | checked | F-10, N19 |
| §5, §6.1, §6.2 | checked | N27, FX-F1 |
| §7 | checked | — |
| §8.1–§8.11 | checked against C §3, §12.2, C4-09, C5-02/03/04, C7-02 | F-04, N14, N15, N24, N25, F-24, n6 |
| §9, §10 | checked | N11 (rotation) |
| §11 C1–C19 | C1, C2, C3, C10 CONFIRMED by reading; C11 superseded (baseline changes per checkout); others consistent | — |
| §12 P1–P36 | P2, P27 re-run; P6, P7, P8–P12 recomputed; the rest not re-run (Docker, keys) | — |
| §13 | checked | — |
| Appx protocol §1 framing | checked (p02, p03) | — |
| §2 sessions | checked | N6, N29, N34 |
| §3.1–§3.8 layouts | sizes summed; DFU, passthrough, diag, IPC read | N3, N4, N12, N13, N14, F-09, F-12, A6 |
| §4.1–§4.3 codes and sentences | checked against the driver strings | N17, F-24, n8, N-7 |
| §5.1–§5.6 kernel | full state walk (P1.3) | N1, N5, N7, N8, N29, N30, F-03, F-17, F-22 |
| §6.1–§6.5 guards | catalogue vs driver | F-01, F-11, F-18 |
| §7.1–§7.4 new guards | checked, p01 | F-01/N2, N30 |
| §8 variants | checked | N11, N31 |
| §9.1–§9.2 simulator | checked | F-09 (commit delay) |
| §10 Bluetooth | checked | N-8, F-15 |
| Appx proofs §1.1–§1.3 | checked | — |
| §2 bench rows (RG-H1 … B13, LEADER-LIMP, OMX-LAG, V1-LAG, HIL, P7, B4–B6, B8–B11) | each read | N12 (B4), N27 (RG-H1), n4 (HIL) |
| §3.1–§3.3 spikes S1–S5, S-J, S7–S13, S16 | each read | F-21, FX-E1 Windows leg in S11/S12 |
| §4.1–§4.2 O4/O5 | checked | — |

### 6.2 Not verified here, and the gate that will
| Item | Why not | Gate |
|---|---|---|
| Joint-4 false trip on the real servo; tracking timing | no hardware | B15 bench + vectors of FX-C1 |
| Flash erase times of the HAT's own flash chip; ACK budgets | no hardware; datasheet of a typical part | P7, FX-A3 soft-board injection |
| Xtensa ABI facts (unsigned `char`, 4-byte `long`) and round 1's QEMU hashes | not re-run | FX-B4 |
| Default pipe DACL and `accept()` behaviour on Windows; remote reachability | macOS host | S11/S12 legs of FX-E1 |
| `esp_fill_random` quality in `prod` on the HAT | no hardware (vendor doc only) | FX-D2 HIL |
| Port-open reset, ROM download entry, EN-reset reason | no hardware | B3/S13b with FX-A6 counting |
| F3 auto-torque, `Lock` power-on value, 16 → 48 copy, `Torque_Limit 0` = no output | no hardware | B7, B9, LEADER-LIMP |
| ESP-IDF v6.1.x build of the probe project (round 1's result) | not re-run | FX-B3 |
| Whether ON_UPDATE-only removes the key from the bootloader (P30 shape) | not re-built | FX-B1 re-run of P30 |
| The sub-agent's research slice | it failed at start (rate limit); done by me with fewer sources | — |
