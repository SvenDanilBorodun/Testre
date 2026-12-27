# SPEC B — Appendix: bench scripts, Windows spikes, records

Part of `SPEC-B-proofs-firmware-armlink.md` (revision 4, 2026-11-28/29: the review fold and the owner's R1–R5 are in;
main spec §14). **Agents never touch hardware**: every bench script is run by the owner at
the bench; every school-PC spike by the owner as a standard user; GitHub spike runs are started by the build session
pushing a `spike/*` branch. Every pass bar below is a **proposal**; the owner approves (or changes) each number at its
gate (PLAN §5 [owner]), and the approval is a sign-off file (§1.3). Where a number can be measured on today's OMX
without spend, it is, and the V1 bar is set against that baseline (Q30): the teleop lag (OMX-LAG) and, where the rig is
available, the collision trip force (B6). **There is no OMX train-and-run baseline** (owner Q-B4, 2026-11-25: no paid
training, no Cloud-Inferenz trials): the V1's train-and-run success bar is set by the owner's judgement at the trial
gate (spec C's `TRIAL-PASSED`), and no script, record or gate of this spec measures one.

**Revision 6 (2026-12-02, motion design; owner „Yes" to the staged plan of
`docs/specs/2026-12-02-smooth-motion/RESEARCH.md` revision 2, `SPEC-DECISIONS.md` MD4, MD14).** New §2.1: the motion
gates X1–X12 (G-EXEC-V1) with the research's pass bars; X1 is the precondition of every motion decision after it,
X7 runs on today's product now, X10–X12 are new. B4 and B5 feed X6; B6 is re-run as X11 under the executor that ships.

**Revision 7 (2026-12-02, final verification; `VERIFY-B-2026-12-02.md`).** B9 dumps registers 0–86 (the servo's
factory block and gains decide what X1, X2 and X10 measure); X1, X2 and X10 record those registers, X1 states which one
bounds the planner, X2 also measures at P 16 (LeRobot's SO setting, a comparison only); X7 has its scripts (main spec
B02) and samples today's driver at its real 50 Hz; HIL: the BOOT key's wiring is CONFIRMED by the schematic;
KIT-ASSEMBLY: the HAT stands alone with its RS-485 terminal empty.

**Revision 9 (2026-12-11, round 1 built; main file §16).** §3.2: the spike workflow reaches a `spike/*` branch staged by
`native/spikes/github/stage_workflow.py` with the repository's current pins (review CI-R2, decision 18), from `main`
once round 1 has merged; the harness registers its tasks with `Register-ScheduledTask -User/-Password` and its
standard-user gate is stricter and proven to refuse on every GitHub job (review CI-15). The bench and HIL gates gain
the idle torque-off's retry and its read-back rule for the B09 sign-off (main file §9). No bar changed.

**Revision 10 (2026-12-11, the data-pipeline review and the owner's decisions of that day; main file revision 10).**
§2.1: X7 records its legs as B02 built them (the leg split and the 1 ms refined `d_min`) and notes the chunk joins
(reviewer E's D2); X11 gains 180 legs of every moving arm motion and the spring gauge (BC-6; owner M5 = (a)), whose pass adds PROGRAM to the
compiled collision scope (owner N7); X12 measures B14's two relay tick sources side by side (BC-4, OD-E4). §3.3: run 2
of the Windows spikes passed every GitHub record; S16's harness takes the camera checks HC-1 … HC-10 of reviewer A as
`S-CAM-n` rows. §4.2: O5's procurement rule. No bar changed except where these rows say so.

---

## 1. Records

### 1.1 Bench record (`native/bench/schema/bench-record-1.json`, validated before write)
```json
{
  "schema": "edubotics-bench-record/1",
  "record_id": "<gate>-<yyyymmdd>-<n>",
  "gate": "RG-H1 | B1 | B2a | … | VR11 | OMX-LAG | V1-LAG | LEADER-LIMP | LEADER-SAMPLES | LEADER-MASS | LEADER-BALANCE | LEADER-FEEL | LEADER-STAY | LEADER-MAP | LEADER-SEAM | LEADER-GLITCH | P7 | HIL | KIT-ASSEMBLY | PILOT-FW-1",
  "script": "native/bench/<file>.py", "script_sha256": "<hex>", "repo_commit": "<git sha>",
  "started_at": "<UTC ISO-8601>", "operator": "owner",
  "rig": {"arm_serial": "V1-0001", "arm_role": "follower|leader", "board": "hat_a:<mac>|adapter",
          "supply": "<V, A, connector, fuse>", "pc": {"model": "…", "os_build": "…", "cpu": "…", "ram_gb": 8,
          "power": "battery|mains"}, "camera_mounted": "none|wrist:<model>"},
  "firmware": {"variant": "diag|bench|prod", "build_number": 0, "sha256": "<hex>"} ,
  "parameters": {}, "raw_files": [{"path": "raw/<name>.csv.gz", "sha256": "<hex>", "bytes": 0}],
  "summary": {}, "proposed_bar": {}, "verdict_by_script": "pass|fail|no_bar",
  "notes": "free text (English)"
}
```
`firmware` is `null` for runs on today's driver/plain adapter. Records live under
`native/bench/records/<phase>/<record_id>/` (`record.json` + `raw/`), ≤ 5 MB per run (gzip CSV).

### 1.2 Raw CSV conventions
UTF-8, header row, `t_mono_ns` (PC) and, where a board is involved, `board_us`; one row per sample; joint values in
ticks **and** radians; servo ids explicit.

### 1.3 Sign-off file (`native/bench/signoffs/<gate>-<n>.json`)
`{"gate", "record_ids": [...], "decision": "approved|rejected|changed", "bars": {...}, "owner_text": "<verbatim
quote of the owner's message>", "date"}`. The build session writes it **only** from an explicit owner message and
quotes it verbatim; it never infers an approval. `test_native_bench_signoffs.py` checks every bench-derived constant in
`arm_spec.py` cites an approved sign-off. The same schema records the owner's answer at a release gate that is not a
bench: `OWNER-FW-CI-<n>.json` (Q-B1's re-ask before the first pilot firmware: "add a `native-firmware` job to
`ci.yml`?"; `record_ids` empty; `approved` = add the job as its own WP, `rejected` = no job, `changed` = the owner's own
wording, e.g. "later"). `sign_release.sh --channel pilot` accepts any of the three — it enforces that the question was
asked, not its answer.

---

## 2. Bench scripts

Common safety rules in `native/bench/README.md`: a hand on the 12 V switch, nobody under or beside the arm's fall
direction, the arm laid down at the end, B7 on a **loose servo**, never the assembled arm.

| Gate | Script (phase) | Measures | Procedure | Proposed bar | Runs on |
|---|---|---|---|---|---|
| **RG-H1** = B2a | `rg_h1_hold_home.py` (1; extended for owner R5) | Holding load of the V1 at HOME `(0, 0.64, 0.64, 0, 0)`, claw 0.90 — a 15-minute and a **long (2 h) hold** — and **how the limp V1 falls** when torque goes off (R5) | `bench_arm`: probe → energise → `glide_home` (floor-checked) → hold 15 min, then on to 2 h; servos 2–4 `Present_Current`, `Present_Temperature`, status at 1 Hz; 12 V input current by meter (manual entry). Then the **limp-fall record**: from HOME, from the observation pose and from a far reach at the zone's edge, `torque_off()` with the operator's hand near (not on) the arm; 60 fps video, the final pose read back, `feetech_geometry.limp_fall_direction` at the start pose recorded beside what happened, and whether the arm touched the tower kit | servo 3 ≤ 1.5 A (~75 % of trip), ≤ 60 °C over the whole 2 h, no overload / over-current bit, no unexpected `Torque_Enable 0` (owner-defined, D49); the fall: no bar — a record the owner reads before signing off the idle torque-off (he accepted that it may fall back toward the tower, R5) | pilot V1 + plain adapter (+ tower kit for the fall) |
| **B2b** | `b2_power.py --profile stress` (1) | Supply sizing under motion | 10 min all-joint stress trajectory (generated in `bench_arm`, velocity-floored like `trajectory_builder`); health at 50 Hz (round robin); meter on the 12 V input; per-servo voltage along the chain | no servo reset; min servo voltage ≥ 10.8 V; supply rating ≥ 1.25 × p99.9 input current (≥ 8 A, research 02 §4.3); connector temperature rise ≤ 30 K (IR, manual) | same |
| **B2c** | `b2_power.py --profile blocked --joint {2,3}` (1) | Protection behaviour | Block one joint against a padded fixture during a slow move; observe current and status for 5 s, then torque off | overload/over-current bits as F5 describes; no other servo resets; fuse rating proposal = next standard value ≥ 1.5 × B2b p99.9 and below the XT60 rating | same |
| **B2d** | `b2_power.py --profile leader-hotplug` (3) | Separate supplies stay separate | Follower energised at HOME; plug/unplug the leader's USB and its own 6 V supply 10× (owner 2026-12-12); if O8 triggers, its variant: the leader bus cable with its 12 V → 6 V step-down, connected only with the 12 V off | no follower servo reset; follower voltage dip ≤ 0.5 V | V1 follower (HAT) + leader (adapter) |
| **B1** | `b1_bus_timing.py` (1) | Bus cycle on the HAT | `diag` firmware: 10 000 cycles per DIAG shape (appendix protocol §3.7) at 100 Hz, arm limp and arm held by hand moving; optional logic-analyser capture of 50 cycles (t_turn per servo, edge rise) | shape 4 p99 ≤ 3.0 ms, shape 5 p99 ≤ 4.0 ms, corrupt replies < 10⁻⁴, missed replies 0 with all servos powered; t_turn recorded (desk arithmetic: 1.58–2.60 ms, main spec P6) | HAT #1 + V1 follower |
| **B3** (= S13b) | `b3_port_open_reset.py` (1) | Does opening the COM port reset the ESP32? | 1 000 × open/close with DTR/RTS deasserted **before** open, then 1 000 × with pyserial defaults; a reset counted by a changed HELLO_ACK `boot_id` (and `uptime_ms` going back) — never by `boot_count` or `reset_reason`, which an EN-pin reset does not change reliably on the ESP32 (FX-A6); also counted: entries into the ROM download mode (no PROBE_ACK until one EN pulse); on the owner's Windows PC as a **standard user** | deasserted: 0 resets; defaults: count recorded (expected > 0 → any foreign program can reset the board; adopt-and-hold makes it harmless) | HAT #1, Windows 11 PC |
| **S13c** | `s13c_echo_latency.py` (1) | Host link latency | 10 000 `DIAG_ECHO` (64 B) round trips; under usbser and, if Windows installs it, WCH's CH343SER | p99 < 5 ms | HAT #1, school PC + slow laptop |
| **B7** | `b7_goal_write_autotorque.py` (1) | Does a goal write set `Torque_Enable` by itself (F3)? | **Loose single servo** of each model (777, 2825): torque off → write Goal = Present → read 40; then a goal outside a narrowed window (servo shaft free) → read 40 and position after 1 s | no bar (a fact); result sets `feetech_sim`'s F3 default; firmware never writes a goal to a limp servo regardless | loose STS3215, loose STS3250 |
| ~~B8~~ | — | *Dropped (owner R5, 2026-11-28): the damped release it was to justify is replaced by the idle torque-off; RG-H1 records the limp fall instead.* | — | — | — |
| **B9** | `b9_register_dump.py` (1) | Facts | READ regs 0–86 (revision 7: 71–86 hold the factory block — `Maximum_Velocity_Limit` 84, `Maximum_Acceleration` 85, `Acceleration_Multiplier` 86 — that X1 depends on; 0–70 alone missed it) of: a factory STS3215 and STS3250 (loose), the provisioned pilot V1 (ids 1–6); `esptool.py chip_id`/`flash_id` on the HAT; USB descriptors (VID:PID, serial number string) of both HAT ports and the adapter | no bar; feeds `feetech_sim` defaults, F10 (`Protection_Current` factory), flash size, chip revision, `ARMLINK_USB_IDS`, per-model firmware versions (G14 uniformity rule) | loose servos, pilot V1, HAT |
| **VR1/3/4/9/11/16** | `vr_checks.py` (1) | Hardware facts | VR1 order (move each joint by hand, see which id changes); VR3 signs; VR4 `provision --dry-run` read-back; VR9 base geometry (caliper entry); VR11 jog j4 to ±1.9198 under the product; VR16 claw ratio (protractor entry) | as `docs/v1-hardware-bringup.md` | pilot V1 |
| **VR5–8, 10, 12–15** | today's WSL product (1) | Product-level gates on the follower | `docs/v1-hardware-bringup.md` §5–§11, results recorded with `vr_checks.py --manual` | as KNOWN-ISSUES | pilot V1 + tower kit |
| **OMX-LAG** | `omx/record_teleop_pair.py` + `teleop_lag.py` (1) | OMX teleop position lag | rclpy script in the running `physical_ai_server` container records `/leader/joint_states` and `/joint_states` (header stamps + arrival) for 3 × 60 s of free teleop (each joint ≥ 0.5 rad peak-to-peak); cross-correlation 0–500 ms, 1 kHz resampling, parabolic peak | no bar (baseline); reports per-joint lag, median, p95 | today's OMX rig, WSL product |
| **B4** | `b4_link_loss.py` (2) | Link-loss stop | **On the `prod` image** it signs off (FX-D4). During a 3 s program glide and during a replay: kill the arm-link/host process; unplug USB; suspend the host 0.2/0.5/1/2 s. The board cannot report while the host is gone, so the script downloads the last 1 000 compact snapshots (10 s) from the RAM ring after reconnecting (`DIAG_STATE_RING`, in every variant, appendix protocol §3.7); plus 60 fps video. SETPOINT (M18): 2 s of 30 Hz setpoints, then a 15 s gap with heartbeats only, then the engine killed | stop starts 1.0 s after the last HEARTBEAT (as built: in the hundredth cycle after the one that took it, by the board's own clock, or in the next, and not in every stop in the next); HOLD within the §5.4 bound; no motion afterwards until a new command; suspensions < 1 s change nothing; SETPOINT: no latch and no measured motion beyond 2 ticks during the 15 s gap, `setpoint_lost` 1.0 s (± 10 ms) after the last heartbeat | HAT `prod` + V1 |
| **B5** | `b5_stall_smoothness.py` (2) | Smoothness through PC stalls | Replay and setpoint streaming with injected 100/250/500 ms host stalls; joint error histogram vs no stall | every run, also without a stall: each joint within a fixed limit of its goal (`lib/hat_bars.py`, not taken from the board); a replay: p99 joint error with 500 ms stalls ≤ 1.5 × without; a stream, whose rows of the stall are lost: the same 1.5 ×, judged from 1.2 s after each stall, the whole run's error recorded and shown (owner, D-20261223-bench-bars-cycle-and-stream); no `link_lost` for stalls < 1 s; data feeds E_j/T_track (§7.2) | same |
| **B10** | `b10_seam.py` (2) | VR6/VR14 through the firmware | edge refusal at j2/j3 tick ≥ 4056; provoked wrong-way abort; truncated trajectory at the cap → overshoot measured (VR14); goal clamp at full extension | equal outcomes to the driver; overshoot recorded vs the 128-tick margin | same |
| **HIL** | `hil_checklist.py` (2) | P4–P6; as built also (2026-12-23): one joint at a time by the operator's eyes, the servos' registers read past the board (the arm limp first: with SW1 away the board cannot let go of it; only before SW1 is glued), the torque-on in place, STOP and MODE HOLD in every motion, the two stream watchdogs apart, the idle count across a restart (REBOOT, B10); reset-during-motion (servos hold, `RESTART_HOLD` set, a new `boot_id`); read-fail latch by unplugging a servo cable; brown-out by switching 12 V; probe refusals (unprovisioned spare servo; a follower servo with `Max_Torque_Limit` 0, the leader value → `max_torque`); **signatures (R2)**: an unsigned `diag` app flashed with esptool boots, while a DFU of an unsigned or foreign-signed image is refused `dfu_signature`; **the BOOT key (R4)**: pressed during a glide, a replay, teleop and a setpoint stream → stop and hold, `STOP_KEY`, CLEAR_LATCH refused while held; a test program asserting DTR alone → a hold and a latch, never motion; IO0's wiring checked on the board (the schematic shows it: S1, VT2 and two 10 kΩ pull-ups, revision 7); the RESET key (S2) pressed during a glide → the board reboots, adopts, `RESTART_HOLD`; **the idle torque-off (R5)**: heartbeats stopped while holding at HOME → torque off at 300 s (± 1 s), the arm limp, `IDLE_TORQUE_OFF` read after reconnecting; **passthrough**: unlock, idle 5 s, still unlocked (the monitor does not fire, FX-B5); 1 000 challenges over 20 reboots without a repeated nonce (FX-D2) | scripted checklist with operator prompts | all items pass; for a board that does not start a firmware the observable is "no PROBE_ACK" (the bootloader is silent with `BOOTLOADER_LOG_LEVEL_NONE`, FX-G2) | same |
| **P7** | `p7_ota_power_cut.py` (2) | Update robustness | 50 updates, the board's one supply, its USB cable, cut at a random moment (relay or by hand at a prompt; the 12 V is off all the while and nothing is in the servo socket), each a case of its own; one good image given up three times by REBOOT and taken all the same; a deliberately failing self-test image (it must roll back three times and then be refused `dfu_rejected`); every image a `bench` image signed with a **bench key** that lives for that build (`native/bench/images.sh p7`, the board running a `bench` app built with that key; no release key involved, R2); flash erases measured against the 1 s chunk deadline (the first release-signed update is gate `PILOT-FW-1`, below) | never bricked (always boots one valid image); the failing image rolls back and is never re-installed; no chunk ACK later than its deadline | HAT |
| **B6** | `b6_collision.py` + `b6_fit.py` (3) | Collision residual | load maps over 200 poses × 3 speeds; σ at rest and moving; contact force at trip with a spring gauge at 3 points; 30 min free teleop | trip force ≤ OMX baseline force measured the same way (if the OMX rig is available) else ≤ 15 N at the claw; trip latency ≤ 150 ms + debounce; **0 false trips in 30 min** | V1 follower + leader |
| **B11** | `b11_radio_jitter.py` (2) | Loop jitter with radio on | `bench` firmware, phone connected and subscribed, 1 h; and advertising-only 1 h | P2: cycle-start jitter p99 ≤ 0.5 ms, 0 missed cycles | HAT `bench` |
| **KIT-ASSEMBLY** | `KIT-ASSEMBLY.md` + `vr_checks.py --kit` (2, B11) | A new kit set up per owner R1 | SW1 in the set-up position → `feetech_provision.py --arm v1` over the HAT's servo USB socket (the schematic's `Type_C1`) → esptool flash over the ESP32 socket (`Type_C2`) of the current pilot release asset, or, before `PILOT-FW-1`, of the reproducible `prod` build of the current tree → SW1 to the ESP32 position, glued → the arm link's discovery. Revision 7 (the schematic, main spec §6.2): supply only through the XT60 with the inline fuse (the 5.5 × 2.5 mm jack and the screw terminal are live too, in parallel, and stay empty); the RS-485 terminal empty; the HAT not mounted on a Raspberry Pi | the probe after gluing is `ok`, HELLO_ACK shows the flashed build, the servo socket now answers nothing (`port_silent`) | one new kit |
| **PILOT-FW-1** | `sign_release.sh --channel pilot` + the arm link's `firmware_update` (B10's `dfu.py`; release gate after B18 and `OWNER-FW-CI`) | The release key's first use | the owner signs the first pilot image (`--channel pilot`, every `PilotGate` check passed); a HAT set up per KIT-ASSEMBLY with the previous reproducible `prod` build takes it as a normal update (DFU through the arm link, DFU_CONFIRM); then the owner uploads the asset | the pilot's build number exceeds every build number in the KIT-ASSEMBLY records (else those kits would refuse it `downgrade`); the update verifies, confirms and survives a reset; HELLO_ACK shows the pilot build number; `SIGNED-MANIFEST.json` committed with the unsigned reproducible hash; the uploaded asset's sha256 equals `signed_sha256` | HAT + V1 |
| **LEADER-LIMP** | `leader_limp_check.py` (3, B11) | The leader is structurally limp (owner Q-B2) | The built O4 leader (`LEADER-DESIGN-O4.md`; no stand-in second V1, owner 2026-12-12) alone on its own plain adapter with its own 6 V supply, follower disconnected, the leader laid on the table (C001's register and hand checks also in LEADER-SAMPLES before the build). After provisioning `--role leader`: power-cycle its 6 V supply; READ registers 16 and 48 of ids 11–16. Then, one servo at a time, with `BenchBus` (bench only — the product's arm link never writes the leader): seed `Goal = Present` (the driver's seed rule), `Torque_Enable 1`, the operator moves that joint by hand through its window at a prompt while `Present_Position`/`Present_Load` are logged at 50 Hz, then `Torque_Enable 0` | registers 16 and 48 read 0 on all six; with `Torque_Enable 1` every joint follows the hand through ≥ 80 % of its window with abs(`Present_Load`) ≤ the limp noise floor measured with `Torque_Enable 0` + 2 % and no felt resistance (operator confirms) — **fail → decided fix:** (a) a joint holds against the hand with `Torque_Enable 1` → the servo firmware does not treat a zero torque limit as "no output": keep register 16 = 0 (harmless), withdraw "structural" from D-B20, the leader rule rests on `Torque_Enable 0` + `leader_torqued` alone, and tell the owner; (b) register 48 ≠ 0 after the power cycle while every joint still follows the hand → register 16 alone caps the output: the arm link's fingerprint drops its register-48 check (`torque_limit_ram`) and B11 drops the power-cycle line | the built O4 leader + its plain adapter, 6 V |
| **LEADER-SAMPLES** (new, owner 2026-12-12) | procedure through B02's `BenchBus`, recorded with `vr_checks.py --manual` (3, before the leader's CAD) | The owner's leader servo, ST3215-C001, before a leader is built (`LEADER-DESIGN-O4.md` revision 3, §3.2) | 2 × ST3215-C001 and one of the follower's 12 V STS3215 parts on the leader's own adapter at 6 V, about an hour: the label; PING and Model_Number (register 3); `Max/Min_Voltage_Limit` (14/15) of a C001 next to the follower part's; the firmware version; the rest of registers 0–86 (B9 style: factory `Protection_Current`); `Present_Voltage` (62) at 6 V — again with all six of the leader's C001 on the supply once they arrive; 10 min of SYNC_READs at 100 Hz through the adapter at 6 V — again with all six; backdrive feel by hand at each joint position (breakaway torque with torque off, a spring gauge on a 100 mm arm, 5 readings each way, judged for the base, wrist and claw turned directly by hand and joints 2/3 through the arm); PING/READ/SYNC_READ at 1 Mbaud through `leader_bus.py`'s allowlist and the provisioning tool's writes read back; 4096 counts per output turn; LEADER-LIMP's register and hand checks. No destructive 12 V step (C001 is a 7.4 V part) | Model 777 (PLAUSIBLE, confirmed here); 4096 counts per output turn; registers 16 and 48 read 0 after a power cycle and each joint follows the hand; 0 failed reads in the 10 min; recorded: the breakaway torques (the friction budget, LEADER-FEEL's forecast), the voltage-limit registers beside the follower part's (whether B11's voltage-class check exists) and `Present_Voltage` at 6 V — **marginal at 6 V (the bottom of C001's stated 6–7.4 V) → the owner decides:** a regulated 7–7.4 V supply on the same barrel plug | 2 × C001 + one follower 12 V part + a plain adapter, 6 V supply |
| **LEADER-MASS** (new) | procedure (3) | The printed leader's mass | weigh each printed link with its servo | ≤ 0.35 kg beyond the elbow, ≤ 0.45 kg beyond the shoulder; the springs' k·a·b re-computed from the weighed masses | the built O4 leader's parts |
| **LEADER-BALANCE** (new) | procedure, recorded with `vr_checks.py --manual` (3) | The counterbalance | springs off: hold each of 10 poses with a spring gauge at the wrist and record the holding force; springs on: move each spring's anchor along its hole row until the force is minimal | the tuned residual ≤ 0.05 N·m at joints 2 and 3 over the 10 poses | the built O4 leader |
| **LEADER-FEEL** (new) | procedure (3) | How easily the leader turns | a spring gauge at the handle and at the claw tab, each joint moved alone, 5 readings | ≤ 3 N per joint at the handle, ≤ 1 N at the tab — C001's 1:345 (PLAUSIBLE) on every joint is the risk, above all at the base, wrist and claw — **fail → the owner decides** (his option: removing the gears, SO-100's method, `LEADER-DESIGN-O4.md` §3.1; the default stays „gears in"; then LEADER-STAY again, which a gearless leader must pass on its springs alone) | the built O4 leader |
| **LEADER-STAY** (new) | the arm link's leader reads, logged (3) | Released, it stays where it was left | release at 20 poses (the holder at HOME, the zone's corners at grasp and hover height, the outer edge, upright, the claw horizontal); log 10 s each | drift ≤ 0.02 rad per joint in 10 s, speed ≤ 0.01 rad/s after 1 s (5× under the stillness bar), never a sag — **fail → decided fix:** re-tune the springs (hole rows); a claw drooping from horizontal → a torsion spring at joint 4; the springs failing → the overhead spring reel (`LEADER-DESIGN-O4.md` §5.3); with C001's friction it may instead show the springs can be smaller (the bench decides) | the built O4 leader |
| **LEADER-MAP** (new) | procedure with the arm link's leader reads and the follower's STATE (3) | Mapping accuracy, leader against follower | leader and follower (limp) in the same three pose fixtures (the jig, the HOME holder, a far block); the leader alone in its holder | mapped leader − follower ≤ 0.02 rad per joint (≈ 8 mm at 0.4 m); the holder reads HOME ± 0.05 rad (the „Leader prüfen“ tolerance) | the built O4 leader + the HAT follower |
| **LEADER-SEAM** (new) | procedure in teleop (3) | The seam fix of B14's fix round on the real leader | in teleop, lay the leader forward onto its joint-2/3 stops, the follower at HOME, a hand on the 12 V switch | the follower follows to ≤ 2.94 rad and never steps back toward 0 | the built O4 leader + the HAT follower |
| **LEADER-GLITCH** (new, owner O4 Q4) | the arm link's leader reads, logged (3) | How often a real leader read fails, arrives corrupt or jumps | 2 h at 100 Hz: at rest, slow moves, fast flicks, the USB hub loaded by both cameras; log failed reads, bad checksums, missing servos and every read-to-read jump > 0.1 and > 0.5 rad | no bar: a record; the owner decides from it whether the relay gets a glitch rule (dropping a reading that jumps > 0.5 rad in 10 ms) | the built O4 leader, the kit hub with both cameras |
| **VR1 / VR3 (leader)** (new) | `vr_checks.py` (3) | Order and signs of the leader | VR1 and VR3 on ids 11–16 | all match | the built O4 leader |
| **V1-LAG** (B12 V1) | `b12_teleop_lag_v1.py` (3) | V1 teleop lag through the PC | as OMX-LAG on the slowest available Windows 11 laptop (record its specs), app minimised | V1 median-over-joints lag ≤ OMX median + 15 ms (proposal) — else the O8 trigger | V1 pair + slow laptop |
| **B13** | `b13_windows_soak.py` (3) | 2 h Windows soak | app minimised, teleop and idle phases; counts link stalls > 100 ms, COM disappearances, selective-suspend events, `link_lost`/`teleop_lost` | 0 COM disappearances; stalls > 250 ms ≤ 1 per hour | slow laptop |

### 2.1 Motion gates G-EXEC-V1 (revision 6, owner 2026-12-02, MD4/MD14; research §6)

On a real, assembled V1 with the `bench` firmware (B09), per servo model (STS3215 joints 1/4/5, STS3250 joints 2/3) —
except X7, which runs on **today's** product. **X1 comes first and is the precondition** of every decision that
follows it (MD5's `Acceleration` 254, MD6's tracker switch); the research plans X1, X8 and X7 for one bench session,
but X7 does not wait for the firmware (MD14: measure it on today's V1 now). Every simulation number a bar refers to is
the research's (`docs/specs/2026-12-02-smooth-motion/`); "`vc` / `none`" are the two planner models.

| Gate | Test | Pass bar / decision | Runs with |
|---|---|---|---|
| **X1 planner identification (precondition)** | 100 Hz goal ramps at 0.5/1/2/3 rad/s with `Acceleration` 0, 50, 150, 254; 0.1 and 0.5 rad steps; a re-target mid-motion; at several poses. Revision 7: first read and record registers 21–27, 37–39 and 84–86 of every servo (B9's dump); `Acceleration` 0 runs under `Acceleration_Multiplier` (86), and `Maximum_Acceleration` (85) may cap the register (LeRobot raises it to 254 on its SO followers) — if 85 reads below 254, the 254 ramps are repeated with 85 set to 254 (bench only, restored after) | classify `vc`-like (lag ≈ v/2A + loop) or `none`-like (lag independent of the register) within ± 10 ms, and name the register that bounds the planner (41 or 85); refit `sim/servo.py` and re-run the research's §2.2 comparison. Decides MD5 and MD6 (a 254 decision then states whether 85 must be provisioned too — a provisioning change, ask-first) | B09 (`bench` image) |
| X2 inner loop | `fit_servo.py` on bench data at P 32 (the factory value, read back), on the assembled V1 at three poses (gravity), not a loose servo; revision 7: the same runs once more at P 16 — LeRobot's SO-follower setting, under which the SO-100 data the research fitted were most likely recorded — as a recorded comparison, no bar | validation rms ≤ 8 ticks (at P 32) | B09 |
| X3 replay parity | 10 teleop episodes through the chosen executor, their actions replayed as inference rows through the cloud schedule | inference-vs-teleop rms ≤ 5 mrad per joint, lag difference ≤ 10 ms; re-derive the per-joint tracker limits from these recordings (MD8) | B17 (needs a leader, O4) |
| **X4 discontinuities (decides the tracker under `vc`)** | first action 0.5 rad away; a 0.1 rad blend step; the first row after a 1 s hold; a +1 rad model jump — the board generator at X1's register (E0), and with `BP_TRACKER` (E2) | encoder-derived peak acceleration ≤ 1.3 × the bound (E0: the register's A; E2: A_j), no overshoot > 10 ticks, no audible knock. If E0 fails, the tracker goes on; if it passes, X11 and X12 decide (MD6) | B09 |
| X5 stops | HOLD_COMMANDED at the chosen register and the tracker brake, from 1, 2, 3 rad/s per joint | distance ≤ 1.3 × the research's §2.6; no swing-back > 10 ticks; the owner sees both columns | B09 |
| **X6 stalls and link loss** | B4, B5; a 0.25 s relay stall and link loss at speed | swing-back ≤ 3 ticks (4.6 mrad) per joint; travel ≤ 1.3 × the research's §2.5; `setpoint_lost` at 1.0 s ± 1 cycle | B09 (the relay stall with B14's relay) |
| **X7 programs vs the tower — on today's product** | the legs of the research's `sim/program_path2.py` at tempo 1 and 2 on today's V1 driver (WSL product), driven through the product as a Roboter-Studio Blockly program (`x7_legs.json`: „Grundstellung", one „Solange sichtbar" pass over an empty table — its retreat is the observation-pose leg, which no text-API call takes —, the claw open/closed, „bewege zu" hovers at the research's targets) so every leg passes the product's own guards; `x7_record.py` (rclpy, `docker exec` in `physical_ai_server`) records `/leader/joint_trajectory` and `/joint_states` — **50 Hz** (revision 7: today's driver reads at `LOOP_HZ` 50 and owns its bus; the research's "100 Hz" cannot be had there), interpolated to 10 ms with the bound a·Δt²/8 reported (≈ 1.5 mrad at 30 rad/s²); `x7_analyze.py` (offline, the release's server image) computes `d_min` and `sweep` per leg exactly as `program_path2.py` does (`TowerGuard.margins`, nominal frames, contract-place tower). Revision 10, as built (B02, `5040a007`): a new leg begins at the first rail message whose arm points leave the previous leg's straight joint-space line or run back along it, and `d_min` is also reported on a 1 ms refined grid around the binding point (the 10 ms grid can step over it on a fast leg); an executed path equal to the commanded one reads 0 only to that resolution (`sweep` ≤ 0.5 mm). Reviewer E's D2: today's driver applies each 1 s chunk's first point at once, so X7 on today's product includes those joins unless the fleet's F2 (every chunk after the first starts at the previous goal, t = 0) is on the rig; the record names the release it ran on. Procedure: kit installed, a valid arm check (or the camera-only record, noted), run bar tempo 1, then 2; owner's hand near the 12 V switch | `d_min` ≥ −1.0 mm and `sweep` ≤ 13 mm on every leg (predicted under `vc`: tempo 1 passes, tempo 2 fails). Else ask first: a tempo cap near the tower, MOVING at `Acceleration` 254 (after X1/X8), or a dynamics term in the tower guard's allowance (a Rule §2 change) | B02's toolkit on the pilot V1 + tower kit, now (MD14) |
| X8 noise and heat | 30 min teleop at Acc 254 vs 50: microphone at 30 cm, servo temperature; since B11 also every gap in the servos' answers | ≤ 3 dB(A) above Acc 50 at equal speeds; temperature within the rating; `SILENT_GOAL_TICKS` stays while an hour of motion has at most one gap of 40 to 300 ms | B09 (with X1) |
| X9 CPU | `max_cycle_us` with the generator and the tracker (HIL item `cycle-time`, in motion, HEALTH windows without a lost reply) | ≤ 3.0 ms per cycle with fast servos (owner, D-20261223-bench-bars-cycle-and-stream; until then 2 ms, less than the wire's own 2.0 to 2.6 ms) | B09 |
| **X10 backlash and dead zone** (new) | 0.5–5 tick goal steps and a 0.2 rad/s ramp per joint, both directions; revision 7: with `CW/CCW_Dead_Zone` (26/27) and `Minimum_Startup_Force` (24) of each servo recorded (the servo's own dead band, B9's dump) | records the smallest step that moves the encoder and the ramp's following error; if > 2 ticks, the tracker's small signals are below the servo's resolution — the dead zone goes into `sim/servo.py` (and appendix protocol §9.2) | B09 |
| **X11 collision residual under the executor** (new, critic M8 a) | B6's soak (0 false trips) and B16's thresholds re-run under the configuration that ships (the register table, `BP_TRACKER`); revision 10 (owner N7 and M5 = (a), reviewer E's BC-6): under the residual, every moving arm motion — programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides — in **180 legs, one per class below, 0 false trips in every class** (owner M5 = (a), 2026-12-11; the counts are this spec's): 50 program contact legs (composite „Greife" on the 30 mm cube, a descend to the mat, a Position taught touching the table, „ablegen bei"), 20 program transit legs („bewege zu" between Ziele, the observation-pose leg), 20 jog moves (joint, Cartesian, „fahre dorthin" to a table Ziel), 30 replays of recorded takes at the run bar's tempo 1 and 2 — at least 15 of them HAND-GUIDED takes with contact (the claw pressed onto the mat, an object pushed along the table) —, 20 manual home glides from poses spread over the zone (some close to the table), 20 activation home glides from limp poses (the laid-forward poses of D88 among them) and 20 sync glides with the leader in varied poses (the built O4 leader: no stand-in, owner 2026-12-12, §4.1); plus a spring-gauge fingertip and pinch force at `Max_Torque_Limit` 800 for joints 2–3 | B6's and B16's bars unchanged; a configuration change re-runs them. Revision 10: 0 false trips on all 180 legs → PROGRAM joins the compiled scope (main file B16); one false trip in any class keeps it out (no partial scope); the forces are recorded. Simulated, the acceleration the residual sees while armed (|ω| ≤ 0.05 rad/s) in teleop is 6.8 (Acc 50), 16.6 (Acc 254), 29.1 rad/s² (tracker) under `vc`, and at an inference far start under `none` 45 without, 6.5 with the tracker | B16 |
| **X12 leader noise and relay timing** (new) | the real leader at rest and moving, the relay's delivery jitter on the slowest supported laptop; revision 10 (OD-E4, reviewer E's BC-4): the relay period and the board's arrival phase for B14's two tick sources (`TimerTick`, `StateTick`) side by side, 10 min each, app minimised, STATE at 100 Hz and IPC traffic on | revision 10 (BC-4, reviewer E's bar): the tick source with p99 period error ≤ 2 ms AND at most 0.1 % of board cycles receiving 0 or 2 new frames over the 10 min ships as `RELAY_TICK`; both pass → the timer stays; neither passes → the variant with the lower count of such cycles ships and the owner is told (OD-E4); also recorded: the PREPARE speed estimate (main file B14 C2) for the real leader at rest on the table and held still by a student's hand, from which `LEADER_STILL_RAD_S` and `LEADER_STILL_WAIT_S` (spec C C5-02) are set and signed; sets the relay's `v_ff` EMA (0.5 or 0.25) and checks the 30 ms TELEOP rule (no BRAKE in ordinary teleop); a leader quieter than 1 tick is MD6's condition for the tracker under `vc`; 2026-12-24: also recorded (`answers`), how late the leader's answers come, for `ANSWER_LATE_S` and `CHECK_PATIENCE_S` of the arm link: twice the latest one, and twice all lateness of any 2 s, must fit; one reading without a servo leaves both open | B17 (with V1-LAG) |
| **X12b a PC that stands still while a hand leads** (2026-12-27, C5-02; with X12, the leader and somebody beside the arm) | a hand leads at an ordinary speed, the PC (robot tier and arm link) stands still for 0.5 and for 0.9 s; once without and once with the tracker; and the leader is let go in the stretched pose, 30 cm high, over a free table and over a cube | records how fast the claw then goes and how far, and the word of the person beside it: did it frighten them? No bar: the owner gives their word on the leader with these numbers, before leader control goes to a school. Beside it: how often a teleoperation ends by itself; with simulated servos, a hand at 4 rad/s and 5 % of their answers lost once in 28 minutes, at 10 % three times. On the simulated servo, without the tracker: 0.52 and 0.66 m/s against 0.32 when led (`docs/KNOWN-ISSUES.md`, „The leader leads“) | X12's sitting, by hand; no program of its own yet |

Only hardware can tell the real planner (X1), the inner loop under gravity (X2), backlash and the dead zone (X10),
noise and heat (X8), real contact forces, the real leader (X12) and whether the SO-100 envelope fits the V1's students
(X3). Each result is a bench record (§1.1); the owner's sign-offs of MD5 and MD6 cite them.

---

## 3. Windows spikes

### 3.1 Spike record (`native/spikes/windows/schema/spike-record-1.json`)
```json
{"schema": "edubotics-spike-record/1", "spike": "S1", "record_id": "S1-<github|schoolpc>-<yyyymmdd>-<n>",
 "context": {"kind": "github|schoolpc", "runner_image": "windows-2025 <ImageVersion>|null",
             "os_build": "10.0.xxxxx.yyy", "edition": "…", "user": "ebspike1", "user_is_admin": false,
             "integrity": "Medium", "python": "3.13.x", "commit": "<sha>", "defender_realtime": true},
 "checks": [{"id": "S1.connect_loopback_engine_port", "expected": "refused", "observed": "refused",
             "detail": "WinError 10013"}],
 "metrics": {}, "verdict": "pass|fail", "failed_checks": []}
```
A record with `user_is_admin: true` or `integrity` ≠ Medium is invalid (the spike proves nothing about schools).

### 3.2 Harness
- GitHub: `native/spikes/github/windows-spikes.yml` staged onto a `spike/*` branch by
  `native/spikes/github/stage_workflow.py`, which writes the repository's current action pins (revision 9; main
  spec §3.4); jobs `platform`,
  `stack`, `sandbox` on `windows-2025`, each gated by the branch prefix; `actions/setup-python` 3.13 for the harness
  only (the spikes use their own pinned runtimes where the spike is about the runtime); artifacts kept 3 days.
