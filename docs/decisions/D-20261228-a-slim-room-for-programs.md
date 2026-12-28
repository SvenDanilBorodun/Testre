---
id: D-20261228-a-slim-room-for-programs
date: 2026-12-28
status: accepted
decided-by: conductor
title: The room for Python and Java holds what a class can meet and no more
supersedes:
superseded-by:
amends: D-20261224-caught-memory-error
amended-by:
---

# The room for Python and Java holds what a class can meet and no more

## Context
The wall around a pupil's program had grown to 1,903 lines and 6,381 lines of tests, much of it against somebody who hides files, shuts folders or fills memory on purpose. The owner, 2026-12-28: „keep the wall for now if we are using the best, most reliable, clean, but very short and simple, not over-engineered slim solution“. The builder's page went through every part: against what, how likely in a class of 13-year-olds, what Windows does by itself.

## Options
For each part: keep, make simpler, take out. Three cuts change what a program may do, so they are named here.

## Decision
The conductor's, on the builder's table, from the owner's word above. It is not the owner's own answer to each.
- **Shared memory is bounded by nobody any more.** No limit of a Job counts it, no lesson uses it, and only an intended attack takes gigabytes of it. This amends the consequence of `D-20261224-caught-memory-error`; its decision stays.
- **Python's own processes do not work** (`multiprocessing`'s queues, pipes and pools, asyncio's processes): 29 lines renamed their pipes, and no class of 13-year-olds meets them. This amends „a program of today's lessons runs“ (owner, 2026-12-23) in this one point. Threads and `subprocess` work, and the teachers' page says it.
- **Where Windows' firewall service is switched off a program may have a network.** Written down, nothing is built. It still reads no file and no recording.
- `native/tests/tools/sandbox_at_the_screen.py` stays until the bench, because the owner asked for that test (`D-20261223-student-programs-same-desktop`), and goes after that evening.

## Consequences
What stays whatever it costs: no recording deleted or sent, no network (but for the line above), one pupil's leftovers never reach the next, „Stopp“ ends everything at once, the robot only through the checked door, its 30 Hz undisturbed, and nothing starts without the room. Simpler ways took the place of the rest: the container's folder is moved away and made new (which empties its places in the registry too), one look at the disk counts what a program wrote, the installer shares the app's folder once. The three open points are in `docs/KNOWN-ISSUES.md`, each with what would reopen it.
