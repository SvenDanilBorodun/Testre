---
id: D-20261223-bench-bars-cycle-and-stream
date: 2026-12-23
status: accepted
decided-by: owner
title: One control step may take 3 ms, and the stream test judges 1.2 s after a stall
supersedes:
superseded-by:
amends:
amended-by:
---

# One control step may take 3 ms, and the stream test judges 1.2 s after a stall

## Context
Two bars of the native firmware's bench gates could not be met by a perfect board (package B09). X9 asked for `max_cycle_us` ≤ 2 ms, while the servo bus alone needs 2.0 ms at 20 µs servo turnaround and 2.6 ms at 100 µs, by the 1 Mbaud wire. B5 asked for a p99 joint error with 500 ms stalls of at most 1.5 times the one without; in a 30 Hz stream the rows of the stall are lost, so the error is 3 to 10 times as large whatever the board does.

The questions as they were put to the owner: „The time limit for one control step becomes 3 ms instead of 2 ms, because the cable alone needs 2.0 to 2.6 ms.“ and „The smoothness test judges 1.2 seconds after a connection loss, plus a fixed limit for how far the arm may be off.“

## Options
- The two bars as quoted.
- Leave them as they are: both gates fail on every board, and a bench day ends with a red that says nothing.

## Decision
Owner, 2026-12-23, to these questions together with two others of the same day: „Yes I do“.

## Consequences
- X9: at most 3.0 ms with servos that answer as fast as B1 expects, in motion, in the HEALTH windows without a lost reply (`hil_checklist.py`, item `cycle-time`, on the prod image and on the tracker's).
- B5: a stream is judged from 1.2 s after each stall's end; every run, the ones without a stall too, also against a fixed limit per joint that does not come from the board (`lib/hat_bars.py`). The whole run's error is still recorded and shown.
- Both numbers wait for the bench like every other bar; slower servos than B1 expects reopen X9.
- `SPEC-B-appendix-proofs.md` and `SPEC-B-proofs-firmware-armlink.md` say the new bars; the smooth-motion `RESEARCH.md` stays as written, it is a record.
