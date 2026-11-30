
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
