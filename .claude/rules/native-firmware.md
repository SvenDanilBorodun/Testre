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
  - "native/bench/x*.py"
  - "native/bench/b12_teleop_lag_v1.py"
  - "native/bench/b13_windows_soak.py"
  - "native/bench/sitting.py"
  - "native/bench/sittings/*.md"
  - "native/bench/proposed_values.py"
  - "native/bench/decisions.py"
  - "native/bench/trial_registers.py"
  - "native/bench/flash_image.py"
  - "native/bench/spare_number.py"
  - "native/bench/shoulder_load.py"
  - "native/bench/rg_h1_hold_home.py"
  - "native/bench/pf1_pinch_force.py"
  - "native/bench/lib/announce.py"
  - "native/bench/lib/before.py"
  - "native/bench/lib/bench_arm.py"
  - "native/bench/lib/gravity.py"
  - "native/bench/lib/keyboard.py"
  - "native/bench/lib/moves.py"
  - "native/bench/lib/pair.py"
  - "native/bench/lib/record.py"
  - "native/bench/lib/records.py"
  - "native/bench/lib/servo_model.py"
  - "native/bench/lib/stops.py"
  - "native/bench/lib/trial.py"
  - "native/bench/lib/bench_bus.py"
  - "native/bench/lib/hat_arm.py"
  - "native/bench/lib/hat_bars.py"
  - "native/bench/lib/hat_link.py"
  - "native/bench/unmeasured.json"
  - "native/bench/unmeasured.py"
  - "robotis_ai_setup/tests/test_native_hat_a_*.py"
  - "robotis_ai_setup/tests/test_native_kernel_*.py"
  - "robotis_ai_setup/tests/native_bench_*.py"
  - "robotis_ai_setup/tests/test_native_bench_*.py"
  - "robotis_ai_setup/tests/test_native_unmeasured.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/armlink/edubotics_armlink/link.py"
  - "native/bench/README.md"
  - "robotis_ai_setup/docker/open_manipulator/feetech_geometry.py"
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
- **`lib/hat_arm.py` is the one session they share**: one thread, heartbeats, the driver's own HOME glide and floor check, a path judged by the driver's box model before it is sent. A program that fails leaves the arm holding and says so; only `release`, after the operator's word, switches the torque off.
- **One way of asking, for every program and for `sitting.py`: `lib/keyboard.py`.** What was typed before the question was printed answers nothing (the terminal's buffer is emptied, and what comes within half a second after it was typed at the question before). Every line is read by the keyboard's own thread, never by the main one, whose read of a Windows console a Ctrl+C need not end; the two share no lock (a Ctrl+C inside `Condition.wait` comes out as a `RuntimeError`, and one in a condition's `__enter__`, which is Python's own, leaves its lock taken for ever; a plain `with threading.Lock()` was never left so), so the main thread of a bench program touches no condition and sets no event (that goes through one), waits with `time.sleep`, and hands lines to a printing thread through a `deque` (`rg_h1_hold_home.py::LivePrinter`); the thread reads only while a question is open (or after `listen()`), so a program the sitting starts has the console alone. A motion, a torque-on and a torque-off wait for the word their question names (`keyboard.go`), never for an Enter; a yes or a no is asked until it is one. `test_native_bench_fences.py::OneKeyboard` finds any other way to the keyboard, `test_native_bench_keyboard.py` starts every program that energises behind a real terminal and types too early, twice and nothing.
- **Ctrl+C ends every bench program in words, wherever it comes.** Its `main` goes through `bench_bus.says_why`, the one place that catches it; the last words come from `bench_bus.POWER`, and in doubt they warn. `test_native_bench_ctrl_c.py` presses the key at the first question and in the middle of every program, behind a real terminal, beside a limp arm and beside one that still stands from the program before, and holds the words against the servos; a program that is not in its table fails it.
- **No program says of the arm what the servos did not say in that moment.** Every program looks once more while its port is open (`Power.look`), also one that switched nothing on: an arm stays under power from one program to the next. A program that could not look says only what it did. Through the board the look is HEALTH's `torque_enable`, dated by the board's own clock (`hat_link.torque_said`), never `torque_mask`: that is what the board switched on, and it reads 0 beside an arm that today's driver left standing. A torque-off is believed when six servos read 0 (`BenchArm.torque_off`, `HatArm.torque_off`, `Pair.end`): today's driver sends one packet to all six, and nobody answers it. Before his hands go to the arm the servos are asked until every one says off (`open_servos(hands=True)`, `HatArm.limp`). A program that ends beside a servo with torque does not end with 0. Every sentence about the arm's state stands in `fixtures/native_bench_state_sentences.json` with what it rests on; `test_native_bench_sentences.py` fails for a new one, and what the played sittings and every tried end put on the screen is held against the same list (`native_bench_said.unlisted`): a sentence formed at run time, or another part's, would be in no source. A program that sends the board no heartbeat asks about an arm that holds before its first measurement (`limp_first(hands=False)`): the board lets it fall after five minutes.
- **Nothing moves, comes under power or is let go unannounced** (`lib/announce.py`): what, how far and how fast (the claw's reach and speed computed from the program's own path), where he stands, what lies under the arm, and what Ctrl+C does in this program. The pages of the sittings are made from the same objects. An arm that hangs drops by as much again when a leg begins at its reading: every leg and glide of the bench begins at the goals the servos hold (`bench_arm.py::glide_home`, `glide_to(from_held=True)`). `native_bench_watch.py` watches the simulated servos while a sitting is played: a motion, a torque-on or a torque-off without its own question before it, or a claw farther out or faster than was said, is a failure.
- **A bench program is proven on broken boards, not only on a good one**: the test modules (`test_native_bench_b4.py`, `test_native_bench_b5.py`, `test_native_bench_b10.py`, `test_native_bench_hil.py`, `test_native_bench_planner.py`, `test_native_bench_loop.py`, `test_native_bench_motion.py`, `test_native_bench_v1_lag.py`, over `native_bench_hat.py`) plant each fault in a copy of `core/` (`hostbuild.core_with`) and the program's own run must fail and name it. A sound arm comes in seven shapes (`native_bench_arms.py`: both planners, slow, heavy, sagging, a weak supply), whose servos are not the model the programs compute with; none of them may be called broken. It weighs what the CAD says, a bag hangs on it only when somebody hung it there, and the arm of the played sittings hangs 2.4 times the tower guard's design. A new bar comes with its broken board. „pass" needs every case; an operator's missed press is „not done", never a failure and never a pass.
- **`native/bench/unmeasured.json` lists every constant that waits for a bench**, with exactly its value; an entry goes only with a signed-off record. Every other number of the arm spec, the core and the HAL has its reason in `test_native_unmeasured.py::ACCOUNTED`; a new number fails until it is in one of the two. `unmeasured.is_empty()` is what a release asks, and a missing or broken file raises. Every entry has a row in `proposed_values.py::RULES` (the gates, the field, the rule, what is safe otherwise): the program reads the records and prints, it changes no value.
- **What his hands do before a step is one table, `lib/before.py`** (12 V, cables, SW1, the bag, where the arm lies): the page prints it, the runner asks it, one word for each thing that is not so already; a plug moves only while the 12 V is off, and what stood near the arm goes away before it moves freely. After a program that failed or broke off the arm may still stand: a hand under its forearm and the 12 V off come first. While a trial is open its value lives on the 12 V: the runner asks nothing about it nor about a plug, but in a sitting that has heard nothing yet, where it asks once whether the 12 V stayed on. **Where the data can say it, they decide**: no servo answers is a question in every program and never a verdict (`bench_bus.open_servos`, `HatArm.powered`), and a hold counts for its bag only when the loads of joints 2 to 4 rose as the bag makes them (`shoulder_load.not_as_said`). A program that asks while `record.signals_held` holds Ctrl+C back fails every test (`free_to_leave`): what is still to be asked after the cases is `cases_run(done=…)`.
- **„Now" is one commit**: the one that ran last on this arm, over all images (`records.builds`); a record of another build is `older`, for the sitting, for the programs that read each other's records and for the values alike.
- **How low an arm may hang has one answer, `hat_bars.of_arm`**: until X2 has measured it, the tower guard's own most (`SAG_FACTOR` = `TOWER_DROOP_KAPPA_V1`, with the guard's own link masses), after it the arm's own number; every bar takes it as an argument without a default. An arm over the first is a finding about the product, not about the board, and is said so in one sentence (`hat_bars.hanging`). Three sets of link masses exist, and each question has its own (`lib/gravity.py`): the guard's for the hang, the CAD's for N·m, the URDF's (2.3 times too heavy) for nothing but the direction of a fall.
- **The shoulder decides what stretches the arm out, not the scale**: `shoulder_load.py` reads its load at one pose come to from both sides, and `refusal` holds each step's own paths to the rated torque on average (root of the mean square) and to the stop rule at the hardest. No reading, no such step.
- **A rule says „keep" only when the data show it.** Missing, older than the arm's last change (`sitting.py changed`) or than the newest build, unanswered, failed and not run are words of their own (`NoAnswer`), and none of them is „keep". `test_native_bench_values.py` takes every number a rule reads away, makes it null, NaN and wrong, for every one of them.
- **How far a joint runs on after a stop has two limits.** Relative: 1.3 times what this arm's own servo can (v²/2A + v·τ from X1 and X2, `lib/stops.py::Servos`); beyond it X5 and X6 fail. Absolute: the owner's (`D-20261224-stop-distance-after-the-bench`), who decides it with the measured centimetres in hand; until then `x5_stops.py::STOP_MOST_CM` is None, X5 gives no pass, and its entry in `unmeasured.json` keeps the list from being empty. X1 and X2 measure and never fail an arm for what they find; the bars of the others (rest, lag) follow their two numbers within limits (`hat_bars.py::own`), and X2 names a joint that hangs or trails beyond them at once. A board that writes other goals than its own rule gives fails whatever the servo makes of them (`goals_beside`). No bar is changed in a program.
- **The record is on the disk after every case** (`record.Keeper`), and every way out, Ctrl+C, a closed console, a defect, a pulled cable, a full disk, leaves a whole one that never says „pass" (`test_native_bench_ways_out.py`); a run that was broken off is never „done" for the sitting (`records.whole`). What was tested is what was flashed: the board names its version and its commit, and `flash_image.py` reads the chip back before it leaves an image where it is.
- **A trial value in a servo's EEPROM is written only by `trial_registers.py`**, the old values on the disk before the first write; until `restore` has read them again after a power cycle every program that asks `bench_bus.require_bench` refuses to start. A run made with a trial counts only when the value was still there when the first `restore` began (`lib/trial.py::counts`), which is noted before its first write. `set` takes only the arm's own values for the old ones: it refuses when a servo carries the trial value already or differs from the arm's newest register dump.
- **`sitting.py` holds the order of everything the owner does**, with what each step waits for; `sittings/*.md` are printed from it (`--page`), never written by hand. A step that fails holds back what rests on it, across sittings. SW1 is glued after sitting 4. A later package's steps beside the limp arm go into `BESIDE_THE_LIMP_ARM`. `test_native_bench_play.py` plays the sittings from the real command lines with a simulated person: a new prompt or a renamed field shows there.
