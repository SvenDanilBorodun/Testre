# REVIEW-B — independent review of SPEC B (proofs, firmware, arm link)

Reviewer: independent review architect, 2026-11-27. Read-only on the repository; `main` @ `da5cda9b` (the five
reference files spec B ports are byte-identical to its base `66382d27`: `git diff --stat` is empty).
Reviewed: `PLAN.md`, `SPEC-DECISIONS.md`, `SPEC-B-proofs-firmware-armlink.md` and both appendices in full;
`VERIFICATION.md` §5–§7, `research/02` §2–§4, spec C §2, §3, §12.2 and packages C4-09, C5-01, C5-02, C5-03; the
driver (`feetech_arm_node.py`, `feetech_bus.py`, `feetech_geometry.py`), `tools/feetech_provision.py`,
`capture_timeline.py::ClockMap`, the OMX collision detector and monitor constants.

Labels: **CONFIRMED** = I observed it (command or `file::symbol` given); **PLAUSIBLE** = argued or taken from a
source I did not re-read; **REFUTED** = an observation contradicts the claim. **(S)** marks a fact first found by my
one sub-agent (effort xhigh, read-only); where I re-checked it myself the row says so. My probes are in
`scratch/review-B/` (`guards_probe.py`, `interp_probe.py`, `p12_golden.py`, `qemu_vectors_main.c`,
`qemu_vectors_expected.py`, `repro/`).

---

## 1. Verdict

Spec B is a careful, mostly correct port plan, and its overall architecture is the right long-term one: a small
safety kernel next to the servos, a portable C core proven against today's driver by vectors, a heartbeat that
proves both halves of the engine, stop-and-hold on link loss, and the arm link as its own process. Every number I
recomputed holds (bus timing, golden PROBE bytes, frame sizes, partition table, gravity torques, the 1-tick
interpolation bound, the mutant result), and all re-run probes reproduce.

It is **not yet correct enough to build as written**. Two points would produce a wrong product:

1. The new continuous runaway guard reuses the torque-on predicate. Joint 4's window is 2504 ticks wide, so a
   legitimate far goal (a fast wrist flick in teleop, or a setpoint after a PC stall, which the owner decided is
   "executed as is") makes the firmware switch joint 4's torque off (F-01).
2. The provisioning passthrough can only be unlocked from `LIMP`, but every arm that needs provisioning boots into
   `PROVISION_FAULT` (F-02).

Eight further major points concern the seam and the proof method (goal after adoption, partial reads, host-only
proof of the guards, the named-pipe IPC, wall-clock tests in the shared CI job, flash-time budgets, the passthrough
timeout, hidden work-package dependencies).

On "best long-term solution": most choices are best or acceptable. Four should change before code is written:
the ESP-IDF line (v5.5 is in Maintenance; the same configuration builds on v6.1.1, which I ran), verify-on-boot with
one key for every variant, the named-pipe IPC, and proving the guards only on the host compiler.

---

## 2. Design judgement (main result)

One row per decision. Verdict: **best** / **acceptable** / **should change**. Rows marked *owner decision* or
*conductor decision* judge PLAN.md / SPEC-DECISIONS.md choices.

### 2.1 Architect decisions D-B1 … D-B20

