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
  - "native/firmware/hat_a/tools/update_ground.py"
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
  - "native/firmware/hat_a/tools/qemu_serve.py"
  - "native/tests/test_whole_chain.py"
  - "native/firmware/hat_a/build.sh"
  - "native/bench/unmeasured.json"
  - "native/bench/unmeasured.py"
  - "robotis_ai_setup/tests/test_native_hat_a_static.py"
---

# native-firmware-update

_The board's signed update with rollback, its provisioning gate, the arm link's half of both, the pilot signing and what proves them (spec B, B10). Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`. The two tasks and the flash rules around it: `.claude/rules/native-firmware.md`._

## The board

- **The chip's bootloader checks no signature** (no secure boot, owner R2). So nothing is ever written into a slot that the next start may take: `DFU_BEGIN` is refused `dfu_unconfirmed` while the running image is on trial OR another one was selected in this run of the board, and `selected` is set before the selection is written. The way out is a confirm, REBOOT or the power switch.
- **No refusal's way out may lead back to it.** At a start the bootloader has just tried the selected image: one that does not run then does not load, and nothing but an update cures that. So no start remembers „another image is selected“ (until 2026-12-25 one did: a single bad spot in the confirmed image, and that board took no update ever again).
- **What happens to the arm, a plug or the link is no evidence about the image.** A build is banned (`dfu_rejected`) only after `BP_DFU_TRIALS` (3) trials it ended BY ITSELF: a panic, a watchdog, the bus monitor, its self-test (`dfu.c::ended_itself`, `strike`). A power cut, EN, a brown-out count for nothing, however often; so does a restart somebody asked for, whoever asked: REBOOT lets the image on trial go first (`bp_dfu_let_go`, written in every state REBOOT is taken in). A newer build begins at nothing. There is no other way to a ban. (Until 2026-12-24 one 12 V plug pulled in the minute of an update banned a sound release on that arm for good.)
- **A new image is confirmed by the host, never by itself**: `DFU_CONFIRM` with its build number, after 100 cycles of the bus task, and only while the servo probe is no worse than when the update BEGAN: `DFU_BEGIN` probes the arm, for a limp arm that was well is not probed again. A mute image therefore heals itself: the next reset brings the old one back.
- **„The arm is limp“ is what the servos say, never `torque_mask`** (the board's belief: servos can be switched on behind its back, and a refused torque-off leaves it 0). `DFU_BEGIN` asks every servo of the arm that has answered since the start (`kernel.c::arm_refusal`, `bp_probe_torqued`), before the probe, so that a refusal changes neither belief nor state, and after it, for who has just come. One that says nothing any more is unknown, not off: `dfu_state` with its bit in the detail. A board that has met NO servo since its start takes the update all the same: a firmware that cannot speak to its servos is cured by nothing else. The mask itself stays the belief, the rail rests on it.
- **Never an older build**: more than the running number, and no less than the kept counter, per variant. The counter's own number is let in while an older image runs: that board was repaired over USB, and the counter outlived its image. Every refusal has its own code and German sentence; none sends a teacher to switch the supply off, for the arm must answer.
- **An update goes on when the trial's record cannot be written**; then nothing is compared at the confirm and nothing can be banned. A challenge of the gate does need its counter written.
- **Before the first byte goes into the other slot, and at the start that finds a trial failed, BOTH selection entries name the running image**, whatever they read (`hal_update.c::name_running`, the HAL's `keep`; a cell that a power cut left half programmed reads now 0 and now 1, one that went bad names nobody, and without an entry slot 0 starts, whatever lies there). The entry that names it already is written last, each is read back, so at every moment one is good. **A start that runs another image than the selected one writes nothing**: whether that one will not load again or did not load once, it cannot know, and writing would throw a sound firmware away for an older one. **An image on trial never confirms itself this way**: refused while its own entry says PENDING; cannot that entry be read, the kept record says that it is on trial (`BP_DFU_UNREAD`).
- **What was refused for its hash or signature is made unstartable at once** (`wipe`); **an image that failed its trial stays, and is not selected**: it is ours, and all there is should the running one go bad. (Without the second entry one bad spot months later would have started it, from slot 0, for ever.) `test_native_dfu.py::Signature` holds the whole table: every moment of a board's life times every single entry or slot gone bad. „Rolled back“ (`ota_state` 2) is therefore said by the first start after it alone.
- **One hole of the bootloader stays**: a power cut inside the write of the selection can spoil its state word alone, which no checksum covers; then the new image runs at once as if confirmed, without a trial. It is ours, whole and signed; what is lost is the way back should it be bad (83 of 5 721 cuts in that write, on ESP-IDF's code with simulated cells). The bootloader's own „aborted“ and the start's write after a failed trial have the same moment. So one cut CAN end in a board that starts the same crashing image for ever, but only with a release of ours that crashes at every start.
- **`dfu_offset` names the chunk that is due**, one past the last once the image is there. An update never goes on across a new session, a HELLO ends it; 30 s without a frame end it too.
- **The record (`bp_record_t`) grows only at its end**, and a shorter or longer one from another firmware is read as far as it goes. NVS that cannot be read is erased: counters are lost, never the way to the next update.

## The HAL (`hal_update.c`)

- **The start's flash work runs at the idle task's priority.** At the main task's own it starves core 0's idle task; the 1 s task watchdog then restarts the board, and in an image's first start that counts against the image (seen under QEMU in 32 of 400 starts).
- **Only `unwatched()` leaves the task watchdog, for the two calls that check a signature** (`esp_ota_end`, the gate's), and comes back on its one way out; everything else erases one sector at most and pauses.
- **The tick wakes the bus task through a semaphore, never a task notification**: right after a flash write ESP-IDF parks a notified task of core 1 in core 0's list, and it sleeps on (`hal_bus.c`).
- **The soft board cannot see this file**: it has a flash, keys and random numbers of its own. `test_native_hat_a_static.py::UPDATE_FACTS` holds its words; a new function of the unit goes there, into `softflash.py`, and into every host harness that fills `bp_update_hal_t`.

## The provisioning gate

- A true-random, counter-mixed, single-use nonce that expires after 60 s; 64 bytes are signed (nonce 32, MAC 6, counter 4, `EDUBOTICS-PROVISION-V1` 22). 2 s of lock-out after a wrong signature and after every start. Only while every servo the last probe heard reads torque off NOW: one that says nothing any more keeps it shut (`read`), unknown is not off. Writes only to the registers `provision()` writes; one packet a cycle; 10 minutes without a packet or `PASSTHROUGH_END` restart the board; a challenge keeps nothing open.

## The arm link

- **One chunk at a time** (`dfu.py`): an erase stops the board's UART for up to 0.4 s. **A stop during an update is held back until the running chunk is answered** (`link.py::_send_held`): sent into an erase it would be sent three times in 0.3 s, never answered, and the session with the update would be gone. The arm is limp.
- **The arm link confirms an image on trial at any connect** (`dfu.Confirmer`, asked by `supervise`), so a PC that went off in the wrong moment costs nothing.
- **A board this app cannot speak to is opened for its update alone** (`UPDATE_ONLY_CODES`), never one that is newer (`app_too_old`).
- **The confirm is asked again until `CONFIRM_S` is over**, `dfu_unconfirmed` included: a plug may be put back, a lost reply comes again. It is asked only once a STATE has come in which the image reads its whole arm (`reads_its_arm`): a good probe says nothing of a cycle that hears no servo.
- **A new image that answers nothing, on a port that is well, gets one EN pulse** (a power-on to the chip) and the sentence `fw_silent`; one under which not every servo answers goes back by REBOOT, `fw_arm_silent`. Nobody is sent to look for a USB cable that is in. Neither is held against the image by the board, so the engine has to remember them (spec C, C7-02).
- **The bound of an update is `fw_update_timeout_s(size)`**, twice the worst case by the flash's datasheet; there is no fixed 120 s. `Updater` holds itself to it and each step to `STEP_S`, the engine waits a little longer (`STEP_TIMEOUT_S`) and watches the progress.

## Signing for a school

- **`sign_release.sh --channel pilot` refuses (exit 3, the key unused) while `pilot_gate.py::PILOT_CONDITIONS` has one open**: `OWNER-FW-CI` answered, `unmeasured.json` empty, the owner's last word on P7 and on HIL a yes that names records which are there, whole and of that gate, the protocol frozen. A part with a condition of its own adds ONE line there; a value that must name a bench record asks `signed_off`, never whether there is text. The image itself: `prod`, a committed state, both committed public keys, every check of `build.sh` passed (`not_checked` is no pass), newer than every number signed on any branch or worktree of this repository, by at most `MAX_JUMP` (a board never goes back, so one slip would lock every arm out).
- **What is checked is what is signed.** The script copies the image and its two papers first (`fwsign.py take`) and checks, signs, verifies and records THAT copy, so a build that lands while openssl waits for the passphrase changes nothing. And what the gate reads is what was committed: HEAD is the commit the image was built from, nothing under `native/` is changed, ignored, hidden from git or a link out of the checkout (`fwsign.py::committed_state`).
- **`fwcheck.py::verify_signed_image` is the one check of a signed image**; the installer's build and the signing script both ask it. No key is ever loaded by our code: openssl alone gets a key's path.

## What proves it, and what not

- The core: `test_native_dfu.py`, `test_native_passthrough.py` (each with a table of planted faults) and **`test_native_dfu_walk.py`**, random lives with the power cut inside any flash operation; `EDUBOTICS_UPDATE_LIVES=<n>` for a long walk. Its rules are written without looking at the core: a change of behaviour changes both. Until 2026-12-24 it took a REBOOT under a trial for evidence and an arm for something that always answers, and so walked past the ban above: a rule asks who caused what.
- **One update goes through the app in the whole chain** (`native/tests/test_whole_chain.py`, on the shipped image with public keys of the test), the good case, and the arm is found again after it. The emulator does not come back from a software reset: the rig switches the board off and on behind the REBOOT (`qemu_serve.py`). Everything that can go wrong is held one storey lower.
- **P7 holds for an update, not for a build** (`update_ground.py::fingerprint`: the update's own code, the start's, the partition table, the settings, the toolchain image; comments and blank lines aside). Every manifest and every P7 record carries it, sitting 6 counts its cuts by it, and the pilot gate compares it with the checkout. A file that changes how an update is written, selected or started goes into its lists.
- **P7's board has ONE supply, the USB cable in its ESP32 socket** (`before={"usb": "board", "power": "off"}`): the 12 V or the cable in the servo socket keeps it alive, and a cut is none. That is „not done“, said once and asked right (`fed_on`), never the board's failure.
- **P7 asks after every cut where the board comes from** (`reset_reason`, `boot_id`), and reads an answer that stayed away before the plug was pulled as the board's fault, never as the cut (`p7_ota_power_cut.py::by_itself`); a plug that came out where nobody asked for it is „not done“, never the board's failure (`unasked`). Its records name their image `p7`: the board's own version counts up with every update that gets through, and a second day would find none of the first one's cases.
- The chip's side: `qemu_update.py` inside `build.sh --qemu-board`, with ESP-IDF's own bootloader and partition table. A cut there is a flash as it stood after the first k writes, the next one done in part (`--update-cuts`, `--update-seed`; the manifest names the seed). Its write log is never flushed to the disk (`cache.no-flush`), or a busy disk stops a core for longer than the interrupt watchdog waits. A board that restarted by itself on a computer on time fails a scenario that went well otherwise, and so do more lost answers than one in a hundred (`lost_at_most`). It cannot show a flash cell that reads now 0 and now 1, the time a real flash takes, nor a software reset: those are P7's (`p7_ota_power_cut.py`) and the HIL items `dfu-signature`, `passthrough-idle`, `prov-nonces`.
