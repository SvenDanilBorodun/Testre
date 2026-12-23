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
- The bus task writes the time since the last heartbeat, or the last ENERGISE if that was later, into two words of RTC memory with every cycle; the next start counts on from there. A heartbeat clears it as before.
- **The arm must never fall early.** Whatever cannot be trusted means zero, the behaviour of before: a power-on (the RESET key and a port opened with DTR/RTS are power-ons for the chip) and a brown-out, a value whose check does not fit, one out of range. And no more ever counts than the RTC timer says the board has had power, because the chip's memory survives a power-on (ESP32 technical reference manual 5.9, §7.1: no reset level clears the RAM).
- The time from the last cycle before a restart to the first tick after it is not counted: up to 1 s of a hang and about 0.4 s of a start, each time.
- What the chip's documents promise is one thing, what this chip does another: a HIL item restarts a held arm at a known age. It needs REBOOT, which the update package (B10) brings.
- Exactly this was allowed. Another time than 300 s, or a torque-off for another reason, is a new question. The bench signature before a release stays as it was.
