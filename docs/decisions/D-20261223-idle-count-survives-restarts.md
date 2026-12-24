---
id: D-20261223-idle-count-survives-restarts
date: 2026-12-23
status: accepted
decided-by: owner
title: The five minutes without a host keep counting across restarts of the board
supersedes:
superseded-by:
amends:
amended-by:
---

# The five minutes without a host keep counting across restarts of the board

## Context
An arm that no host has talked to for 300 s is let go (owner R5, reworded by D1: `core/watchdog.h`). The count lived in the board's memory and began again at every start, so a board that restarts more often than every five minutes held an arm nobody talks to for ever: an hour of restarts, every second or every 299 s, left it torqued. The checker of package B09 found it.

The question as it was put to the owner (Rule §2): „The 5 minutes keep counting across restarts, then the arm goes limp as you decided.“

## Options
- The count goes on across a restart.
- Leave it as it is: a board that restarts again and again never lets go, and the servos stay hot under load until somebody switches the 12 V off.

## Decision
Owner, 2026-12-23, to this question together with three others of the same day: „Yes I do“.

## Consequences
- When a heartbeat or an ENERGISE begins the 300 s anew, the bus task keeps that MOMENT in two words of RTC memory: the count of the RTC timer, which runs on through a restart and begins at zero with the power (ESP32 technical reference manual 5.9, §9.3.12: no reset but the power-up stops or resets it). The next start asks how long ago it was. So the time in which the board does not run counts too: a board that dies half a second after every start, or hangs in every start until its watchdog bites, lets go like one that runs.
- **The arm must never fall early.** The timer runs on an RC oscillator, so only 95 % of what it says counts, for the time before and in a restart; after the start the board's own clock counts. An arm nobody talks to is therefore let go between 300 s and about 316 s after the last heartbeat when the board restarted meanwhile, and after 300 s when it did not. Whatever cannot be trusted means zero, the behaviour of before: a power-on (the RESET key and a port opened with DTR/RTS are power-ons for the chip), a word whose check does not fit, a count before the kept moment.
- **How far the oscillator is off is not known.** The board measures it against its crystal at every start; how far it drifts from there with the temperature nobody has measured, and Espressif names no figure. More than 5.2 % fast and the arm could fall early. The HIL item `idle-across-restart` measures it on the board; it stands in `native/bench/unmeasured.json` until then.
- One gap is left on purpose: a heartbeat (or an ENERGISE) that falls into the very cycle in which the board dies is not kept; nor is one that comes while the bus task hangs, up to the second its watchdog takes. After 300 s of silence before it, the arm then goes limp right after the restart. A host that is there speaks again before that.
- A board that dies in its very first cycle, every time, never lets go: the torque-off needs the second one.
- What the chip's documents promise is one thing, what this chip does another: the same HIL item restarts a held arm at a known age. It needs REBOOT, which the update package (B10) brings.
- Changed 2026-12-24, after the independent check: the first version kept the time itself, with every cycle, and did not count the restarts; a board that died in its second cycle would have held the arm for 21 minutes, one that hung there for 57.
- Exactly this was allowed. Another time than 300 s, or a torque-off for another reason, is a new question. The bench signature before a release stays as it was.
