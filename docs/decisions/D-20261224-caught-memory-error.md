---
id: D-20261224-caught-memory-error
date: 2026-12-24
status: accepted
decided-by: conductor
title: A student program that catches its MemoryError goes on, as today
supersedes:
superseded-by:
amends:
amended-by: D-20261228-a-slim-room-for-programs
---

# A student program that catches its MemoryError goes on, as today

## Context
The package text of the Windows sandbox (spec C, C6-03, item 3 and the acceptance) asked for a rule today's product does not have: a program that is refused memory, catches the error and goes on is ended within two seconds. It was built that way, and on GitHub's Windows machine it ended the everyday lesson „try a huge list, catch the MemoryError“ after one second (run 51450109919): what Windows calls the most a job ever held counts a request that was refused, 970 MB in a job of 512, so no number tells who really filled his memory. Today's container lets both kinds go on (asked through its real supervisor on 2026-12-24).

## Options
- Keep the rule and look for a better number: the design review tried three counters of Windows, none is truthful for a program that ended without a report.
- No rule: the job refuses what is too much, and the program decides. Ten seconds at the limit, every error caught, left the robot's clock at p99 0.63 ms (Python) and 0.58 ms (Java) against a bar of 2.0 (the design review's run 51465037725).

## Decision
The conductor's, on the design review's proposal (D1), from the owner's word of 2026-12-23 that both languages work as they do today. It is not the owner's own answer. A program that catches its MemoryError or OutOfMemoryError goes on, in both languages. The job's limit is the only rule for a program's own memory. Why a program ended is said by its launcher, which keeps a small reserve for it, and never guessed by the broker.

## Consequences
Shared memory, which no limit of Windows counts, is bounded at the language's own memory (`native/sandbox/edubotics_sandbox/run.py`), or a program could take the PC's. `native/tests/test_sandbox_windows.py::test_a_program_that_lives_at_its_limit_goes_on_and_the_robots_clock_stays` holds both halves. The question is opened again when that test shows a late clock on a school PC.