- `run_as_standard_user.ps1 -Group <g>`: creates `ebspike1`/`ebspike2` (random 24-char passwords, masked), grants them
  read on the checkout and write on `spike-records\`, registers a scheduled task per spike (revision 9: `Register-ScheduledTask -User … -Password …
  -RunLevel Limited` — no `-LogonType Password` form takes a password), runs it, waits (timeout per spike), collects records, deletes the users. Every spike's first
  check is `standard_user` (not in an enabled Administrators group, Medium IL; revision 9: a UAC-filtered
  administrator — Administrators deny-only at Medium IL — is refused too, and every GitHub job first runs
  `spike_common.py gate-self-test` as the runner's administrator, which must refuse, review CI-15). Records never
  carry an account, computer or domain name, an FQDN or a UNC path (review CI-16).
- School PC: `schoolpc/run_all.ps1` from a zip, started by the owner logged in as a standard user (no admin at any
  step); writes records to `%LOCALAPPDATA%\EduBoticsSpikes\`; the owner copies them back.

### 3.3 Spikes: what, where, pass, and the decided fix for each failure
**Revision 7 (seam SB2, 2026-12-06):** S1–S5 and S-J are spike results, never the product's rules. Spec C's C6-02 and
C6-03 decide the product's sandbox and win where a decided fix below differs; the S1 and S3 fixes below say so where
they did. S4 runs `code_rpc` OUTSIDE any container, so it proves the pipe adapter, not the sandbox.
| Spike | Proves | GitHub part | School-PC part | Pass | Failure → decided fix |
|---|---|---|---|---|---|
| **S1** | CPython 3.13 embeddable in an AppContainer | all checks | all checks | imports ok; loopback/internet/user files/engine process refused; run pipe opens; `sys.monitoring` present; start latency recorded. **Coordinator decision 2026-12-11 (the owner's runas logic):** on GitHub, where session 0 may have no named-object path, an `open_run_pipe` left unproven there does not fail S1; the school-PC run must judge it | python.exe does not start → grant RX to the AppContainer SID (and `ALL APPLICATION PACKAGES`) on the runtime folder, re-run; loopback reachable → recorded, never accepted for the product (revision 7, seam SB2: spec C's C6-03 refuses loopback to a student process, failing test `test_a_student_process_cannot_reach_loopback`; its fix is decided there); internet or Documents reachable → retry as LPAC; still reachable on both contexts → O11 (owner) |
| **S2** | JVM + javac in an AppContainer | all | all | `javac` errors are real text; JIT active; no hsperf/tmp failure | start failure → `-Djava.io.tmpdir`, `-Duser.home=<run dir>`, `-XX:-UsePerfData`, `-XX:+DisableAttachMechanism`; JIT failure → never set ACG; else `-Xint` with timing recorded → owner if slower than 3×; Win32k lockdown breaks → keep it off |
| **S3** | Job limits, nesting, kill-on-close | all | all | each limit trips; children die with the broker; a 30 Hz tick in a separate process stays within ±2 ms p99 under the CPU cap | per-process memory limit ineffective → job-wide `JOB_MEMORY`; nesting with UI limits fails → recorded; the product keeps every `JOB_OBJECT_UILIMIT_*` and creates the broker with breakaway, owning its own kill-on-close job (spec C C6-03's alternative; revision 7, seam SB2); tick budget broken → lower CPU cap + BELOW_NORMAL; kill-on-close fails → the host holds the job handle |
| **S4** | `code_rpc` over named pipes (revision 7, seam SB2: outside any container — it proves the adapter; spec C's C6-02 proves `code_rpc` inside the AppContainer) | listed subset of `test_code_rpc*.py` + `test_code_program_stop.py` through `pipe_socket_adapter.py` (count recorded) | — | subset green; `CODE_STOP_DEADLINE_S` holds | fix the adapter's timeout semantics (overlapped I/O); re-derive the deadline |
| **S5** | Escape matrix | all 8 attempts | all 8 | every `escape`-class attempt refused; `enumerate_pipes` (class `information`) recorded only (FX-E9). **Owner decision 2026-12-11:** on GitHub (session 0, no desktop) `shellexecute_runas` alone may stay unjudged — `unproven_no_desktop`, marked „decided on the school PC" — and only when the session-0 broker control proves there is no desktop: the broker's own runas outside the container failed with ERROR_CANCELLED or ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION (1459, what GitHub's session 0 answered in sandbox run 48867783949; coordinator decision 2026-12-11 under this owner decision) and the probe inside failed with one of the two as well; an access denial inside stays refused; the school-PC run must judge runas, and every other unproven or errored attempt keeps S5 from passing | an `escape`-class success confirmed on both → O11 (owner); `enumerate_pipes` succeeding is recorded, never escalated (listing names grants no access; the IPC has no name anyway, D-B21) |
| **S-J** | jlinked JDK | size + SmokeMain | — | size recorded; SmokeMain passes inside the AppContainer | missing module → add it to `--add-modules`, re-run |
| **S7** | Curated lock + LeRobot writer on Windows | spike lock install (`--require-hashes --only-binary :all:`), `python -X importtime` of the recorder/Daten closure, `av.codec.Codec('libx264','w')`, a LeRobot-only 2-camera writer smoke (create, add 300 frames, save, finalize, load, decode), and an attempt at `record_fsm_smoke.py` whose blocking imports are recorded | — | the first three green | an import fails → record the module; fix by pin or shim (spec C); no libx264 → licence-reviewed alternative (owner); writer smoke fails → blocker for spec C's recorder |
| **S8** | Installed size | full and with `torch/lib/*.lib` + `torch/include` stripped | — | sizes recorded; S7's writer smoke still passes stripped | stripping breaks → keep that part |
| **S9** | Paths | `dataset_paths.confine` (read-only use) with `C:foo`, `\\?\`, `NUL`, `file.mp4:stream`, 8.3 names, junctions (`mklink /J`), a 250-char root; PyAV/pyarrow open/write | — | refused or handled, no data loss | a case passes `confine` wrongly → test case for spec C's fix; MAX_PATH failures → short root `%LOCALAPPDATA%\EB\d` + a name-length guard (spec C) |
| **S10** | Daten swaps under Windows file semantics | `daten_smoke.py` with a spike-local `fcntl` shim (`msvcrt.locking`), a concurrent reader holding an mp4, Defender on | same | no corrupted swap; leftovers logged | swap fails on open handles → reader quiescing + retry/back-off (spec C portability layer); data loss → blocker for Daten |
| **S11** | Timers; one monotonic clock across processes | `time.sleep`, `Event.wait`, high-res waitable timer (ctypes `CREATE_WAITABLE_TIMER_HIGH_RESOLUTION`) at 33.3 ms and 10 ms; with/without power-throttling opt-out; a 20 Hz timer next to a CPU-bound thread (the heartbeat case, §8.5 of the main spec); **cross-process bracket test**: a child returns `time.monotonic_ns()`, the parent brackets it with its own before/after stamps, 10 000 round trips; **full-pipe heartbeat**: the §8.9 mailbox client over a pipe end inherited from the parent to a peer that never reads — 2 000 `heartbeat()` calls timed, then the peer killed (main spec §12 P35 is the POSIX leg); **pre-connected IPC (FX-E1)**: `multiprocessing.Pipe()` ends handed to two children through `STARTUPINFO.lpAttributeList['handle_list']`, the parent closing its copies; a silent child; a third process (`ebspike2` too) looking for anything to connect to (main spec §12 P41 is the POSIX leg) | plus a window minimised / occluded (EcoQoS) | 30 Hz and 100 Hz within ±2 ms p99 with the chosen primitive; the 20 Hz timer never gaps ≥ 0.5 s; **0** child stamps outside the parent's bracket; `heartbeat()` p99 ≤ 100 µs and max ≤ 1 ms with the pipe full, `False` within 100 ms after the peer dies; the inherited end works in the child, a silent child costs only the 2 s handshake, EOF within 100 ms of a peer's death, nothing for a third process to open | choose the primitive that passes; minimised throttling → opt-out (both bits of main spec B14, state 0, read back; revision 7, seam SB1) + MMCSS; if nothing passes → the relay tolerates it (board timestamps; B5 bars) and the owner is told; bracket violations → the arm link sends an explicit clock-offset estimate (I_HELLO_ACK + periodic ping) and §8.7's leader mapping becomes offset-corrected; `heartbeat()` over its bound on Windows (it never touches the pipe, so only the slot lock or the GIL can delay it) → the slot becomes a lock-free attribute swap (atomic under the GIL) and the writer wakes on a semaphore; re-run; the inherited pipe end unusable in a child (handle inheritance blocked by policy) → REVIEW-B2's fallback, a named pipe the arm link creates itself with a logon-SID-only DACL, `PIPE_REJECT_REMOTE_CLIENTS`, one instance and a ≤ 2 s handshake per connection (B05's `pipes.py` SDDL pattern), and the owner is told |
| **S12** | Session cookie | loopback HTTP + WS spike server; same user with/without cookie; `ebspike2` connects | same | no-cookie and second user get 401, no data | fix the server; must pass before spec C ships |
| **S13a** | CH343P binding without admin | — (no USB on runners) | plug HAT (both ports) and adapter as a standard user, online and offline; record driver (usbser vs CH343SER), COM appears, the school's device-install policy | COM appears without admin | blocked by policy → IT allowlist `USB\VID_1A86&PID_55D3` (as today); WCH driver installed → S13c on both drivers |
| **S13b** | = B3 | — | B3 as standard user | B3 bar | resets with deasserted lines → owner decides: accept (adopt-and-hold) or a hardware mod |
| **S13c** | Latency | — | as table §2 | p99 < 5 ms | raise/lower baud; batch frames |
| **S16** | MSMF in `opencv-python-headless` | `cv2.videoio_registry.isBackendBuiltIn(cv2.CAP_MSMF)` (corrected 2026-12-24: `getBackends()` contains it in the headless build too) | today's capture parameters (`win_camera.open_scene_capture`, read-only use) with a real camera | backend present and capture works | missing → the capture process ships `opencv-python` (spec C) |

(No S14: the WSL-export spike was dropped with the data import, owner Q-C3, 2026-11-25.)

**Revision 10 — the GitHub runs (2026-12-11).** Run 2 (`spike/platform-20261211-2`, `spike/stack-20261211-2`; runs
48808971248 and 48808977108; image `windows-2025-vs2026 20261207.335.1`) passed S7, S8, S9, S10, S11, S12, S13a and
S16, every record valid; the records and `DECISIONS.md` are on `fix/native-spike-harness` (`0b1940e3`, PR #108, not
merged when this was written). Run 1 produced no valid record (the `windows-2025` label now serves `win25-vs2026`,
which the harness did not name; fixed in `c8386b6d`) and found two real issues, both fixed before run 2: **S9** —
`dataset_paths.confine` accepted `<dataset>\NUL` and `<dataset>\CON` (device names that resolve below the root but
open the null device and the console); `confine` now refuses a component below the root whose base name is a Windows
device name (CPython 3.13's `os.path.isreserved` table), on Windows only (spec C's C5-05 keeps it). **S12** — the
spike expected `0.0.0.0:P` and `[::]:P` to fail beside our exclusive `127.0.0.1:P`; Windows lets them bind. The
spike now judges what the server must hold: nobody can take `127.0.0.1:P`, and wildcards held and listening by
another account receive none of its requests. Recorded too: `localhost` tries `::1` first and a foreign `[::]:P`
listener receives that connection — hence the host navigates to the IPv4 literal only (spec C Appendix 4 B2). The
school-PC runs (B04 acceptance 4) are still the owner's. Before spec C's C5-00 merges, S7 runs again on a
`spike/stack-*` branch with C5-00's engine lock (LeRobot 0.6.1, the native recorder's version under the amended Rule
§5) as its input; spec C names that record `B-S7-061`.

**Revision 10 — the camera checks (reviewer A, `VERIFY-DATA-A-cameras.md` §5).** S16 stays the confirmation that
MSMF captures in the full `opencv-python`; its harness (`native/spikes/windows/s16_msmf.py`, its `PROBES` rows) takes
reviewer A's checks as rows `--spike S-CAM-n`, school-PC part only: HC-1 format census (S-CAM-1), HC-2 the MF sample
time as a diagnostic only (S-CAM-2: no stamp switch follows from it), HC-3 colour (S-CAM-3), HC-4 topology
(S-CAM-4), HC-5 identity and failure causes (S-CAM-5; today's 2.41.9 is expected to fail it, MA-1), HC-6 CPU
(S-CAM-6), HC-7 latency (S-CAM-8), HC-8 dim room and 50 Hz flicker (S-CAM-9), HC-10 WebView2 and iPad (S-CAM-7);
HC-9 is the Pi's (the fleet). Their bars are reviewer A's table; spec C's C4-10b and C4-10c name which decide what
(the Media Foundation reader becomes the default only after HC-1, HC-2, HC-4, HC-5 and HC-8 pass). HC-5's bar, with
C4-10b's rebinding rule (fix round): never another camera's picture in a role; a camera replugged into the SAME port
is back within 5 s; replugged into ANOTHER port (a webcam without a serial number comes back under a new device link)
it is back within 5 s when it is the only unbound device with its role's VID, PID and friendly name, else the role
stays empty and spec C's `CAPTURE_REASSIGN_DE` appears within 5 s.

Every row's result goes to `native/spikes/results/<context>/<spike>.json`; `native/spikes/DECISIONS.md` lists, per
failed check, the fix taken from this table (or the O11 escalation) and the re-run record id.

---

## 4. O4 (lighter leader) and O5 (wrist camera): what software needs, and the interim

### 4.1 O4 — the leader design must deliver to software
servo model(s) and their Model_Number (register 3) → `LEADER_ACCEPTED_MODELS`; confirmation that they speak STS/SMS
(little-endian, sign-magnitude, 4096 ticks/rev, 1 Mbaud) or a protocol note; 12 V; per joint: zero (jig) definition,
direction, gear ratio to the follower joint, travel window → the leader spec in `arm_spec.py` (windows for the
fingerprint, the `mapping.py` table `offset, sign, ratio`); the claw handle → a 16-point leader-angle → `RL_joint`
table (0 = closed … 0.90 open command; the recorded action may exceed 0.90 only if the follower window allows,
clamped at send); ids 11–16, `Return_Delay 0` and `Max_Torque_Limit 0` (structurally limp, owner Q-B2) at
provisioning (`--role leader`), so the chosen servo model must honour `Max_Torque_Limit`/`Torque_Limit` 0 as "no
output" (LEADER-LIMP repeated on it); a plain Bus Servo Adapter (A).
~~Interim: a second V1 on a plain adapter, provisioned `--role leader` with the follower windows, identity mapping.~~
No interim: the owner wants no stand-in second V1 for now (2026-12-12).

**Delivered 2026-12-12 (owner O4; `LEADER-DESIGN-O4.md` revision 2; main file §17).** Servo model: Feetech STS3215,
**ST3215-C001 on all six joints** (owner, revision 3: „note down for the leader only C001 servos"; it supersedes
revision 2's C044/C046), Model_Number 777 PLAUSIBLE → `LEADER_ACCEPTED_MODELS` = {777}, confirmed by the sample ping;
STS/SMS as the follower's (Feetech's C001 page: a 12-bit magnetic encoder, 4096 per 360°, CONFIRMED; 4096 ticks per
output turn and 1 Mbaud confirmed by LEADER-SAMPLES); gear ratio 1:345, PLAUSIBLE (not on Feetech's page; SO-101's
shoulder part); **the voltage is the 7.4 V class, not 12 V** (Feetech: operating 6–7.4 V, CONFIRMED; the owner's
supply answer: the leader's own 6 V 2 A supply on a barrel plug, at the bottom of that range, so LEADER-SAMPLES checks
it), with a `Present_Voltage` range 5.0–8.4 V (proposal) checked at provisioning and PREPARE; zero = the follower's jig pose (a printed
leader jig), signs +1 by mounting, ratio 1 → the `mapping.py` table is the identity (plus B14's window-centred
unwrap), the leader windows are the follower's; the claw copies the follower's mechanics, so its 16-point table is
the identity too, with an open stop at ≈ 0.92 rad; ids 11–16, `Return_Delay 0`, `Max_Torque_Limit 0` (the servos
are sensors only, torque off forever); its own Bus Servo Adapter (A). Nothing is stored per kit, and there is no
calibration step (spec C's read-only „Leader prüfen“).

### 4.2 O5 — the wrist camera must deliver to software
UVC with MJPG ≥ 640 × 480 at 30 fps on Windows MSMF (S16); cable route that leaves joints 4–5 and the claw free; mass
and CoM on link 5 → the firmware gravity model's masses (B16 re-fit; **B6 must be repeated with the camera mounted**),
the tower guard's arm model and `V1_LINK_BOXES` (spec C / geometry owners), the clip-on calibration target fit, VG1/VG5
re-measured. Interim: no wrist camera; the tower camera alone; B6 is run without it and marked for repetition.
**Revision 10 (procurement, reviewer A and the camera design):** the camera offers MJPG 640 × 480 at 30 fps (ideally
listed FIRST among its Media Foundation types), has a 4:3 sensor, fixed focus and a small isochronous reservation,
passes S-CAM-1 (HC-1) on Windows before a batch is ordered, and keeps 30 fps beside the tower camera and the CH343 on
the kit hub (S-CAM-4).
**Camera chosen 2026-12-12 (owner): the Innomaker U20CAM 720p; the owner designs its mount.** The procurement rule
above applies to it: whether it offers MJPG 640 × 480 at 30 fps (and lists it first), has a 4:3 sensor and fixed
focus is not checked yet (its 720p name suggests a 16:9 sensor, unverified); S-CAM-1 before a batch is ordered decides it. Its
mount, cable route, mass and CoM on link 5 come from the owner's design (spec C's `O5-geometry`).
