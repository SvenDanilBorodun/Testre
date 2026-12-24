---
id: D-20261223-link-task-watchdog
date: 2026-12-23
status: accepted
decided-by: owner
title: The board restarts itself when the part that talks to the PC hangs
supersedes:
superseded-by:
amends:
amended-by:
---

# The board restarts itself when the part that talks to the PC hangs

## Context
The HAT's firmware runs two tasks (`.claude/rules/native-firmware.md`). The bus task holds the arm and was under ESP-IDF's 1 s task watchdog; the link task, which talks to the PC, was not. A link task that hangs left a held arm nobody could reach: no STOP, no STATE, and after 300 s without a host the arm fell limp. The checker of package B09 found it and named the firmwares that do it the other way (Klipper and PX4's IO processor feed their hardware watchdog from the loop that talks to the host).

The question as it was put to the owner (Rule §2): „If the part that talks to the PC hangs, the board restarts itself, keeps holding the arm and is reachable again after about 1.5 seconds.“

## Options
- The link task goes under the 1 s task watchdog: a hang costs a motion, never the hold.
- Leave it as it is: the arm holds for five minutes, nobody can stop or move it, then it falls limp. While the app runs, its search for the board helps by itself (it pulses the board's reset line after about a second without an answer); without a PC only the RESET key or the 12 V switch does.

## Decision
Owner, 2026-12-23, to this question together with three others of the same day: „Yes I do“.

## Consequences
- `hal_link.c::link_task` subscribes to the task watchdog and feeds it in every pass. The restart is the one every other crash takes: nothing is written to the servos, the arm is adopted at the goals it holds, `restart_hold` is latched and a host has to clear it. Under QEMU the board answers again about 1.7 s after the hang began: 1 s until the watchdog bites, the start, and the host's HELLO.
- Nothing on the link task may take a second any more. The longest today is a sector erase, 400 ms by the flash's datasheet. The update package (B10) must take the task off the watch around `esp_ota_end` and `esp_ota_set_boot_partition`, which verify the whole image in one call.
- A false restart in a lesson would be worse than the hang it cures: `build.sh --qemu-board` measures the task's longest pass, and `test_native_hat_a_static.py` holds the subscription.
- Exactly this was allowed. A second watchdog, another timeout or a restart for another reason is a new question. The bench signature before a release stays as it was.
