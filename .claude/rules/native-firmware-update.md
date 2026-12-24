---
paths:
  - "native/firmware/core/dfu.*"
  - "native/firmware/core/passthrough.*"
  - "native/firmware/hat_a/main/hal_update.c"
  - "native/firmware/hat_a/partitions.csv"
  - "native/firmware/hat_a/sign_release.sh"
  - "native/firmware/hat_a/tools/fwimage.py"
  - "native/firmware/hat_a/tools/fwsign.py"
  - "native/firmware/hat_a/tools/pilot_gate.py"
  - "native/firmware/hat_a/tools/qemu_update.py"
  - "native/armlink/edubotics_armlink/dfu.py"
  - "native/protocol/edubotics_boardproto/fwcheck.py"
  - "native/protocol/edubotics_boardproto/passthrough_client.py"
  - "native/devboard/edubotics_devboard/softflash.py"
  - "native/devboard/edubotics_devboard/update_rig.py"
  - "native/bench/p7_ota_power_cut.py"
  - "native/bench/lib/hat_update.py"
  - "native/KEYS.md"
  - "robotis_ai_setup/tests/test_native_dfu*.py"
  - "robotis_ai_setup/tests/test_native_passthrough.py"
  - "robotis_ai_setup/tests/test_native_fwcheck.py"
  - "robotis_ai_setup/tests/test_native_hat_a_signing.py"
  - "robotis_ai_setup/tests/test_native_bench_update.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/armlink/edubotics_armlink/link.py"
  - "native/armlink/edubotics_armlink/client.py"
  - "native/firmware/core/kernel.c"
  - "native/firmware/hat_a/main/hal_bus.c"
  - "native/firmware/hat_a/tools/qemu_board.py"
  - "native/firmware/hat_a/build.sh"
  - "native/bench/unmeasured.json"
  - "native/bench/unmeasured.py"
---

# native-firmware-update

_The board's signed update with rollback, its provisioning gate, the arm link's half of both, the pilot signing and what proves them (spec B, B10). Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`. The two tasks and the flash rules around it: `.claude/rules/native-firmware.md`._

## The board

- **The chip's bootloader checks no signature** (no secure boot, owner R2). So nothing is ever written into a slot that the next start may take: `DFU_BEGIN` is refused `dfu_unconfirmed` while the running image is on trial OR another one is selected, and `selected` is set before the selection is written. The way out is a confirm, REBOOT or the power switch.
- **An image is banned on evidence only, once** (`bp_dfu_judge`): it was on trial, the bootloader gave it up, AND the chip restarted by itself (software, panic, a watchdog, a locked CPU). A power cut, EN, a brown-out never ban; no count of tries either. What was on trial is written before the image is selected. Gone in the write of the verdict itself, the image gets one more trial.
- **A new image is confirmed by the host, never by itself**: `DFU_CONFIRM` with its build number, after 100 cycles of the bus task, and only when the servo probe is no worse than under the old image. A mute image therefore heals itself: the next reset brings the old one back.
- **Never an older build**: more than the larger of the kept counter and the running number, per variant. Every refusal has its own code and German sentence.
- **`dfu_offset` names the chunk that is due**, one past the last once the image is there. An update never goes on across a new session, a HELLO ends it; 30 s without a frame end it too.
- **The record (`bp_record_t`) grows only at its end**, and a shorter or longer one from another firmware is read as far as it goes. NVS that cannot be read is erased: counters are lost, never the way to the next update.

## The HAL (`hal_update.c`)

- **The start's flash work runs at the idle task's priority.** At the main task's own it starves core 0's idle task; the 1 s task watchdog then restarts the board, and in an image's first start that counts against the image (seen under QEMU in 32 of 400 starts).
- **Only `unwatched()` leaves the task watchdog, for `esp_ota_end` alone**, and comes back on its one way out; everything else erases one sector at most and pauses.
- **The tick wakes the bus task through a semaphore, never a task notification**: right after a flash write ESP-IDF parks a notified task of core 1 in core 0's list, and it sleeps on (`hal_bus.c`).

## The provisioning gate

- A true-random, counter-mixed, single-use nonce that expires after 60 s; 64 bytes are signed (nonce 32, MAC 6, counter 4, `EDUBOTICS-PROVISION-V1` 22). 2 s of lock-out after a wrong signature and after every start. Only with every answering servo off. Writes only to the registers `provision()` writes; one packet a cycle; 10 minutes of silence or `PASSTHROUGH_END` restart the board.

## The arm link

- **One chunk at a time** (`dfu.py`): an erase stops the board's UART for up to 0.4 s. **A stop during an update is held back until the running chunk is answered** (`link.py::_send_held`): sent into an erase it would be sent three times in 0.3 s, never answered, and the session with the update would be gone. The arm is limp.
- **The arm link confirms an image on trial at any connect** (`dfu.Confirmer`, asked by `supervise`), so a PC that went off in the wrong moment costs nothing.
- **A board this app cannot speak to is opened for its update alone** (`UPDATE_ONLY_CODES`), never one that is newer (`app_too_old`).
- **The bound of an update is `fw_update_timeout_s(size)`**, twice the worst case by the flash's datasheet; there is no fixed 120 s. A caller watches the progress; no step takes `STEP_TIMEOUT_S`.

## Signing for a school

- **`sign_release.sh --channel pilot` refuses (exit 3, the key unused) while `pilot_gate.py::PILOT_CONDITIONS` has one open**: `OWNER-FW-CI` answered, `unmeasured.json` empty. A part with a condition of its own adds ONE line there; a value that must name a bench record asks `signed_off`, never whether there is text. The image itself: `prod`, a committed state, both committed public keys, every check of `build.sh` passed (`not_checked` is no pass), newer than all of `native/firmware/releases/`.
- **`fwcheck.py::verify_signed_image` is the one check of a signed image**; the installer's build and the signing script both ask it. No key is ever loaded by our code: openssl alone gets a key's path.

## What proves it, and what not

- The core: `test_native_dfu.py`, `test_native_passthrough.py` (each with a table of planted faults) and **`test_native_dfu_walk.py`**, random lives with the power cut inside any flash operation; `EDUBOTICS_UPDATE_LIVES=<n>` for a long walk. Its rules are written without looking at the core: a change of behaviour changes both.
- The chip's side: `qemu_update.py` inside `build.sh --qemu-board`, with ESP-IDF's own bootloader and partition table. A cut there is a flash as it stood after the first k writes, the next one done in part (`--update-cuts`, `--update-seed`; the manifest names the seed). It cannot show a flash cell that reads now 0 and now 1, the time a real flash takes, nor a software reset: those are P7's (`p7_ota_power_cut.py`) and the HIL items `dfu-signature`, `passthrough-idle`, `prov-nonces`.
