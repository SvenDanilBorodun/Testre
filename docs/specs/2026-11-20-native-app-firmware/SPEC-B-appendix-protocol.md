# SPEC B — Appendix: board protocol, kernel, guards, codes

Part of `SPEC-B-proofs-firmware-armlink.md`. Everything here is the content of `native/protocol/bp_schema.py`,
`native/protocol/arm_spec.py` and the kernel; the coder renders it, the tests hold the code to it. Little-endian
throughout. "Tick" = the servo's 0..4095 position unit. Board time = `esp_timer_get_time()` µs (int64, monotonic).
Revision 4 (2026-11-28/29) folds both review rounds (`REVIEW-B2.md` §5, ids `FX-…`) and the owner's R1–R5
(`SPEC-DECISIONS.md`); the main file's §14 lists every fix and where it landed.

**Revision 6 (2026-12-02, motion design; owner „Yes" to the staged plan of
`docs/specs/2026-12-02-smooth-motion/RESEARCH.md` revision 2, `SPEC-DECISIONS.md` MD1–MD14).** Changed: §3.2
(SETPOINT gains `v_ff` and `span_us`, F 16 → F 32), §5.2 (the per-mode register table: `Acceleration` 50 now, 254 in
TELEOP/SETPOINT after X1), §5.4 (setpoint acceptance R0–R4; the target generator — research E0 — now; the tracker
behind `BP_TRACKER`, built and verified now, switched on by X1's rule), §5.5 (stops per source; the stale-stream
brake), §5.6 (on-board teleop with the generator and the tracker), §6.3/§6.4 (the `setpoint_validate` and `tracker`
vector families and their mutants), §7.2 (the tracking stop re-derived on bench data under the shipped executor),
§9.2 (the simulator's planner variants `vc`/`none` and the heavy-joint variant). Every number is the research's
(simulation, CONFIRMED as a simulation result; the hardware gates X1–X12 decide what the real V1 does).

**Revision 7 (2026-12-02, final verification; `VERIFY-B-2026-12-02.md`).** Changed: §1 (SETPOINT's wire size, the
TELEOP link budget), §3.1 (HELLO_ACK `features`, E 171 → E 175), §3.2 (CONFIG key 4 `TRACKER_SCALE_PCT`; SETPOINT
refusal rule 5), §3.8 (`I_SETPOINT` carries the slope), §4.2 (SW1 still in the set-up position → `unconverted_follower`),
§5.2 (`A_STOP` follows MOVING's register), §5.4 (the generator's exact integer formula; a SETPOINT only in its mode;
MODE entry discards the old frame; the tracker's integer target; the teachers' scale), §5.5 (the BOOT key's wiring
CONFIRMED by the schematic), §6.2 (the servo registers left at factory that the motion gates read), §6.3 (the
`generator` family's exact rule), §8 (fixed-width types; QEMU runs every integer family),
§9.1 (the servo registers B9 and X1/X2/X10 must read). Nothing here changes an owner decision.

**Revision 8 (2026-12-07, verification against release 2.41.9, `VERIFY-BC-2026-12-07.md`).** §5.4 and §6.3 (finding 1): the research's validator and its
48 vectors cover the five arm joints only (`sim/setpoint_validate.py` `N = 5`); the `setpoint_validate` family is now
written by the reference's six-joint port — the 48 vectors each extended by a claw entry, ten claw-only vectors, and
the fuzz over all six joints. Nothing here changes an owner decision.

**Revision 9 (2026-12-11, round 1 built and verified; main file §16 lists every place where the code and this
appendix differed).** §2: the board's command memory is 32 ids and never evicts a queued one, `cmd_id` 0 is refused,
a command never crosses a session on the board either, and ARM_SPEC follows every accepted arm-link HELLO_ACK (owner
D6). §3.3: the ARM_SPEC row; LOG keeps printable ASCII only. §3.4: a re-send is safe only inside the arm link's window,
priority lane, fence and motion epoch (main file §8.12). §3.8: `n_pos` no longer bounded by `n_names`. §4.1: codes 74
`arm_spec_missing` and 126 `traj_aborted`; `superseded` is no code. §3.7: DIAG_RESULT's bins are 250 µs. §4.2: discovery pings first (owner D3). §4.3: the
two new sentences and `traj_too_large` as the code has it. §5.2: one progress counter. §5.3 and §5.5: owner D1's idle
torque-off with the 1 s retry and the unknown read-back (decision Q1, review FW-R5). §5.4: HOLD_MEASURED keeps the
commanded goal of a missing servo. §6.2: register 7 is not read until B9. §8: the verification key is compiled as the
raw X‖Y (B03's spec correction); `bench` needs B12 to add the `bt` component (B12 deferred, owner Q7 2026-12-15:
`bench` stays radio-free until then). No other owner decision changed.

**Revision 10 (2026-12-11, the data-pipeline review and the owner's decisions of that day; main file revision 10).**
§3.8: `I_REPLY`'s teleop_prepare payload gains `leader_speed f64[6]` (B14's C2, owner N2). §5.2: no cell of the
per-mode register table moves to 254 before B14's C1 (the handover bound follows the register) and the chunk-join
fix are in (owner OD-E6). §5.6 and §6.5: the handover bound is B14's C1, one rule (0.30 rad while every cell is 50).
§7.4: the compiled collision scope becomes {TELEOP, PROGRAM} — every rail message, so every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7) — in
the first build after X11 passes on all 180 legs (owner N7, O10 decided, scope M5 = (a)); SETPOINT stays off. No frame layout of protocol 1 changed beyond §3.8's field
(B18 has not frozen it).

---

## 1. Framing (frozen at B01)

- Stream: frames separated by `0x00`. Each frame on the wire = `COBS(body) ‖ 0x00`. A sender writes one extra `0x00`
  before its first frame after opening the port (flushes garbage such as the ESP32 ROM boot log at 115 200 baud,
  which cannot be silenced without an eFuse or a strapping pin — PLAUSIBLE, research 02 H6).
- `body = header ‖ payload ‖ crc32`; header (6 B): `fver u8` (framing version, **always 1**), `type u8`, `seq u16`
  (per-direction counter, diagnostic only), `len u16` (payload length). `crc32` = CRC-32/ISO-HDLC (reflected poly
  0xEDB88320, init 0xFFFFFFFF, xorout 0xFFFFFFFF; = Python `zlib.crc32`) over `header ‖ payload`, little-endian.
- Limits (serial link only; the IPC family has its own header and bound, §3.8): `BP_MAX_PAYLOAD = 1024`; decoder
  buffer `BP_MAX_ENCODED = 1100`. A stream decoder that exceeds the buffer discards bytes until the next `0x00` and
  counts `rx_overflow`. On-wire sizes (header 6 + payload + CRC 4, COBS +1 per ≤ 254 bytes, delimiter 1): HEARTBEAT
  16 B (320 B/s at 20 Hz), STATE 95 B (≈ 4.75 % of 2 Mbaud at 100 Hz), DFU_DATA ≤ 536 B (main spec §12 P45); SETPOINT
  (F 32, revision 6) 44 B, so TELEOP sends 4.7 kB/s (2.4 %) and receives ≈ 10.3 kB/s (5.2 %) (revision 7, P56).
- A decoder drops (never acts on) a frame with: COBS error; decoded length < 10; `len ≠ decoded − 10`; CRC mismatch;
  `fver ≠ 1`; unknown `type` (counted); a payload whose length is not the type's fixed size (strict types) or is
  below the type's minimum (extensible types; trailing bytes ignored); a variable-length type whose inner length field
  disagrees with `len`. Every drop increments a counter reported in HEALTH (`rx_bad_frames`).
- Golden PROBE frame (fver 1, type 0x01, seq 0, len 4, payload `"EDBP"`): wire bytes
  `00 03 01 01 01 02 04 09 45 44 42 50 7d a4 df f2 00` (leading `0x00` = the flush). No `0xFF` byte, so no Feetech
  servo can parse it (a Feetech instruction starts with `FF FF`). Pinned by B01.

## 2. Sessions, versions, command ids

- Discovery: PROBE → PROBE_ACK carries `proto_min`, `proto_max`, variant, build number, MAC. No session yet.
- HELLO carries the chosen protocol `proto` (the host picks the highest version both support), `host_kind`
  (1 arm link, 2 provisioning tool, 3 bench, **4 update-only**) and a random non-zero `session_nonce`. The board
  answers HELLO_ACK with `proto_accepted` (0 = refused, with `refuse_code` `app_too_old` / `firmware_too_old`), its
  random `boot_id` and the `schema_hash` of the accepted protocol (§3.1). A new HELLO (new nonce) starts a new
  session: command-id memory cleared, **latches and physical state kept**. **Revision 9 (owner D6):** right after
  every accepted HELLO_ACK of a session that is not update-only (after EVENT `boot` when that is sent) the board
  sends ARM_SPEC (§3.3); the three leave under one lock, so only a lost frame lets a STATE come first. The arm link
  refuses a RECEIVED ARM_SPEC whose hash is not its own (`schema_mismatch`, in a running session too) and treats a
  MISSING one (a STATE or HEALTH first, or none within 150 ms) as lost: PROBE and HELLO again; three misses in a row
  per connect end it with `arm_spec_missing` (74). No command, HEARTBEAT or forwarded sample before the match. The first frame the board sends after the
  first HELLO_ACK of each boot is EVENT `boot` (`data[0]` reset reason, `data[1]` adopted torque mask); `boot` is never
  sent into a board without a session.
- **Update-only session (FX-A2).** `host_kind 4` with `proto` = the firmware's `proto_max` from PROBE_ACK is always
  accepted, whatever the app's own range: only the bootstrap types, DFU_* and REBOOT are accepted in it (any other
  type → ACK `update_only_session`); HEARTBEAT is accepted and feeds the watchdogs as in any session. So a HAT whose
  protocol range no longer overlaps the app's (`firmware_too_old`) can still be updated — the bootstrap layouts it
  needs never change.
- **Schema hash (FX-A8).** `schema_hash u8[8]` = the first 8 bytes of a sha256: for a **frozen** version, of that
  version's `FROZEN-<v>.json` (fixed forever, so append-only additions inside the version never change it); for the
  **dev** version before B18, of `bp_schema.py`'s canonical rendering (`render.py` writes it into `bp_msgs.h` and
  `_generated.py`). The arm link refuses a session whose HELLO_ACK hash differs from its own value for the accepted
  version (`schema_mismatch`), in every build — after the freeze a mismatch means a corrupted or foreign build, before
  it two dev builds that disagree. **An update-only session (`host_kind 4`) is exempt** (it uses only the bootstrap and
  DFU layouts, frozen on their own schedule), so a mismatch can never block the update path.
- Version rule: the firmware of release N implements protocol `P_N` and `P_{N−1}`. **Freeze schedule (FX-A4):** the
  framing and PROBE, PROBE_ACK, HELLO, HELLO_ACK, HEARTBEAT, ERROR and ACK are frozen at B01; DFU_* (incl.
  DFU_CONFIRM) and REBOOT are frozen after the P7 bench (B10); every other type at B18. The first frozen firmware
  announces `proto_min = 1`; nothing before it is ever accepted (there is no "v0" session). After the freeze (B18)
  every change is append-only: new types, or new trailing fields on extensible types; a layout break needs a new
  protocol version.
- Every command carries `cmd_id u32 ≠ 0`, unique per session (revision 9, review FW-5: a frame with `cmd_id` 0
  fails both codecs' bad-value check — the board answers ERROR `bad_length` and no ACK; the Python encoder refuses
  to build it). The board keeps the last **32** `(cmd_id, result)` (revision 9, review FW-1: `BP_KCMD_MEMORY` 32 >
  the 16-command queue `BP_KCMD_QUEUE`, static-asserted): a new id takes a free slot or the OLDEST answered one, never
  a queued one, and a command refused `busy` because the queue is full takes none (FW-R2). The arm link keeps at
  most `CMD_WINDOW` = 8 ids between the oldest unanswered command and the newest sent, plus at most one STOP, one
  TORQUE_OFF and one MODE HOLD in its priority lane (main spec §8.12), so every re-send lies inside the memory. A
  duplicate is answered with the stored result and **never re-applied**. **No command crosses a session (FX-C14):** a
  command whose ACK never came before the host re-HELLOs is reported `busy` to its caller and is never re-sent in the
  new session (a TRAJ re-sent there would restart its motion from the first point). Revision 9 (review FW-R4): the
  board enforces it too — a command still queued from an older session when a HELLO arrives is dropped unanswered.
