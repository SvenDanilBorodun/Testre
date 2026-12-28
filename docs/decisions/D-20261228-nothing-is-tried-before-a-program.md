---
id: D-20261228-nothing-is-tried-before-a-program
date: 2026-12-28
status: accepted
decided-by: owner
title: Python and Java programs start at once, and nothing is tried before them
supersedes:
superseded-by:
amends: D-20261224-run-pipe-outside-the-container
amended-by:
---

# Python and Java programs start at once, and nothing is tried before them

## Context
The native app runs a pupil's Python and Java in a Windows container (`native/sandbox/edubotics_sandbox`). At every „Umgebung starten“ its broker first ran a Python and a Java program of ours through it and into its wall, and refused everybody until that was over. Spec C asks for it (C6-03, „The fallback is a runtime rule“). On a calm PC it took 3.4 to 4.7 s, beside a lesson 30 to 56 s, and a pupil who pressed „Start“ meanwhile read „belegt“ or „bitte die Umgebung neu starten“, which began it all again (run 52270719111).

## Options
- The pupil's program waits its turn behind the trial and says so. The wait stays.
- No trial, and each run looks at the wall itself in our own first lines. Windows drops a contained program's word to the PC's own ports instead of refusing it, so every press would cost a second; and a security program that swallows a packet would read as a hole.
- Nothing is tried. The room is whole or nothing starts.

## Decision
The owner: „Why the trial programs have to run at all? Can't we just skip it?“, and „And why students have to wait and why it does not start right away“. The broker serves as soon as its pipe is there.

## Consequences
- Each part of the room taken away in turn, in both languages: no program starts (`native/tests/test_sandbox_room.py`). The one part that can be missing without a start failing is Windows' firewall service; see `D-20261228-a-slim-room-for-programs`.
- That the wall stands is shown by the Windows tests for each version, and on each PC by the installer's check and „EduBotics prüfen“ in the start menu, which run what the trial ran (`self_test.py`). An installation by an IT tool without a desktop is not checked, as before.
- Spec C's rule is amended: `self_test` runs at an installation and not at every broker start; `/status.sandbox` says only whether the PC gives a container; a program that cannot start says so itself. „Never a weaker sandbox“ stays.
- `D-20261224-run-pipe-outside-the-container` said that the trial would find a Windows that refuses a container a pipe outside. Now the tests that decision names and the installer's check do.
- Reopened by a school PC on which a program ran without the wall.
