---
paths:
  - "native/firmware/core/**"
  - "native/firmware/hat_a/**"
  - "native/firmware/host/**"
  - "native/protocol/arm_spec.py"
  - "native/devboard/edubotics_devboard/softboard.py"
  - "native/bench/b4_link_loss.py"
  - "native/bench/b5_stall_smoothness.py"
  - "native/bench/b10_seam.py"
  - "native/bench/hil_checklist.py"
  - "native/bench/vr11_joint4.py"
  - "native/bench/x1_planner.py"
  - "native/bench/x2_inner_loop.py"
  - "native/bench/x3_replay_parity.py"
  - "native/bench/x4_jumps.py"
  - "native/bench/x5_stops.py"
  - "native/bench/x6_stall_at_speed.py"
  - "native/bench/x8_noise_heat.py"
  - "native/bench/x9_cycle_time.py"
  - "native/bench/x10_dead_zone.py"
  - "native/bench/x12_leader_noise.py"
  - "native/bench/b12_teleop_lag_v1.py"
  - "native/bench/b13_windows_soak.py"
  - "native/bench/sitting.py"
  - "native/bench/sittings/*.md"
  - "native/bench/proposed_values.py"
  - "native/bench/decisions.py"
  - "native/bench/trial_registers.py"
  - "native/bench/flash_image.py"
  - "native/bench/lib/moves.py"
  - "native/bench/lib/pair.py"
  - "native/bench/lib/record.py"
  - "native/bench/lib/records.py"
  - "native/bench/lib/servo_model.py"
  - "native/bench/lib/stops.py"
  - "native/bench/lib/trial.py"
  - "native/bench/lib/hat_arm.py"
  - "native/bench/lib/hat_bars.py"
  - "native/bench/unmeasured.json"
  - "native/bench/unmeasured.py"
  - "robotis_ai_setup/tests/test_native_hat_a_*.py"
  - "robotis_ai_setup/tests/test_native_kernel_*.py"
  - "robotis_ai_setup/tests/native_bench_hat.py"
  - "robotis_ai_setup/tests/test_native_bench_b4.py"
  - "robotis_ai_setup/tests/test_native_bench_b5.py"
  - "robotis_ai_setup/tests/test_native_bench_b10.py"
  - "robotis_ai_setup/tests/test_native_bench_hil.py"
  - "robotis_ai_setup/tests/test_native_unmeasured.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/armlink/edubotics_armlink/link.py"
  - "native/bench/README.md"
---

# native-firmware

_The HAT (A)'s firmware (spec B, B03, B08, B09): two tasks and what crosses between them, what each may do, how the board restarts, what its proofs are, and the bench programs that move the arm behind it. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Two tasks, no lock

- **The bus task (core 1, `hal_bus.c`) owns the servos and the kernel; the link task (core 0, `hal_link.c`) owns the UART to the computer and the flash.** `diag` runs the same two tasks without the kernel. Neither ever waits for the other.
- **Everything that crosses has one of the three forms of `core/xcore.h`**, each with one writer and one reader: `bp_spsc_t` (commands down, frames up, requests), `bp_latest_t` (a triple buffer for the newest heartbeat and SETPOINT; a double buffer tears when the reader is slower than two publications), and a single `bp_word_t` whose 32 bits are whole by themselves: a state (`summary`, `accepts`, `session`), stored before the answer that rests on it, or a count (`rx_bad`, `out_lost`, `progress`). C11 atomics with acquire and release, never `volatile`, never a lock. `test_native_hat_a_static.py::WORDS` lists every single word: a new one is a decision about its order.
- **The order is part of the contract, each rule fenced by a planted fault** (`test_native_kernel_two_tasks.py`, ThreadSanitizer on two real threads): `summary` and `accepts` are published BEFORE the ACK that rests on them (a SETPOINT written right after the ACK of its MODE is taken); the bus task takes `down` after popping each command; every command gets exactly one answer record, tagged with its session; a flash write begins only while no command is under way and the kernel's state allows it.
- **What the bus task sends is dropped, never waited for, when the link has no room**, and each kind keeps its share of the 64 slots: every command under way has a slot for its answer (`BP_OUT_ANSWERS`), events have theirs, STATE, HEALTH and ring items take the rest. A lost frame leaves a gap in the wire's `seq`. A new kind of frame is given its share, never the answers'.
- **No unit of the bus task allocates, logs, sleeps, takes a lock or touches flash; flash is the link task's, between `bp_board_flash_begin` and `bp_board_flash_end`** (`test_native_hat_a_static.py`: the units come from the build's own source lists and from what each task reaches; a new `core/*.c` that is not built fails). `core/` names no platform: no `ESP_PLATFORM`, no `CONFIG_*`.