| # | Decision and what was chosen | Strongest alternatives | Verdict | Reasoning (reliability, safety, simplicity, maintenance) | Evidence and sources |
|---|---|---|---|---|---|
| D-B1 | All new code under one top-level `native/` | Separate repository; spread over existing trees | **best** | Additive, no deploy path filter matches it, and the later removal of the WSL stack is one boundary. | CONFIRMED: W2/W3/W4 `paths:` read (`railway-deploy-*.yml`, `docker-publish.yml`); `tools/**` is the one filter B11 touches. |
| D-B2 | Tests of `native/` live in `robotis_ai_setup/tests/test_native_*.py`; C compiled by the tests with `cc` | `native/tests/` plus one bridge file (what spec C does, M1); an own CI job | **should change** (small) | Forced by "no `ci.yml` edit", and running in today's job is right. But the product then has two test homes (B's here, C's in `native/tests`), B's tests must move when the WSL tree goes, and wall-clock tests in this shared job can block unrelated merges (F-07). Keep the tests in `native/tests/` and load them through one bridge file, as C already does. | Spec C §12.2 M1; `ci.yml::python-tests` has `timeout-minutes: 45` (CONFIRMED). |
| D-B3 | ESP-IDF v5.5.6, digest-pinned image; migrate "before end of support" | v6.1.x (In Service); v5.4; Zephyr / NuttX / Rust esp-hal | **should change** | v5.5 left its Service period about 2026-07. Espressif: "Using an 'In Service' version is recommended when starting a new project" and Maintenance is "Recommended for new projects? No". The bootloader flashed at EduBotics stays in the field for the board's life, so the first line chosen matters. I built the architect's own probe project on v6.1.1: the whole `sdkconfig.defaults` resolves (signed apps without secure boot, ECDSA scheme, on-boot and on-update, rollback, `REV_MIN=0`, no BT), the bootloader builds, and the app builds and verifies ("Signature is valid") after one change: `mbedtls/ecdsa.h` no longer exists, the check must use PSA. Staying on ESP-IDF itself is right; the alternatives add risk for a portable C core. | CONFIRMED in the pinned image: `/opt/esp/idf/SUPPORT_POLICY.md`. CONFIRMED: [esp-idf releases](https://github.com/espressif/esp-idf/releases) show v6.1 (27 Aug), v6.1.1 (16 Nov, "Latest"), v5.5.6 (16 Oct). CONFIRMED: my build of `scratch/architect-B/idf_probe` on `espressif/idf:v6.1.1` (`build_exit=0`, app 262 132 B, bootloader 23 456 B; image removed afterwards). |
| D-B4 | Host link 2 Mbaud on UART0 (CH343P), bus 1 Mbaud on UART1, GPIO19/18 | 1 Mbaud or 921 600 host link | **acceptable** | Both divisors are exact (80 and 40). STATE needs 4.7 % of 2 Mbaud. The CH343 side is not exact (internal clock about ±1 %), so 1 Mbaud would give more margin at +0.5 ms per STATE frame; S13c decides. | CONFIRMED arithmetic (`p12_golden.py`). Pins: (S) HAT schematic. CH343 tolerance: (S) datasheet, PLAUSIBLE. |
| D-B5 | 100 Hz loop; SYNC_READ(56, 6 B) every cycle; health round-robin; write only when needed | 50 Hz (driver), 200 Hz; SYNC_READ(56, 15 B) every cycle | **best** | 1.58–2.06 ms of 10 ms on paper, 4× headroom. LeRobot runs 60 Hz from a PC. B1 measures it; the 15-byte shape stays measurable so current can join later. | CONFIRMED: `bus_timing.py` re-run, and recomputed by hand (14 B + 6×12 B + 56 B). LeRobot fps 60: (S) [lerobot_teleoperate.py](https://github.com/huggingface/lerobot/blob/v0.5.1/src/lerobot/scripts/lerobot_teleoperate.py). |
| D-B6 | TRAJ default = today's replace semantics (JUMP); FROM_CURRENT and APPEND opt-in | Splice by default; Klipper-style absolute start times | **best** | Phase 4 must reproduce today's motion first; `start_at_us` keeps the scheduled variant open. | Driver `_trajectory_cb` / `_replace_trajectory` read; P25 re-run (CONFIRMED). |
| D-B7 | Per-cycle command clamp on the board; arm link subdivides at the radian-limit crossing | Clamp waypoints only; send radians to the board | **best** | My independent model: in-band max difference 1 tick; with subdivision 1 tick; without it far more. ("157 ticks" is the architect's sample; mine gave 297. The number is not a bound, the design is right.) | CONFIRMED: `interp_probe.py` (494 500 samples: `inband 1, B_cross 297, C_cross 1`). |
| D-B8 | No per-cycle step-cap refusal on the board | A cap (research 02) | **acceptable** | Parity with the driver; a new refusal is a new Rule §2 guard. Revisit with VR12/B5 data. | Driver `_write_targets` has no cap (CONFIRMED by reading). |
| D-B9 | No per-rig joint-sign override; signs compiled into the arm spec | Keep the env knob | **best** | The knob already required re-provisioning; one less way to run a wrong convention. | `feetech_arm_node._parse_signs` comment (CONFIRMED). |
| D-B10 | No wire switch disables a guard; rollbacks become build variants; CONFIG tighten-only | Runtime disable flags; an owner-signed parameter blob | **best** | A guard a frame can switch off is a guard a bug can switch off. The price (a false refusal needs a new signed firmware) is acceptable for a pilot fleet that updates. | Compare: Dynamixel's bus watchdog is a plain writable register ([e-manual](https://emanual.robotis.com/docs/en/dxl/x/xm430-w350/), CONFIRMED by my fetch). |
| D-B11 | Three variants `prod` / `bench` / `diag`; arm link refuses non-`prod` outside `--bench` | One image with runtime flags | **acceptable** | Right split, but the refusal is a soft check in the arm link, and all three variants are signed with the release key (see D-B12): a signed bench image is a valid DFU payload for a school HAT. | Appendix §8; DFU_BEGIN carries no variant (appendix §3.6). |
| D-B12 | ESP-IDF "signed apps without secure boot", ECDSA V1, verified on update **and at boot**; the same key in every variant; never-downgrade by an NVS counter | Verify on update only (Espressif's default); a separate bench/dev key; Secure Boot with eFuses (owner refused) | **should change** | Espressif on verify-at-boot without hardware secure boot: "doesn't add significant security by itself so most users will want to leave it disabled". Here it costs three things. (1) Every `diag`/`bench` image needs the owner's offline release key, so the key is used far more often and gate `OWNER-KEYS` sits on the first diag flash. (2) The key lives in the bootloader, so it can never be rotated over the air; with on-update-only the key lives in the app and a signed update can carry a new key. (3) Bench images signed with the release key weaken D-B11. Better: `prod` bootloader verifies with the release key if the owner wants unsigned USB flashes refused; `bench`/`diag` HATs run unsigned images (or a dev key). Then a bench image can neither boot on nor be sent by DFU to a school HAT. | CONFIRMED in the pinned image: `components/bootloader/Kconfig.projbuild` (help of `SECURE_SIGNED_ON_BOOT_NO_SECURE_BOOT`). "Secured against remote network access, but not physical access": (S) [Secure Boot V1 doc](https://docs.espressif.com/projects/esp-idf/en/v5.5.1/esp32/security/secure-boot-v1.html). |
| D-B13 | Passthrough unlocked by an ECDSA signature over a board challenge; authority key offline | Provision through the HAT's second USB-C socket with SW1 in the bus position before gluing (no firmware, no key); a physical jumper | **acceptable**, see §4 | Sound in principle. As written it cannot be used on an unprovisioned arm (F-02), its timeout is too short for EEPROM commits (F-09), its nonce is pseudo-random in `prod` (F-15) and it filters by denylist where the driver's own stance is an allowlist. | Appendix §3.5, §5.1; (S) schematic: C1 → CH343 → SW1 position B → bus. |
| D-B14 | The arm link never synthesises a board HEARTBEAT; only HEARTBEATs feed the link watchdog | Any frame feeds it (Dynamixel); arm link heartbeats on its own | **best** | Stricter than every compared system: a live arm link behind a dead or blind engine cannot keep the board fed. P34 re-run. | CONFIRMED: `setpoint_mode_model_probe.py` re-run. Dynamixel "all the Instruction Packet" feeds its watchdog (CONFIRMED by my fetch). |
| D-B15 | Vectors over each guard's full input domain, plus mutants that must fail | Property tests only; sampled grids | **best**, with two gaps | The grid really misses the `>=` mutant and the full domain catches it with 8 mismatches (reproduced). Gaps: the domains stop at the register range although the driver defines behaviour for decoded values outside it (F-18), and the proof runs only on the host compiler (F-05). | CONFIRMED: `guards_probe.py` (73 719 cases, 0 / 8 mismatches; grid 0). |
| D-B16 | German sentences in one table next to the codes; ported ones byte-equal | Sentences in the engine | **best** | One owner, lockstep-tested; fits Rule §1. | Appendix §4.3. |
| D-B17 | Leader bus class has no write method at all, AST-fenced | A convention | **best** | Structural, cannot regress silently. | — |
| D-B18 | The CI question is enforced by a refusal in `sign_release.sh --channel pilot` | Decide now; a normal CI job | **acceptable** | It works, but it is a process gate coded into a signing script. A build job with the reproducibility and map checks should exist before the first pilot image; the gate only guarantees the question is asked. | SPEC-DECISIONS Q-B1. |
| D-B19 | Signing through host `openssl dgst -sign`, espsecure's external-signature path | espsecure `--keyfile`; a PIV token (YubiKey) | **acceptable** | Keeps the key out of the container. Two notes: these signatures are randomised, so the appendix's "two signings give the identical file" no longer applies (F-20); a hardware token (key not exportable, PIN and touch) is the stronger custody. | CONFIRMED locally: two `openssl dgst -sha256 -sign` runs differ (OpenSSL 3.5.6). Token: (S) [Yubico PIV](https://docs.yubico.com/yesdk/users-manual/application-piv/apdu/generate-pair.html). |
| D-B20 | Leader structurally limp: `Max_Torque_Limit = 0`, checked (16, 48, 40) before every PREPARE | LeRobot's way: the host writes `Torque_Enable 0` at connect | **acceptable** | The vendor table confirms the copy 16 → 48 at power-on. Nothing documents what a limit of 0 does, so the value rests on LEADER-LIMP; the spec's fallback is right. A leader is limp at power-on anyway (`Torque_Enable` default 0) and the product has no write path, so this is a second layer. | CONFIRMED by my fetch: [Waveshare ST memory map](https://docs.waveshare.com/Memory_Map_Explanation/ST_Servo_Memory_Map_Explanation) ("Assigned to address 48 torque limit at power-on"). LeRobot `disable_torque()`: (S). |

### 2.2 Work-package approaches

| WP | Approach chosen | Alternatives | Verdict | Reasoning | Evidence |
|---|---|---|---|---|---|
| B01 | One Python schema renders C structs, Python codec and vectors; COBS + CRC-32; libFuzzer | nanopb/protobuf; MAVLink's generator; CRC-16 | **best**, one addition | Stronger framing than Dobot (8-bit checksum), myCobot 280 (none) or MAVLink (CRC-16). CRC-32 gives Hamming distance 5 for a STATE frame. Add a hash of the rendered schema to PROBE_ACK/HELLO_ACK (MAVLink `CRC_EXTRA`, Klipper's dictionary CRC) so two dev builds with one protocol number and different layouts refuse each other. Bootstrap DFU layouts are frozen too early (F-19). | CONFIRMED: golden bytes and CRC (`p12_golden.py`). (S): [MAVLink serialization](https://mavlink.io/en/guide/serialization.html), [Klipper Protocol](https://github.com/Klipper3d/klipper/blob/master/docs/Protocol.md), [Koopman CRC-32](https://users.ece.cmu.edu/~koopman/crc/crc32.html). |
| B02 | Bench driver built by binding the driver's own extracted methods onto a stub | Re-typing the sequence | **best** | The bench energises a real arm with exactly today's bytes. | Pattern exists in `test_feetech_bus.py`. |
| B03 | Diagnostic firmware first; owner signs even the `diag` image | Unsigned bench images | **should change** (follows D-B12) | Also has a hidden dependency on B07's bus codec and fingerprint (F-10), and its reset counting needs care (F-14). | — |
| B04 | Spikes on GitHub `windows-2025` as a scheduled-task standard user, plus a school PC | Self-hosted Windows 11 runner | **acceptable** | Server is not Windows 11; the spec says so and makes the school PC authoritative. The dependency on B03 is unnecessary and delays the spikes PLAN wants in parallel (F-10). | (S) Task Scheduler grants batch logon automatically ([MS Learn](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/security-policy-settings/log-on-as-a-batch-job)). |
| B05 | AppContainer + Job Object spikes; LPAC as fallback; O11 on a confirmed escape | Chromium's restricted token + untrusted integrity; WASM | **acceptable** | Right order of fallbacks. `enumerate_pipes` as a must-refuse check may be wrong, and by itself it is no escape (F-21). | (S) [Chromium sandbox design](https://chromium.googlesource.com/chromium/src/+/main/docs/design/sandbox.md). |
| B06 | Byte-level Feetech simulator, cross-checked against today's driver and tool | Hardware only; QEMU of the full image | **best** | The oracle is validated against the code it replaces. It should also model EEPROM commit delay (F-09). | — |
| B07 | Ported pure guards proven by vectors from the driver | Formal proof; review only | **best**, see F-05, F-18 | — | `guards_probe.py`. |
| B08 | Kernel as portable C11; soft board through `ctypes`; traces replayed under sanitizers | Kernel in its own host process; Renode/QEMU only | **best** | The SITL pattern (PX4, ArduPilot). The sanitised replay solves the ASan-under-Python problem cleanly. The adopted-goal state is unspecified (F-03). | — |
| B09 | Two tasks on two cores, lock-free queue, bus monitor, HIL benches | TWDT alone | **acceptable** | The separate 200 ms monitor is optional: the TWDT API takes milliseconds. It also fires after flash writes outside UPDATE (F-13). | CONFIRMED in the image: `esp_task_wdt.h` (`uint32_t timeout_ms`). |
| B10 | Own DFU into OTA slots, rollback, PENDING_VERIFY confirmed by self-test + first HELLO | Flash through the ROM bootloader (esptool is GPL-2.0; esp-serial-flasher has no Windows host); MCUboot | **acceptable** | Own DFU is the right call (no GPL, no reset lines, A/B rollback, ROM stays as recovery). Open: time budgets (F-08), the build-number field (F-12), and "first HELLO" is a weak confirmation; an explicit confirm after the host has checked build and probe is the usual pattern. | (S) [Memfault DFU cookbook](https://interrupt.memfault.com/blog/device-firmware-update-cookbook); esptool licence (S). |
| B11 | Extend the existing tool: board transport, leader role with one value changed | A second tool | **best** | The byte stream of the follower path is fenced unchanged. Depends on F-02, F-09. | P28 re-run (CONFIRMED). |
| B12 | Bluetooth only in `bench`; design on paper; jitter bench | Build nothing yet | **acceptable** | Measures the one risk (loop jitter) early. The HAT has no LED the firmware can drive, so "identify = LED" is not available (N-8). | (S) schematic. |
| B13 | Probe every `1A86:55D3` port; roles by protocol, never by COM number | Remember ports by the CH343's USB serial number; custom VID/PID | **acceptable** | Probing is unavoidable: the HAT's two sockets and the leader adapter enumerate alike. Cache the last good mapping by serial number and location; add a verdict for "adapter present but silent" (F-16). | (S) CH343 datasheet (unique serial); wiki "Type-C × 2" (CONFIRMED by my fetch of the [HAT wiki](https://www.waveshare.com/wiki/Bus_Servo_Driver_HAT_(A))). |
| B14 | Relay thread at 100 Hz with MMCSS; latest-wins mailboxes; `multiprocessing.connection` IPC | In-engine thread; inherited pipe handles; ZeroMQ, gRPC | process split **best**; IPC **should change** | The separate process and the non-blocking client are right (P35 reproduced). The named pipe is the weak part (F-06). | CONFIRMED: `heartbeat_nonblocking_probe.py` re-run; CPython 3.13 source read. |
| B15 | Runaway and tracking guards in the kernel | Tracking window + timeout as in CiA 402; no torque-off | principle **acceptable**; predicate **should change** | Window plus timeout plus "no progress" is the industry pattern. The runaway predicate is wrong for joint 4 (F-01). | CONFIRMED: `wrong_way_joints({4: 3186}, {4: 910})` trips. (S) CiA 402 0x6065/0x6066. |
| B16 | Residual of `Present_Load` against a fitted gravity + friction model; low-speed gate; 150 ms debounce | Current-based residual (UFactory); momentum observer | **acceptable** | Register 60 is PWM duty, so the low-speed gate is necessary, and the model terms are the right ones. Have B6 also log and fit `Present_Current` (register 69); it is the better torque proxy and the only route to detection during motion later. | CONFIRMED by my fetch: memory map ("Duty cycle of the drive output", "Present motor phase current"). Constants equal the OMX detector (`DEFAULT_VELOCITY_GATE 0.05`, `DEFAULT_DEBOUNCE_MS 150`, `COLLISION_SETTLE_WINDOW_S 0.5`, CONFIRMED by grep). (S) [UFactory](https://docs.supportarticle.ufactory.cc/support_articles/developer/collision-detection-in-ufactory-robotic-arms-current-and-dynamic-model-based-feature.html). |
| B17 | Lag bar against the OMX baseline; on-board teleop only if the bar fails | Build on-board teleop first | **best** | Measure before adding firmware complexity. | — |
| B18 | Freeze file with hashes; N / N−1 | Feature bits | **acceptable** | Good. The first frozen firmware should not claim to accept a never-frozen "v0" (F-19). | — |
| B19 | Docs last | — | **best** | — | — |

### 2.3 Design choices in the appendices

| Topic | What was chosen | Strongest alternatives | Verdict | Reasoning | Evidence |
|---|---|---|---|---|---|
| Framing | COBS + CRC-32/ISO-HDLC, 6-byte header, payload ≤ 1024 | SLIP/HDLC, MAVLink v2, Dynamixel-style header + checksum | **best** | Self-synchronising after ROM garbage, strong check, trivial in C and Python. | CONFIRMED sizes: STATE 82, HELLO_ACK 159, PROBE_ACK 18, EVENT 32 (`p12_golden.py`). |
| Sessions and command ids | HELLO nonce; last 16 `(cmd_id, result)`; duplicates re-acknowledged, never re-applied | Sequence numbers with ack/nak (Klipper) | **best** | Makes retries safe, which matters for a JUMP. | Appendix §2. |
| ACK rule | 100 ms, two re-sends, then `busy` | Per-type deadlines | **should change** | Fine for RAM commands; wrong for DFU_BEGIN/DATA/END and PROV_UNLOCK (F-08). | — |
| Boot | Read-only probe, adopt a torqued arm, re-probe every 1 s | Energise or torque off at boot | **best** (owner decision) | A reset never moves or drops the arm. The held goal after adoption is not defined (F-03). | Driver `main()` retries every 5 s (CONFIRMED). |
| Torque choke point | One synchronous sequence, port of `set_torque(True)` | — | **best** | I compared the eight steps with the driver line by line: read → edge gate (transition or bus fault) → 7-byte seed (acc 50, speed 200, clamp 0..4095) → window clamp → enable → up to 2 reads → abort with belief off. All match. | `_seed_goal_from_present_locked`, `_verify_after_energise_locked`, `set_torque`, `_torque_cb` (CONFIRMED by reading). |
| Executor | 512-waypoint ring, int64 interpolation, round half away | Float interpolation; splines on the board | **best** | Deterministic and identical in C and Python; ≤ 1 tick from the driver. | `interp_probe.py`. |
| Stop generator | PATH_DECEL by scaling path time, `A_STOP` 5000 ticks/s² | Hold at once (driver); torque off | **best** | Stays on the planned path; 0.568 s and ≤ 807 ticks at the cap (recomputed). Unit of `T_stop` and the zero-velocity case are not written down (F-23). | CONFIRMED: 2840²/(2·5000) = 806.6. |
| Link watchdog | 1.0 s, heartbeats only, decelerate then hold, latched | 0.2–0.5 s; any-frame feed; torque off | **best** (owner decision on 1 s) | A Category-2-style stop is the only one that does not drop a brake-less arm. Dynamixel's bus watchdog also stops, makes goals read-only and needs an explicit clear; ODrive goes idle (limp), which suits wheels. Typical timeouts: ros2_control diff_drive 0.5 s, MAVLink 4–5 missed 1 Hz beats. Take the default from B13's stall histogram; CONFIG can already lower it to 0.2 s. | CONFIRMED by my fetch: Dynamixel e-manual. (S): [ODrive](https://docs.odriverobotics.com/v/latest/fibre_types/com_odriverobotics_ODrive.html), [MAVLink heartbeat](https://mavlink.io/en/services/heartbeat.html), [diff_drive](https://control.ros.org/rolling/doc/ros2_controllers/diff_drive_controller/doc/userdoc.html). |
| SETPOINT without a stream watchdog; TELEOP with one | Heartbeat guards SETPOINT | Stream watchdog in both | **best** | Matches today's Cloud-Inferenz (publishes nothing for up to 15 s). | CONFIRMED: `_cloud_inference_tick` publishes only `if r.action is not None`; `STALL_END_S_MAX = 15.0`. |
| Heartbeat source (§8.5) | 20 Hz timer in its own callback group, sent only while the sensor loop's stamp is under 0.25 s old | A free-running thread; the default group | **best** | Proves "can see" and "can act" together. | CONFIRMED: `_sensor_alive_mono` stamped before `spin_once(timeout_sec=0.1)`; `_heartbeat_cb_group` exists. |
| Read-fail latch | First miss opens a 1.0 s window, latch clears on a full published read; one per-id retry | Driver's behaviour without retry | **acceptable** | Parity plus a retry. What the engine sees during the window is not defined (F-04). | `_read_tick` (CONFIRMED). |
| Brown-out detection | Round-robin READ(40) of joints believed on | None (driver) | **best** | Closes a residual the driver documents. A lost torque-OFF write is only reported, not corrected (F-17). | Driver comment on the optimistic flag. |
| Runaway guard | `wrong_way(goal, present, 2048)` every cycle → that joint's torque off | Per-joint threshold from the window width; hold instead of torque off | **should change** | F-01. | `guards_probe.py`, one-liner in §3. |
| Tracking stop | wrap-aware error > 300 ticks and progress < 50 ticks/s for 0.5 s → hold at measured | CiA-402 window + timeout | **acceptable**, error term **should change** | The "no progress" clause is what lets far goals pass. The wrap-aware error has the wrong sign for joint 4 beyond 2048 ticks (F-01); use the servo's own naive error. Numbers are proposals with a sign-off file, which is right. | — |
| Collision relax | goal := measured, re-captured at +0.35 s and +0.70 s | Torque off | **best** | Same as the OMX flow, minus its DDS delay. | `RELAX_RESEND_EVERY_S 0.35`, `RELAX_SENDS 3` (CONFIRMED). |
| Extended EEPROM fingerprint | Exact equality of 16, 28, 36, 7, 8, 55 | Check only EEPROM registers | **acceptable** | Good idea; `Lock` (55) is SRAM with power-on value 1, so it is no provisioning fact (F-11). | CONFIRMED by my fetch: memory map lists 55 under "SRAM Control", initial 1. |
| Never-downgrade | NVS counter, written after the image is confirmed | eFuse anti-rollback (owner refused) | **acceptable** | A USB attacker can re-flash anyway (accepted, Q4). | — |
| Passthrough rules | PING/READ/WRITE only; no register 5, no register 40 ≠ 0 | Allowlist of the registers `provision()` writes | **should change** (small) | An allowlist also keeps a tool bug from writing `Baud_Rate` (6), which would lose the servo until a baud scan on a plain adapter. | `feetech_bus.SAFE_TORQUE_ENABLE_VALUES` comment argues for allowlists. |
| IPC | `multiprocessing.connection`, named pipe, authkey on stdin, same frame codec | Handles of `multiprocessing.Pipe()` inherited by both children; hardened pipe | **should change** | F-06. | CPython source (CONFIRMED). |
| Clock mapping (§8.7) | Unchanged `ClockMap` fed arm-link arrival + `board_us`; leader mid-point | Engine receipt time; lifting the lag clamp | **best** | Reproduced: spacing 9.98–10.01 ms after stalls of 0.3–3.0 s. Reset rule should not key on `boot_count` (F-14). | `clockmap_backlog_probe.py` re-run (CONFIRMED). |
| Simulator dynamics | Naive, non-wrap-aware loop; raw goal read-back; power-on copy 16 → 48 | — | **best** | Mirrors the measured and documented servo behaviour. | Memory map; driver bench datum. |
| Bluetooth design | App-layer Noise XX over one GATT pipe; USB session makes BLE read-only | LE Secure Connections pairing | **acceptable** | Independent of OS pairing behaviour. Needs true randomness when keys are made (F-15). | — |
| Bench and sign-off method | Schema-validated records, raw-file hashes, sign-off file with the owner's verbatim text, constants cite a sign-off | Free-form notes | **best** | Provenance for every safety number. | Appendix proofs §1. |

### 2.4 Owner and conductor decisions (inputs to spec B, judged on request)

| Decision | Chosen | Strongest alternatives | Verdict | Reasoning | Evidence |
|---|---|---|---|---|---|
| *owner* Firmware next to the servos, planning on the PC | Safety kernel on an MCU | Host-only loop (LeRobot) | **best** | LeRobot has no stop when the PC freezes. Products for non-experts (Dobot Magician, myCobot, UFactory) put execution in the controller; Klipper enforces the host's deadlines on the MCU. | (S) [Dobot protocol](https://download.dobot.cc/product-manual/dobot-magician/pdf/en/Dobot-Communication-Protocol-V1.1.5.pdf), [Klipper MCU commands](https://github.com/Klipper3d/klipper/blob/master/docs/MCU_Commands.md). |
| *owner* HAT (A) is the final board, no custom track | Waveshare HAT (A) | Custom ESP32-S3 board (research 02) | **acceptable for the pilot**, see §4 | Cheap and available. Permanent weak points: NRND module, no fuse or reverse-polarity protection, the auto-program circuit, two identical USB-C sockets, no LED or stop input, vendor controls the BOM. The spec keeps the door open (core has no IDF include, HAL boundary). | CONFIRMED by my fetch: wiki ("ESP32-WROOM-32", "Type-C × 2", "XT60, 5.5×2.5 mm DC", "9~25V"). Schematic details (S). |
| *owner* Leader on a plain adapter; teleop relayed by the PC; O8 fallback | PC relay ~100 Hz | Leader on the HAT's bus | **best** | The norm in research teleop (LeRobot 60 Hz, GELLO 100 Hz), and the PC sees exactly the action it records. Bench-gated with a decided fallback. | (S) [GELLO](https://github.com/wuphilipp/gello_software/blob/main/experiments/run_env.py). |
| *owner* A far goal is executed as is | No per-step clamp | LeRobot's optional `max_relative_target`; refuse | **acceptable** | LeRobot's default is no clamp. The servo registers are the rate limit. It makes F-01 reachable, so fix that first. | CONFIRMED by my fetch: `max_relative_target: float \| dict[str, float] \| None = None` ([config_so_follower.py](https://raw.githubusercontent.com/huggingface/lerobot/v0.5.1/src/lerobot/robots/so_follower/config_so_follower.py)). |
| *owner* Link loss: stop and hold; teleop resumes only by a student action | — | Auto-resume when in tolerance | **best** | — | — |
| *owner* Runaway → that joint off; tracking → stop and hold | — | Always hold | **acceptable** | Torque off is right for a true wrong-way run. It makes a false positive expensive, hence F-01. | — |
| *owner* No stop button | On-screen stop + watchdog | The HAT's BOOT key (IO0) read at runtime as "stop and hold" | **acceptable**, see §4 | Zero-cost alternative exists on the board. | (S) schematic: IO0 = BOOT key. |
| *owner* Signed updates with rollback, no eFuses | — | Secure Boot | **acceptable** | Protects the update path, not a USB attacker; stated honestly in the spec. | Espressif doc (S). |
| *owner* Gated firmware passthrough for provisioning | — | SW1 + second USB socket before gluing | **acceptable**, see §4 | — | — |
| *owner* Never downgrade; N / N−1 | Roll forward only | Owner-signed downgrade | **best** | A rebuild with a higher build number is the same thing with one rule fewer. | — |
| *owner* Damping release only on the bench | `prod` keeps holding | A decided host-independent policy | **acceptable**, see §4 | `prod` has no rule for an energised arm the PC abandoned. | Appendix §7.3. |
| *owner* Q-B2 leader `Max_Torque_Limit = 0` | — | — | **acceptable** | See D-B20. | — |
| *owner* Q-B3 keys offline with the owner | PEM on an encrypted medium | Hardware token; a separate dev key | **acceptable** | See D-B12, D-B19. Keep a second copy; the release key cannot be rotated over the air under D-B12. | Spec §10. |
| *owner* Q-B4 no OMX train-and-run baseline | Owner's judgement at the gate | A measured baseline | **acceptable** | Saves spend; the trial gate loses its objective bar. Not a spec B design matter. | — |
| *conductor* Q-B1 no `ci.yml` job now | Tests in today's job; builds local | A firmware job now | **acceptable** until the first pilot image | Nothing ships before B18. Before a pilot image the container build, reproducibility, map check and the Xtensa vector run (F-05) should run automatically. | — |
| *owner* Wi-Fi never; Bluetooth after proofs and the legal check | — | — | **best** | Smallest radio and compliance surface. | — |
| *owner* One 12 V XT60 supply per board | — | — | **acceptable** | The Adapter (A) has no XT60 (5.5×2.1 jack or screw terminal), so the leader needs a lead; on the HAT "XT60 only" must also exclude the screw terminal. | (S) adapter and HAT schematics. |
| *owner* Q9 soft board for development and CI only | Never shipped | A shipped fallback without firmware | **best** | A PC-side loop has no stop when the PC freezes; shipping it would undo the reason for the firmware. | — |
| *owner* Q17 recorded action = mapped leader reading before any clamp | — | Record the clamped sent goal | **best** | It is what LeRobot's record loop stores, so datasets stay comparable; the arm link stamps it at the source. | VERIFICATION §6 D (LeRobot check); §8.3 `on_leader.action_rad`. |
| *architect* Relay timing: a Python thread at 10 ms with MMCSS and a throttling opt-out | — | A high-resolution waitable timer; the relay on the board (O8) | **acceptable** | Left to spike S11 and the lag bench, which is right; the spec names the fallback for every outcome. | (S) [CreateWaitableTimerExW](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-createwaitabletimerexw). |

---

## 3. Findings

Counts: **2 blocker, 8 major, 14 minor, 8 nit.** A blocker means the package, built as written, gives a wrong or
unusable result.

### 3.1 Blocker

**F-01 — The continuous runaway guard switches joint 4 off on a legitimate far goal.**
- *Where:* B15; appendix protocol §7.1, §7.2.
- *Spec's claim:* "Cannot fire in normal motion: the per-cycle clamp keeps every goal ≥ 128 ticks from the seam … and
  the window clamp cannot cross it."
- *Evidence (CONFIRMED):* the predicate separates "legitimate" from "wrapped" only at torque-on, where the goal is the
  seeded present position (largest legitimate distance 2008 ticks, the driver's own comment). Used every cycle, the
  legitimate population is any goal/present pair inside one window. Joint 4's window is 796–3300, 2504 ticks wide.
  ```
  joint4 window 796 3300 width 2504
  wrong_way_joints({4: 3186}, {4: 910})  ->  [(4, 3186, 910, 2276)]      # +100° commanded from −100°
  tracking wrap-aware e' for goal=3300 present=796: -1592  (servo naive error is 2504)
  ```
  All other joints have windows ≤ 2048 ticks, so only joint 4 is affected.
- *Why it matters:* in teleop the goal is the newest setpoint. A leader wrist moved from −110° to +110° in 0.4 s
  leaves the follower about 2100 ticks behind (it covers ½·5000·0.4² = 400 ticks), and a PC stall does the same. The
  firmware then writes `Torque_Enable 0` to joint 4 and latches `RUNAWAY`: a guard causing the drop it exists to
  prevent, on the exact case the owner decided is "executed as is". §7.2's wrap-aware error also has the wrong sign
  there, so the tracking counter runs for the first 456 ticks of such a move. B15's tests (`test_no_false_positive_on_
  vectors`, a 1.0 rad far goal) do not reach this case.
- *Fix:* (1) runaway per joint: threshold `max(2048, window_width_j + boot band)` (joint 4: 2904; a true seam
  crossing shows ≥ 3443 by the driver's own analysis), or require the measured position to lie outside the joint's
  window by more than the boot band. (2) tracking: use the servo's own naive error `goal_eff − present`. (3) add a
  vector family "every in-window (goal, present) pair of every joint never trips" and a scenario with a 2504-tick jump
  on joint 4 in TELEOP and SETPOINT.

**F-02 — The passthrough cannot be unlocked on an arm that needs provisioning.**
- *Where:* B10, B11; appendix protocol §3.5 and §5.1.
- *Spec's claim:* "UNLOCK only from LIMP with every servo reading `Torque_Enable 0`"; and "Fingerprint failure →
  `PROVISION_FAULT` … (only TORQUE_OFF allowed)".
- *Evidence (CONFIRMED by reading both sections):* a factory servo, a replaced servo and an arm whose limits changed
  with a new firmware all fail the fingerprint, so the kernel is in `PROVISION_FAULT`, never `LIMP`. The unlock is
  refused `not_limp` in every real use.
- *Why it matters:* the feature is unusable as specified. B10 acceptance 2 and B11's
  `test_provision_via_softboard_passthrough` are either unsatisfiable (factory sim arm) or vacuous (an arm that is
  already provisioned writes nothing: every write path is read-compare-skip).
- *Fix:* allow PROV_CHALLENGE/UNLOCK in `LIMP` **and** `PROVISION_FAULT` when every answering servo reads
  `Torque_Enable 0`; say what happens with a missing servo or a duplicate id; run the acceptance on a jigged
  factory-default sim arm and assert the write log is non-empty.

### 3.2 Major

**F-03 — The kernel's held goal after adopting a torqued arm is undefined.**
- *Where:* appendix §5.1 (boot read list), §5.4 (MODE entry "writes exactly that goal", FROM_CURRENT), §7.1, STATE
  `goal`.
- *Evidence:* the boot probe's read list (appendix §5.1) does not contain `Goal_Position` (42) (CONFIRMED by reading).
  After an ESP32 reset the servos hold goals the kernel does not know. A zero-initialised goal makes
  `wrong_way(0, present)` true for every joint above tick 2048 (HOME's joint 2 sits at 2465), so B15's guard would
  switch torque off right after a reset. B08's `BootIsReadOnly` would catch that only by luck of its poses.
- *Why it matters:* adopt-and-hold is the normal start path and the answer to every port-open reset.
- *Fix:* read register 42 of every torqued servo at adoption (the kernel only ever writes in-window goals, so raw =
  effective) and adopt it; arm the continuous guards and allow MODE / FROM_CURRENT only once the goal is known; add
  `Adopt::` scenarios (reset mid-trajectory, then MODE SETPOINT, then B15's guards).

**F-04 — Partial reads: the driver publishes nothing, the seam says nothing.**
- *Where:* §8.3 `on_follower`, §8.4; appendix STATE `missed_mask`; spec C C4-09 `state.py`.
- *Evidence (CONFIRMED):* `_read_tick`: "A browned-out servo must NEVER feed a frozen angle into the IK — publish
  NOTHING this tick". The board sends STATE every cycle with `missed_mask`; `grep -n missed_mask` finds it only in
  the layouts; C4-09 publishes `/joint_states` from every sample.
- *Why it matters:* for up to 1 s before the bus-fault latch the recorder and IK receive a frozen angle.
- *Fix:* the arm link does not deliver `on_follower` for a sample with `missed_mask ≠ 0` (it counts them and reports
  the count), stated in §8.4; one B14 test.

**F-05 — The guards are proven on the host compiler, not on the compiler that ships.**
- *Where:* D-B15, B07, B09 acceptance 2, §6.1 "Every ported guard equals today's driver".
- *Evidence (CONFIRMED):* the vector runner is built with the host `cc`. The product is built by
  `xtensa-esp32-elf-gcc`. I compiled the three tick guards for the ESP32 in the pinned image and ran them under the
  image's own `qemu-system-xtensa`:
  ```
  REVB wrong_way=a74cf697 edge=d8708429 clamp=fc67559b char_min=0 sizeof_long=4 sizeof_int=4     (Xtensa, QEMU)
  driver  wrong_way=a74cf697 edge=d8708429 clamp=fc67559b                                         (Python driver)
  host char_min=-128 sizeof_long=8                                                                (this macOS host)
  ```
  The hashes over the full domains are equal, and the two ABIs differ in `char` signedness and `long` width — the
  classic sources of a port that passes on the host and fails on the target.
- *Why it matters:* a stray `long`, `char` or `size_t` in kernel code is invisible to host vectors and sanitizers.
- *Fix:* `build.sh --qemu-vectors`: build the vector runner for esp32 and compare full-domain hashes under QEMU (no
  hardware, already in the pinned image); record the result in `BUILD-MANIFEST.json` and require it in `PilotGate`.
  Also compile the host core once with `-funsigned-char`. Optionally a `DIAG_VECTORS` command for the HIL checklist.

**F-06 — The engine ⇄ arm-link named pipe can be blocked by any other account.**
- *Where:* §8.2, B14, appendix §3.8.
- *Evidence (CONFIRMED in CPython 3.13.13 `multiprocessing/connection.py`):* `PipeListener._new_handle` calls
  `CreateNamedPipe(…, PIPE_UNLIMITED_INSTANCES, …, _winapi.NULL)` (default security descriptor, no
  `PIPE_REJECT_REMOTE_CLIENTS`); `Listener.accept()` runs `deliver_challenge`, whose `recv_bytes(256)` has no timeout.
  Windows' default pipe DACL grants read access to Everyone ((S) [Microsoft](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipe-security-and-access-rights)).
- *Why it matters:* a second Windows account on a shared school PC (fast user switching), or a domain client where
  file sharing is reachable, can connect read-only and stay silent; `accept()` then never returns and the robot is
  unusable (consequence PLAUSIBLE: derived from the source and the documented default DACL, not run on Windows). The board holds, so this is availability, not safety. Pipe names can be listed, so the random name does
  not hide it (PLAUSIBLE for the remote case).
- *Fix (preferred):* the station creates `multiprocessing.Pipe()` (one instance, already connected) and hands one
  handle to each child: no name, no authkey, no listener. Otherwise: explicit owner-only DACL,
  `PIPE_REJECT_REMOTE_CLIENTS`, one instance, a handshake deadline. This changes §8.2, so settle it before B14.

**F-07 — Wall-clock acceptance tests inside the shared CI job.**
- *Where:* D-B2; B08 acceptance 9; B14 acceptance 1, 3, 3c.
- *Evidence:* bounds such as "at t₀ + 1.0 s (± 20 ms)", "p99 ≤ 100 µs, max ≤ 1 ms" over 2 000 Python calls,
  "gap of 950 ms never trips", 15 s and 60 s scenarios, run against a real arm-link process. The job is
  `ci.yml::python-tests` (45 min, shared with the cloud API and the WSL product; private-repository runners have
  2 vCPU per CLAUDE.md).
- *Why it matters:* such tests fail at random on shared runners and then block unrelated merges; minutes of sleeping
  are added to a job that already needed parallelising.
- *Fix:* give the arm link an injectable clock and an in-process transport for logic tests (deterministic, fast);
  keep real-time bounds in a separate class with loose CI limits, and prove the tight numbers in spike S11 and on
  the bench. State a time budget for `test_native_*`.

**F-08 — The ACK and request deadlines do not fit commands that write flash.**
- *Where:* appendix §3.4 ("waits 100 ms … re-sends at most twice … then `busy`"), §3.6, main spec §8.9
  (`REQUEST_TIMEOUT_S` 2.0 s).
- *Evidence (PLAUSIBLE; flash timings (S): sector erase typically 70 ms, up to 500 ms; all tasks suspended meanwhile,
  CONFIRMED in `spi_flash_concurrency.rst` of the pinned image):* DFU_BEGIN erases the slot (about 1 s for 262 KB,
  more in the worst case), DFU_DATA crosses a sector erase every few chunks, DFU_END hashes the image and verifies an
  ECDSA signature, PROV_UNLOCK verifies one. All exceed 300 ms at times; `fw_update_begin` can exceed 2 s.
- *Why it matters:* the soft board has instant flash, so CI passes and the first real update reports `busy` and drops
  the link (found only at bench P7).
- *Fix:* per-type deadlines in the schema (for example 5 s BEGIN/END, 1 s DATA, 1 s UNLOCK); use
  `OTA_WITH_SEQUENTIAL_WRITES`; let the soft board inject flash delays; exempt the update operations from the 2.0 s
  rule.

**F-09 — The passthrough reply timeout is shorter than the tool's EEPROM budget.**
- *Where:* appendix §3.5: `timeout_us u16 (≤ 50 000)`.
- *Evidence (CONFIRMED in `tools/feetech_provision.py::main`):* "EEPROM writes … trigger real EEPROM programming
  (~tens of ms) once Lock=0, far longer than the driver's 20 ms RAM-reply budget — bench-observed", hence
  `FeetechBus(args.port, timeout_s=0.2)`. A u16 in microseconds cannot even express 200 ms.
- *Why it matters:* provisioning through the board can time out where the plain adapter works; the simulator has no
  commit delay, so CI cannot see it.
- *Fix:* `timeout_ms u16 (≤ 500)`; the simulator delays the status reply of an EEPROM write while `Lock = 0`.

**F-10 — Hidden dependencies and an over-wide acceptance in the work-package graph.**
- *Where:* §4; B03, B04, B07, B08, B10.
- *Evidence (CONFIRMED by reading):*
  - B03's boot probe, HELLO_ACK fingerprint fields and DIAG shapes need the bus codec and `fingerprint_check`, which
    are B07's deliverables; B03 and B07 are parallel branches.
  - B07 acceptance 1 requires "every vector family of §6.3", which includes `choke_point`, `read_fail`, `convert` and
    `traj_accept` — code of B08 and B13.
  - B08 acceptance 2 uses "the 12 arms of B02" without depending on B02.
  - B10's `dfu.py` and `passthrough_client.py` need a transport and session client, which B13 builds later.
  - B04 depends on B03 although only S13b/c need the diag firmware, and those scripts are already B03's files. This
    puts every Windows spike behind the firmware skeleton; PLAN wants them in parallel.
- *Fix:* split out "B07a: bus codec, register-40 rule, fingerprint" before B03; B07's acceptance names its own
  families; a shared fixture module for the 12 arms; "B13a: transport + board client" before B10; B04 depends on
  nothing.

### 3.3 Minor

- **F-11 — `Lock` (55) is not an EEPROM fact.** Appendix §6.2 checks `Lock 1` as a provisioning fingerprint with the
  sentence "Sicherheitswert im EEPROM … Bitte EduBotics kontaktieren". The vendor table lists 55 under SRAM with
  power-on value 1 (CONFIRMED by my fetch); `feetech_bus.py` says "RAM" too. After a power cycle it always reads 1;
  after another tool left it 0 the remedy is a power cycle. Drop the check or give it its own sentence. Also:
  register 7 is "Reserved address" in the same table ((S); the tool's read-back supports that it exists), so keep the
  `Return_Delay 0` refusal only after B9 reads it; and the `Goal_Speed` unit is "set by phase" (0.732 or 0.0146 RPM,
  PLAUSIBLE), so B9 should record register 18 and the fingerprint should compare the whole Phase byte per model.
- **F-12 — The build number's home does not exist.** Appendix §3.6: "stored in `project_name`'s companion field
  `BP_BUILD_NUMBER`". `esp_app_desc_t` has no such field (CONFIRMED in the image's `esp_app_desc.h`);
  `secure_version` needs anti-rollback. Use `version` (PROJECT_VER) or a custom description in `.rodata_custom_desc`
  (fixed offset 288, `app_image_format.rst`).
- **F-13 — Flash writes outside UPDATE meet the 200 ms bus monitor.** Marking the app valid and writing
  `max_valid_build` happen at the first HELLO, while the bus loop runs; a flash operation suspends every task
  (CONFIRMED in the image's docs). Relax the monitor around every flash write, or do both writes before the bus task
  starts cycling. Research correction C6 is only half right: `CONFIG_ESP_TASK_WDT_TIMEOUT_S` is whole seconds, the API
  takes `timeout_ms` (CONFIRMED).
- **F-14 — Reset detection must not rest on `boot_count` or the reset reason.** On the ESP32 an EN-pin reset (the
  DTR/RTS port-open reset) reports `ESP_RST_POWERON`; `ESP_RST_EXT` is "not applicable for ESP32" (CONFIRMED in the
  image's `esp_system.h` and `reset_reason.c`). `RTC_NOINIT_ATTR` is documented to survive only restarts and deep
  sleep (CONFIRMED in `esp_attr.h`), so the counter is not reliable across the most likely reset. B3 must count by
  `uptime_ms`; §8.7 should say "reset the ClockMap on a `boot` event, a new HELLO or a `board_us` that went
  backwards", which is what C4-09 already does. A random `boot_id` in HELLO_ACK would settle it.
- **F-15 — The unlock nonce is pseudo-random in `prod`.** With no radio and outside the bootloader, ESP-IDF says the
  RNG output "should be considered as pseudo-random only" unless `bootloader_random_enable()` is called (CONFIRMED in
  the image's `random.rst`). Call it around `esp_fill_random`; state that a nonce is single-use and expires.
- **F-16 — Two user-reachable dead ends in discovery.** (a) The HAT has two identical USB-C sockets. A cable in the
  servo socket, with SW1 glued to the ESP32 side, is a silent `1A86:55D3` port; the verdict is `no_board` ("kein
  EduBotics-Roboterarm gefunden"). Add a verdict and sentence for "adapter present but silent" that names the other
  socket, and block that socket in the kit. (b) A foreign program that toggles DTR/RTS in bootloader order leaves the
  ESP32 in ROM download mode: no firmware, no watchdog, servos holding, again `no_board`. Let the arm link recognise
  it and recover with one deliberate EN pulse; let B3 count download-mode entries too. ((S) schematic; PLAUSIBLE.)
- **F-17 — `torque_off_failed` (code 33) has no producer.** SYNC_WRITE is unacknowledged and "believed off but reads
  1" raises an event only. Read register 40 back in the cycle of every `Torque_Enable` write, repeat a torque-off
  once, and return the code when it still reads 1. Torque-off is the product's universal manual exit.
- **F-18 — "Full input domain" stops at the register range.** The driver defines the out-of-range cases
  (`edge_parked_joints({1: -1})` → refused; `wrong_way_joints` with a negative present → abort; CONFIRMED by
  `guards_probe.py`). Add rows for decoded values in [−32767, 32767] to `edge`, `wrong_way` and `band`.
- **F-19 — DFU layouts are "frozen forever" at B01,** nine packages before DFU is built and benched, and later
  packages are forbidden to change bootstrap layouts. Freeze discovery (PROBE, HELLO) at B01, DFU after P7, everything
  at B18. `NMinusOne::test_firmware_accepts_v0_sessions_until_v2`: "v0" was never frozen; the first frozen firmware
  should announce `proto_min = 1`.
- **F-20 — "Two signings give the identical file" no longer holds.** Host openssl ECDSA signatures are randomised
  (CONFIRMED). Rule (c) forbids signing a build number twice, so a signed binary lost before upload costs a new build.
  Either sign with `-sigopt nonce-type:1` (OpenSSL ≥ 3.2; not in macOS's LibreSSL) or delete the claim and keep the
  signed file next to the manifest until the upload is confirmed.
- **F-21 — S5 treats pipe enumeration as an escape.** Listing names is not access; classify S5 attempts by
  severity so that this one is recorded, not escalated to O11. (PLAUSIBLE: I found no source on whether an
  AppContainer can list `\\.\pipe\`.)
- **F-22 — The first motion before any heartbeat is undefined.** `last_hb` has no stated initial value. Define:
  TRAJ and MODE TELEOP/SETPOINT are refused unless a heartbeat arrived within `T_LINK`.
- **F-23 — PATH_DECEL leaves two details open:** the unit and rounding of `T_stop` (the text needs fractional
  seconds, "ceil" suggests an integer), and the case of zero velocity (division by zero in the rate step). Write the
  microsecond formula and "v = 0 → hold at once".
- **F-24 — Names differ across the seam.** C5-03 waits for a `collision_stop` event and B16 speaks of a
  `COLLISION_HOLD` latch; the code table has event `collision` (110) and latch `COLLISION`. B08 acceptance maps
  "read→read" although the post-energise read failure is `read_after_energise`. The order in which a rail message is
  refused (`torque_off` before `non_finite`, as in `_trajectory_cb`) is not stated.

### 3.4 Nit

- **N-1** STATE is 94 bytes on the wire (not ≈ 92), HEARTBEAT 16 (320 B/s, not 280); STATE + HEALTH = 5.09 % of
  2 Mbaud (CONFIRMED, `p12_golden.py`).
- **N-2** 0.30 rad is 195.57 ticks; "196" (appendix §5.6) admits 0.3007 rad. Use 195.
- **N-3** "up to 157 ticks" (D-B7, C4) is one sample's maximum, not a bound.
- **N-4** "LeRobot #4207 lesson" for the per-id READ retry: that change retries the whole sync-read up to three times
  ((S); the driver's own comment at `FIRMWARE_SUSPECT_VERSIONS` says the same). The per-id retry is spec B's own.
- **N-5** The header's base is `66382d27`; `main` is `da5cda9b` (2.41.1). Nothing spec B reads changed.
- **N-6** The HAT's jack is 5.5 × 2.5 mm, the adapter's 5.5 × 2.1 mm; "XT60 only" on the HAT should also name the
  screw terminal ((S)).
- **N-7** `leader_fingerprint` / `teleop_not_synced` sentences do not say what to do when the leader stands outside
  the follower's range.
- **N-8** Appendix §10 "identify = LED": the HAT has no LED the firmware can drive ((S) schematic).

---

## 4. Owner decisions worth reconsidering

These are inputs, not spec defects. Each has evidence and a concrete alternative.

1. **Verify-on-boot with one key for every variant (follows from "signed updates, no eFuses").** See D-B12. Proposal:
   signature on update for `prod` only; bench HATs run unsigned or dev-signed images; optionally the `prod`
   bootloader also verifies at boot. Gains: the offline key is used only for releases, it can be rotated by a signed
   update, and bench firmware cannot reach a school HAT even by mistake.
2. **ESP-IDF line.** Start on v6.1.x (see D-B3). The cost measured here is one function (PSA instead of legacy
   mbedTLS). Decide before B03, because the bootloader flashed first stays in the field.
3. **Provisioning passthrough (Q6).** The HAT already has a hardware path: the second USB-C socket reaches the bus
   when SW1 is in the other position, and today's tool works there unchanged. Provisioning before gluing needs no
   firmware code and no second key. The passthrough then only serves a servo swap after gluing. If it stays, F-02,
   F-09 and F-15 must be fixed.
4. **No stop button (Q3).** The HAT's BOOT key (IO0) can be read at runtime as "stop and hold" at no cost. It works
   when the PC is frozen, where today only the 1 s watchdog acts. Risk: a host that asserts RTS alone also pulls IO0
   low; the result would be a hold and a latch, never motion.
5. **An energised arm the PC abandons.** With damping release compiled only into `bench`, `prod` holds until the
   servos' own overload or 70 °C protection acts, which is an uncontrolled drop. RG-H1 covers 15 minutes. Decide,
   with B8's data, what `prod` does after a long silent hold or a temperature warning without a session.
6. **HAT (A) as the final board.** Fine for the pilot. Before anything is sold, weigh a small own carrier or an added
   protection board: fuse and reverse-polarity protection, one USB socket, no auto-program transistors, a stop input,
   a status LED. The spec's HAL boundary keeps this cheap.
7. **CI for the firmware (Q-B1).** Before the first pilot image, a job should build in the pinned container and run
   the reproducibility check, the map check and the Xtensa vector run of F-05.

---

## 5. Claims verified correct (coverage)

| Claim | How | Result |
|---|---|---|
| P2: driver suite | `python3 -m unittest discover -s tests -p 'test_feetech_*.py'` | CONFIRMED: `Ran 324 tests in 56.119s`, `OK` (Python 3.13.13) |
| P6: bus timing 1.58–2.06 ms; L=15 2.12–2.60 ms; leader 0.76–1.24 ms | `bus_timing.py` re-run + hand count of bytes | CONFIRMED |
| P7: HOME (0.934, −2.211, −0.413) N·m = 19/45/14 %; 29.2 % | `gravity_duty.py` re-run | CONFIRMED |
| P8/P9: grid misses `>=`, full domain catches it with 8 | my own C port and vectors | CONFIRMED |
| P10 / D-B7: ≤ 1 tick in band and with subdivision | `interp_probe.py` | CONFIRMED |
| P11: windows `[(1024,3072),(2048,4095),(2048,4095),(796,3300),(1024,3072),(2048,3072)]` | `guards_probe.py` | CONFIRMED |
| P12: golden PROBE bytes, no `0xFF`, CRC check value | `p12_golden.py` | CONFIRMED |
| Layout sizes; `BP_MAX_ENCODED` 1100 ≥ 1040; partition table fits 4 MB with 0x20000 spare; divisors 80 and 40 | `p12_golden.py` | CONFIRMED |
| P14: image digest `bf72fe7a…`, resolved config (rollback on, anti-rollback off, `REV_MIN 0`, BT off) | local image + `idf_resolved_sdkconfig.txt` | CONFIRMED (I did not rebuild twice) |
| P17/P18: no workflow fires on `spike/**`; `tools/**` fires `docker-publish` | workflow files read | CONFIRMED |
| P19, P21, P24 (stamps, groups, `INGEST_ALIVE_S`) | grep in the code | CONFIRMED |
| P25, P26, P27, P28, P33, P34, P35 | architect's probes re-run from `scratch/review-B/repro` | CONFIRMED |
| Guard catalogue G1–G15 against the driver: operators (`<` margin, strict `>` and `wrapped < naive`, `<=` band, `> 1` window), constants (40, 2048, 128/130, 400, 200, 2840, 50, 1.0 s, 2 reads), transition gate, seed exemption, belief rules, read-fail timeline | line-by-line reading; boundary run in `guards_probe.py` (edge refuses ≤ 39 and ≥ 4056; clamp 128…3967; joint-3 bound tick 3964 = 131 from the end) | CONFIRMED |
| `_trajectory_cb` acceptance as §8.6 states it | reading + P25 | CONFIRMED |
| Collision constants equal the OMX detector and monitor | grep | CONFIRMED |
| Register facts: 40 = {0, 1, 2 damping, 128 re-datum}; 16 copied to 48 at power-on; 60 = PWM duty, sign bit 10; 69 = current; 55 SRAM | Waveshare ST memory map (my fetch) | CONFIRMED |
| HAT: ESP32-WROOM-32, two USB-C, XT60 + 5.5×2.5 jack, 9–25 V | HAT wiki (my fetch) | CONFIRMED |
| Signed apps without secure boot: ECDSA scheme, on-boot depends on it | Kconfig in the pinned image | CONFIRMED |
| Corrections C1 (probe pings 1–6 only), C2, C3, C10 | code read | CONFIRMED |
| B ↔ C seam: §8.2–§8.11 against C §3.2 (R-1…R-15), §12.2 (M1–M20), C4-09, C5-01…03 | reading | agree, except F-04, F-14, F-24 |

## 6. Not verified, and why

- Anything on hardware or Windows: bus timing, port-open reset, auto-torque (B7), EEPROM commit time, flash erase
  times on the HAT's flash chip, AppContainer behaviour, CH343 driver binding, timer jitter. No hardware, macOS host.
- The HAT schematic details (auto-program circuit, SW1 wiring, no fuse, no LED, VBUS tie) and the Adapter (A)
  schematic: read by the sub-agent only; I confirmed the wiki-level facts.
- Whether `Torque_Limit = 0` means no output; whether RTC memory survives an EN reset or brown-out; whether an
  AppContainer can list pipe names; whether Windows Update installs WCH's driver; remote reachability of the pipe.
  No authoritative source found.
- Bit-identical rebuilds (P14) and the external-signature path in espsecure (P29, P30, P36): not re-run; consistent
  with what I did run (the build on v6.1.1 produced a signed image that verifies).
- LeRobot issue #3585 and PR #4207, GELLO, Klipper, ODrive, MAVLink, UFactory, Memfault, Koopman, CiA 402 pages:
  quoted from the sub-agent's reading, not re-fetched (I re-fetched LeRobot's `max_relative_target`, the Dynamixel
  bus watchdog, the ESP-IDF release list, the Waveshare memory map and the HAT wiki).
- Spec C beyond the seam sections, and research 01, 03, 04 beyond the spike table.
