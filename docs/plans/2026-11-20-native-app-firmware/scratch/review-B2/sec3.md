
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
