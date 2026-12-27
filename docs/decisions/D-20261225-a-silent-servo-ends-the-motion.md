---
id: D-20261225-a-silent-servo-ends-the-motion
date: 2026-12-25
status: accepted
decided-by: conductor
title: A servo that does not answer ends the motion before the next goal is more than 100 ticks from the last it heard
supersedes:
superseded-by:
amends:
amended-by:
---

# A servo that does not answer ends the motion before the next goal is more than 100 ticks from the last it heard

## Context
Decided under `D-20261224-the-conductor-decides`; native app only, no school has it yet. A servo that does not answer hears nothing either. The board went on along the path for up to a second, and the servo snapped to wherever the path was when it answered again: on the soft board 21 degrees after 0.3 s of a playback, 50 of a program's fastest move, 71 of a teleoperation at 4 rad/s. A first choice ended the motion after 0.3 s of silence, which still allows all of these.

## Options
- As today: only after 1 s.
- After 0.3 s: 5 degrees of a slow motion, up to 71 of a fast one.
- By distance: no goal goes further than a fixed number of ticks from the last one the servo has heard. 64 ticks end a full-speed teleoperation every few minutes on a cable that loses one answer in ten; 195 (the bound of a teleoperation's start, 0.30 rad) leave up to 17 degrees.

## Decision
By distance, 100 ticks: 8.8 degrees, 5.8 cm at full reach. The next goal beyond them is not written, and the motion ends as after the 1 s that stays beside it: the same latch, sentence and way back. The goal heard last counts and not the reading, because a sound joint trails its goal by up to 326 ticks.

## Consequences
- What is left to jump is 100 ticks and one cycle of the path (10 degrees at 2.83 rad/s, 11 at 4.36).
- **The price**: a motion also ends when only the answers were missing. After about 0.5 s at 0.3 rad/s, 0.11 s at 1.2, 0.05 s at 2.83, three missed cycles at 4.36. Lost single answers do not end one (none of 12 ways at 2.83 rad/s with 5 % lost, on the soft board).
- The number is unmeasured (`native/bench/unmeasured.json`, `SILENT_GOAL_TICKS`): bench program X8 counts how often a real cable is silent for 40 to 300 ms in an hour of motion. At more than one the number changes, not the rule.
- A gap in the LEADER's rows has no such rule (the owner's „executed as is“): `docs/KNOWN-ISSUES.md`.
- Reopened by: X8, or a sound arm whose motions end.
