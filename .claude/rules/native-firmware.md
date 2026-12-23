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
  - "native/bench/lib/hat_arm.py"
  - "native/bench/unmeasured.json"
  - "native/bench/unmeasured.py"
  - "robotis_ai_setup/tests/test_native_hat_a_*.py"
  - "robotis_ai_setup/tests/test_native_kernel_*.py"
  - "robotis_ai_setup/tests/test_native_bench_hat_arm.py"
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
- **Everything that crosses goes through `core/xcore.h`**: `bp_spsc_t` (commands down, frames up, requests; one producer, one consumer) and `bp_latest_t` (a triple buffer for the newest heartbeat and SETPOINT; a double buffer tears when the reader is slower than two publications). C11 atomics with acquire and release, never `volatile`, never a lock. A shared word that goes around these two is a defect, whatever its type.
- **The order is part of the contract, each rule fenced by a planted fault** (`test_native_kernel_two_tasks.py`, ThreadSanitizer on two real threads): `summary` and `accepts` are published BEFORE the ACK that rests on them (a SETPOINT written right after the ACK of its MODE is taken); the bus task takes `down` after popping each command; every command gets exactly one answer record, tagged with its session; a flash write begins only while no command is under way and the kernel's state allows it.
- **What the bus task sends is dropped, never waited for, when the link has no room**, and each kind keeps its share of the 64 slots: every command under way has a slot for its answer (`BP_OUT_ANSWERS`), events have theirs, STATE, HEALTH and ring items take the rest. A lost frame leaves a gap in the wire's `seq`. A new kind of frame is given its share, never the answers'.
- **No unit of the bus task allocates, logs, sleeps, takes a lock or touches flash; flash is the link task's, between `bp_board_flash_begin` and `bp_board_flash_end`** (`test_native_hat_a_static.py`: the units come from the build's own source lists and from what each task reaches; a new `core/*.c` that is not built fails). `core/` names no platform: no `ESP_PLATFORM`, no `CONFIG_*`.

## The HAL's traps

- **`uart_write_bytes` spins when the driver's ring is full**: `hal_link_write` asks for the free size first and reports „no room".
- **The bus task blocks on the UART driver for a long wait and spins only for a short one** (`LONG_WAIT_US`): both cores' idle tasks are watched by the 1 s task watchdog, which must be able to run. `vTaskDelay` there would cost up to a tick of the cycle.
- **An overrun skips its slots**: the cycle's notification count is cleared after each tick (`ulTaskNotifyTake`), so a late cycle never runs twice in a row.
- **A sector erase stops both cores' tasks for up to 400 ms** (datasheet). The cycle resumes, no servo moves, and the monitor is quiet for the epoch. The UART's interrupt does not run either: what its 128-byte FIFO cannot hold of the host's bytes is lost, which is one reason more to write flash only while the arm stands and no command is under way.

## Restarts

- **The link task's monitor restarts the chip when the bus counters stand still for 200 ms outside a flash epoch** (`core/monitor.c`); it reads the clock BEFORE and AFTER the counters, so a sampler that was itself held up never takes its own delay for a hang. The task watchdog (1 s) is for both tasks hanging, the interrupt watchdog for a core that takes no interrupt.
- **Every start only reads the bus.** A torqued arm is adopted at the goals its servos hold, with `restart_hold`; nothing is written before a host asks. `boot_id` is new at every start and is the only reset detector.

## Proofs and their limits

- **`build.sh --qemu-board` runs the image just built, byte for byte, under the pinned QEMU** with `feetech_sim` on its bus, then a copy with `qemu_board/qemu_hooks.c` in it that hangs or crashes each task. Two QEMU faults are worked around, not findings: a byte on UART0 while the image starts, and any start after a software reset, crash every ESP-IDF image there (its interrupt matrix keeps a line's level). Whether the real chip minds a talking host at its start is HIL item `probe-while-booting`.
- **`--qemu-vectors` runs every family the two host runners know** (read out of their dispatch functions), once without and once with `BP_TRACKER`; the same build measures the core's instructions per cycle against `CYCLE_COST_MAX` and `COMMAND_COST_MAX`.
- **The atomics must be instructions**: `fwbuild.py::atomics_problems` refuses a core that calls an `__atomic_*` library.
- **`--acceleration` and `--tracker` build a `bench` image for the motion gates; `kernel.c` refuses both in any other variant**, and the image's version names them (`bench-254t`). Changing the table in `arm_spec.py` stays ask-first (Rule §2).

## The bench programs that move the arm

- **`lib/hat_arm.py` is the one session they share**: one thread, heartbeats, the driver's own HOME glide and floor check, a path judged by the driver's box model before it is sent. A program that fails leaves the arm holding and says so; only `release`, after the operator's answer, switches the torque off.
- **A bench program is proven on broken boards, not only on a good one**: `test_native_bench_hat_arm.py` plants each fault in a copy of `core/` (`hostbuild.core_with`) and the program's own run must fail and name it. A new bar comes with its broken board. „pass" needs every case; an operator's missed press is „not done", never a failure and never a pass.
- **`native/bench/unmeasured.json` lists every constant that waits for a bench**, with exactly its value; an entry goes only with a signed-off record. `unmeasured.is_empty()` is what a release asks, and a missing or broken file raises.