## The HAL's traps

- **`uart_write_bytes` spins when the driver's ring is full**: `hal_link_write` asks for the free size first and reports „no room".
- **The bus task blocks on the UART driver for a long wait and spins only for a short one** (`LONG_WAIT_US`): both cores' idle tasks are watched by the 1 s task watchdog, which must be able to run. `vTaskDelay` there would cost up to a tick of the cycle.
- **An overrun skips its slots**: the cycle's notification count is cleared after each tick (`ulTaskNotifyTake`), so a late cycle never runs twice in a row.
- **A sector erase stops both cores' tasks for up to 400 ms** (datasheet). The cycle resumes, no servo moves, and the monitor is quiet for the epoch. The UART's interrupt does not run either: what its 128-byte FIFO cannot hold of the host's bytes is lost, which is one reason more to write flash only while the arm stands and no command is under way.

## Restarts

- **The link task's monitor restarts the chip when the bus counters stand still for 200 ms outside a flash epoch** (`core/monitor.c`); it reads the clock BEFORE and AFTER the counters, so a sampler that was itself held up never takes its own delay for a hang.
- **Both tasks are under the 1 s task watchdog and feed it in every pass** (D-20261223-link-task-watchdog): a link task that hangs would leave a held arm nobody can reach. So nothing on the link task may take a second. The longest today is a sector erase (400 ms); `esp_ota_end` and `esp_ota_set_boot_partition` verify the whole image in one call and need the watch taken off this task around them. The interrupt watchdog is for a core that takes no interrupt.
- **Every start only reads the bus.** A torqued arm is adopted at the goals its servos hold, with `restart_hold`; nothing is written before a host asks. `boot_id` is new at every start and is the only reset detector.
- **The 300 s without a host go on across a restart** (D-20261223-idle-count-survives-restarts): when a heartbeat or an ENERGISE moves the reference, the bus task keeps that MOMENT in two words of RTC memory (`bp_idle_keep`), as the raw count of the RTC timer, which runs on through a restart (`hal_bus_rtc_ticks`); the next start asks how long ago it was (`bp_idle_since`), so the time in which the board does not run counts too. The arm must never fall early: of the timer, an RC oscillator, `BP_IDLE_RTC_PCT` count; only a DIFFERENCE of counts is ever turned into time, by the tick this start measured, never a time kept across restarts (ESP-IDF's own RTC time is one: it can jump by its whole age); a count before the moment, a tick nobody measured or a word whose check does not fit means zero. Another meaning of the words needs another pair of check constants, or an older image's are taken for it. `kernel.c` is their one reader and writer, and `host/idle_walk.c` walks thousands of restarts at random: a change here runs it.

## Proofs and their limits

- **`build.sh --qemu-board` runs the image just built, byte for byte, under the pinned QEMU** with `feetech_sim` on its bus, then a copy with `qemu_board/qemu_hooks.c` in it that hangs, puts to sleep or crashes each task. It is a step of CI's `firmware-build` job. A servo's reply has 0.6 ms, so on a busy computer a failed scenario is begun again, twice at most and only with two witnesses (the board missed a reply or was reset by a watchdog, AND the servos' process was held up); the manifest counts it. Two QEMU faults are worked around, not findings: a byte on UART0 while the image starts, and any start after a software reset, crash every ESP-IDF image there (its interrupt matrix keeps a line's level). Whether the real chip minds a talking host at its start is HIL item `probe-while-booting`.
- **`--qemu-vectors` runs every family the two host runners know** (read out of their dispatch functions), once without and once with `BP_TRACKER`; the same build measures the core's instructions per cycle against `CYCLE_COST_MAX` and `COMMAND_COST_MAX`.
- **The atomics must be instructions**: `fwbuild.py::atomics_problems` refuses a core that calls an `__atomic_*` library.
- **`--acceleration` and `--tracker` build a `bench` image for the motion gates; `kernel.c` refuses both in any other variant**, and the image's version names them (`bench-254t`). Changing the table in `arm_spec.py` stays ask-first (Rule §2).

## The bench programs that move the arm

- **A board is never judged by a run of the same board, nor by its own word alone** (`lib/hat_bars.py`): the goals are the ones the program asked for, how far a joint may rest from or lag behind them comes from the driver's dead zone, the tower kit's design sag and the simulated servo, the board's clock is held against this computer's, and two HIL items have another witness altogether: `servos-asked-directly` (the servos' registers over the HAT's servo socket) and `one-joint-at-a-time` (the operator's eyes). **A question while the arm is under power** goes through `HatArm.asks`: the program is silent until the answer, so the board lets go after 300 s; the question says so, and a later answer ends the case. Nothing that takes the board's servos away from it (SW1) happens beside an arm that holds. A sound arm may be slow: a stop is judged once the arm stands still (`judge_halt`), and the checklist runs whole on a slower arm in its tests.
- **Every position is counted from its goal the short way round** (`hat_bars.near`): past the end of its map a joint reads 0, 1, 2 …. A program never energises a joint that stands there (`HatArm.energise`).
- **`lib/hat_arm.py` is the one session they share**: one thread, heartbeats, the driver's own HOME glide and floor check, a path judged by the driver's box model before it is sent. A program that fails leaves the arm holding and says so; only `release`, after the operator's answer, switches the torque off.
- **A bench program is proven on broken boards, not only on a good one**: the test modules (`test_native_bench_b4.py`, `test_native_bench_b5.py`, `test_native_bench_b10.py`, `test_native_bench_hil.py`, `test_native_bench_planner.py`, `test_native_bench_motion.py`, `test_native_bench_v1_lag.py`, over `native_bench_hat.py`) plant each fault in a copy of `core/` (`hostbuild.core_with`) and the program's own run must fail and name it. A sound arm comes in seven shapes (`native_bench_arms.py`: both planners, slow, heavy, sagging, a weak supply), whose servos are not the model the programs compute with; none of them may be called broken. A new bar comes with its broken board. „pass" needs every case; an operator's missed press is „not done", never a failure and never a pass.
- **`native/bench/unmeasured.json` lists every constant that waits for a bench**, with exactly its value; an entry goes only with a signed-off record. Every other number of the arm spec, the core and the HAL has its reason in `test_native_unmeasured.py::ACCOUNTED`; a new number fails until it is in one of the two. `unmeasured.is_empty()` is what a release asks, and a missing or broken file raises. Every entry has a row in `proposed_values.py::RULES` (the gates, the field, the rule, what is safe otherwise): the program reads the records and prints, it changes no value.
- **What lies beyond a bar as the research's slowest servo, or this arm's own by X2, would do is „beyond the bar": no pass and no failure, a question for the owner** (`lib/stops.py`). A board that writes other goals than its own rule gives fails whatever the servo makes of them (`goals_beside`). No bar is changed in a program.
- **The record is on the disk after every case** (`record.Keeper`), and every way out, Ctrl+C, a closed console, a defect, a pulled cable, a full disk, leaves a whole one that never says „pass" (`test_native_bench_ways_out.py`).
- **A trial value in a servo's EEPROM is written only by `trial_registers.py`**, the old values on the disk before the first write; until `restore` has read them again after a power cycle every program that asks `bench_bus.require_bench` refuses to start. A run made with a trial counts only when the value was still there at the `restore` (`lib/trial.py::counts`).
- **`sitting.py` holds the order of everything the owner does**, with what each step waits for; `sittings/*.md` are printed from it (`--page`), never written by hand. A step that fails holds back what rests on it, across sittings. SW1 is glued after sitting 4. `test_native_bench_play.py` plays the sittings from the real command lines with a simulated person: a new prompt or a renamed field shows there.
