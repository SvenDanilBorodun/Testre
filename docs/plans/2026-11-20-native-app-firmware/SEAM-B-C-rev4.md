# Seam terms spec B → spec C after the review fold (spec B revision 4, 2026-11-28)

Status: **FINAL** (spec B revision 4, after its independent check, 2026-11-29). No term is open.

**Superseded in part (2026-12-02/06; revision 8, `VERIFY-BC-2026-12-07.md` finding 5).** Spec B revisions 6 and 7
changed the seam after this file: `setpoint(q_rad, v_ff=None, span_s=0)` with the arm link's driver-like clamp and its
rest-frame fallback (`sp_slope_dropped`); `I_SETPOINT` = `seq u32, q f64[6], v_ff f64[6], span_us u32`; HELLO_ACK and
`firmware_info()` carry `features` (bit 0 `BP_TRACKER`); `config_tighten('tracker_scale_pct', 20–100)`; EVENT
`setpoint_refused` is displayed, rule 5 = a frame outside TELEOP/SETPOINT; SB1 (both power-throttling bits), SB3 (the
rail fixture's floats exact on Linux glibc only), SB4 (samples keep flowing through ENERGISE's pull-in). For every term
read spec B §8 (`SPEC-B-proofs-firmware-armlink.md`), not this file.

**TERMS CHANGED by the independent check (2026-11-29) — old → new; spec C must reconcile these** (no name or code
number changed; each is a value or a rule):
1. §1 / §8.2 **I_HELLO deadline: old "2 s" → new: the arm link waits `IPC_HELLO_WAIT_S` = 120 s for the FIRST
   `I_HELLO`** (the robot tier starts after the arm link and its interpreter start can take tens of seconds on a slow
   school PC); a frame once begun must still complete within 2.0 s. Exit code 4 now means "no first `I_HELLO` within
   120 s, or a begun frame not completed within 2 s". `connect(timeout_s=5.0)` bounds only the engine's own wait for
   the answer.
2. §10 **`firmware_update` preconditions: old "LIMP, idle HOLD, or PROVISION_FAULT / BUS_SILENT / MIXED_TORQUE with
   torque mask 0" → new: torque mask 0 in every state** (LIMP, HOLD, PROVISION_FAULT, BUS_SILENT, MIXED_TORQUE).
   DFU_BEGIN with any servo torqued — an idle HOLD included — is refused `dfu_state`. C already calls `torque_off()`
   after "arm laid down", so C's flow is unchanged; only a precondition check in C that admitted a torqued HOLD is wrong.
3. §10 **`clear_latch` keys: old list (8 keys) → new list adds `runaway` and `servo_torque_lost`** (10 keys). Both also
   clear on the next successful `energise()` as before.
4. §7 **idle torque-off trigger: old "while any servo is believed torqued" → new "believed torqued or last read
   `Torque_Enable 1`"** (a servo energised behind the board's back counts). C-visible behaviour unchanged.
5. §5 / §6 → new general rule **every latch set in TELEOP or SETPOINT ends that mode** (old: named for collision, stop
   key and restart only): `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key` → mode
   HOLD in that cycle, later setpoints refused `latched`, and in teleop `on_teleop_state(LOST, <that code>)`.
6. §10 **`read_state_ring()` meaning: old "what happened while the PC was away (a stop-key press, the idle torque-off)"
   → new: the last 10 s only** — useful after a short absence (a robot-tier restart); the idle torque-off (300 s after
   the PC left) is known from its latch, never from the ring.