- **Only HEARTBEAT frames feed the link watchdog** (§5.5; settled with spec C as M18, 2026-11-25): a TRAJ, SETPOINT or
  any other command proves only that something sends, while a HEARTBEAT is relayed by the arm link once per engine
  heartbeat, which the engine sends only while its executor dispatches and its sensor loop is fresh (main spec §8.5).
  `last_hb` = board time of the last HEARTBEAT (initialised at boot; a HELLO does not change it); TRAJ and MODE
  TELEOP/SETPOINT are refused **`link_stale`** unless a HEARTBEAT of the **current** session has arrived and
  `now − last_hb < T_LINK` (FX-C5: no motion is ever started that the next cycle's watchdog would abort). Frames before
  HELLO other than PROBE/HELLO are answered `ERROR session`.
- **`stops`: what an order knew (2026-12-27, B11).** The board counts its stops in one u32, STATE's `stops`: at the start it
  is the random `boot_id`, every latch that is set adds one, also a latch that is set already (a second press of the STOP key
  counts), and it is never 0. ENERGISE, TRAJ, MODE TELEOP/SETPOINT and CLEAR_LATCH carry the number of the reading their asker
  judged. If it is another number than the board's own, nothing is done and the answer is `stopped_since` (43), before every
  other refusal. **Equality, never „not older“**: after a restart, or with another board on the cable, two numbers have no
  order. So an order from before a STOP, a bus fault that healed itself or a restart never runs behind it, however long the PC
  stood still, and no window of time is needed (the idea of HTTP's `If-Match`, RFC 7232 §3.1, and of a fencing token). STOP,
  TORQUE_OFF and MODE HOLD are never refused for it (MODE's field is not looked at for HOLD); the PC's own STOP and MODE HOLD
  set no latch and do not count, for the arm link keeps their order (§3.4). A SETPOINT carries none: its mode is entered by a
  MODE that does, and every latch ends it. The number is the ENGINE's: the arm link hands it on as it came and never puts a
  newer one of its own in its place. A client that names none gets its newest reading's (the bench programs).

## 3. Message layouts

Columns: id · name · direction (H→B host to board, B→H) · fields in order · size (F fixed, E extensible minimum,
V variable).

### 3.1 Bootstrap (frozen at B01, §2's schedule)
| id | name | dir | fields | size |
|---|---|---|---|---|
| 0x01 | PROBE | H→B | `magic char[4] = "EDBP"` | F 4 |
| 0x41 | PROBE_ACK | B→H | `magic char[4] = "EDBA"`, `board_kind u8` (1 = HAT_A), `proto_min u8`, `proto_max u8`, `variant u8` (1 prod, 2 bench, 3 diag), `build_number u32`, `mac u8[6]` | F 18 |
| 0x02 | HELLO | H→B | `proto u8`, `host_kind u8` (1 arm link, 2 provisioning tool, 3 bench, 4 update-only), `session_nonce u32` | F 6 |
| 0x42 | HELLO_ACK | B→H | `proto_accepted u8`, `refuse_code u16`, `session_nonce u32`, `variant u8`, `fw_version char[16]` (NUL-padded ASCII), `git_sha u8[20]`, `build_number u32`, `chip_rev u16` (major·100+minor), `mac u8[6]`, `reset_reason u8` (`esp_reset_reason_t`; an EN-pin reset reads `ESP_RST_POWERON` on the ESP32, so never a reset detector), `boot_count u32` (RTC_NOINIT; survives only software restarts — diagnostic), `uptime_ms u32`, `ota_state u8` (0 valid, 1 pending_verify, 2 rolled_back), `kernel_state u8`, `torque_mask u8`, `probe_code u16`, `seen_ids u32` (bit n−1 = id n answered, ids 1–16 pinged), `n_servos u8` (6), then 6 × {`id u8`, `present u8`, `model u16`, `fw_major u8`, `fw_minor u8`, `angular_resolution u8`, `fp_code u16`, `fp_register u8`, `fp_read u16`, `fp_expected u16`}, then `boot_id u32` (random per boot: `esp_random()` inside `bootloader_random_enable()`/`disable()`, FX-A6 — the one reset detector), `schema_hash u8[8]` (§2, FX-A8), `features u32` (revision 7: the build's compiled switches — bit 0 `BP_TRACKER`, bit 1 `BP_FEATURE_ONBOARD_TELEOP`, every other bit 0; the arm link's relay and spec C read it, main spec §8.3) | E 175 |
| 0x03 | HEARTBEAT | H→B | `session_nonce u32` | F 4 |
| 0x45 | ACK | B→H | `cmd_id u32`, `result u16` (0 ok, else a code of §4), `detail u16` | F 8 |
| 0x4F | ERROR | B→H | `code u16`, `related_type u8`, `reserved u8`, `related_cmd_id u32` | F 8 |

### 3.2 Torque and motion
| id | name | dir | fields | size |
|---|---|---|---|---|
| 0x04 | ENERGISE | H→B | `cmd_id u32`, `stops u32` (§2) | F 8 |
| 0x05 | TORQUE_OFF | H→B | `cmd_id u32`, `mask u8` (bit i = servo id i+1), `reserved u8` | F 6 |
| 0x07 | TRAJ | H→B | `cmd_id u32`, `stops u32` (§2; every frame of one message the same), `flags u8` (bit0 FROM_CURRENT, bit1 APPEND; 0 = JUMP/replace), `purpose u8` (0 program, 1 sync_glide, 2 recovery, 3 jog, 4 replay, 5 home, 6 rest; diagnostic only), `start_at_us u64` (0 = the cycle that applies it; **must be 0 with APPEND**, else `time_order`), `n u16` (1..60), n × {`t_us u32` (offset, strictly increasing: from `start_at` for JUMP/FROM_CURRENT, **from the queue's base** — the base of the JUMP that started it — for APPEND, and greater than the last queued point, FX-C10), `tick i16[6]`} | V 20+16n |
| 0x08 | SETPOINT | H→B | `seq u32`, `tick i16[6]`, `v_ff i16[6]` (ticks/s: the slope to the next row; 0 for a rest frame and, while `BP_TRACKER` is off, in TELEOP), `span_us u32` (µs to the next row; 0 = a rest frame or a TELEOP setpoint) — validated by R0–R4 of §5.4 before the frame replaces the current one (no ACK; refusals as EVENT `setpoint_refused`, `data[0]` = the rule 0–4, or 5 for a frame outside mode TELEOP/SETPOINT, `data[1]` = frames refused since the previous event, `joint_mask` = the failing joints; revision 7). Revision 6 (MD2): F 16 → F 32, fixed before B18 freezes protocol 1 where possible; after the freeze an append-only SETPOINT2 carries the two fields instead (a new type id, F 16 stays decodable) | F 32 |
| 0x09 | MODE | H→B | `cmd_id u32`, `stops u32` (§2; not looked at for HOLD), `mode u8` (0 HOLD, 1 TELEOP, 2 SETPOINT, 3 TELEOP_ONBOARD reserved for O8), `reserved u8` — entry and exit change no goal (§5.4) | F 10 |
| 0x0A | STOP | H→B | `cmd_id u32`, `kind u8` (0 PATH_DECEL, 1 HOLD_COMMANDED, 2 HOLD_MEASURED), `reserved u8` | F 6 |
| 0x0B | CLEAR_LATCH | H→B | `cmd_id u32`, `stops u32` (§2), `mask u16` (latch bits of §5.1) | F 10 |
| 0x0C | CONFIG | H→B | `cmd_id u32`, `key u8` (1 COLLISION_SCOPE_ADD, 2 LINK_TIMEOUT_MS, 3 TELEOP_TIMEOUT_MS, 4 TRACKER_SCALE_PCT — revision 7, the teachers' limit of MD8: 20…100, default 100, §5.4), `reserved u8`, `value i32` — tighten only (a value outside the key's range → `out_of_window`) (a looser value → `config_loosen`; an **equal** value is a no-op, ACK `ok`, so the arm link's re-application and a duplicate are harmless); reset at boot (the arm link re-applies the client's CONFIG after every new board session, main spec §8.3, FX-E8) | F 10 |

### 3.3 Board → host stream
| id | name | fields | size |
|---|---|---|---|
| 0x43 | STATE (every cycle, 100 Hz, only within a session) | `board_us u64` (read completion), `cycle u32`, `kernel_state u8`, `mode u8`, `torque_mask u8` (of a servo that answers: 0 only when it was READ as off, §5.5; one in `missed_mask` it says nothing of), `latch_mask u16` (bits of §5.1), `stops u32` (§2), `flags u8` (bit0 bus_fault, bit1 executing, bit2 detector_armed, bit3 link_ok, bit4 probe_ok, bit5 `stop_key_down` — the debounced BOOT-key level, R4), `missed_mask u8`, `last_cmd_id u32`, `queue_free u16`, `horizon_us u32`, `pos i16[6]`, `vel i16[6]` (steps/s, sign-magnitude bit 15 decoded), `load i16[6]` (±1000, sign bit 10 decoded), `goal i16[6]` (the goal written this cycle, or the held goal), `status u8[6]`; O8 extension (only with `BP_FEATURE_ONBOARD_TELEOP`): `leader_ok_mask u8`, `leader_pos i16[6]`, `action_tick i16[6]` | E 87 |
| 0x44 | HEALTH (10 Hz) | `board_us u64`, 6 × {`voltage_dv u8`, `temp_c u8`, `current_raw u16`, `status u8`, `torque_enable u8`, `age_cycles u16`}, `rx_bad_frames u16`, `bus_corrupt u16`, `bus_missed u16`, `cycle_overruns u16`, `max_cycle_us u16` (counters since the previous HEALTH) | E 66 |
| 0x46 | EVENT | `board_us u64`, `code u16`, `cmd_id u32`, `joint_mask u8`, `reserved u8`, `data i32[4]` | E 32 |
| 0x47 | LOG | `level u8`, `len u8`, `text char[len ≤ 200]` (English; the arm link replaces every byte outside 0x20–0x7E with `?` before it writes a log line, FX-G3 — revision 9: 0x80–0x9F are unsafe too, 0x85 splits a line and 0x9B starts an escape sequence) | V |
| 0x48 | ARM_SPEC (revision 9, owner D6; not a bootstrap message, frozen with the others at B18) | `arm_spec_hash u8[8]` = the first 8 bytes of a sha256 over every constant of `arm_spec.py` (90 at `41d44ded`, `T_IDLE_RETRY_US` included), sorted by name, each written by `render.py`'s exact literal writer (`render.arm_spec_hash`; `b72e8c4423901dcb` at `41d44ded`); sent after every accepted HELLO_ACK of a session that is not update-only (§2). Constants outside `arm_spec.py` (the tick, the bus margins, the probe timing, the queue and memory sizes) change only with firmware code and are not covered | F 8 |

### 3.4 Acknowledgement rules
- Every command with a `cmd_id` gets exactly one ACK, sent in the bus cycle that applies or refuses it (≤ one cycle
  after receipt plus the link task's latency). TRAJ is acknowledged when validated and queued; its completion is the
  EVENT `traj_done`. ENERGISE is acknowledged after step (8) of §5.3 or its refusal.
- SETPOINT and HEARTBEAT are never acknowledged; a refused SETPOINT raises EVENT `setpoint_refused` at most once per
  second.
- **ACK deadlines are per type** (FX-A3), held in `bp_schema.py` and rendered into both codecs: RAM-only commands
  (ENERGISE, TORQUE_OFF, TRAJ, MODE, STOP, CLEAR_LATCH, CONFIG) 100 ms; DFU_BEGIN 5 s; DFU_DATA 2 s (B10: the first
  chunk erases a sector of the slot and writes both selection entries first, 400 ms for each sector by datasheet); DFU_END 5 s
  (SHA-256 + one ECDSA verify); DFU_CONFIRM 1 s (one NVS commit); PROV_CHALLENGE 1 s (an NVS counter commit);
  PROV_UNLOCK 3 s (B10: one ECDSA verify, 0.5–0.7 s under QEMU, not timed on the chip); PASSTHROUGH its own
  `timeout_ms` + 100 ms; REBOOT 1 s (B10: an image on trial is let go in the NVS, then the ACK, then the restart). On a missed deadline the arm
  link re-sends the **same** `cmd_id` (safe by the duplicate rule: the board's memory counts ids and not time, and §2's window
  keeps this one inside it), waits twice as long as before, and so on; at the end of its patience it reports `busy` to its
  caller, drops the link to `connecting`, re-HELLOs, and never re-sends that command in the new session (§2). **The patience
  of a RAM-only command is 1 s (2026-12-27): sent at 0, 100, 300 and 700 ms, given up at 1000 ms, which is `T_LINK`.** Until
  then it was 300 ms (three sends 100 ms apart), a third of what the board itself waits for a sign of the host before it stops
  the arm, and on a slow PC an ordinary movement was over for an answer that came late (soft board, one pause of the answers of
  0.4 to 0.8 s in a movement of 10 s: 47 of 180 ended). Ever more rarely, because on a line that stands still every copy waits
  and arrives at once, in front of the heartbeats behind it. For every RAM-only command alike: a stop must not be given up
  sooner than a movement, and what `stops` (§2), the fence and the motion epoch forbid stays forbidden however late a copy
  comes. What the student sees is an arm that holds for up to a second and then begins where it stands, since a JUMP's base is
  the cycle that applies it. A flash command is sent twice, as before, and given up after twice its deadline.
  **A deadline is judged as of the moment the last read began**: what had come by then has been read. The program may stand
  still at any moment, and then all its deadlines are over at once while the answers lie in the port (seen on GitHub's Windows,
  2026-12-27). The soft board injects the datasheet maxima (main spec B10).
  **Revision 9 (main spec §8.12):** a command written before a STOP, TORQUE_OFF or MODE HOLD is never re-sent after
  it — it is fenced and ends `busy` at its deadline unless its ACK arrives first (review AL-R7) —, and a TRAJ of an
  older motion epoch is never written or re-sent (`superseded`, the client's answer, no code).
- ERROR is reserved for protocol-level faults (`session`, `bad_length`, `unknown_type`, `not_in_variant`,
  `update_only_session`); it never replaces an ACK for a well-formed command.

### 3.5 Provisioning passthrough (`prod` and `bench`; never used by the arm link; servo swaps on assembled kits only)
**Scope (owner R1, 2026-11-28).** A NEW follower is provisioned through the HAT's own servo USB-C socket **before SW1 is
glued**: SW1 in the "USB → bus" position makes the HAT's second CH343 a plain bus adapter, and
`tools/feetech_provision.py --arm v1` runs unchanged on it (no firmware path, no authority key); then the firmware is
flashed through the ESP32 socket and SW1 is switched to the ESP32 position and glued (kit runbook
`native/bench/KIT-ASSEMBLY.md`, main spec B11). The passthrough below exists only for a **later servo swap on an
assembled kit** (SW1 glued), so it stays, with every fix of the review rounds.

| id | name | dir | fields |
|---|---|---|---|
| 0x10 | PROV_CHALLENGE | H→B | `cmd_id u32` |
| 0x50 | PROV_CHALLENGE_ACK | B→H | `cmd_id u32`, `nonce u8[32]`, `mac u8[6]`, `counter u32`, `expires_in_ms u16` |
| 0x11 | PROV_UNLOCK | H→B | `cmd_id u32`, `sig u8[64]` = raw r‖s (big-endian, 32 + 32 B) of an ECDSA-P256-SHA256 signature over `nonce ‖ mac ‖ counter(LE) ‖ "EDUBOTICS-PROVISION-V1"` (fixed 68 B) |
| 0x12 | PASSTHROUGH | H→B | `cmd_id u32`, `timeout_ms u16` (1..500, FX-D1), `expected_replies u8` (0..1), `pkt_len u8`, `pkt u8[pkt_len ≤ 250]` = one Feetech packet |
| 0x52 | PASSTHROUGH_REPLY | B→H | `cmd_id u32`, `n_replies u8`, `reserved u8`, `total_len u16`, `bytes u8[total_len ≤ 600]` |
| 0x13 | PASSTHROUGH_END | H→B | `cmd_id u32` → ACK, then reboot |

The UNLOCK signature is made on the owner's machine by `tools/feetech_provision.py --transport board
--authority-key <path on the owner's encrypted medium>` through the host `openssl dgst -sha256 -sign` and converted to
raw r‖s by the same stdlib DER parser `sign_release.sh` uses (`sig_der_to_raw.py`); the firmware verifies raw r‖s with
PSA (`psa_verify_message`, the only ECDSA API left in ESP-IDF v6's mbedTLS 4, main spec §12 P42) and therefore carries
no DER parser. The private key never leaves that medium and no CI run provisions (owner Q-B3, main spec D-B19).

Rules:
- **States (FX-C2).** PROV_CHALLENGE/UNLOCK are accepted in **LIMP and PROVISION_FAULT** (the state every arm that
  needs provisioning boots into), only while every **answering** servo reads `Torque_Enable 0` (the board reads
  register 40 of every id that answered the last probe; a torqued PROVISION_FAULT arm first gets TORQUE_OFF; else
  `not_limp`). A **missing** servo does not block the unlock (the tool then refuses with its own message, because it
  requires all six); a **duplicate id** makes replies collide, the probe reports `read_failed` for that id, the unlock
  is allowed, the tool's PING of that id fails and it refuses — the remedy is `assign-id` on a plain adapter (the board
  never writes register 5). So the gate, and the flash rule its counter needs, go by the servos that are **known** to hold;
  one that has not said is in STATE's `torque_mask` and not here, and the bus side asks every servo before it opens (`read`
  when one says nothing). Every other state has its own word, for the person at the set-up reads it: under power
  `not_limp`, `BUS_SILENT` `read`, `BOOT_PROBING` `not_probed`, `UPDATE` `bad_mode`.
- **Nonce (FX-D2).** The 32-byte nonce comes from `esp_fill_random` called between `bootloader_random_enable()` and
  `bootloader_random_disable()` (the SAR-ADC entropy source; without it the RNG of a radio-free `prod` image is
  pseudo-random only — Espressif, ESP32 RNG), mixed with `counter`, an NVS value incremented and committed before the
  challenge is answered (so a nonce never repeats across reboots). One UNLOCK attempt per CHALLENGE: the attempt,
  right or wrong, spends it; a challenge older than `PROV_CHALLENGE_TTL_MS` = 60 000 is spent too (`challenge_expired`).
  A wrong signature → `bad_signature` and a 2 s lock-out.
- **What passes (FX-C17).** PASSTHROUGH only while unlocked; the board parses `pkt`: instructions PING, READ, WRITE
  only (SYNC_WRITE, SYNC_READ and the broadcast id refused); a WRITE only when its whole span lies in the register
  allowlist **{7, 8, 9–12, 16–17, 18, 28–29, 30, 31–32, 33, 36, 40, 55}** — exactly the registers
  `tools/feetech_provision.provision` writes (`Return_Delay`, `Response_Status_Level`, the two position limits,
  `Max_Torque_Limit`, `Phase`, `Protection_Current`, `Angular_Resolution`, `Homing_Offset`, `Operating_Mode`,
  `Overload_Torque`, `Torque_Enable`, `Lock`) — and register 40 only with the value 0. So `Baud_Rate` (6), the ID (5) and
  every goal register (41–47, which may energise a limp servo, F3) are refused `passthrough_forbidden` with `detail` =
  the first refused register. READ is allowed anywhere. The un-awaited Lock/Response_Status_Level repair (the tool's
  `await_status=False`) is `expected_replies 0`.
- **Timing (FX-D1, FX-B5).** `timeout_ms` covers an EEPROM commit (the tool's own 200 ms budget for `Lock = 0`
  writes, `feetech_provision.py::main`); the simulator delays EEPROM-write replies while `Lock = 0` (§9.2). The 100 Hz
  loop is stopped while unlocked and the bus monitor is suspended (§5.2). 10 min without a frame → reboot;
  PASSTHROUGH_END → reboot. A reboot after a swap re-runs the boot probe.
These rules admit exactly the ordered sequence of `tools/feetech_provision.provision` (PING, READ, the un-awaited
Lock/Response_Status_Level repair, `Torque_Enable 0`, Lock, Phase, Angular_Resolution, Homing_Offset, limits, safety
EEPROM, re-lock, read-backs), proven against the real tool's write log on the soft board (main spec B10). A
replacement follower servo gets its id 1–6 on a plain adapter (`feetech_provision.py assign-id`) before it is mounted.

### 3.6 Update (DFU)
| id | name | dir | fields |
|---|---|---|---|
| 0x20 | DFU_BEGIN | H→B | `cmd_id u32`, `size u32`, `sha256 u8[32]`, `build_number u32` |
| 0x21 | DFU_DATA | H→B | `cmd_id u32`, `offset u32` (a multiple of 512), `len u16`, `data u8[len]` — `len` = 512 for every chunk but the last, which is shorter (FX-A1) |
| 0x22 | DFU_END | H→B | `cmd_id u32` |
| 0x23 | REBOOT | H→B | `cmd_id u32` |
| 0x24 | DFU_CONFIRM | H→B | `cmd_id u32`, `build_number u32` (must equal the running image's) — FX-C16 |

**The image's identity (FX-A5, FX-B2).** Every image carries `bp_image_desc_t` {`magic "EDBD"`, `build_number u32`,
`variant u8`, `board_kind u8`, `proto_min u8`, `proto_max u8`, `reserved u8[4]`} in `.rodata_custom_desc`, at the fixed
file offset 288 (image header 24 + segment header 8 + `esp_app_desc_t` 256), kept by the link flag `-u bp_image_desc`
(without it the linker drops the section — main spec §12 P42); `PROJECT_VER` is `"b<n>-<variant>"` for humans
(`esp_app_desc_t.version`, offset 48). `esp_app_desc_t` itself has no build-number field. The first DATA chunk
(offset 0, 512 B) therefore contains both descriptions and is checked before anything is written.

Rules:
- **States (FX-C2, tightened).** BEGIN only with **every servo off, as the servos themselves say it in that moment** (as built,
  2026-12-24: the torque mask is the board's belief, and servos can be switched on behind its back) — in LIMP, and in
  PROVISION_FAULT, BUS_SILENT and MIXED_TORQUE once every servo is off (after TORQUE_OFF). A servo that has answered since the
  board's start and says nothing now is unknown, not off: `dfu_state`, its bit in the `detail`. A refusal changes neither
  state nor mask. A board that has met no servo since its start takes the update — so a roll-forward that fixes a false fingerprint refusal can
  always be installed (D-B10); never with a torqued servo (idle HOLD included: the host torques off first, which spec
  C's "arm laid down" consent already does), never in PASSTHROUGH, MOVING, STOPPING, TELEOP or SETPOINT (`dfu_state`).
  So in UPDATE every servo is off, the guards have nothing to guard, and the BOOT key and the idle torque-off are
  rightly idle there.
- **Checks at BEGIN and on chunk 0:** `size` ≤ slot size; the custom description's `magic`, `board_kind` = 1 and
  `build_number` = BEGIN's; `variant` = the running image's unless the session's `host_kind` is 3 (bench), else
  `wrong_variant` (`host_kind` is self-declared, so this check stops accidents; the real barrier for a bench image is
  its bench-key signature, §8); `build_number` > the running image's and ≥ `max_valid_build[variant]` (the
  never-downgrade counter is per variant, FX-B2; B10: its own number is let in while an older image runs, a board that was
  repaired over USB), else `downgrade`; a `build_number` that has ended three trials on this board **by itself** →
  `dfu_rejected` (FX-C13 as B10 corrected it, see Confirmation; a newer build is accepted). BEGIN probes the arm: the new
  image is compared with that moment.
- **Transfer (FX-A1).** `esp_ota_begin(slot, OTA_WITH_SEQUENTIAL_WRITES, …)` erases sector by sector as data arrives
  (nothing large up front; FX-A3). DATA must arrive at `offset = bytes_written`, else ACK `dfu_offset` with `detail`
  = expected offset / 512 (exact; a u16 addresses 32 MiB ≥ the 1.875 MiB slot); the host resumes there (P39: the rev 3
  rule with 960-B chunks and a KB detail could not express the resume point at 281 of 299 drop points).
- **END:** sha256 of the written bytes = BEGIN's (`dfu_sha_mismatch`), then `esp_ota_end` verifies the ECDSA signature
  with the **key compiled into the running app** (`CONFIG_SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT`, owner R2;
  `dfu_signature`), then `esp_ota_set_boot_partition`; ACK ok. REBOOT → `esp_restart`.
- **Confirmation (FX-C16).** The new image boots PENDING_VERIFY and runs its self-test (kernel initialised, bus task ran
  100 cycles, frame codec self-check). It is marked valid (`esp_ota_mark_app_valid_cancel_rollback()`, then
  `max_valid_build[variant]` written) only on **DFU_CONFIRM**, which the host sends after it has checked the new
  HELLO_ACK's build number, received one STATE without a missed servo, and seen a probe result no worse than at BEGIN (ok
  stays ok; a fault before may stay a fault or heal); while it is worse the host asks again for 10 s, then restarts the
  board (`fw_arm_silent`). Without a confirm it stays pending, and the next reset rolls back (`ota_state` 2 in HELLO_ACK).
  **What a rollback says about the image (B10, 2026-12-24).** Only a trial that the image itself ended counts against it:
  a panic, a watchdog, the bus monitor, its self-test. A power cut, a reset key, a restart a host asked for (REBOOT lets
  the image go first) and an arm that answers worse count for nothing, however often. After three such trials of one build
  it is refused (`dfu_rejected`); a newer build begins at nothing. Before, one pulled 12 V plug in the minute of an update
  banned a sound release on that arm for good.
- **Exit (FX-C13).** UPDATE aborts (`esp_ota_abort`, back to the state before BEGIN, event `dfu_aborted`) after 30 s
  without a DFU frame or on a new HELLO.
- **Flash and the 100 Hz loop (FX-A3, FX-B5).** Flash writes stall both cores (classic ESP32: the cache is disabled).
  The kernel writes flash **only** in UPDATE, LIMP, idle HOLD and the mask-0 fault states above (DFU data; the NVS
  commits of DFU_CONFIRM — the new image boots limp, or adopts and latches, so it is idle — of the rolled-back record
  and of the challenge counter); never while MOVING, STOPPING, TELEOP or SETPOINT. The bus monitor is relaxed for the
  duration of every flash operation and in UPDATE (§5.2).

### 3.7 Diagnostics (`diag`, `bench`; in `prod` only the read-only state ring, everything else `not_in_variant`)
`DIAG_STATE_RING` is in **every** variant (FX-D4): it is a static RAM ring written by the bus task and only read over
the link — no write path, no allocation — so the B4 link-loss bench runs on the `prod` image it signs off, and an
engine that returns within 10 s can read what the board did meanwhile (a stop-key press, a link-loss stop). An event
older than the ring (the idle torque-off comes 300 s after the PC left) is known from its latch, never from the ring.
`DIAG_DAMP` is gone (the bench damping release was dropped with owner R5, §7.3).
| id | name | dir | fields |
|---|---|---|---|
| 0x30 | DIAG_BUS_TIMING | H→B | `cmd_id u32`, `shape u8` (1 SR(56,6) ids 1–6; 2 SR(56,15); 3 READ(62,9)+READ(40,1) one servo; 4 shape 1 + SW(41, 1 B per servo, the value read back first); 5 shape 2 + shape 4), `reserved u8`, `cycles u16`, `period_us u32` |
| 0x53 | DIAG_RESULT | B→H | `cmd_id u32`, `shape u8`, `reserved u8`, `n u16`, `hist u16[32]` (cycle µs in 250 µs bins covering 0–8 ms, the last open-ended — revision 9, as built: 50 µs bins ended at 1.6 ms; p50/p99/max carry the exact figures), `p50_us u32`, `p99_us u32`, `max_us u32`, `missed u32`, `corrupt u32`, `t_first_byte_median_us u16[6]` |
| 0x31 | DIAG_ECHO | H→B | `cmd_id u32`, `len u8`, `data u8[len ≤ 64]` |
| 0x54 | DIAG_ECHO_REPLY | B→H | same as DIAG_ECHO |
| 0x32 | (retired: DIAG_DAMP, never reused) | — | — |
| 0x33 | DIAG_STATE_RING | H→B (every variant) | `cmd_id u32`, `from_index u16`, `count u16` → answered by up to `count` frames 0x55 |
| 0x55 | DIAG_STATE_RING_ITEM | B→H | `cmd_id u32`, `index u16`, `board_us u64`, `kernel_state u8`, `mode u8`, `latch_mask u16`, `torque_mask u8`, `pos i16[6]`, `goal i16[6]` (the firmware keeps the last 1 000 such 37-byte snapshots = 10 s, 37 KB, in a static RAM ring written by the bus task — no allocation; read by B4 and by a returning engine to see what happened while the host was gone; lost on a board reset) |
| 0x56 | DIAG_CURRENTS | B→H (`bench` alone, unasked) | `board_us u64`, `cycle u32`, `current i16[6]`: one behind each cycle's STATE, with its time and its cycle. Register 69 of every servo with its sign (one step is 6.5 mA by the vendor), −32768 for a servo whose current was not read in this cycle: the read of all six lost it (a servo that is asked again is asked for the short 6 bytes, in every image), or nobody read it (no 12 V). In the tick that asks a faulty arm again, once a second, the currents are those of the cycle before, as the positions in its STATE are. The bench image reads 15 bytes a servo for it (56 to 70) where every other image reads 6; it is recorded so that a stop which also judges moving joints can be fitted from B6's load maps, and nothing acts on it |

### 3.8 IPC family (engine ⇄ arm link; never on the serial link)
Transport (FX-E1, main spec §8.2): **one pre-connected duplex pipe** that the station creates with
`multiprocessing.Pipe(duplex=True)` and hands to its two children (the arm link and the robot tier) by handle
inheritance; the station closes its own copies. No name, no listener, no authkey; the receiving side wraps the
inherited number in a `multiprocessing.connection` connection and uses `send_bytes`/`recv_bytes`. The arm link waits
at most `IPC_HELLO_WAIT_S` = 120 s for the first `I_HELLO` (the robot tier is started after the arm link and may need
its interpreter start and imports on a slow school PC; nothing else can reach the pipe, so waiting blocks nobody), and
a frame once begun must complete within 2.0 s; otherwise it exits 4 and the station restarts the pair. Body = `header ‖ payload ‖ crc32` (no COBS) with an **IPC header of
its own** (FX-A7): `fver u8` (1), `type u8`, `seq u16`, `len u32` (8 B). `IPC_MAX_PAYLOAD` = 1 048 576 (1 MiB ≈ 18 000
rail points of six joints — 120 × the largest producer, the 150-point activation glide); `BP_MAX_PAYLOAD` applies to the
serial link only. A `traj` whose encoded I_REQUEST would exceed it is refused **`traj_too_large`** by the client before
anything is sent (the running trajectory continues). Types 0x80–0xBF; `IPC_VERSION` must be equal on both sides.
Radians are `f64`, joint order `joint1..joint5, RL_joint`.

**Outbound flow (FX-E4).** In the arm link, ONE sender thread owns the pipe's send side, fed by a bounded in-process
queue of ≥ 5 s of traffic (`IPC_OUT_QUEUE_ITEMS` = 1 200 ≥ 5 s × (100 Hz follower + 100 Hz leader + 10 Hz health) +
events); the board reader, the leader reader and the relay never write to the pipe and never block on it. On overflow
the oldest I_FOLLOWER/I_LEADER/I_HEALTH items are dropped (never an I_EVENT, I_REPLY, I_LINK_STATE or
I_TELEOP_STATE), counted, and one I_EVENT `ipc_overflow` (arm-link event, not displayed) is queued per overflow
episode. (A raw `send_bytes` to a peer that stops reading blocks after ≈ 8 KB — 40 follower frames, 0.4 s; §12 P41.)
Ordering guarantees: I_EVENT `boot` precedes the first I_FOLLOWER of a new `boot_id`; replies keep request order.

| id | name | dir | fields |
|---|---|---|---|
| 0x80 | I_HELLO | E→A | `ipc_version u16`, `engine_pid u32` |
| 0x81 | I_HELLO_ACK | A→E | `ipc_version u16`, `armlink_version char[16]` |
| 0x82 | I_HEARTBEAT | E→A | `seq u32`, `sensor_age_ms u16` (diagnostic only; the engine sends nothing when its sensor age ≥ 250 ms, main spec §8.5; handed to the client's writer through a latest-wins slot, never written on the caller's thread, main spec §8.9) |
| 0x83 | I_REQUEST | E→A | `req u32`, `op u8` (energise, torque_off, traj, mode, stop, clear_latch, config, teleop_prepare, teleop_on, teleop_off, fw_info, fw_update_begin, fw_update_data, fw_update_end, fw_update_confirm, read_state_ring, shutdown), op-specific payload (traj: `stops u32`, `flags u8`, `purpose u8`, `n_names u8`, `n_names × name` (u8 length + ASCII ≤ 32), `n_points u16`, n_points × {`t_s f64`, `n_pos u8`, `pos f64[n_pos]` (revision 9, review CI-21: `n_pos` independent of `n_names` — the driver refuses a non-finite position at ANY index and `rail.accept` checks every one, so the IPC carries every position; the old bound `n_pos ≤ n_names` is dropped before B18 freezes the layout)} — today's rail message shape, main spec §8.6; `teleop_on`: `stops u32`, for both its MODEs; others as §3.2) |
| 0x84 | I_SETPOINT | E→A | `seq u32`, `q f64[6]`, `v_ff f64[6]` (rad/s; all 0 for a rest frame), `span_us u32` (0 = a rest frame) — revision 7: the slope of `setpoint(q, v_ff, span_s)` had no field; the arm link clamps, converts and falls back to a rest frame as main spec B13 says |
| 0x85 | I_REPLY | A→E | `req u32`, `code u16`, `detail u16`, op-specific payload (teleop_prepare: `follower_q f64[6]`, `leader_action_q f64[6]` (NaN × 6 when no leader), `follower_age_s f64`, `leader_age_s f64` (NaN when no leader), `leader_ok u8`, revision 10: `leader_speed f64[6]` (rad/s per joint over the PREPARE's 20 reads, main spec B14 C2; NaN × 6 when no leader); fw_info: the HELLO_ACK fields) |
| 0x86 | I_FOLLOWER | A→E | `board_us u64`, `arrival_mono_ns u64`, `boot_id u32` (from the session's HELLO_ACK, FX-A6), `cycle u32`, `kernel_state u8`, `mode u8`, `torque_mask u8`, `latch_mask u16`, `stops u32`, `flags u8`, `missed_mask u8` (always 0: a STATE with a missing servo is never forwarded as I_FOLLOWER, FX-E2), `last_cmd_id u32`, `queue_free u16`, `q f64[6]`, `dq f64[6]`, `load_frac f32[6]`, `goal_tick i16[6]`, `goal_q f64[6]`, `status u8[6]` |
| 0x87 | I_LEADER | A→E | `request_mono_ns u64`, `arrival_mono_ns u64`, `seq u32`, `ok_mask u8`, `leader_tick i16[6]`, `action_q f64[6]` (mapped, unclamped), `status u8[6]` |
| 0x88 | I_HEALTH | A→E | HEALTH fields + `arrival_mono_ns u64` + `partial_samples u16` (board STATEs not forwarded because `missed_mask ≠ 0`, since the previous I_HEALTH, FX-E2) + `ipc_dropped u16` (FX-E4) |
| 0x89 | I_EVENT | A→E | `board_us u64` (0 for arm-link events), `arrival_mono_ns u64`, `code u16`, `source u8` (1 board, 2 arm link), `joint_mask u8`, `cmd_id u32`, `data i32[4]` |
| 0x8A | I_LINK_STATE | A→E | `follower u8`, `leader u8` (0 absent, 1 connecting, 2 ok, 3 lost), `code u16` |
| 0x8B | I_TELEOP_STATE | A→E | `state u8` (0 OFF, 1 PREPARED, 2 ON, 3 LOST), `code u16` |
| 0x8C | I_CURRENTS | A→E | DIAG_CURRENTS passed on: `board_us u64`, `arrival_mono_ns u64`, `cycle u32`, `current i16[6]`; only from a bench image. Sent only while nothing else waits, so no I_FOLLOWER ever waits behind one in the arm link; the newest 100 are kept. It may therefore come behind a later I_FOLLOWER: join by `cycle`. In the pipe itself they do stand in the way: an app that reads fewer than about 300 messages a second gets its samples a quarter of a second old |

---

## 4. Codes and German sentences

### 4.1 Codes (u16; names are the stable contract)
| range | codes |
|---|---|
| 1–49 refusals (ACK result / I_REPLY code) | 1 `torque_off`, 2 `bus_fault`, 3 `bad_mode`, 4 `out_of_window`, 5 `time_order`, 6 `queue_full`, 7 `collision_latched`, 8 `latched`, 9 `edge`, 10 `read` (the seed read, before any write), 11 `wrongway`, 12 `read_after_energise` (the post-energise read; torque already dropped), 13 `provision_fault` (`detail` = the probe sub-code), 14 `not_probed`, 15 `not_limp`, 16 `not_unlocked`, 17 `bad_signature`, 18 `downgrade`, 19 `busy`, 20 `session`, 21 `config_loosen`, 22 `bad_length`, 23 `unknown_type`, 24 `dfu_state`, 25 `dfu_sha_mismatch`, 26 `dfu_signature`, 27 `dfu_offset`, 28 `passthrough_forbidden`, 29 `not_in_variant`, 30 `executing`, 31 `app_too_old`, 32 `firmware_too_old`, 33 `torque_off_failed` (also raised as an EVENT when an autonomous torque-off does not read back, §5.3), **34 `link_stale`**, **35 `stop_key_held`**, **36 `dfu_rejected`**, **37 `wrong_variant`**, **38 `update_only_session`**, **39 `challenge_expired`**, **40 `dfu_unconfirmed`**, **41 `dfu_image`**, **42 `dfu_flash`** (B10), **43 `stopped_since`** (B11: the arm has stopped or started since the reading this order went by, §2) |
| 50–99 arm-link refusals | 50 `non_finite`, 51 `teleop_not_synced`, 52 `leader_absent`, 53 `leader_fingerprint`, 54 `leader_torqued`, 55 `engine_silent`, 56 `port_busy`, 57 `no_board`, 58 `multiple_followers`, 59 `follower_on_leader_port`, 60 `leader_on_follower_bus`, 61 `board_bus_silent`, 62 `unconverted_follower`, 63 `bench_firmware`, 64 `ipc_version`, 65 `teleop_prepare_stale` (`teleop_on` with a PREPARE older than 10 s), 66 `unknown_joints`, 67 `empty_trajectory`, 68 `time_range`, 69 `armlink_gone` (client side: the arm-link process ended or its pipe broke, main spec §8.9), **70 `schema_mismatch`** (revision 9: also a RECEIVED ARM_SPEC with another hash), **71 `traj_too_large`**, **72 `leader_out_of_range`** (also teleop's LOST code, and then raised as an arm-link EVENT whose `joint_mask` names the joint, since `I_TELEOP_STATE` carries no detail: a whole leader reading more than 10° past the follower's window while PREPARED or ON, or in a PREPARE while PREPARED; B14, owner decision A), **73 `port_silent`**, **74 `arm_spec_missing`** (revision 9, owner D6, decision O5: three ARM_SPECs missing in a row at one connect), **75 `fw_silent`** (the new firmware did not answer; one EN pulse, and the old one runs), **76 `fw_arm_silent`** (under the new firmware not every servo answered; restarted, and the old one runs; both B10) |
| 100–199 events | 100 `boot`, 101 `traj_done`, 102 `stop_done`, 103 `link_lost`, 104 `teleop_lost`, 105 `setpoint_lost`, 106 `bus_fault_latched`, 107 `bus_ok`, 108 `servo_torque_lost`, 109 `servo_torque_unexpected`, 110 `collision`, 111 `runaway_torque_off`, 112 `tracking_stop`, 113 `status_bits`, 114 `health_warn`, 115 `probe_result`, 116 `fw_note`, 117 `setpoint_refused`, 118 `leader_lost`, 119 `leader_ok`, 120 *(retired: `idle_release`, never reused)*, **121 `stop_key`**, **122 `idle_torque_off`**, **123 `restart_hold`**, **124 `dfu_aborted`**, **125 `ipc_overflow`** (arm link), **126 `traj_aborted`** (arm link, revision 9: a rail message ended because one of its frames was refused or its fate is unknown; displayed) |
| 200–219 probe sub-codes (`fp_code`, `probe_code`) | 200 `ok`, 201 `missing`, 202 `model`, 203 `read_failed`, 204 `mode`, 205 `phase`, 206 `window`, 207 `band`, 208 `edge_at_boot`, 209 `max_torque`, 210 `protection_current`, 211 `overload_torque`, 212 `return_delay`, 213 `response_level`, 214 *(retired: `lock`, FX-C9)*, 215 `all_silent`, 216 `leader_ids_present`, 217 `extra_ids_present`, 218 `torque_limit_ram` (leader only: RAM `Torque_Limit` (48) ≠ 0) |

**Displayed or not (FX-G5).** `codes.py` carries a `displayed` flag per code (rendered from `bp_schema.py`). **Not
displayed** — no sentence, never shown, the lint exempts exactly these: `empty_trajectory` (the driver drops an empty
message silently), `traj_done`, `stop_done`, `probe_result`, `boot` (its consequences carry their own codes:
`restart_hold`, a fault probe code), `leader_ok`, `ipc_overflow`, and the probe sub-code `ok`. Every other code is
displayed and has a sentence (§4.3). **Revision 7 (seam SB5):** that includes EVENT `setpoint_refused` (117). After
revision 7 only a corrupt frame or a frame outside its mode reaches it (a near-limit value is clamped and a slope the
board would refuse goes out as a rest frame, main spec §8.3), so it is displayed; spec C shows it at most once per 5 s
during a run and the run goes on (C4-09). **Revision 9: `superseded` is not a code.** The board client answers a
TRAJ that a newer motion command overtook `superseded` (main spec §8.12); it has no number, no `displayed` flag and no
sentence, and a rail message that ends so reports nothing — `texts_de` never sees it.

### 4.2 Arm-link discovery (B13)
Per candidate port (VID:PID ∈ `ARMLINK_USB_IDS`), opened with DTR/RTS deasserted before `open()` (so the HAT's
auto-program circuit pulls neither EN nor IO0). **Revision 9 (owner D3, review AL-6): the two steps below run in the
opposite order** — step 2's 1 Mbaud PINGs first (≈ 0.25 s on a port that answers none); a port that answered a PING
is a Feetech bus and is never PROBEd or pulsed; only a port that answered no PING is PROBEd at 2 Mbaud (after a
FLUSH) and, if still silent, pulsed. A plain leader is found in ≈ 0.12 s instead of ≈ 2.9 s; the 1 Mbaud bytes on
the HAT's 2 Mbaud link decode only as garbage frames, counted in `rx_bad_frames` (modelled with a UART model;
unmeasured on the ESP32). Verdict order when no board is found: `unconverted_follower`, `port_busy`, `port_silent`,
`no_board`; of several leaders the first wins; a board whose ARM_SPEC never arrives: `arm_spec_missing`.
1. **at 2 000 000 baud**: write `0x00` + PROBE; PROBE_ACK within 150 ms → **follower board** (then HELLO). No answer →
   PROBE again, three attempts spread over ≥ 1.0 s (a board that just reset needs ROM + bootloader + the ≈ 200 ms
   probe). Still silent → **one EN pulse** (RTS asserted 100 ms with DTR deasserted, then released: the ESP32 resets
   and boots normally, which also leaves a ROM download mode a foreign program's DTR/RTS sequence may have entered —
   PLAUSIBLE, HIL item) and PROBE for another 1.5 s. A reset of a running board is harmless (it adopts and latches
   `restart_hold`, §5.1), and the pulse is sent only to a port that answered nothing.
2. else **at 1 000 000 baud**: Feetech PING 11..16 (20 ms each); all six answer with an accepted leader model →
   **leader adapter**; some answer → `leader_fingerprint` (partial); PING 1..6 answer → `unconverted_follower` (a
   follower on a plain adapter, or a HAT whose SW1 still stands in the set-up position; if a board was already found,
   `follower_on_leader_port` — **revision 7:** only when that board's own bus answers; a board whose probe is
   `all_silent` plus ids 1–6 on a plain CH343 port is the HAT with SW1 still in the set-up position, whose servo socket
   (U1) then reaches the bus — verdict `unconverted_follower`, whose sentence names the switch; and never when that board's
   own six answer and no leader id among them: a second arm on a plain adapter, `multiple_followers`). (A 2 Mbaud PROBE never reads as `FF FF` at 1 Mbaud and a 1 Mbaud PING yields no `0x00`
   at 2 Mbaud, REVIEW-B2 p03: the two probes cannot alias.)
3. else **`port_silent`** (FX-E6): a CH343 port that answers neither — most often the cable in the HAT's second
   (servo) USB-C socket while SW1 is glued to the ESP32 side; its sentence names the other socket.
Verdicts: no board → `no_board`; board found but its HELLO_ACK `probe_code` = `all_silent` → `board_bus_silent`;
`leader_ids_present` in the board's probe → `leader_on_follower_bus`; two boards → `multiple_followers`; open fails
with access denied → `port_busy`; HELLO_ACK `variant` ≠ prod without `--bench` → `bench_firmware`; HELLO_ACK
`schema_hash` ≠ the arm link's rendering → `schema_mismatch`.
**No leader is not an error (owner R6):** with a board and no leader adapter the link state is follower `ok`, leader
`absent` (`leader_absent`); the arm link re-runs step 2 on candidate ports it does not own every 2.0 s while no leader
is found (event `leader_ok` when one appears, `leader_lost` when it goes).

### 4.3 German sentences (`texts_de.py`)
**Ported byte-equal** (lockstep test renders both for the same inputs): `edge` = `edge_refusal_message(o,
self_healing=False)`; `edge_at_boot` = `edge_refusal_message(o, self_healing=True)` — true in the native product
because the board re-probes every 1.0 s and the engine energises again by itself when the probe heals (main spec
§8.3 "Boot energise", FX-E7; if spec C ever drops that rule, this becomes `self_healing=False`); `wrongway` =
`wrong_way_abort_message`; `read_after_energise` = `post_energise_read_failure_message`; `read` = the seed-read
refusal in `_seed_goal_from_present_locked`; `missing`, `model`, `band` = the `probe_bus` strings; `bus_fault_latched`
= the `_read_tick` latch string; `bus_ok` = „Servobus wieder erreichbar — Bewegungen sind wieder möglich.“;
`torque_off` = „[WARNUNG] Trajektorie verworfen: Drehmoment ist aus (Hand-Führung aktiv?).“; `bus_fault` =
„[WARNUNG] Trajektorie verworfen: Servobus antwortet nicht (siehe Fehlermeldung oben).“; `non_finite` = the driver's
NaN refusal; `unknown_joints` = „[WARNUNG] Trajektorie ohne bekannte Gelenknamen ignoriert (erhalten: {names}).“
(`_trajectory_cb`); `empty_trajectory` has no sentence (it is not displayed, like every code of §4.1's not-displayed
list, which the lint test exempts exactly); `status_bits` = „[WARNUNG] Servo {sid} meldet: {describe_error_bits(e)} (Status {e:#04x}).“;
`torque_off_failed` = the driver's „FEHLGESCHLAGEN … 12-V-Netzteil … ausschalten“ string; `fw_note` (firmware) =
`firmware_fingerprint_notes`; the two `BOOT_PHYSICAL_REMEDY_DE` entries (keys `remedy_edge`, `remedy_wrongway`).

**Reworded** (the driver's sentence names a bench tool, an env var or a Python exception text): `mode`, `phase`,
`window`, `fw_note` (angular resolution) → keep the first clause byte-equal, replace the tail with „Bitte EduBotics
kontaktieren: der Arm muss neu provisioniert werden.“ and drop `({e})`. `read_failed` is a **cabling** verdict, not a
provisioning one (FX-E7): only the exception text goes — „[FEHLER] Servo {sid}: EEPROM-Kontrolle fehlgeschlagen —
Verkabelung prüfen und erneut versuchen.“ (the driver's `probe_bus` string without `({e})`). `band` is ported
byte-equal (its „die Umgebung startet dann von selbst weiter" holds for the same reason as `edge_at_boot`).

**New** (drafts; the coder may polish, the lint test binds):
- `board_bus_silent`: „[FEHLER] Die Steuerplatine des Arms antwortet, aber kein Servo meldet sich. Ist das 12-V-Netzteil des Follower-Arms eingesteckt und eingeschaltet? Steht der kleine Schiebeschalter auf der Platine in der richtigen Stellung?“
- `max_torque`/`protection_current`/`overload_torque`/`return_delay`/`response_level`: „[FEHLER] Servo {sid}: Sicherheitswert im EEPROM (Register {reg}) ist {read} statt {expected} — dieser Arm ist nicht korrekt provisioniert. Bitte EduBotics kontaktieren.“ (`lock` is no longer checked: register 55 is RAM, power-on value 1, FX-C9)
- `link_lost`: „[FEHLER] Die Verbindung zum Roboterarm war länger als eine Sekunde unterbrochen. Der Arm hat angehalten und hält seine Stellung.“
- `teleop_lost`: „[WARNUNG] Die Teleoperation wurde unterbrochen. Der Arm hält seine Stellung. Zum Weitermachen die Teleoperation neu starten.“
- `setpoint_lost`: „[WARNUNG] Die Steuerung hat länger als eine Sekunde keine Befehle geschickt. Der Arm hält seine Stellung.“
- `servo_torque_lost`: „[FEHLER] Servo(s) {ids} haben ihr Drehmoment verloren (Stromversorgung kurz unterbrochen?). Der Arm hält an. Bitte das 12-V-Netzteil des Follower-Arms prüfen und den Arm neu aktivieren.“
- `collision`: „[STOPP] Kollision erkannt (Gelenk {joints}). Der Arm hat angehalten und hält seine Stellung; hat er etwas im Greifer, sinkt er dabei ein paar Zentimeter. Er bewegt sich erst wieder, wenn der Roboter neu aktiviert wird. Bis {COLLISION_PAYLOAD_G} g hebt er überall; mit mehr kann es sein, dass er anhält oder weit ausgestreckt nachgibt.“
- `runaway_torque_off`: „[FEHLER] Gelenk {joint} wurde weit über seinen Bewegungsbereich hinaus gedreht — von dort aus würde es in die falsche Richtung losfahren. Sein Drehmoment wurde sofort abgeschaltet, dieses Gelenk ist jetzt weich. Bitte das Gelenk von Hand zurück in seinen normalen Bereich drehen und den Arm neu aktivieren.“ (the guard now fires on a joint far outside its window, §7.1)
- `restart_hold`: „[WARNUNG] Die Steuerplatine des Arms ist neu gestartet, oder ein anderes Programm hat den Arm eingeschaltet.
  Der Arm hält seine Stellung. Drücke auf der Startseite auf „Roboter aktivieren“, dann geht es weiter.“
- `stop_key`: „[STOPP] Die Stopptaste (BOOT) auf der Steuerplatine wurde gedrückt. Der Arm hat angehalten und hält seine Stellung. Zum Weitermachen den Roboter neu aktivieren.“
- `stop_key_held`: „Die Stopptaste (BOOT) auf der Steuerplatine ist noch gedrückt. Bitte die Taste loslassen. Wenn sie nicht gedrückt ist: das USB-Kabel des Arms einmal aus- und wieder einstecken.“
- `idle_torque_off`: „[WARNUNG] Der Arm war fünf Minuten lang ohne Verbindung zur App und wurde deshalb stromlos geschaltet. Er kann dabei in sich zusammengesunken sein. Zum Weitermachen den Roboter neu aktivieren.“
- `link_stale`: „Die Steuerung meldet sich gerade nicht beim Roboterarm. Bitte einen Moment warten und es erneut versuchen.“
- `torque_off_failed` (board, autonomous torque-off): the driver's „FEHLGESCHLAGEN … 12-V-Netzteil … ausschalten“ string, as above.
- `dfu_rejected`: „Diese Firmware-Version ist auf diesem Arm dreimal von selbst abgestürzt und wird nicht erneut aufgespielt. Der Arm arbeitet mit der bisherigen Firmware weiter. Bitte die EduBotics-App aktualisieren, sie bringt eine neuere Firmware mit. Gibt es noch keine neuere App, bitte EduBotics kontaktieren.“
- `dfu_aborted`: „Die Firmware-Aktualisierung wurde abgebrochen. Der Arm arbeitet mit der bisherigen Firmware weiter. Bitte die Aktualisierung erneut starten.“
- `wrong_variant` / `update_only_session` / `challenge_expired` / `schema_mismatch`: „Der Roboterarm hat eine Anfrage abgelehnt, die nicht zu seiner Firmware passt. Bitte EduBotics kontaktieren.“ (support codes; the code name goes to the log)
- `traj_too_large`: „[WARNUNG] Trajektorie verworfen: sie hat zu viele Punkte für die Übertragung.“ (revision 9: the code's text)
- `arm_spec_missing` (revision 9): „Die Verbindung zur Steuerplatine des Roboterarms ist gestört: Eine wichtige Meldung der Platine ist mehrmals nicht angekommen. Bitte das USB-Kabel prüfen, den Arm neu einstecken und es noch einmal versuchen.“
- `traj_aborted` (revision 9): „[WARNUNG] Die Bewegung wurde abgebrochen, weil ein Teil von ihr nicht beim Roboterarm angekommen ist. Der Arm hält seine Stellung.“
- `leader_out_of_range`: „Der Leader-Arm steht außerhalb des Bereichs, den der Follower-Arm erreichen kann (Gelenk {joint}). Bitte den Leader-Arm in eine normale Stellung bringen und die Teleoperation erneut starten.“ (FX-E10)
- `port_silent`: „Ein USB-Kabel am Roboterarm steckt in einer Buchse, die nicht antwortet. Bitte das 12-V-Netzteil des Follower-Arms prüfen und an seiner Steuerplatine die andere USB-C-Buchse verwenden.“
- `tracking_stop`: „[STOPP] Gelenk {joint} kommt seiner Zielstellung nicht nach (blockiert oder überlastet). Der Arm hat angehalten und hält seine Stellung.“
- `health_warn` (temperature): „[WARNUNG] Servo {sid} ist heiß ({temp} °C). Bitte den Arm ablegen und abkühlen lassen.“; (current): „[WARNUNG] Servo {sid} zieht seit über zehn Sekunden viel Strom ({amps} A). Bitte den Arm entlasten.“; (voltage): „[WARNUNG] Die Versorgungsspannung ist niedrig ({volts} V). Bitte das 12-V-Netzteil des Follower-Arms prüfen.“
- `teleop_not_synced`: „Follower- und Leader-Arm stehen noch nicht gleich (Abweichung über 17°). Bitte den Leader-Arm ruhig halten und die Teleoperation erneut starten.“
- `leader_absent`: „Der Leader-Arm wurde nicht gefunden. Bitte sein USB-Kabel und sein eigenes 6-V-Netzteil (runder Stecker) prüfen.“
- `leader_torqued`: „Ein Servo des Leader-Arms ist bestromt, obwohl der Leader-Arm immer weich sein muss. Bitte sein eigenes 6-V-Netzteil (runder Stecker) kurz ausstecken und wieder einstecken.“
- `leader_fingerprint`: „Der Leader-Arm ist nicht korrekt eingerichtet (Servo {sid}). Bitte EduBotics kontaktieren.“
  (shown for every WRONG value of a leader except `torque_limit_ram`; a leader with `max_torque` — not provisioned limp —
  needs re-provisioning, hence the contact. A servo that does not answer, `missing` or `read_failed`, has the next one)
- `leader_silent` (2026-12-24; a sentence, no code of its own: the reply stays `leader_fingerprint` with `missing` or
  `read_failed`, after §6.5's second chance): „Servo {sid} des Leader-Arms antwortet nicht. Bitte prüfen, ob Kabel und Stecker dieses Servos fest sitzen, und es dann erneut versuchen.“
  When none of the six answers, it is no servo's cable: `leader_lost`'s sentence.
- `torque_limit_ram`: „Der Leader-Arm ist nicht weich geschaltet (Servo {sid}: Drehmomentgrenze im Arbeitsspeicher {read} statt 0). Bitte sein eigenes 6-V-Netzteil (runder Stecker) kurz ausstecken und wieder einstecken.“
- `port_busy`: „Der Roboterarm wird gerade von einem anderen Programm oder einem anderen Windows-Konto verwendet. Bitte dieses Programm schließen.“
- `no_board`: „Es wurde kein EduBotics-Roboterarm gefunden. Bitte das USB-Kabel des Follower-Arms prüfen.“
- `multiple_followers`: „Es sind zwei Follower-Arme angeschlossen. Bitte nur einen anschließen.“
- `follower_on_leader_port` / `leader_on_follower_bus` / `leader_ids_present`: „Leader- und Follower-Arm sind vertauscht angeschlossen. Bitte zuerst den Follower-Arm festhalten und das 12-V-Netzteil des Follower-Arms ausschalten: Es kann die Motoren des Leader-Arms zerstören. Danach die Motorkabel richtig stecken: den Follower-Arm an die Steuerplatine, den Leader-Arm an seinen USB-Adapter. Erst dann das Netzteil wieder einschalten.“ (a board that restarted under a held arm adopts its torque, also with a leader on its bus)
- `unconverted_follower`: „Dieser Arm hängt an einem einfachen USB-Adapter, oder der kleine Schiebeschalter auf der Steuerplatine steht noch in der Stellung zum Einrichten. Für die App braucht der Follower-Arm die EduBotics-Steuerplatine mit dem Schalter in der Betriebsstellung.“
- `bench_firmware`: „Auf dem Roboterarm läuft eine Werkstatt-Firmware. Bitte EduBotics kontaktieren.“
- `app_too_old`: „Die Firmware des Roboterarms ist neuer als diese App. Bitte die App aktualisieren.“
- `firmware_too_old`: „Die Firmware des Roboterarms muss aktualisiert werden.“
- `engine_silent`: „Die Teleoperation wurde angehalten, weil die App nicht mehr reagiert hat.“
- `downgrade`: „Diese Firmware ist älter als die auf dem Arm. Ältere Firmware wird nicht aufgespielt.“
- `time_range`: „[WARNUNG] Trajektorie verworfen: sie ist länger als 71 Minuten.“
- `armlink_gone`: „Die Verbindung zur Armsteuerung ist unterbrochen. Der Arm hält seine Stellung.“
Every other displayed code (§4.1's `displayed` flag) gets a sentence in the same style; the lint test fails on a
missing one and on a sentence for a non-displayed code (FX-G5).

**The O4 leader's own supply (owner, 2026-12-12; `LEADER-DESIGN-O4.md` §8.1, §10.1; main file §17; built 2026-12-25).** The
leader has its own 6 V supply on a round plug, and 12 V destroys its servos. A sentence that sends somebody to it names that
supply by its voltage (`texts_de.LEADER_SUPPLY_DE`): beside a follower on the plain adapter a 12 V supply with the same plug
lies on the table, so „sein Netzteil" alone would not tell them apart. For the same reason every other sentence of ours says
„12-V-Netzteil des Follower-Arms“, `port_silent` above all: a leader whose supply is off is a silent port too. The ported ones
keep the driver's words. If the samples (LEADER-SAMPLES) lead to 7 or 7.4 V, that constant and the page's line change. The new
leader `fp_code` `voltage` (§6.5) gets its own sentence, like `torque_limit_ram`: „Am Leader-Arm liegt die falsche Spannung an.
Bitte nur sein eigenes 6-V-Netzteil (runder Stecker) anschließen.“ — so `leader_fingerprint`'s generic sentence is then shown
for every wrong value except `torque_limit_ram` and `voltage`. That code is not built yet.

---

## 5. Kernel

### 5.1 States (`kernel_state`)
`BOOT_PROBING` → {`BUS_SILENT`, `PROVISION_FAULT`, `LIMP`, `HOLD` (adopted), `MIXED_TORQUE`}; `LIMP`, `HOLD`,
`MOVING`, `STOPPING`, `TELEOP`, `SETPOINT`, `PASSTHROUGH`, `UPDATE`. Latches (orthogonal, `latch_mask u16`): bit0
`COLLISION`, bit1 `LINK_LOST`, bit2 `TELEOP_LOST`, bit3 `SETPOINT_LOST`, bit4 `TRACKING_STOP`, bit5 `BUS_FAULT`,
bit6 `SERVO_TORQUE_LOST`, bit7 `RUNAWAY`, **bit8 `RESTART_HOLD`** (FX-C3b), **bit9 `STOP_KEY`** (R4), **bit10
`IDLE_TORQUE_OFF`** (R5); bits 11–15 reserved. One function sets a latch (`kernel.c::latch`), and it counts it (§2 `stops`). `BUS_FAULT` clears itself on the first full read (driver semantics);
`RUNAWAY`, `SERVO_TORQUE_LOST` and `IDLE_TORQUE_OFF` clear on the next successful ENERGISE (or by CLEAR_LATCH); the
others only by CLEAR_LATCH, and CLEAR_LATCH of `STOP_KEY` is refused `stop_key_held` while the key still reads pressed.

Boot (read-only): ping 1..16 (12 ms each; every ping is one bus transaction, so the probe never looks like a stalled
bus to the monitor, §5.2); for 1..6 read model, `Operating_Mode`, `Phase`, `Min/Max_Position_Limit`,
`Present_Position`, firmware 0/1, `Angular_Resolution`, `Max_Torque_Limit`, `Protection_Current`, `Overload_Torque`,
`Return_Delay`, `Response_Status_Level`, `Torque_Enable`, and **`Goal_Position` (42) of every servo that reads
`Torque_Enable 1`** (FX-C3a). No write of any kind. All `Torque_Enable 1` → belief on, `HOLD` (adopted; the servos keep
their goals; the kernel's held goal of joint j = `clamp(reg42_j, lo_j, hi_j)` — the servo itself clamps its goal into
its window, and a seed written just before the reset may lie outside it, because the seed is exempt from the window).
MODE, FROM_CURRENT and the continuous guards (§7) of an adopted joint start only once that goal is known. **A boot that
adopts any torqued servo sets `RESTART_HOLD`** (FX-C3b): the next TRAJ or MODE TELEOP/SETPOINT is refused `latched`
until the host's CLEAR_LATCH — so a chunk still in flight from before a TWDT, monitor, port-open or brown-out reset can
never move the arm by itself; the engine clears it only inside the student's activation. All 0 → `LIMP`. Mixed →
`MIXED_TORQUE` (motion refused; ENERGISE and TORQUE_OFF allowed). Fingerprint failure → `PROVISION_FAULT` with the
adopted mask (TORQUE_OFF, PROV_* and — with mask 0 — DFU allowed, §3.5–§3.6). Nothing answers → `BUS_SILENT`. Re-probe
every 1.0 s while not OK (the driver retried every 5 s; faster costs nothing, reads only); a fault that heals (a joint
pushed out of its band and moved back, a servo whose cable is plugged back) moves the kernel to `LIMP`. Ids 11–16
answering → `probe_code leader_ids_present` (refusal of ENERGISE unless O8 build); id 7 or other extras →
`extra_ids_present` (refusal).

**The board's own look (2026-12-27, B11; `D-20261225-the-board-looks-itself`).** What a start reads is true for that start. Two
things can change behind it, and the board looks again by itself:
- *Which servos they are.* A limp arm whose bus was silent for 1 s (the `BUS_FAULT` latch), whose servos lost their power, or of
  which the board learns that somebody else has had it (a servo believed off that reads on), is probed in the next cycle in which
  it is limp and then once a second until all is well, exactly as at a start: `BUS_SILENT` or `PROVISION_FAULT` meanwhile, 0.13 s
  for each look, beside a limp arm only. Never for an arm that holds or moves, and a successful ENERGISE owes no look any more. A
  servo that is found on is adopted as at a start: `HOLD` or `MIXED_TORQUE`, `RESTART_HOLD`. **The board never switches it off**:
  nobody may be holding the arm.
- *Where the joints are.* The first ENERGISE of an arm that was found limp or that lost its power by itself (a start, a probe, the
  idle torque-off, a dropped torque-on, a brown-out) holds its own seed read against the start's band
  (`BOOT_POSITION_TOLERANCE_TICKS` beyond each window): outside → `band` (207, `detail` = the joints), nothing written. **Never
  after a host's TORQUE_OFF**: the student had the arm in the hand (owner, `D-20261224-no-look-after-hand-guiding`).

**Command acceptance** (every cell of the state × command walk, REVIEW-B2 P1.3):
Before every cell of this table: `stopped_since` for another `stops` than the board's own (§2).

| State | ENERGISE | TORQUE_OFF | TRAJ | MODE T/S | MODE HOLD | STOP | CLEAR_LATCH | CONFIG | DFU_BEGIN | PROV_* |
|---|---|---|---|---|---|---|---|---|---|---|
| BOOT_PROBING | `not_probed` | ok | `not_probed` | `not_probed` | `not_probed` | `not_probed` | ok | ok | `dfu_state` | `not_probed` |
| BUS_SILENT | `not_probed` | ok | `bus_fault` | `bus_fault` | `bad_mode` | `bad_mode` | ok | ok | ok | `read` |
| PROVISION_FAULT | `provision_fault` (detail = probe sub-code) | ok | `provision_fault` | `provision_fault` | `bad_mode` | `bad_mode` | ok | ok | ok (mask 0) | ok |
| MIXED_TORQUE | ok | ok | `torque_off` | `torque_off` | `bad_mode` | `bad_mode` | ok | ok | ok (mask 0) | `not_limp` |
| LIMP | ok | ok | `torque_off` | `torque_off` | `torque_off` | `torque_off` | ok | ok | ok | ok |
| HOLD | ok (re-seed) | ok | ok¹ | ok¹ | no-op | ok | ok | ok | `dfu_state` (torque off first) | `not_limp` |
| MOVING | ok (stops: queue cleared, re-seed) | ok | ok¹ (replace/splice/append) | `bad_mode` | HOLD_COMMANDED | ok | ok | ok | `dfu_state` | `not_limp` |
| STOPPING | ok (as MOVING) | ok | ok¹ | `bad_mode` | HOLD_COMMANDED | ok | ok | ok | `dfu_state` | `not_limp` |
| TELEOP / SETPOINT | `bad_mode` | ok | `bad_mode` | `bad_mode` (other mode); the same mode: ok, a no-op³ | HOLD_COMMANDED | → HOLD | ok | ok | `dfu_state` | `not_limp` |
| PASSTHROUGH | `bad_mode` | ok² | `bad_mode` | `bad_mode` | `bad_mode` | `bad_mode` | ok | ok | `dfu_state` | ok (per §3.5) |
| UPDATE | `bad_mode` | ok² | `bad_mode` | `bad_mode` | `bad_mode` | `bad_mode` | ok | ok | `dfu_state` | `bad_mode` |
¹ with every joint torqued, no latch set and a fresh heartbeat of this session (§2): a limp joint → `torque_off`;
`BUS_FAULT` → `bus_fault`; `COLLISION` → `collision_latched`; any other latch → `latched`; no or stale heartbeat →
`link_stale`. ² in PASSTHROUGH and UPDATE every servo is already off; TORQUE_OFF is written anyway (the loop runs the
one write and its read-back). ENERGISE under a `BUS_FAULT` latch is allowed (the seed read decides, as in the
driver). ENERGISE and TORQUE_OFF are allowed under every latch, `STOP_KEY` included.
³ 2026-12-24, relied upon by the arm link's start of a teleoperation (main spec B14): nothing is entered anew, the frame it
holds stays, and the stream clock goes on. The newest SETPOINT is looked at again after every command, so this ACK says that
every SETPOINT written before the MODE has arrived and is carried out in that cycle.

### 5.2 The cycle (bus task, core 1, every 10 ms)
1. `SYNC_READ(56, 6, ids 1..6)` (the bench image 15 bytes, for DIAG_CURRENTS, §3.7); per reply decode pos/vel/load + status byte; per-reply deadline = expected bytes ×
   10 µs + 500 µs; a missing reply ends the transaction (driver tail-break); one immediate per-id READ retry for missing
   ids within the same cycle (spec B's own rule; LeRobot #4207 retries the whole sync-read instead, FX-G2); stamp
   `board_us` at completion. Any id still missing sets its bit in `missed_mask` (the arm link never forwards such a
   STATE as a follower sample, main spec §8.4).
2. Health round-robin: servo `(cycle mod 6) + 1`: `READ(62, 9)` and `READ(40, 1)`.
3. BOOT key (R4): read IO0; 3 consecutive low readings = pressed, 3 high = released (§5.5).
4. Read-fail latch, brown-out check, watchdogs (§5.5), guards (§7), executor goal or — in TELEOP/SETPOINT — the
   target generator's goal for this cycle (§5.4; it runs here, after the sync read, ≈ cycle start + 1.5 ms).
5. If any torqued joint needs a goal this cycle: `SYNC_WRITE(41, 7 B)` = `Acceleration` (the per-mode table below),
   goal (per-cycle command clamp, §5.4), `Goal_Time 0`, `Goal_Speed 2840`; only for joints in the torque mask (P6).
   In idle HOLD and LIMP nothing is written. Every `Torque_Enable` write of this cycle (§5.3) is read back in the same
   cycle (`SYNC_READ(40, 1)` of the written ids, FX-C7).

   **Per-mode register table (revision 6, MD3/MD5).** `Goal_Speed` 2840 and `Goal_Time` 0 in every mode, as today.
   `Acceleration`:

   | mode | now (until X1 and X8 are in) | after X1 (owner sign-off; D-B8 amended) |
   |---|---|---|
   | TELEOP, SETPOINT (and TELEOP_ONBOARD, §5.6) | 50 | **254** if X1 finds a `vc`-like planner (lag ≈ v/2A + loop) **and** X8 passes; otherwise 50 (under a `none`-like planner the register shapes nothing); revision 10 (owner OD-E6): and only once main spec B14's C1 (the handover bound follows this cell) and the chunk-join fix (F2 in the shared `chunked_publish`) are in |
   | MOVING, STOPPING (programs) | 50 | 50 until X7 (appendix proofs §2.1); 254 only as one of X7's ask-first options, and (revision 10, OD-E6) only after the chunk-join fix (F2 in the shared `chunked_publish`, both products; spec C's C6-01b sends one message per move in the app) and with MOVING generated at 100 fps or with velocities (reviewer E's m5: 30 fps points interpolated linearly make a velocity step every 33 ms at 254) |
   | HOLD_COMMANDED out of a mode (BOOT key, heartbeat watchdog, MODE HOLD; §5.5) | the value of the mode it stopped | the same rule (research §1.6: the last goal with the mode's register) |
   | ENERGISE's seed (§5.3 step 4) | 50 (with `Goal_Speed` 200) | unchanged |

   The table is compiled in (no wire switch changes it, D-B10); changing a cell is a Rule §2 change (ask-first). Why X1 decides:
   under the `vc` model `Acceleration` 50 costs ≈ 40 ms of lag (a stream of goals trails by ≈ v/(2A): 65 ms at 1 rad/s
   with 50, 13 ms with 254); under the `none` model it does nothing (research §2.3, §2.4). LeRobot runs its SO
   followers at 254 (`lerobot/motors/feetech/feetech.py::configure_motors`).
6. Publish the STATE snapshot (as built: a lock-free ring, `core/xcore.h`; a double buffer would tear); HEALTH every 10th cycle; append the state-ring snapshot (§3.7).
**Bus monitor (FX-B5).** The bus task increments `bus_progress` once per cycle and once per completed bus transaction
(revision 9, review FW-3: ONE counter on the HAL, incremented in `core/busio.c` for every transaction of every caller —
the boot probe and its 1 s re-probe, diagnostics, the kernel, the health round — and once per tick; a re-probe of a
silent bus therefore never leaves it unmoved for more than one tick);
any task that writes flash increments `flash_epoch` before and after the operation (odd = in progress). The link task
samples both every 50 ms and restarts the chip (`esp_restart` → read-only boot, adopt, `RESTART_HOLD`) only when,
outside PASSTHROUGH and UPDATE, `bus_progress` has not moved for ≥ 200 ms **and** `flash_epoch` was even and unchanged
over that span. A flash operation stalls both cores (the monitor too) for up to one 4 KB sector erase (≤ 400 ms by
datasheet); afterwards the monitor sees a moved epoch and does not fire. Model, main spec §12 P40: a silent-bus boot
probe, an NVS commit in idle HOLD and a 64-sector DFU cause no reset; a hung bus task resets 200 ms after its last
progress. TWDT 1 s on the bus task and, since 2026-12-23, on the link task (owner, D-20261223-link-task-watchdog) (> the longest single flash operation: neither NVS nor sequential OTA erases a 64 KB
block). A cycle overrun (> 10 ms) skips to the next slot and counts `cycle_overruns`.

### 5.3 Torque choke point (ENERGISE), one cycle, synchronous
Port of `FeetechArmNode._torque_cb(True)` + `set_torque(True)` (the driver does **not** refuse a torque-on because the
bus-fault latch is up; it lets the seed read decide, and the latch only widens the edge gate): (1) queue cleared;
(2) `SYNC_READ(56, 2)`; any missing → `read` (nothing written); (3) transition = not every joint believed on, **or**
`BUS_FAULT` was latched at the start of this cycle → `edge_parked(present, 40)` non-empty → `edge` (nothing written);
an arm nobody has looked at since it was limp → the band of the start's look, `band` (§5.1, nothing written);
(4) seed: `SYNC_WRITE(41, 7 B)` with `Acceleration 50`, goal =
`clamp(present, 0, 4095)` (exempt from the command clamp), `Goal_Time 0`, `Goal_Speed 200`; (5) effective goals =
`clamp(seed, window_lo, window_hi)`; (6) `SYNC_WRITE(40, 1)` = 1 for all six; (7) up to 2 × `SYNC_READ(56, 2)`;
`wrong_way(effective, present, 2048)` non-empty or any missing → `SYNC_WRITE(40, 0)` to all six from the prebuilt
payload (nothing between the verdict and the write), belief off, `wrongway` / `read_after_energise`; (8) belief on,
`HOLD`. A redundant ENERGISE over a held arm re-seeds `Goal = Present` exactly like today's redundant
`set_torque(True)` (the server asserts torque on every jog). The seed of step (4) is the **one** goal write a limp
servo ever receives (PLAN §2.4's "never a goal to a limp servo" has exactly this exception, FX-C11). Step (6) is read
back in the same cycle (FX-C7): a servo that reads 0 after the enable is treated at once like a brown-out (belief off
for it, `SERVO_TORQUE_LOST`, HOLD for the rest; §5.5), never re-written. TORQUE_OFF: queue cleared, `SYNC_WRITE(40, 0)`
for the mask from the prebuilt payload, read back in the same cycle; a servo that still reads 1 gets the write once
more and a second read, and so does one whose read-back got lost (the write may be what got lost); still 1 → ACK
`torque_off_failed` (`detail` = the mask still on), belief follows the reading. A servo that did not say twice keeps its bit in
STATE's `torque_mask` until it is read as off.
The same read-back and repeat apply to every autonomous torque-off (post-energise abort, runaway §7.1, idle torque-off
§5.5), which raise EVENT `torque_off_failed` instead (in the idle torque-off for an unanswered read-back too, §5.5).
TORQUE_OFF is never refused.

### 5.4 Executor and stop generator
- Queue: ring of 512 waypoints `(t_us int64 absolute board time, tick i16[6])`.
- JUMP: replace the queue; `base = start_at` (0 → the applying cycle's `board_us`); before `base + t_0` the goal is
  `p_0`. FROM_CURRENT: drop queued points at or after `start_at`, insert the virtual point `(start_at, current_goal)`.
  APPEND (FX-C10): `start_at_us` must be 0; each point's absolute time is `base + t_us` with the queue's existing base,
  and must exceed the last queued point (else `time_order`); an APPEND to an empty or finished queue is `time_order`
  too. The arm link drops every not-yet-sent APPEND frame of the previous rail message the moment a new `traj`
  arrives (the new message's JUMP replaces the queue anyway).
- Goal at board time τ between `(t_a, p_a)` and `(t_b, p_b)`: `p_a + div_round_half_away((p_b − p_a)·(τ − t_a),
  t_b − t_a)` (int64); after the last point: `p_last` (hold), event `traj_done` once.
- Per-cycle command clamp (G8): written goal = `clamp(goal, m, 4095 − m)`, `m = 128` (ceiling 130); the seed and
  HOLD_MEASURED of a joint resting inside the band are exempt (a guard must not create motion), exactly as today.
- PATH_DECEL (FX-C4): on STOP(0), a link-loss stop or a BOOT-key press in MOVING/STOPPING (§5.5),
  `v_j = (g_k − g_{k−1})·10⁶ / dt_us` ticks/s (integer goals, so the resolution is one tick per cycle = 100 ticks/s);
  **`T_stop_us = max(dt_us, ceil(max_j |v_j| · 10⁶ / A_STOP))`, capped at 2 000 000**, with `A_STOP = 5000 ticks/s²`
  (the `Acceleration 50` profile — revision 7: it is MOVING's register value × 100, so if X7 ever moves MOVING to 254,
  `A_STOP` is re-derived with it and the `stop` vectors re-generated; until then 5000); **`max_j |v_j| = 0` (a dwell, a hold segment, the first cycle) → HOLD at once at the
  current goal, event `stop_done`** — never a division. Otherwise rate `r` (Q16, 65536 = 1) falls by
  `ceil(65536·dt_us/T_stop_us)` (1 … 65536) per cycle to 0; τ advances by `(dt·(r_old + r_new)) >> 17`; at r = 0 →
  HOLD at the current goal, event `stop_done`. If the path ends first, it ends there. All integers (no float on the bus
  task). Measured over every integer speed 0…2840 ticks/s (main spec §12 P38): no division by zero, the distance after
  the stop never exceeds `v²/(2·A_STOP)` + one cycle, and at the cap (28 ticks per cycle) T_stop = 0.56 s, 795 ticks.
  **Stop bound (P4):** link loss detected at the last HEARTBEAT + 1.0 s (± 1 cycle); HOLD reached ≤ T_stop + 1 cycle
  later; at the 2840 ticks/s cap T_stop ≤ 0.568 s and the remaining path ≤ 807 ticks (the driver's own figure).
- HOLD_COMMANDED: queue cleared, goal kept. HOLD_MEASURED: goal := last measured position plus the hang the stop's weight model
  gives there (§7.4 „The hold"; the bare reading until a B6 record names the model) (per joint, torqued only;
  revision 9, review FW-6: a joint whose servo is missing this cycle keeps its commanded goal, because its last
  reading may be up to a second old),
  queue cleared.
- TELEOP/SETPOINT: the goal is the **target generator's** goal for the newest accepted SETPOINT (below; per-cycle
  clamp); nothing is buffered beyond that one frame — a SETPOINT row carries its successor's slope, not the successor;
  a far setpoint is executed as is, shaped only by `Goal_Speed`/`Acceleration` (owner Q10, **kept** on 2026-12-02 while
  `BP_TRACKER` is off; with the tracker switched on after X1 it is executed through the tracker's limits, MD6).
  A setpoint that fails a rule of „Setpoint acceptance" below is dropped, event `setpoint_refused` (rate-limited 1/s),
  the previous frame stays. **MODE entry** (HOLD → TELEOP/SETPOINT) keeps the held goal: until
  the first SETPOINT of the mode arrives the cycle writes exactly that goal, so entering a mode moves nothing; it also
  starts TELEOP's stream clock at the applying cycle. With `BP_TRACKER` on, entry initialises the tracker from the held
  goal (`p` = goal, `v = a = 0`): entering moves nothing in either build. **MODE HOLD** from TELEOP/SETPOINT = HOLD_COMMANDED: the goal of
  the last cycle is kept with the torque unchanged, no latch, nothing new written (idle HOLD writes nothing, §5.2).
  So leaving and re-entering SETPOINT needs no CLEAR_LATCH and causes no goal change of its own; the first setpoint
  after a re-entry is executed as any setpoint is.

**Setpoint acceptance (revision 6, MD2; research §1.3, `sim/setpoint_validate.py`).** `W_j` = joint j's EEPROM window
∩ the per-cycle clamp band [128, 3967] (`lo_j`, `hi_j`). On arrival, before a frame replaces the current one, the board
refuses it on the first rule that fails — exactly like today's window refusal: dropped, counted, event
`setpoint_refused`, the previous frame stays.

| rule | condition (per joint j) |
|---|---|
| R0 | `q_j ∈ W_j` (today's check) |
| R1 | `|v_ff_j| ≤ V_j`, the joint's speed limit (the per-joint table below; ≤ `Goal_Speed` 2840) |
| R2 | `span_us = 0` or `5 000 ≤ span_us ≤ 100 000` (30 fps: 33 333) |
| R3 | SETPOINT mode: `span_us = 0 ⇒ v_ff = 0` (a rest frame carries no velocity); TELEOP mode: `span_us = 0` |
| R4 | `q_j·10⁶ + v_ff_j·S ∈ [lo_j·10⁶, hi_j·10⁶]`, exact in integers, `S` = the longest the generator extrapolates the frame: `span_us + G` (a SETPOINT row) or `H_TELE` (TELEOP) |

Proof (research §2.8): 200 000 fuzzed frames, both modes, edge values included, and 2 000 closed-loop sequences of 60
frames (half of them the most aggressive legal frame toward an edge, frames late or missing): no accepted frame's
target ever leaves `W_j` (exact over every age), no written goal leaves `W_j`, the goal never steps more than
⌈V_j·h⌉ + 1 ticks per cycle. Unvalidated, a `v_ff` at the i16 maximum drives the target to the band edge (tick 3967 on
joint 1, whose window ends at 3072); R1 refuses it. The 48 representative vectors (frame, mode, verdict, rule) of
`sim/out/setpoint_validate.json` seed the `setpoint_validate` family (§6.3: extended to the claw). (The research ran
the five arm joints, `sim/setpoint_validate.py` `N = 5`; B08's fuzz repeats it over six, the claw included.)

**Target generator (revision 6, MD1; research §1.2 — the spec text IS `sim/pipelines2.py::run`).**
- *Stamping.* The link task stamps every frame with `arrival_us` (the board's monotonic µs clock) the moment its CRC
  checks; the frame is validated (above) and then becomes *the newest frame* — a frame never replaces one that arrived
  later. The generator runs once per cycle after the sync read (§5.2 step 4) and computes `age = max(0, now_us −
  arrival_us)` of the newest frame, in µs, `int64_t`. **Revision 7:** a SETPOINT is taken only while the mode is TELEOP
  or SETPOINT (otherwise dropped, `setpoint_refused` rule 5), and MODE entry discards the newest frame and the
  rest-frame latch, so a frame of an earlier episode is never resumed (main spec B08 `FrameOutsideMode`,
  `ReentryDiscardsFrame`).
- *SETPOINT, a row* (`span_us > 0`): `goal = div_round_half_away(q·10⁶ + v_ff · min(age, span_us), 10⁶)` in `int64_t`
  (revision 7: the exact rule; the research's float simulation rounds half to even, the reference and the vectors use
  this integer function) — forward interpolation to the next row, frozen there if the next frame is late
  (`BP_TRACKER` off, research E0).
- *SETPOINT, a rest frame* (`span_us = 0`, `v_ff = 0`: the cloud tick had no next row): `goal = q`.
- *TELEOP* (`span_us = 0`): `goal = q` (spec B as written: TELEOP stays direct while `BP_TRACKER` is off).
- *Clamp.* The goal is clamped into `W_j`; the per-cycle command clamp (m = 128) stays.
- Constants (compiled, `arm_spec.py`): `G` = 10 000 µs (the grace), `H_TELE` = 30 000 µs.

**Tracker (revision 6, MD6; behind the compiled switch `BP_TRACKER`, TELEOP and SETPOINT together; research §1.4,
`sim/tracker2.py::TrackerI2`, C port `sim/c/bp_track2.c`).** Built and verified now; **off** in every shipped build
until X1 decides by the rule of MD6 (`none`-like → on; `vc`-like → on if E0 fails X4, else only with X12 ≤ 1 tick of
leader noise and a clean X11 refit). Switching it on is a Rule §2 change (it overturns Q10 for TELEOP and SETPOINT) and
needs the owner's sign-off after X1 and X4.
- *Target selection* (the generator's second half): SETPOINT row — while `age < span_us + G` (strictly, as
  `sim/pipelines2.py::run`): target `q + v_ff·age/10⁶`, `v_t = v_ff`, law TRACK; afterwards BRAKE (the stream is stale; the grace is load-bearing:
  without it the tracker brakes 92 times per run at normal timing and its lag rises 56 → 86 ms). Rest frame — target
  `q`, `v_t = 0`, TRACK, until the joint passes `q` while moving (the error changes sign while |v| > ¼ tick/cycle);
  from then on BRAKE, latched until the next frame — it never returns to `q`. TELEOP — while `age ≤ H_TELE`: target
  `q + v_ff·age/10⁶`, `v_t = v_ff`, TRACK; afterwards BRAKE (a 15 ms limit brakes on 2.8 % of cycles under
  Windows-like relay timing). Link loss → BRAKE.
- *Law* (per joint; `p`, `v`, `a` in Q8 ticks per cycle^k; integers only; `div_rha`, `isqrt32`):
  ```
  p      = clamp(p + v, lo_j, hi_j)        if clamped against v: v = a = 0        (anti-windup)
  goal   = round_half_away(p / 256)                                             (written this cycle)
  TRACK: e = p_t − p ;  w = min( isqrt(Ac² + 2|e|·A) − Ac , |e| / n_lin )
         v_des = clamp(v_t + sign(e)·w, −V, V)
         v_des = clamp(v_des, −edge(p − lo_j), edge(hi_j − p))                  (band-edge constraint)
  BRAKE: v_des = 0, limits A_s, J_s                                             (target = own position, every cycle)
  a_des  = clamp(round((v_des − v) / n_v), −A, A) ;  a = clamp(a_des, a − J, a + J) ;  v = clamp(v + a, −V, V)
  Ac = A²/(2J) + A·n_v     edge(d) = isqrt(Ae² + 2d·A) − Ae,  Ae = A²/J + A·n_v  (a full acceleration reversal)
  ```
  T_V = 20 ms, T_LIN = 80 ms (`n_v` = 2, `n_lin` = 8). **Revision 7 — the integer target:** `pt_q =
  div_round_half_away(q·256·10⁶ + v_ff·256·age, 10⁶)` and `vt_q = div_round_half_away(v_ff·256, 100)` (Q8 ticks per
  10 ms cycle), both `int64_t` before the clamp of the target into `W_j`·256 — the research's float `round` is replaced
  by these in the reference that writes the `tracker` vectors. The band is `W_j`. **BRAKE** re-reads the tracker's own position
  every cycle as its target with `v_t = 0` at the stop limits: the joint decelerates to rest and stays there; it never
  goes back to an earlier target (a target frozen once swung back by up to 241 mrad, critic B1/m1). A new valid frame
  returns the joint to TRACK. The edge constraint uses `Ae`, not `Ac`: with `Ac` the closed-loop fuzz found a goal
  second difference of 7 ticks/cycle² (107 rad/s²) when a far frame arrived while the tracker accelerated toward the
  edge; with `Ae` none above 4.
- *Limits per joint* (MD8; the p99.9 of the teleoperated leader over three SO-100 datasets × 1.25, exact Q8 integers,
  V capped at `Goal_Speed` 2840; re-derived from the first V1 recordings, X3; a tighten-only CONFIG for teachers —
  revision 7: key 4 `TRACKER_SCALE_PCT` p ∈ [20, 100] scales each joint's `Vq` and `Aq` to `max(1, ⌊x·p/100⌋)` with
  `Ac`/`Ae` recomputed, taking effect at the next MODE entry (when `v = a = 0`, so a lower `V` never clips a running
  velocity); `Jq`, the stop limits `A_s`/`J_s` and R1's compiled `V_j` are never scaled; a smaller table only lowers
  every radicand, so `isqrt32_ok` holds; in a build without the tracker the key is stored and has no effect, and
  HELLO_ACK `features` bit 0 tells the host so):

  | joint | V rad/s | A rad/s² | J rad/s³ |
  |---|---|---|---|
  | 1 (base) | 2.60 | 12.9 | 527 |
  | 2 (shoulder) | 3.47 | 36.4 | 1 216 |
  | 3 (elbow) | 2.57 | 20.3 | 677 |
  | 4 (wrist) | 1.70 | 24.2 | 1 073 |
  | 5 (roll) | 1.58 | 28.5 | 1 576 |
  | claw | 4.36 | 23.0 | 920 |
  | stop (all) | — | 39.0 (`A_s`) | 3 068 (`J_s`) |

  `arm_spec.py`'s renderer asserts `isqrt32_ok` (every radicand below 2³¹ for these limits and bands; true while
  Aq ≤ ~768 — the per-joint maximum is 608, the stop limit 650).
- *What it is and is not* (critic m4): a bound, not a general smoother — in ordinary motion it raises the peak
  acceleration (perfect policy: 29.8 / 26.3 rad/s² against E0's 23.7 / 25.4); its gains are at chunk joins
  (E0 23.8 / 35.0 → 14.9 / 13.2 rad/s²), far starts (38.0 / 66.1 → 24.4 / 36.5 rad/s²) and the impact speed after an
  unexpected travel (joint 1 after 0.1 rad: 2.79 rad/s at Acc 254 without it, 1.61 with it).
- *Vectors and mutants.* The `tracker` family (§6.3) from `sim/tracker2.py`; the C port equals the Python reference
  bit for bit (research: 360 000 joint-cycles over four limit sets and five adversarial streams). Each mutant of §6.4
  M-T1 … M-T5 must fail ≥ 1 vector.

### 5.5 Watchdogs, latches, brown-out
- Link (heartbeat) watchdog: `last_hb` = board time of the last HEARTBEAT (§2: nothing else feeds it; initialised at
  boot, not changed by a HELLO, so a re-HELLO mid-motion cannot extend a motion past its last heartbeat). Motion is only
  ever started with a heartbeat of the current session less than `T_LINK` old (`link_stale` otherwise, §2, FX-C5).
  `now − last_hb ≥ T_LINK` (1 000 000 µs; CONFIG may lower to ≥ 200 000) → in MOVING/STOPPING: PATH_DECEL, latch
  `LINK_LOST`; in TELEOP: HOLD_COMMANDED, mode HOLD, latch `TELEOP_LOST`; in SETPOINT: HOLD_COMMANDED, mode HOLD, latch
  `SETPOINT_LOST`; each with its event, `data[0]` = 1 (cause: heartbeat). Idle HOLD/LIMP: no action (nothing moves).
- Stream watchdog, **TELEOP only**: `now − max(last_setpoint, mode_entry) ≥ T_STREAM` (1 000 000 µs; CONFIG ≥ 200 000)
  → HOLD_COMMANDED, mode HOLD, latch `TELEOP_LOST`, event `data[0]` = 2 (cause: relay stream). The relay must stream;
  heartbeats alone never keep TELEOP alive.
- **SETPOINT has no stream watchdog** (M18): an action gap of any length while heartbeats arrive keeps SETPOINT and its
  last goal (Cloud-Inferenz legitimately publishes nothing for up to `stall_end_s` 15 s and the arm holds its last
  commanded pose, as today's V1 driver holds its last trajectory point). A dead engine or arm link stops the
  heartbeats and trips the link watchdog 1.0 s after the last one, whatever setpoints still arrive (reference model:
  main spec §12 P34).
- Re-entering TELEOP or SETPOINT after one of these latches requires CLEAR_LATCH then MODE (CLEAR_LATCH never moves;
  for TELEOP the engine adds the student's action and the sync glide).
- Read-fail (G11, port): any servo missing after the retry → `fail_since` (first miss); `now − fail_since ≥ 1 000 000
  µs` → latch `BUS_FAULT`, queue cleared, writes silenced, event `bus_fault_latched`; cleared only by a full read whose
  STATE was published, event `bus_ok`.
- **A silent servo in a motion (2026-12-27, B11; `D-20261225-a-silent-servo-ends-the-motion`).** A servo that does not answer hears
  nothing either, and jumps to whatever goal stands when it answers again. So in MOVING, STOPPING, TELEOP and SETPOINT no goal goes
  further than `SILENT_GOAL_TICKS` (100 ticks, 8.8°) from the last goal a silent servo has heard (the one that stood when it
  last answered). A goal that would is not written, and `BUS_FAULT` trips there and then: the latch, event (`data[0]` = ms of
  silence), sentence and way back of the 1 s, and no `traj_done`. By distance and not by time, for 0.3 s are 5° of a slow motion and
  71° of a fast one; from the goal and not from the reading, for a sound joint trails its goal by up to 326 ticks. It ends a motion of
  0.3 rad/s after about 0.5 s, of 1.2 after 0.11 s, of 2.83 (a program's fastest) after 0.05 s; what is left to jump is 100 ticks and
  one cycle of the path. Single lost replies end nothing. The number is proposed (`native/bench/unmeasured.json`): X8 counts how
  often a real cable is silent for 40 to 300 ms in a motion.
- Brown-out: the round-robin `READ(40)` (or the same-cycle read-back of an enable, §5.3) of a joint believed on reads 0
  → belief off for it, latch `SERVO_TORQUE_LOST`, HOLD_COMMANDED for the rest, event (no automatic re-energise).
  Believed off but reads 1 → event `servo_torque_unexpected`; STATE's `torque_mask` says so from that cycle on, and a limp arm is
  probed and adopted (§5.1).
- **BOOT key = stop and hold (owner R4, FX-F2).** IO0 is read every cycle (§5.2 step 3; configured as an input with the
  pull-up at boot — it is a strapping pin, so holding it at power-on still enters the ROM download mode, which the arm
  link's discovery leaves with one EN pulse, §4.2). A debounced press (3 consecutive low readings, ≈ 30 ms): in
  MOVING/STOPPING → PATH_DECEL (§5.4) then HOLD; in TELEOP/SETPOINT → HOLD_COMMANDED, mode HOLD (no `TELEOP_LOST` or
  `SETPOINT_LOST` on top); in every other state the latch only (nothing moves); ignored in PASSTHROUGH and UPDATE
  (every servo is off there; the level still shows in STATE `flags` bit 5). Latch `STOP_KEY`, event `stop_key` (once
  per press). While `STOP_KEY` is set, TRAJ and MODE TELEOP/SETPOINT are refused `latched`; ENERGISE and TORQUE_OFF stay
  allowed. CLEAR_LATCH of `STOP_KEY` is refused `stop_key_held` while the key reads pressed (a stuck key, or a foreign
  program holding DTR alone asserted — the HAT's auto-program circuit then pulls IO0 low: the result is a hold and a
  latch, never motion; the arm link itself opens the port with DTR/RTS deasserted). No CONFIG, variant or wire command
  disables it (D-B10). IO0 on the HAT is wired to the BOOT key (S1), the auto-program transistor VT2 and two 10 kΩ
  pull-ups only — CONFIRMED by the Waveshare schematic (revision 7, main spec §12 P49); the HIL item still proves it on
  the board. The RESET key (S2, EN) sits beside it: a press reboots the board, which adopts and latches `RESTART_HOLD`.
- **Idle torque-off (owner R5, FX-F1; replaces the bench-only damping release; revision 9: reworded by owner D1 on
  2026-12-08, with decision Q1's retry and review FW-R5's read-back rule).** `last_any_hb` = board time of the last
  HEARTBEAT of any session (boot time at boot — the first tick, where the boot probe starts; a HELLO does not change it);
  `energised` = board time of the last successful ENERGISE (boot time at boot). When `now − max(last_any_hb, energised)
  ≥ T_IDLE_TORQUE_OFF` (300 000 000 µs, a compiled constant, every variant) while any servo is believed torqued **or last
  read `Torque_Enable 1`** (a servo energised behind the board's back, `servo_torque_unexpected`, counts too) and the
  kernel is not in PASSTHROUGH or UPDATE (where every servo is already off): queue cleared, `SYNC_WRITE(40, 0)` to all
  six from the prebuilt payload, read back and repeated once (§5.3), belief off, state `LIMP` (or `PROVISION_FAULT`/
  `MIXED_TORQUE` → their mask-0 form), latch `IDLE_TORQUE_OFF`, event `idle_torque_off` (`data[0]` = the torque mask
  before), and `torque_off_failed` naming every servo whose torque-off is not confirmed. There is **no once-per-silence
  flag**: the rule holds whenever a servo is believed torqued past that point, so an ENERGISE without heartbeats after a
  torque-off is torqued off again 300 s after that ENERGISE, and a servo energised behind the board's back is switched
  off again (with its own `idle_torque_off`: a new fact). **A servo that still reads 1** after the write and its
  repeat (`idle_failed`, the name kept) is asked again once per `T_IDLE_RETRY_US` (1 000 000 µs, `arm_spec.py`) for as
  long as that reference stands — only that servo: the write, its read-back, its one repeat; no new latch or
  `idle_torque_off`; `torque_off_failed` again only when the set of refusing servos changes and is not empty (≈ 0.56 ms
  of bus time once a second; a per-cycle retry would double the bus load and send 200 events a second). A HEARTBEAT
  or a successful ENERGISE moves the reference and ends the retries; the next silence tries that servo again. **A
  register-40 read-back that went unanswered is unknown, not off** (FW-R5): the servo stays in `idle_failed` and in the
  read mask until a read shows 0 (the retry's next read-back, or the health round's), so a flaky connection to a
  refusing servo never makes the health round fire the whole torque-off again. The arm falls limp where it is — the
  board cannot plan a glide; the owner accepted that a limp V1 may fall back toward the tower (R5), and RG-H1's long
  hold records how it falls (appendix proofs §2). A running app never triggers it (its heartbeats flow); a board that
  reboots with no host adopts a held arm, and **the count goes on across the reboot** (owner 2026-12-23,
  D-20261223-idle-count-survives-restarts; until then it began again): when that reference moves, the bus task
  keeps its MOMENT, the raw count of the RTC timer, with a check in two words of RTC memory; the next start takes the
  time since from the timer (95 % of it: an RC oscillator's, measured at the start) and puts both references that long
  before itself. So the restart itself counts, and the arm falls 300 s to about 316 s after the last heartbeat, never
  sooner. The timer begins at zero with the power (an EN pulse is a power-on), so nothing of before counts then; a count
  before the kept moment or a word whose check does not fit means the 300 s begin at the boot (`core/watchdog.c`
  `bp_idle_keep`/`bp_idle_since`, `test_native_kernel_idle_restart.py`). The event is usually emitted with no host
  listening: the latch is how a returning engine learns it (the 10 s state ring holds it only if the engine returns
  within 10 s). It clears on the next successful ENERGISE. Fenced by `test_native_kernel_fences.py`
  (`IdleFromTheLaterOfHeartbeatAndEnergise`, `IdleRetryOncePerSecond`) and the scenarios of main spec B08
  acceptance 13. Unproven until B9: whether a real STS servo ever leaves `Torque_Enable` 0 unapplied while it answers
  reads (the case the retry exists for; the board has no switch for the servo rail).
- **Stops per source (revision 6, MD7; research §1.6, §2.6).** Deliberate stops keep HOLD_COMMANDED — the last
  goal, with the mode's `Acceleration` (§5.2): the BOOT key, the heartbeat watchdog (1.0 s; by then the stale-stream
  rule below has already stopped the arm) and MODE HOLD (the PC asks: on-screen stop, run end). It is the shortest
  stop in both planner models (from 2 rad/s: 106 / 60 mrad at Acc 254, 315 / 60 at Acc 50; the tracker brake 175 /
  129). A **stale stream** — TELEOP older than `H_TELE` (30 ms), a SETPOINT row older than `span_us` + `G` (10 ms),
  link loss — is not a stop command: with `BP_TRACKER` off the generator simply freezes the goal (a row at its end, a
  TELEOP frame at its `q`; no swing-back); with it on the tracker BRAKEs in place (§5.4: no return; the rest point
  lies ≈ v²/(2·A_s) past the last command, 12 / 49 / 109 / 196 mrad from 1 / 2 / 3 / 4 rad/s). Neither replaces a
  watchdog: the TELEOP stream watchdog (1.0 s, below) and the heartbeat watchdog latch exactly as before. Collision
  relax and the tracking stop stay HOLD_MEASURED — they fire at near-zero speed, where it is safe; HOLD_MEASURED at
  speed overshoots and swings back by ≈ v²/2A and is never used there. If X1 finds `none` and the owner wants a softer
  deliberate stop, the tracker brake is the alternative for MODE HOLD (43 vs 64 rad/s² from 4 rad/s at 2.3× the
  distance): an owner choice after X1, not a default.
- **Every latch ends TELEOP and SETPOINT (FX-C6, generalised).** A latch that is set while the mode is TELEOP or
  SETPOINT — `COLLISION`, `TRACKING_STOP`, `RUNAWAY`, `SERVO_TORQUE_LOST`, `STOP_KEY`, `BUS_FAULT`, as well as the
  watchdogs' own `TELEOP_LOST`/`SETPOINT_LOST` — sets mode HOLD in the same cycle with the hold that latch defines
  (relax-in-place, HOLD_MEASURED or HOLD_COMMANDED), adds no second latch, and refuses later setpoints `latched`, so the
  relay's next setpoint can never overwrite the stop; the arm link reports `teleop_state` LOST with that latch's code.

### 5.6 On-board teleop (conditional on O8; B17)
`BP_FEATURE_ONBOARD_TELEOP`: the probe expects ids 11–16; the cycle reads `SYNC_READ(56, 2, 11..16)` after the follower
read; MODE 3 requires |follower − mapped leader| within main spec B14's handover bound (C1, revision 10: 0.30 rad
while TELEOP_ONBOARD's `Acceleration` is 50 or the tracker is on, 0.10 rad at 254 without it; in ticks, rounded down so
the board is never looser than the PC's check, FX-G1: 195 — 0.30 rad = 195.57 ticks — and 65 — 0.10 rad = 65.19
ticks; generated from the same rule) on all six; the goal = the mapped leader
ticks (generated per-joint table `offset, sign, ratio_q16`, claw by a 16-point piecewise-linear table); the STATE
extension carries `leader_pos` and `action_tick` with the same `board_us`; the write mask is computed from the
follower torque mask and can never include 11–16 (structural, B17 test).
**Generator and tracker in MODE 3 (revision 6; research §1.10, critic M8 b).** There is no relay and no stale stream:
the target is at most one cycle old. With `BP_TRACKER` off the goal is the mapped leader tick (as above). With it on:
target = the mapped leader tick, `v_t` = EMA 0.5 of the on-board differences of `action_tick` (no extrapolation, age
≈ 0), and BRAKE when the leader read fails (`leader_ok_mask` bit clear) for 3 cycles — the same law as a stale relay
frame. Recordings made this way are then the training data; inference rows interpolated on the same board differ from
them by less than from a relay recording. B17's lag bench and X3 measure it.
**The O4 leader on the HAT's bus (owner, 2026-12-12; `LEADER-DESIGN-O4.md` §8.2; main file B17, §17).** The leader's
servos are 7.4 V parts (ST3215-C001, owner, revision 3 of the design; operating 6–7.4 V) and the HAT's bus carries 12 V, so the leader joins it only through a leader bus cable with a
12 V → 6 V step-down in its power line (data and ground straight through). The generated per-joint table applies the
same window-centred unwrap as the arm link's `mapping.py` (B14's fix round): each leader tick is read as the
representative nearest its window's centre, so a reading a few ticks past an end stays past that end; with the O4
leader the table is the identity apart from that unwrap, the claw's 16-point table too. **The relay's range rule
holds here too (B14, owner decision A, 2026-12-13):** each reading is mapped on its own (stateless); up to
`LEADER_RANGE_MARGIN_TICKS` (114 ticks, 10°) past a window end the goal clamps at that end, and a reading with a joint
beyond it is never followed: it ends MODE 3 naming the joint, as the relay's LOST `leader_out_of_range` does. Which
latch or EVENT code carries that on the board is B17's to fix before B18 freezes the protocol.

---

## 6. Ported guards

### 6.1 Catalogue (driver symbol → firmware home → vector family)
| G | Driver rule (symbol, constant) | Firmware | Vectors |
|---|---|---|---|
| G1 | `probe_bus`: ping all, model ∈ {777, 2825} | boot probe | `probe` |
| G2 | fingerprint: mode 0, Phase bit 4 clear, windows = `position_limit_window` ± 1 | `fingerprint_check` | `probe` |
| G3 | boot band `BOOT_POSITION_TOLERANCE_TICKS` 400 | `boot_band_ok` | `band` |
| G4 | edge refusal `EDGE_REFUSE_MARGIN_TICKS` 40, transition-gated (`_torque_on and not _bus_fault`) | `edge_parked` + §5.3(3) | `edge`, `edge_gate` |
| G5 | seed Goal = Present, `SEED_SPEED_STEPS` 200, acc 50, exempt from the clamp; effective = window clamp | §5.3(4–5) | `seed` |
| G6 | post-energise abort `TORQUE_ABORT_ERROR_TICKS` 2048 strict `>` and `wrapped < naive`; 2 reads | `wrong_way` + §5.3(7) | `wrong_way` |
| G7 | command clamp `GOAL_EDGE_MARGIN_TICKS` 128, ceiling 130 | per-cycle clamp | `clamp` |
| G8 | register-40 span rule {0,1} on WRITE and each SYNC_WRITE block | `bp_check_safe_torque_enable` | `reg40_span` |
| G9 | TRAJ refused while limp / bus-faulted / non-finite | acceptance + arm link (`non_finite`) | `traj_accept` |
| G10 | radian clamp to `JOINT_LIMITS_RAD` | arm link `convert.py` with subdivision | `convert` |
| G11 | read-fail latch 1.0 s wall clock, cleared by a full published read | §5.5 | `read_fail` |
| G12 | status bits named, unknown bits by value | codes `status_bits` + `describe_error_bits` (PC) | `status_bits` |
| G13 | `Goal_Speed` 2840 + `Acceleration` 50 on every write (revision 6: `Acceleration` from §5.2's per-mode table — 50 in every mode until X1/X8, MD3/MD5) | §5.2(5) | `write_block` |
| G14 | angular resolution ≠ 1 and firmware non-uniform / 3.9 → warnings only | HELLO_ACK fields + PC notes | `fw_notes` |
| G15 | torque-off belief rules (`_verify_after_energise_locked` sets off even if the drop failed; `set_torque` except-path keeps belief) | §5.3 | `choke_point` |

### 6.2 Extended EEPROM fingerprint (new refusals, PLAN Phase 2 "full EEPROM check")
Expected (from `tools/feetech_provision.py`, lockstep): `Max_Torque_Limit` 800 (ids 1–5) / 150 (id 6);
`Protection_Current` 310; `Overload_Torque` 80; `Return_Delay` 0; `Response_Status_Level` 1. Exact equality.
A provisioned arm already carries every one of these (the tool writes them; `Response_Status_Level` is normalised to
1) — PLAUSIBLE until B9's dump of a provisioned arm confirms. Revision 4 (FX-C9): **`Lock` (55) is not checked** — it
is a RAM register with power-on value 1 (`feetech_bus.REG_LOCK` "RAM"; vendor table), so it says nothing about
provisioning and a power cycle restores it; `Return_Delay` (7) is checked only once B9 has read register 7 on both
models (the vendor table calls it reserved; until then the check is compiled out and B9's record decides; revision 9, review FW-4: until then register 7 is
not even READ — `BP_FP_NOT_READ` —, so a servo that does not answer it still boots, as with today's driver, which
never reads it; a failed model read is reported `model`, the driver's verdict, not `read_failed`); `Phase`
(18): today's bit-4 rule stays (G2), and the **whole byte** is compared per model against B9's recorded provisioned
value (`arm_spec.PHASE_EXPECTED = {777: …, 2825: …}`, cited sign-off) once B9 has recorded it — the `Goal_Speed` unit
depends on other Phase bits. Exact equality also means a follower
servo provisioned with the leader role's `Max_Torque_Limit` 0 (owner Q-B2) is refused `max_torque` at boot, and a
leader provisioned with follower values is refused by §6.5: the two roles cannot be swapped silently. Values left at factory
(`Protective_Torque`, `Protection_Time`, the over-current time, `Max_Temperature`, voltage limits, `Unload_Condition`)
are reported in B9 and the provisioning record, not checked. **Revision 7:** so are the registers the motion gates
depend on and nothing writes — `P/D/I_Coefficient` (21–23), `Minimum_Startup_Force` (24), `CW/CCW_Dead_Zone` (26/27),
the velocity-loop gains (37, 39) and the factory block `Maximum_Velocity_Limit` (84), `Maximum_Acceleration` (85) and
`Acceleration_Multiplier` (86) (LeRobot 0.5.1's STS table; LeRobot writes 85 = 254 and P = 16 on its SO followers, main
spec §12 P53); B9 dumps them per model and X1/X2/X10 cite them.

### 6.3 Vector families and domains (generated by `gen_guard_vectors.py`, full domains)
Domains cover every value the decoder can produce (FX-C8): a sign-magnitude u16 decodes to −32767 … 32767, and the
driver defines the out-of-register cases (`edge_parked_joints({1: -1})` refuses; `wrong_way_joints` with a negative
present aborts).
- `edge`: tick −32767..32767 × margin {0, 1, 39, 40, 41, 2046, 2047} → bool (458 745 cases; + the transition gate
  truth table).
- `wrong_way`: error −36862..36862 (goal 0..4095 minus a decoded present) × threshold {0, 1, 401, 2047, 2048, 2049,
  3000, 4094, 4095} → bool (663 525 cases; the predicate depends on the error alone).
- `clamp`: tick 0..4095 × margin {0, 1, 127, 128, 129, 130} → tick; plus `rad_to_command_tick` over 10⁵ seeded
  radians in [−4, 4] × signs ±1 (arm-link `convert`).
- `seed`: present −50..4145 (incl. out-of-register) × the six windows → (written tick, effective goal).
- `band`: present −32767..32767 × windows × tolerance {0, 400, 4096}.
- `runaway` (B15, a new guard, not a port): every in-window (goal, present) pair of every joint and every present in
  its band never trips; every legal out-of-band energise pull-in never trips; every seam crossing at 0.5 … 44.5 rad/s
  sampled every 10 ms trips no later than two cycles after the crossing, armed or not; a single corrupt sample never
  trips; out-of-register presents trip on two consecutive cycles (main spec §12 P37, P47).
- `stop` (B08): straight paths at every integer speed 0…2840 ticks/s and 5 000, 20 000, 204 800 ticks/s (a JUMP's
  step) → cycles to HOLD and distance, equal to the Python reference; v = 0 and v = 1 tick/cycle included.
- `probe`: generated register sets (every single-field deviation from a provisioned servo — `Max_Torque_Limit` 0, the
  leader value, on each id included —, missing replies at each position, wrong model per id) → (ok, first failing
  servo, code) equal to `probe_bus`'s verdict order, extended by §6.2's checks after it.
- `reg40_span`: (addr 0..60, len 1..8, byte at 40 ∈ {0, 1, 2, 127, 128, 255}) → allowed.
- `read_fail`: miss timelines (cycle-level, injected time) → latch time and clear time.
- `choke_point`: the 12 arms of `arm_cases.py` (B06) → the write sequence and the refusal code.
- `status_bits`: 0..255 → the list of named bits and the unnamed remainder (C side returns codes; text on the PC).
- `convert`: radian trajectories crossing the limits → subdivided tick waypoints; kernel goal stream ≤ 1 tick from the
  driver's.
- `setpoint_validate` (B08, revision 6; six joints, revision 8): written by the reference
  `edubotics_boardproto/reference/generator.py::validate` — a port of the research's `sim/setpoint_validate.py`
  with `N = 6`, the claw's window (2048, 3072) and its `V` of §5.4's table (2840 ticks/s) — as (a) the research's 48
  representative (frame, mode, verdict, rule) vectors, each extended by a claw entry at tick 2635 (`GRIPPER_OPEN_RAD`
  0.90) with `v_ff` 0, so every vector keeps its verdict and rule; (b) ten vectors whose ONLY failing joint is the
  claw (R0 at 2047 and at 3073, R1 at ±2841, R4 at 3 ticks from 3072 moving outward, each in SETPOINT and TELEOP);
  (c) the generator's own fuzz over all six joints (§5.4: no accepted target and no written goal outside `W_j` over
  every age).
- `generator` (B08, revision 6): rows, rest frames and TELEOP frames at every arrival age → the goal of every cycle
  (`div_round_half_away(q·10⁶ + v_ff·min(max(age, 0), span), 10⁶)`, frozen after `span`, every exact half included —
  revision 7; a rest frame and a TELEOP frame write `q`); an older frame never replaces a newer one; a frame outside its
  mode and the frame of an earlier episode are never used (rule 5, MODE entry).
- `tracker` (B08, revision 6; `BP_TRACKER` builds only): `tracker/*.json` from `sim/tracker2.py` — the per-joint limit
  sets, adversarial streams, random BRAKE cycles, steps from every v ≤ V, the closed-loop edge fuzz → the goal stream,
  equal bit for bit to the Python reference.

### 6.4 Mutants (each must fail ≥ 1 vector; compiled with `-DBP_MUTANT=<n>`)
1 `naive >= th`; 2 `wrapped <= naive`; 3 edge `d <= m`; 4 edge without the transition gate; 5 clamp `4096 − m`;
6 clamp lower bound `m − 1`; 7 span `index <= len`; 8 allowlist accepts 2 in any variant; 9 fingerprint window
tolerance 2; 10 band `<` for `<=`; 11 read-fail latch at 0.99 s; 12 seed clamped by the command clamp; 13 domain stops
at 0..4095 (an out-of-register present passes `edge`); 14 runaway without the arming rule (trips on a legal far
energise pull-in); 15 runaway as `wrong_way(goal, present)` alone (trips joint 4 on a legal far goal — rev 3's
predicate); 18 runaway without the `wrong_way` term (an unarmed joint forced across the seam never trips); 19 runaway on
one candidate cycle (a single corrupt sample trips);
16 tracking with the wrapped error `((g − p + 2048) mod 4096) − 2048`; 17 PATH_DECEL without the `v = 0` branch
(sanitised runner: division by zero). **Revision 6 (the tracker, research §5; `BP_TRACKER` builds):** M-T1 the jerk
clamp dropped; M-T2 `Ac` instead of `Ae` in the band-edge constraint; M-T3 BRAKE at `span` without the grace `G`; M-T4
the BRAKE target frozen once instead of re-read every cycle; M-T5 TELEOP brakes at 15 ms instead of `H_TELE`. Every
vector family also runs in a host build with `-funsigned-char` and, in
`build.sh --qemu-vectors`, in the esp32 build under the pinned image's QEMU (§8, FX-B4).

### 6.5 Leader fingerprint (arm link, before PREPARE)
Ids 11–16 answer; models ∈ `LEADER_ACCEPTED_MODELS` (interim {777, 2825}); mode 0; Phase bit 4 clear; windows =
the leader spec (interim = the follower windows) ± 1; `Return_Delay 0` (once B9 has read register 7, as §6.2);
`Response_Status_Level 1` (`Lock` is not checked: RAM, power-on 1, FX-C9).
**Structurally limp (owner Q-B2 = (a), main spec D-B20):** `Max_Torque_Limit` (16) = `LEADER_MAX_TORQUE` = 0 on all
six (else `leader_fingerprint` / `max_torque`) and RAM `Torque_Limit` (48) = 0 on all six (else `leader_fingerprint`
/ `torque_limit_ram`: the servo copies 16 into 48 at power-on — `feetech_bus.py`'s comment, marked "R2-verify",
ASSUMPTION until LEADER-LIMP — so after provisioning 48 still holds the factory value until the leader is
power-cycled, and a foreign RAM write shows here too); `Torque_Enable` reads 0 on all six (else `leader_torqued`).
Three READs per servo (16 2 B, 48 2 B, 40 1 B), at every PREPARE only, never on the 100 Hz relay path; the arm link
never writes to fix anything. **A late answer is waited for, a lost one asked for again (2026-12-24).** A busy PC
hands answers over late, several in a row, and that says nothing about the arm (a Mac at a load of 45: 37 of 14 452 later
than 20 ms, the latest 41 ms, none lost). So a check waits up to 100 ms more for the answer to a
PING or a READ and 0.5 s more in all (one of PREPARE's readings has 120 ms for its six servos and no more), looks into the
port once more before it gives up, and asks a servo that then has not answered once more in the whole check. A WRONG value is refused at
its first answer. An answer does not name its question, so between a READ or a SYNC_READ and the same one again stands a
PING, whose answer alone has no data: once it is there, every older answer has gone by. Without it Max_Torque_Limit's 0,
come late, passes for Torque_Limit's, and a leader that is not limp for one. The scan of §4.2 has the same second chance,
its patience from the first servo that answers. Simulated: the registers take 0.10 s, at the end of all patience 0.73 s,
PREPARE's readings 0.2 s more; the app waits 2.0 s. A servo silent again → `leader_fingerprint` / `missing` or
`read_failed` with the sentence `leader_silent` (§4.3). Ids 1–6 answering on the leader port → `follower_on_leader_port`. At PREPARE the mapped
leader pose is also compared with the follower's windows, the margin first: a joint more than
`LEADER_RANGE_MARGIN_TICKS` (114 ticks, 10°; B14, owner decision A, 2026-12-13) past its follower window in ANY of the
PREPARE's readings → `leader_out_of_range` with that joint, and a PREPARED an earlier PREPARE left (spec C's PREPARE →
sync glide → PREPARE) ends LOST `leader_out_of_range`, the joint on an arm-link EVENT, as the relay's; below the margin,
a joint whose mapped value in the last reading lies outside its follower window
by more than the handover bound (main spec B14's C1; 0.30 rad while every cell is 50 — no sync glide could close it) → `leader_out_of_range` with that joint
(FX-E10). **The O4 leader (owner, 2026-12-12; `LEADER-DESIGN-O4.md` §9.2; main file §17):** with the leader's first
build `LEADER_ACCEPTED_MODELS` narrows to {777} (ST3215-C001 on every joint, owner; its model number 777 is PLAUSIBLE,
confirmed by the sample ping; no second V1 as leader is planned, so an STS3250 there is refused), the leader windows stay the follower's — deliberately, the
leader is zeroed on the follower's jig pose —, and one more READ per servo at PREPARE checks the supply:
`Present_Voltage` (62, × 0.1 V) must lie in `LEADER_VOLTAGE_RANGE_DV` (50, 84), else `leader_fingerprint` /
`voltage` (a new probe sub-code, numbered before B18; §4.3 has its sentence) — the follower's 12 V supply on the
leader, or a dying 6 V one. **The leader bus cannot write (FX-E5):** `leader_bus.py` has one send function, whose first statement
refuses every instruction byte other than PING 0x01, READ 0x02 and SYNC_READ 0x82 (a runtime check like
`assert_safe_torque_enable`), and an AST test holds that function the only place in `edubotics_armlink` that writes
to a leader port (a numeric literal 3 = WRITE is refused at run time, not only a name).

---

## 7. New guards (Rule §2; each signed off by the owner after its bench)

### 7.1 Runaway (B15; predicate rewritten in revision 4, FX-C1)
**Rev 3's predicate was wrong.** `wrong_way(goal, present, 2048)` separates "legitimate" from "wrapped" only at
torque-on, where the goal is the seed (≈ present). Used every cycle with real goals it flags 208 392 of 24 111 060
legal in-window (goal, present) pairs — every one on joint 4, whose window 796–3300 is 2504 ticks wide — and 167 086
legal band pull-ins (main spec §12 P37), so a legal far goal (owner Q10) would torque the wrist off.

**Rev 4 rule (the band carries the test).** For joint j with designed window `[lo_j, hi_j]` (`position_limit_window`) and band
`T = BOOT_POSITION_TOLERANCE_TICKS = 400` (the driver's own budget for a legitimate excursion outside a window):
`band_j = [max(lo_j − T, 0), min(hi_j + T, 4095)]`. `armed_j` becomes true the first cycle the torqued joint's
`present_j` lies inside `band_j` after an off → on transition of j, and is cleared only when j's torque goes off (a
redundant ENERGISE of a torqued joint keeps it). A cycle is a **candidate** for j ⇔ j ∈ torque mask ∧ present_j ∉ band_j
∧ (armed_j ∨ `wrong_way(goal_eff_j, present_j, 2048)`) — the second term catches a joint that was energised outside its
band (so never armed) and is then forced across the seam (independent check of revision 4: j1 energised at tick 3550
and pushed to tick 100 has a naive error of 2972 the long way round). An out-of-register decoded value is outside by
definition. **Trip ⇔ two consecutive candidate cycles** (20 ms), so one corrupt reply that slips past the 8-bit Feetech
checksum cannot switch a joint off (a real crossing yields a run of out-of-band samples). Trip →
`SYNC_WRITE(40, 0)` for that joint only (prebuilt per-joint payload, read back, §5.3), belief off for it, latch
`RUNAWAY`, HOLD_COMMANDED for the rest, event `runaway_torque_off`.

Why it is right (P37 and P47, every V1 joint): (a) it never trips on any in-window (goal, present) pair, nor on any
present in the band — so every energise the boot band admits, and the pull-in that follows, is silent; (b) a joint
energised **outside** its band on the service path (the driver allows j2/j3 down to tick 40) with every legal goal the
driver admits (G6 passed, so `wrong_way` is false and stays false while the error shrinks) never trips (P47: 940 legal
out-of-band pull-ins, 0 trips); (c) every seam crossing of an armed torqued joint, pushed at 0.5 to 44.5 rad/s and
sampled every 10 ms, trips no later than two cycles after the crossing (P47: 72 crossings, 0 late) — for windows clear
of the seam (j1, j4, j5, claw) while the joint is still on the near side (the smallest band-to-seam gap is 396 ticks,
≈ 61 rad/s to cross within one cycle), for j2/j3 (window ends at 4095) in the first cycles past it; (d) an unarmed joint
forced across the seam trips (P47: 10 of 10); (e) a single corrupt out-of-band sample never trips (P47). REVIEW-B2's FX-C1 wording (`wrong_way` **and** outside the band) misses many of those crossings,
because a crossed j2/j3 with a goal near its lower window end has a naive error below 2048 (P37: at 44.5 rad/s 285 of
2048 legal goals untripped at the first sample past the seam; on the j2/j3 lower side every goal); the band test needs
no goal for an armed joint, and `wrong_way` only widens it to a joint that was never armed. A trip outside the band without a crossing (a joint pushed 35°+ beyond its window while torqued)
is a conservative, intended torque-off of that joint.

### 7.2 Tracking stop (B15; error term corrected, FX-C1)
While MOVING/STOPPING/TELEOP/SETPOINT, per torqued arm joint (claw excluded): **`e = goal_eff − present`** — the
servo's own naive error (both lie in the window, so this is the direction it actually drives); progress =
`sign(e)·vel`; trip when `|e| > E_j` and progress < `P_MIN` for `N_TRACK` consecutive cycles → HOLD_MEASURED (with the
hang, §7.4 „The hold": a bare reading would let the arm sink by 1.3 to 3 cm at the claw), latch
`TRACKING_STOP`, event. Proposed until B5/VR12 records replace them: `E_j = 300` ticks (0.46 rad), `P_MIN = 50`
ticks/s, `N_TRACK = 50` (0.5 s). A far goal executed at speed never trips (P37: a full joint-4 sweep 796 → 3300 at the
Acceleration-50 profile has 0 "no progress" cycles with `e`; rev 3's wrapped error had the wrong sign for 42
consecutive cycles, 8 short of a false trip).
**Revision 6 (MD10; research §4.3, §5 „with the tracker").** `E_j` and `N_TRACK` are re-derived with B5's bench data
under the executor configuration that ships (the register table of §5.2, `BP_TRACKER` on or off), and with X2's
gravity offsets: the research's goal − arm figures ignore them. Simulated, the goal runs ahead of the arm by 120 / 92
ticks at normal timing and 326 at a far start without the tracker (§5.4's generator, `Acceleration` 254), by 60 / 45
and 124 / 82 with it. A tighter, servo-response tracking stop (main spec §15 IDEA-B1 item 3) is evaluated on the same
bench data; it needs a goal that does not race far ahead of the arm.

### 7.3 Idle torque-off (owner R5) — the bench damping release is dropped
The bench-only damping release of rev 3 (`BP_FEATURE_IDLE_DAMPING`, `Torque_Enable 2`, `DIAG_DAMP`, the B8 bench) is
removed: R5 replaced "a slow release in damping mode after a long idle hold" by the idle torque-off of §5.5, so nothing
depends on it any more. **Register 40 receives only {0, 1} in every variant** (the allowlist {0,1,2} and mutant 8's
"bench" case are gone). Trigger to bring it back: the owner asks for a damped release again.

### 7.4 Gravity-compensated collision residual (B16)
- **What it does and what it does not.** It stops an arm that STANDS on something. While the arm is led, by the leader or by a
  path, it looks away: it judges a joint only at rest, and a claw that has met something does not bring the joints to rest. The
  servos give way and the joints fold on around the contact; simulated, from about 0.2 rad/s of one joint the trip comes some
  0.2 s after the LEADER stops, not after the touch. Until then only the servos' own torque limit bounds the force: about 12 N at the
  claw at HOME by the vendor's stall torque at `Max_Torque_Limit` 800, more nearer the base. B6's `touch` measures it; what
  judging a moving joint would take is IDEA-B1, item 2.
- Gravity: float32 port of `feetech_geometry.limp_gravity_torques` (joint origins `_V1_J*_XYZ/RPY`, axes `(0,0,−1)`,
  masses/CoMs `V1_LINK_MASSES`, g 9.81) → τ2, τ3, τ4; τ1 = τ5 = 0. Reference tolerance 1·10⁻⁴ N·m; HOME =
  (0.934, −2.211, −0.413) N·m (§12 P7 of the main spec).
- Model per joint j = 1..5: `pred_j = a_j·τ_j + b_j·sign(ω_j)·[|ω_j| > ω0] + c_j·ω_j + d_j` in load units (±1000);
  residual `r_j = load_j − pred_j`; trip candidate when `|r_j| ≥ θ_j` and `|ω_j| ≤ 0.05 rad/s` (OMX gate kept until B6
  says otherwise); debounce 15 consecutive cycles (150 ms, the OMX `DEFAULT_DEBOUNCE_MS`); status bit 0x20 (overload)
  = immediate trip. Claw excluded. Disarmed for 0.5 s after ENERGISE, mode entry and CLEAR_LATCH
  (`COLLISION_SETTLE_WINDOW_S`).
- Scope: armed in a mode only if the mode ∈ scope; compiled default {TELEOP}; CONFIG `COLLISION_SCOPE_ADD` may add
  SETPOINT and/or PROGRAM (= MOVING/STOPPING), never remove (O10 decides the compiled default). **Revision 10 (owner
  N7, O10 decided):** the compiled default is the generated `arm_spec.COLLISION_SCOPE_COMPILED`, today `('teleop',)`;
  it becomes `('teleop', 'program')` in the first build after X11 shows 0 false trips on all 180 legs of every
  moving arm motion (appendix proofs X11, BC-6; owner M5 = (a)) and the owner's sign-off; SETPOINT stays off.
  PROGRAM is MOVING/STOPPING, which every TRAJ enters whatever the arm link's `purpose` tag (`program`, `home`, the
  sync glide's), so the scope covers every rail message: programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides. A changed constant changes the `ARM_SPEC`
  hash, so the arm link and the board always agree on it.
- **Until a B6 record names the model** (`COLLISION_FIT_RECORD` `None`) the stop is armed only in what CONFIG names, TELEOP not
  at all, and no compiled scope but TELEOP renders (D-20261224-b16-unfitted-arms-on-config): with the URDF's masses a sound
  arm at rest reads as a push. The record's name in `arm_spec.py` arms the whole scope, and nothing else does.
- **What the claw carries reads as a push (D-20261225-b16-payload).** The model knows the arm alone. So θ_j = what the heaviest object a school lifts
  (`COLLISION_PAYLOAD_G`, 200 g) asks of joint j wherever the servos hold it, plus the room of an empty arm, max(6σ_j, 100); and that room on its own clears
  1.1 times the largest residual with nothing touched and nothing lifted. A sum, because weight and noise act at once. More than that weight may trip the stop
  although nothing touched the arm. The price is the push it takes: 3.2 N at HOME and 10.6 N at the most over the reach (design numbers), and the fit fails
  when it goes over the 15 N. A weight that brings a servo over its overload threshold (300 g beyond 44 cm) is not held: the servo protects itself, its overload
  bit trips the stop at once, and the arm gives way there.
- **The hold (D-20261225-b16-hold-neither-presses-nor-sinks).** A servo without an integral term stands off its goal by what it
  carries: goal − reading = k·load, k = `HANG_TICKS_PER_LOAD` (joints 2–4, from B6's maps). HOLD_MEASURED holds each torqued joint that
  answered at its reading + k·pred_j(ω = 0), so it neither presses on nor lets the arm sink; the bare reading loses the whole hang
  each time it is taken (4 cm at the claw after the three of the OMX rule, 9 for a soft arm; simulated). The bare reading while
  the model is not fitted, and in a cycle in which a joint of the arm did not answer; never out of the joint's command window, and
  a reading outside it is held as it is. An arm that carries what the model does not know still sinks (100 g in the claw: 2 cm). The renderer takes no hang beyond the 2.6 times the
  tower guard counts on (per N·m that is really there 2.88, 3.08 and 3.34 times the design's: the guard reckons with heavier links); the few ticks a servo rests
  short of its goal whatever it carries are not counted as hang.
- Trip: source frozen (setpoints ignored, queue cleared), the hold above, taken once more at +0.35 s (`COLLISION_RELAX_SENDS` 2: what the
  thing it met gives back is let go; the OMX's third, for a message that could be lost, would only add the model's error again), latch `COLLISION`, event `collision` (joint mask, residuals in `data`) — one name each, used by spec C
  too (FX-C12). In TELEOP or SETPOINT the mode becomes HOLD at the trip (FX-C6): no second latch (`TELEOP_LOST` /
  `SETPOINT_LOST` are not added), and the arm link reports `teleop_state` LOST with code `collision`. Recovery (glide
  to the V1 HOME, resync, the two German steps) is the engine's.
- Parameters `a,b,c,d,θ,ω0` per joint from `b6_fit.py` with a record id in `arm_spec.py`.

---

## 8. Build variants (`sdkconfig.defaults` + `.<variant>`)

Toolchain (owner R3, FX-B3): **ESP-IDF v6.1.1**, the newest in-service line (v6.1 released 2026-08-27: Service
until ≈ 2027-08, support until ≈ 2029-02 by Espressif's 30-month policy), image
`espressif/idf@sha256:2b4f966c37eaedc19542b0637a5f850b2eff9478d8e858192aa0073d92c2dc91` (index; amd64
`sha256:e5b767c6…f05c`, arm64 `sha256:4cdef32c…3a9d`). Every probe of this spec that depends on the IDF line was
re-run on it (main spec §12 P42–P44): two builds at different paths bit-identical, the resolved configuration below,
0 radio sections, the verification key in the app only, the custom app description at offset 288, PSA ECDSA,
`bootloader_random_enable`, sequential OTA, the guard vectors under QEMU, and the external signing path with esptool
5.6.0.

Common (probed on v6.1.1, P42): `CONFIG_IDF_TARGET="esp32"`, `CONFIG_ESPTOOLPY_FLASHSIZE_4MB=y` (ASSUMPTION until
B9), `CONFIG_PARTITION_TABLE_CUSTOM=y`, `CONFIG_PARTITION_TABLE_OFFSET=0x10000`,
`CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`, `CONFIG_APP_REPRODUCIBLE_BUILD=y`,
`CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT=y`, `CONFIG_SECURE_SIGNED_APPS_ECDSA_SCHEME=y`,
**`CONFIG_SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT=y` and NOT `…_ON_BOOT_…`** (owner R2, FX-B1: the signature is checked
when an update is installed, never at boot — Espressif: boot verification without secure boot "doesn't add significant
security by itself"), `CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES=n` with `CONFIG_SECURE_BOOT_VERIFICATION_KEY` = the
variant's public key (below). With boot verification off the key is compiled into the **app only** (P42; revision 9, B03's spec
correction: compiled as the raw 64-byte X‖Y of the public point, which `tools/fwbuild.py` derives from the PEM —
ESP-IDF v6.1.1's `esp_secure_boot_verify_ecdsa_signature_block` refuses any other length at run time
(`SIGNATURE_VERIFICATION_KEYLEN` 64), so the PEM text P42 built with would have refused every signed update; the raw
key is found once in the app and 0 times in the bootloader, and the main component links with
`-u esp_secure_boot_verify_ecdsa_signature_block`, without which the verifier and the key are dropped), so: an image flashed over USB boots whether signed or not (a USB
attacker could re-flash any ESP32 anyway, owner Q4); every update that arrives over DFU is verified by the running app
against its own key; and the key can be **rotated by a signed update** (image N, signed with the old key, carries the
new key). Keys per variant: `prod` and `diag` compile (the raw point of) `native/firmware/keys/release_pub.pem` (a `diag` HAT can then
take a release-signed `prod` image over DFU — in a bench session only (`host_kind 3`; any other session refuses another
variant `wrong_variant`, §3.6), else the `prod` image is flashed by esptool; before `OWNER-KEYS` a `diag` build uses
`--scratch-key`, a public key
whose private half is never written — fine, because `diag` images are never signed); `bench` compiles the **bench
key** the owner generates for a bench session (`--bench-key <pub>`, never committed, its private half outside the
repository; P7 signs its 50 update images with it), so no bench image can ever pass a school HAT's signature check;
the variant check of §3.6 also refuses it outside a bench session, which only stops accidents (`host_kind` is
self-declared) — the signature is the barrier. `diag` and `bench` images are flashed **unsigned** by esptool
(R2); only `prod` images for DFU are signed — by the owner with `sign_release.sh`, on his machine, from his offline
medium, through the host `openssl` and espsecure's pre-calculated-signature path (D-B19; CI, coders and agents never
hold a private key, owner Q-B3). Signing is **not** deterministic on that path: host OpenSSL ECDSA uses a random nonce
(P43: two signatures of one file differ), so the signed file is kept next to its manifest until the owner's upload
is confirmed (main spec B10, FX-D3); the old note "two signings give the identical file" held only for espsecure's own
key-file signing (P23) and is withdrawn.
`CONFIG_ESP_CONSOLE_NONE=y`, `CONFIG_BOOTLOADER_LOG_LEVEL_NONE=y`, `CONFIG_FREERTOS_HZ=1000`,
`CONFIG_ESP_TASK_WDT_EN=y`, `CONFIG_ESP_TASK_WDT_TIMEOUT_S=1`, `CONFIG_ESP_TASK_WDT_PANIC=y`,
`CONFIG_ESP_TIMER_SUPPORTS_ISR_DISPATCH_METHOD=y`, `CONFIG_COMPILER_OPTIMIZATION_PERF=y`; CMake `MINIMAL_BUILD ON`; the
main component links with `-u bp_image_desc` (§3.6). The firmware's own ECDSA verify (PROV_UNLOCK) uses PSA
(`psa_verify_message`; mbedTLS 4 in ESP-IDF v6 removed `mbedtls/ecdsa.h`, REVIEW-B D-B3 row, P42).
Forbidden everywhere (B03 test): `CONFIG_SECURE_BOOT=y`, `CONFIG_SECURE_BOOT_V2_ENABLED=y`,
`CONFIG_SECURE_FLASH_ENC_ENABLED=y`, `CONFIG_BOOTLOADER_APP_ANTI_ROLLBACK=y`, any `CONFIG_SECURE_UART_ROM_DL_MODE_*=y`,
`CONFIG_SECURE_SIGNED_ON_BOOT_NO_SECURE_BOOT=y`.
`prod`: `CONFIG_BT_ENABLED` unset; `BP_VARIANT=1`. `bench`: `CONFIG_BT_ENABLED=y`, `CONFIG_BT_NIMBLE_ENABLED=y` (B12; revision 9: B03 builds `bench` without BT —
`MINIMAL_BUILD` has no `bt` component, so B12 must add it; B12 deferred, owner Q7 2026-12-15: `bench` stays radio-free
until then),
`BP_VARIANT=2`, diag commands. `diag`: BT unset, `BP_VARIANT=3`, bootstrap + diag only. Register 40 takes only {0, 1}
in all three (§7.3).
**QEMU vectors (FX-B4).** `build.sh --qemu-vectors` builds the guard-vector runner as an esp32 app with the pinned
toolchain and runs it under the image's `qemu-system-xtensa` (`/opt/esp/tools/qemu-xtensa/…`); the FNV-1a hashes of
every full-domain family must equal the driver's, and (revision 7) every other integer family — `stop`, `generator`,
`setpoint_validate`, `tracker` (in a `BP_TRACKER` runner), `runaway` — must equal the host runner's (`collision`, a
float32 model, within its 1·10⁻⁴ N·m tolerance); `core/` uses only `<stdint.h>` fixed-width types, because a `long`
µs × tick product hashes equal on the host and differs on the ESP32 (main spec §12 P50) (P44 on v6.1.1: wrong-way `a74cf697`, edge `d8708429`, clamp
`fc67559b`, equal to the driver; Xtensa `char` unsigned and `long` 4 bytes, where the macOS host has signed `char` and
8-byte `long` — the reason the host core is also built with `-funsigned-char`, which gives the same hashes). The result
goes into `BUILD-MANIFEST.json` (`qemu_vectors`) and `sign_release.sh --channel pilot` requires `pass`.

## 9. Simulator model (B06)

### 9.1 Factory defaults (ASSUMPTION until B9 replaces them per model)
ID 1, `Baud_Rate` 0 (1 Mbaud), `Return_Delay` 250 (500 µs), `Response_Status_Level` 1, `Min/Max_Position_Limit`
0/4095, `Max_Temperature` 70, `Max_Torque_Limit` 1000 (never 0: a fake whose register 16 starts at 0 hides a missing
leader write, main spec C16), `Phase` bit 4 clear, `Unload_Condition` 44,
`Protection_Current` 511 (the vendor tables; `feetech_provision.py` calls factory "~2 A (310)" — conflict F10, B9
settles), `Angular_Resolution` 1, `Homing_Offset` 0, `Operating_Mode` 0, `Protective_Torque` 20,
`Overload_Torque` 80, `Lock` 1 (revision 7: `P/D/I_Coefficient` 32/32/0, the dead zones, 84–86 as B9 reads them —
until then the simulator's planner variants stand in for 85/86), RAM: `Torque_Enable` 0, `Acceleration` 0, goal =
present at power-on, `Torque_Limit`
(48) = `Max_Torque_Limit` at power-on (`feetech_bus.py` comment, "R2-verify"; ASSUMPTION until LEADER-LIMP), and a
simulated power cycle re-copies it.

### 9.2 Dynamics
Position loop per sim tick (1 ms): target = goal clamped into the window (register 42 reads the raw written value);
error naive `target − present` (not wrap-aware); velocity follows the trapezoid of `Goal_Speed` and `Acceleration`
(100 steps/s² per LSB; 0 = unlimited) toward the error; present wraps mod 4096 when forced; load = gain·τ_gravity +
injected external torque, saturating at `Torque_Limit`; `Torque_Limit` 0 ⇒ no output at all, so a torqued servo with
`Torque_Limit` 0 moves exactly like a limp one (the structurally limp leader, Q-B2); overload bit after load >
`Overload_Torque` for 2 s. **EEPROM commit delay (FX-D1):** while `Lock = 0`, the status reply of a WRITE to an EEPROM
register is delayed by a configurable `eeprom_commit_ms` (default 40, tests up to 200), as the bench observed
(`feetech_provision.py::main`); a passthrough timeout shorter than it fails the provisioning, which is what B11's
board-transport test proves cannot happen at `timeout_ms` ≤ 500.

**Planner variants (revision 6, MD4; research §2.4, `sim/servo.py`).** The 30 Hz SO-100 data cannot tell the servo's
planner behind `Acceleration` apart, so until X1 decides the simulator carries both: `vc` (the trapezoid above: the
servo trails a stream of goals by ≈ v/2A so it can always stop at the newest one) and `none` (no planner: the register
does nothing, the inner loop follows the goal), each with the research's fitted inner loop (validation rms 6.38 /
6.29–6.08 ticks), plus the heavy-joint variant (joints 2 and 3: ωn × 0.7, ζ / 0.7, motor acceleration limit
15 rad/s²). B06's sim exposes the choice; every B08 scenario that depends on the planner runs under both. After X1
the identified model and X2's inner loop under gravity replace the fits, and X10's dead zone joins the model.

### 9.3 Soft-board HAL extras (B08)
The host HAL injects: flash operation durations (`flash_erase_ms`, default 0, the B10 tests use the datasheet maximum
400 ms per 4 KB sector; the kernel's `flash_epoch` and the monitor rule of §5.2 run against it), the IO0 level (the
BOOT key, R4), a reset with a chosen reset reason and a fresh `boot_id`, and an injectable clock for every watchdog
(the 300 s idle torque-off runs in milliseconds of test time).

## 10. Bluetooth design (B12; not shipped)

- Role: follower board only; BLE 4.2 (ESP32 classic), NimBLE host on core 0, controller and host off in `prod`.
- Advertising: name `EduBotics-<short id>` (short id = last 3 bytes of MAC in base32), manufacturer data = status
  (kernel state, latch mask, firmware build) — read-only, no control.
- Data: one GATT service (128-bit UUID generated at B12 and frozen), characteristic RX (write without response) and TX
  (notify); the same COBS frames, chunked to `ATT_MTU − 3` (never assume > 20 B); same protocol, same codes.
- Security (designed, not implemented this round): application-layer Noise `XX_25519_ChaChaPoly_SHA256` (mbedTLS
  X25519 + ChaCha20-Poly1305 + SHA-256) with a per-device static key pair generated at provisioning and stored in NVS
  (no flash encryption: physical access can read it — accepted threat model: classroom mis-association, not cloning);
  the kit's QR label carries the static public-key fingerprint + short id; the client verifies it; nonces = 64-bit
  counters (replay protection); one controlling session; a live USB session makes BLE read-only; "identify" = a
  1-tick nudge (research 02) only after authentication — the HAT has no LED the firmware can drive (FX-G2), so an
  LED needs the carrier board of main spec §5.
- Loop protection: flash writes forbidden while energised and moving; BT on core 0, bus task on core 1; P2 bar:
  cycle-start jitter p99 ≤ 0.5 ms and 0 missed cycles in 1 h radio-on (B11).
- Shipping gate: B11 pass + the compliance consultant (RED incl. 2022/30 / EN 18031, CRA) + owner. Licences (NimBLE
  Apache-2.0, mbedTLS Apache-2.0) join `THIRD_PARTY_NOTICES` when shipped.
