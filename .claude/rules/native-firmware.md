---
paths:
  - "native/firmware/core/**"
  - "native/firmware/hat_a/**"
  - "native/firmware/host/**"
  - "native/protocol/arm_spec.py"
  - "native/devboard/**"
  - "native/armlink/**"
  - "native/tests/test_arm_link_suites.py"
  - "native/tests/test_arm_link_on_a_serial_line.py"
  - "native/tests/test_board_vectors.py"
  - "native/tests/test_left_out_by_an_if.py"
  - "robotis_ai_setup/tests/test_native_armlink_*.py"
  - "native/bench/b4_link_loss.py"
  - "native/bench/b5_stall_smoothness.py"
  - "native/bench/b10_seam.py"
  - "native/bench/hil_checklist.py"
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
  - "native/bench/README.md"
  - "native/engine/edubotics_proc/spawn.py"
---

# native-firmware

_The HAT (A)'s firmware (spec B, B03, B08, B09): two tasks and what crosses between them, what each may do, how the board restarts, what its proofs are, the bench programs that move the arm behind it, and the simulated arm that stands for it on a PC. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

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
- **A bench program is proven on broken boards, not only on a good one**: a test module per program (`test_native_bench_b4.py`, `test_native_bench_b5.py`, `test_native_bench_b10.py`, `test_native_bench_hil.py`, all over `native_bench_hat.py`) plants each fault in a copy of `core/` (`hostbuild.core_with`) and the program's own run must fail and name it. A new bar comes with its broken board. „pass" needs every case; an operator's missed press is „not done", never a failure and never a pass.
- **`native/bench/unmeasured.json` lists every constant that waits for a bench**, with exactly its value; an entry goes only with a signed-off record. Every other number of the arm spec, the core and the HAL has its reason in `test_native_unmeasured.py::ACCOUNTED`; a new number fails until it is in one of the two. `unmeasured.is_empty()` is what a release asks, and a missing or broken file raises.

## The simulated arm on a PC

- **The soft board is this core compiled for the PC, by one command line on every system** (`hostbuild.build_kernel_lib`), without an `#ifdef` for one. On Windows the compiler is MinGW-w64's GCC, the release the chip's image is built with, dependent on no Visual Studio; GitHub's image has it as `cc.exe` on the machine's PATH, and the tests' standard user runs it. Nothing else decides about a compiler than `hostbuild.need_compiler`, which fails under GitHub Actions and on both legs of the native proof. `test_board_vectors.py` holds the Windows leg's build to the vector families the chip runs, by `fwbuild.py`'s own judgement; on Linux ci.yml's native-tests has them, so they run once on each system.
- **The arm link's own tests run where the students are**: ci.yml's native-tests runs `test_native_armlink_*` on Linux, `test_arm_link_suites.py` the same modules on the Windows leg, by the same script, a process each. `NOT_ON_WINDOWS` there holds every skip with its reason, and nothing else may be skipped. No test under `native/tests` nor of these modules is left out by an `if` on one platform: `test_left_out_by_an_if.py` finds it, since a run says nothing of a test that is not there. A real child starts through `edubotics_devboard/children.py`, which is the station's own `spawn.spawn_child`, never through `pass_fds` or PYTHONPATH: Windows has no such descriptors, and the shipped interpreter ignores the variable. Whatever a child has loaded goes after the child.
- **Two kinds of port, and what each can show.** `SoftBoardSerial` and `WallPort` are objects in the arm link's own process: its rules, most of them on an injected clock. `serial_line.Line` is a line the system carries, a pseudo-terminal or, on Windows, a named pipe under pyserial's own Windows port (`protocol_pipe.py`): the opener, pyserial, two threads on one handle, a second process, a cable pulled and put back. None shows the USB chip and its driver, so no baud rate, no EN pulse, no error text of a real unplug.
- **A port belongs to one opener at a time**, on the simulated PC (`usb_world.World.open`) as on a real one. Only the error number 5 says busy (`transport._is_busy`): other numbers are a PermissionError to Python too, and a port whose driver hangs is broken. So whoever gives up a client closes what it holds: a board client whose port failed lets go of it before anybody searches (`BoardClient.release_port`, called by the arm link's `supervise`), and a first start that finds no arm to work with does too; a port still open would refuse the arm link's own search for good. **A board that comes back with silent servos is taken, not dropped** (its USB plug came before its 12 V): one session in which it finds its servos by itself, as when the 12 V go in the middle of a lesson; closed and searched again it would never come to rest. Each search passes over the port the OTHER arm has at that moment, never the one it had at the start: cables change places. A cable can go at any question of the discovery too: that port is let go, the search goes on with the others, and the arm link lives (`discovery.py::_classify`, `LeaderScan.poll`).
- **A leader's late answer is waited for (`leader_bus.Patience`, bounded for the whole check), a lost one asked for once more, and between the two questions stands a PING** (`leader.Questions`; PREPARE with its readings, and the scan). Late answers come in spells, so a second question alone does not help against them. The PING is no politeness: an answer does not name its question, and without it a late 0 of Max_Torque_Limit passes for Torque_Limit's, a leader that is not limp for a limp one (`test_no_late_answer_passes_for_the_answer_to_another_question`). A wrong value is refused at its first answer, never asked for twice, and it alone sends the student to EduBotics; a silence speaks of the cable of that servo (`leader_silent`). Before a question gives up it looks into the port once more: a program that stood still finds its answer there.
- **An age that decides about motion counts from the earliest instant its reading can stem from, never from when it was fetched.** While the program stands still, answers lie in the ports with the poses of before; counted from the fetching they passed for new, and an arm began to follow with a step of 0.8 rad where 0.30 is the bound. A leader's reading and the relay's slope count from the question (`request_mono_ns`), a STATE by the board's own clock (`clock.BoardClock`: a full port keeps the OLDEST bytes), a PREPARE from its first question, the leader's speed by the shortest time two readings can be apart; `op_teleop_on` asks for the ages once more in the hold that sends the MODE, and holds no lock while it waits. `arrival_mono_ns` stays what it says and goes to the app; whoever decides by it there needs the board's own time as well (`test_native_armlink_teleop.py::AfterAStandStill` has one test for each).
- **A leader that nobody reads is looked after** (`link.py::_look_after_the_leader`: one PING every two seconds, for the port's sake; an unanswered one says nothing). Without it a cable that is out and in again between two lessons leaves a dead port open and the next start says that there is no leader. The look goes on while the teleoperation is LOST: that state lasts until somebody ends it. A test that means the relay counts `leader_readings()`, never every packet.
- **The end of the engine's pipe is an end, however the system tells it** (`ipc.FrameReader.read_once`): a socket ends in the read, a Windows pipe already in `poll`, by a `BrokenPipeError`. Taken for a broken stream it would be exit 4, a fault, instead of 0. And a Windows pipe hands over whole messages, so a frame begun and never finished exists on a socket alone.