7. (Not a seam term, for C's B-FIRMWARE-ARTIFACT planning) the first release-signed firmware and its upload are now
   **release gate `PILOT-FW-1`** after B18 + `OWNER-FW-CI` (spec B §4, §8.1); before it a kit is set up with the
   reproducible `prod` build flashed by esptool.

**Changes since the 21:40 version (2026-11-28) that spec C may already have used** — none of them changes a name,
code number or rule; they only make a line precise or add something optional:
- §10 "Not displayed": the garbled sentence is replaced by the exact list (`empty_trajectory`, `traj_done`,
  `stop_done`, `probe_result`, `boot`, `leader_ok`, `ipc_overflow`, probe sub-code `ok`).
- §10 (added, optional for C): `ArmLinkClient.read_state_ring()` returns the board's last 10 s of compact state
  (every variant, read-only) — useful to explain a stop during a short absence (see change 6 at the top).
- §10 (added): `teleop_prepare()` can also answer `leader_out_of_range` (72) — already listed among the new codes.

Original status line: Status: **FINAL** (spec B revision 4). Spec B's main file §8 says exactly the same; where this file and §8 ever
differ, §8 of `SPEC-B-proofs-firmware-armlink.md` wins and this file is corrected. Codes are names from
`edubotics_boardproto.codes` (appendix protocol §4.1); every displayed code has its German sentence in
`texts_de.py` (appendix protocol §4.3, spec B owns it). Fix ids refer to `REVIEW-B2.md` §5 and
`SPEC-DECISIONS.md` R1–R6.

## 1. IPC mechanism and process boundary (FX-E1)
- **One pre-connected duplex pipe per arm-link process, created by the station.** The station calls
  `multiprocessing.Pipe(duplex=True)` (Windows: CPython creates ONE named-pipe instance with
  `FILE_FLAG_FIRST_PIPE_INSTANCE` and connects the second end at once — CPython 3.13 source read; POSIX: a
  `socketpair`), starts the **arm link first** with one end, then the **robot tier** with the other end, and then
  **closes both of its own copies** (probe P41: with the station's copies open, a dead peer is never seen — no EOF;
  closed, the survivor sees EOF within 10 ms). No pipe name, no listener, no authkey, nothing a third process can
  connect to; a silent peer cannot block anything (the arm link waits at most **120 s** for the first `I_HELLO` —
  CHANGED from 2 s, see the top — and 2 s for a begun frame).
- Handing the end to a child: Windows — the handle made inheritable and passed with
  `subprocess.STARTUPINFO(lpAttributeList={'handle_list': [h]})` and `close_fds=True`; POSIX — `pass_fds=(fd,)`.
  The child gets the number in argv.
- **Arm-link entry:** `python -I -m edubotics_armlink --ipc-handle <int> [--follower auto|<port>] [--leader
  auto|<port>] [--log-dir <dir>] [--bench]`. Exit codes: 0 after `shutdown()`; 2 bad arguments; 3 the handle is not
  a usable pipe end; 4 no valid first `I_HELLO` within 120 s (CHANGED from 2 s) or a begun frame not completed within
  2 s. (The `--ipc <address>` argument and the stdin authkey are gone.)
- **Engine side:** `ArmLinkClient.from_handle(<int>)` (the robot tier receives the number in its own argv) or
  `ArmLinkClient.from_connection(conn)` (the station's own short-lived client). `connect(timeout_s=5.0)` sends
  `I_HELLO` (its timeout bounds only the engine's wait for the answer); the versions must be equal.
- **One client per arm-link process; a new client needs a new pair.** The station restarts the arm link and the
  robot tier **as a pair** (C4-09 acceptance 4c already says so). A scan with the robot tier down, and R7's fallback
  (robot tier dead or hung at „Stoppen" / app close), use a **short-lived arm-link process paired with the station
  itself**; for a hung (not dead) robot tier the station first ends the running arm-link process (it holds both COM
  ports exclusively; the board holds the arm and latches by mode 1.0 s later — idle HOLD latches nothing), then starts
  the short-lived one. Nothing else may open the COM ports meanwhile.

## 2. Board restarts: `boot_id`, the ClockMap reset rule, the restart latch (FX-A6, FX-C3a/b)
- `boot_id` (u32, random per board boot from the hardware RNG with its entropy source enabled) is in HELLO_ACK and
  in **every follower sample** (`FollowerSample.boot_id`).
- **ClockMap reset rule (C4-09 `state.py`):** replace the follower's `ClockMap` with a fresh one on (a) a sample whose
  `boot_id` differs from the previous sample's, (b) a sample whose `board_us` is lower than the previous sample's,
  (c) `on_link_state` reporting the follower leave `ok` and return (a new board session). The arm link guarantees the
  order: `on_event(boot)` is delivered before the first sample of a new `boot_id`.
- **Restart latch:** a boot that **adopts a torqued arm** (any servo reads `Torque_Enable 1`) sets latch
  `RESTART_HOLD` (clear key `'restart_hold'`) and raises event `restart_hold`; the board also raises event `boot`
  (`data[0]` = reset reason, `data[1]` = adopted torque mask) right after the first HELLO_ACK of every boot. While the
  latch is set, TRAJ and MODE TELEOP/SETPOINT are refused `latched`; ENERGISE and TORQUE_OFF stay allowed. Cleared
  **only by `clear_latch`** (C: only inside the student's activation). The adopted goal is register 42 clamped into
  the window; nothing is written at boot.

## 3. Samples with a non-zero `missed_mask` (FX-E2)
**Never delivered as `on_follower`** (the driver publishes nothing in such a tick). The arm link counts them:
`client.stats()['partial_samples']` and `Health.partial_samples` (count since the previous HEALTH). The board's own
`bus_fault_latched` after 1.0 s of misses is unchanged. C4-09 shows the count; the recorder simply sees a follower gap.

## 4. CONFIG across board boots (FX-E8, folded with a deviation)
C sends each `config_tighten(key, value)` **once per `ArmLinkClient`** (C5-03: at robot-tier start). **The arm link
re-applies every CONFIG the client set** (the tightest value per key) after every new board session (every HELLO,
so after every board boot) **before** it forwards the next follower sample or accepts the next request. C does not
re-send after `boot`.

## 5. Collision names (FX-C12, FX-C6)
Latch **`COLLISION`** (clear key `'collision'`), event **`collision`** (code 110, joint mask, residuals). C5-03's
`COLLISION_HOLD` and `collision_stop` are renamed to these. A trip in TELEOP sets mode HOLD (no second latch, no
`teleop_lost`) and `on_teleop_state(LOST, 'collision')`. **General rule (CHANGED, see the top):** every latch set in
TELEOP or SETPOINT — `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key` — ends that
mode the same way (HOLD in that cycle, later setpoints refused `latched`, in teleop LOST with that code).
**A second latch after the mode's end (B16, 2026-12-14).** The board keeps judging HOLD after TELEOP, SETPOINT or
PROGRAM ends — whatever ended it, a latch included — until the arm has rested 0.3 s (at most 1.25 s): a contact that
persists trips there, so the event `collision` and the latch `COLLISION` can follow `on_teleop_state(LOST,
'stop_key')` (or `teleop_lost`, `bus_fault`). C5-03 must accept that event while teleop is already LOST and clear both
keys (`bus_fault` clears itself).

## 6. The BOOT key stops and holds (R4)
- The HAT's BOOT key (IO0) is read every bus cycle; **pressed = low for 3 consecutive cycles (≈ 30 ms), released =
  high for 3**. On a press: MOVING/STOPPING → PATH_DECEL then HOLD; TELEOP/SETPOINT → HOLD at the commanded goal, mode
  HOLD; every other state → the latch only (nothing moves). Ignored (reported only) in PASSTHROUGH and UPDATE.
- Latch **`STOP_KEY`** (clear key `'stop_key'`), event **`stop_key`** (code 121), STATE `flags` bit 5 `stop_key_down`
  (the debounced level). TRAJ and MODE TELEOP/SETPOINT refused `latched` while set; ENERGISE and TORQUE_OFF allowed.
  **Cleared only by `clear_latch`**, which is refused **`stop_key_held`** (code 35) while the key still reads pressed.
  In TELEOP the arm link reports `on_teleop_state(LOST, 'stop_key')`. No CONFIG or wire command disables it.

## 7. Torque off after 5 minutes without a heartbeat (R5)
- `T_IDLE_TORQUE_OFF_S = 300`, measured from the **last HEARTBEAT of any session** (from boot if none since boot; a
  HELLO does not restart it). When it elapses while any servo is believed torqued or last read `Torque_Enable 1`
  (CHANGED, see the top; and the board is not in
  PASSTHROUGH or UPDATE): TORQUE_OFF of all six from the prebuilt payload, read back, belief off; the arm falls
  limp where it is (owner R5). Latch **`IDLE_TORQUE_OFF`** (clear key `'idle_torque_off'`), event
  **`idle_torque_off`** (code 122, `data[0]` = torque mask before). Heartbeats flowing (the app alive) never trigger
  it. The latch clears on the next successful ENERGISE (like `RUNAWAY`, `SERVO_TORQUE_LOST`) or by `clear_latch`.
- The event is usually raised while no host listens; the latch is how a returning engine learns it (STATE
  `latch_mask`; the 10 s state ring is too short to hold it). C: the activation state is `failed` with the latch's sentence; the student's activation energises.

## 8. A V1 without a leader (C's owner decision R6)
- **Discovery** without a leader adapter: `on_link_state(follower='ok', leader='absent', code='leader_absent')` —
  not an error. The arm link looks for a leader again every 2.0 s on candidate ports it does not own; found →
  `leader='ok'` + event `leader_ok`; lost → `leader='lost'` + event `leader_lost`.
- `teleop_prepare()` with no leader returns at once, reads nothing: `TeleopPrep(follower_q, leader_action_q=None,
  follower_age_s, leader_age_s=None, leader_ok=False, code='leader_absent')`. `teleop_on()` → `leader_absent`.
  Everything else (`energise`, `traj`, `mode`, `setpoint`, `stop`, `torque_off`, …) works without a leader.

## 9. Boot energise: refusal codes and the retry rule (FX-C12, FX-E7)
- `energise()` refusals: **physical** `edge`, `wrongway` — never retried; their sentence asks to move the joint;
  **retryable** `read` (the seed read), `read_after_energise`, `not_probed`, `busy` — the engine's boot retry,
  3 attempts 1.0 s apart (the driver's `BOOT_TORQUE_ON_ATTEMPTS`, `BOOT_TORQUE_ON_RETRY_S`); **waiting**
  `provision_fault` with `detail` = the probe sub-code (its sentence is that sub-code's) and `bad_mode`
  (PASSTHROUGH/UPDATE) — not retried.
- **Rule:** the engine energises by itself (motionless: seed `Goal = Present`) once at robot-tier start **and once
  more each time the board's probe heals** (`kernel_state` leaves PROVISION_FAULT or BUS_SILENT into LIMP) until the
  student's first activation. The board re-probes every 1.0 s, so a boot refusal for a joint pushed out of range
  (`band`, `edge_at_boot`) heals when the joint is moved back — which is why those two sentences keep „… startet dann
  von selbst weiter". After `idle_torque_off` the engine does not energise by itself (the activation does).
- The driver's single refusal kind `'read'` is split: `read` (seed read, before any write) vs `read_after_energise`
  (the post-energise read; torque already dropped).

## 10. Other terms C must use
- `firmware_update(image, sha256, build_number, progress_cb)` is **streamed**: progress callback, its own timeout
  `FW_UPDATE_TIMEOUT_S = 120` (never `REQUEST_TIMEOUT_S`), never on the heartbeat group. The arm link opens an
  **update-only session** when needed (a firmware whose protocol range no longer overlaps the app's can still be
  updated, so `firmware_too_old` → „update" always works) and sends `DFU_CONFIRM` itself after it checked the new
  build number, one STATE and a probe result no worse than before; C does nothing for the confirm. Preconditions on
  the board: **torque mask 0** in LIMP, HOLD, PROVISION_FAULT, BUS_SILENT or MIXED_TORQUE (CHANGED: a torqued idle
  HOLD is refused `dfu_state`; C asks for „arm laid down" and calls `torque_off()` first, as before).
- New refusals: `link_stale` (34: TRAJ or MODE TELEOP/SETPOINT before the first heartbeat of the session or 1.0 s
  after the last), `stop_key_held` (35), `dfu_rejected` (36: a build that rolled back on this board), `wrong_variant`
  (37), `update_only_session` (38), `challenge_expired` (39), `schema_mismatch` (70), `traj_too_large` (71: a rail
  message whose IPC payload exceeds 1 MiB — refused before sending, the running trajectory continues),
  `leader_out_of_range` (72: the mapped leader lies outside the follower's window; from `teleop_prepare`, and since
  owner decision A also teleop's LOST code, below),
  `port_silent` (73: a CH343 port that answers neither PROBE nor PING — „the other USB socket"). New events:
  `stop_key` (121), `idle_torque_off` (122), `restart_hold` (123), `dfu_aborted` (124), `ipc_overflow` (125, not
  displayed). Retired, never reused: 120 `idle_release` (the bench damping release is dropped, R5), probe sub-code
  214 `lock` (FX-C9).
- `teleop_on()` answers `teleop_prepare_stale` (65) for a PREPARE older than 10 s and `teleop_not_synced` (51) for a
  fresh PREPARE beyond 0.30 rad.
- **`traj` answered `ok` with `detail` 1 means NOT EXECUTED, and no `traj_done` follows** (spec B revision 11, B14's
  verification MINOR-8): a newer motion command overtook the message, or a stop the engine sent after it fenced it
  before it reached the board. A stopgap of the dev IPC: B18 gives it a non-displayed code of its own. C treats it like
  a refusal that shows nothing (the program's motion did not happen; the stop that caused it is C's own).
- `LeaderSample.action_rad` is each whole reading mapped on its own by the window-centre rule (owner decision A,
  2026-12-13; nothing is carried between readings); C records it as it comes (the unclamped action), and the relay's
  follower goal stays clamped to the window. A whole reading with a joint more than 10° past the follower's window ends
  PREPARED or ON LOST `leader_out_of_range` (72), nothing sent for it, the joint in the `joint_mask` of an arm-link
  `I_EVENT` of that code (C shows that event's sentence; `I_TELEOP_STATE` carries no joint); `teleop_prepare` refuses
  such a reading too, and run while PREPARED (PREPARE → sync glide → PREPARE) it also ends that PREPARED LOST with the
  same event. Recovery is the usual CLEAR_LATCH → PREPARE → sync glide → `teleop_on`.
- STOP, TORQUE_OFF, MODE HOLD and `teleop_off` reach the board within one cycle of their receipt, whatever request the
  arm link is answering; their replies may overtake an earlier request's (C matches replies by request id). A motion
  request C sent before one of them and that had not reached the board is answered and never sent (spec B revision 11).
- Not displayed (C shows nothing for them; `codes.py` carries a `displayed` flag): exactly `empty_trajectory`,
  `traj_done`, `stop_done`, `probe_result`, `boot`, `leader_ok`, `ipc_overflow` and the probe sub-code `ok`. Every
  other code is displayed with its spec-B sentence (appendix protocol §4.1).
- `clear_latch` keys: `collision`, `link_lost`, `teleop_lost`, `setpoint_lost`, `tracking_stop`, `runaway`,
  `servo_torque_lost`, `restart_hold`, `stop_key`, `idle_torque_off` (CHANGED: `runaway` and `servo_torque_lost`
  added). `bus_fault` clears itself and has no key. `latch_mask` is u16 everywhere (STATE, I_FOLLOWER, CLEAR_LATCH).
- `FollowerSample` gains `boot_id`; `Health` gains `partial_samples` and `ipc_dropped`; `read_state_ring()` is new
  (optional for C; the last 10 s only — CHANGED meaning, see the top). `heartbeat()`/`setpoint()` contract (§8.9)
  unchanged.
- The arm link's outbound side is one sender thread with a bounded queue of ≥ 5 s; on overflow it drops the oldest
  follower/leader/health samples (never events or replies), counts them and raises `ipc_overflow` once per episode.
- The M18 owner decision stands: a `setpoint_lost` latch ends a cloud run (spec B §8.10 records it).
