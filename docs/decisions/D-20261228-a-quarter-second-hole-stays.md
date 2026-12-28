---
id: D-20261228-a-quarter-second-hole-stays
date: 2026-12-28
status: accepted
decided-by: conductor
title: A take in which a source was silent for a quarter of a second is still recorded again
supersedes:
superseded-by:
amends:
amended-by:
---

# A take in which a source was silent for a quarter of a second is still recorded again

## Context
The owner's rule of round 5 (2026-10-01, short names O2 and C6; `docs/CLAUDE-CHANGELOG.md`, „Session ends that keep what was saved“): a take during which a camera or an arm was silent for 0.25 s or more (`SOURCE_GAP_S`) is recorded again, at most twice, then kept with a warning. No measurement stood beside the number, and LeRobot itself takes an old picture for up to 0.5 s without a word (`camera_opencv.py::read_latest`). On a PC that pauses for 0.2 to 0.5 s every ten seconds the rule throws away 56 % of the takes of 8 s and 78 % of those of 17 s. Those pauses are assumed; no school was counted. So a longer limit was built and measured.

LeRobot 0.5.1's ACT, a small one, learned to put a cube into a bowl from 50 simulated recordings; what each held came out of the real recorder. Two trainings for each of two sets, 100 tries each:

| Recordings | Cube in the bowl of 100 |
|---|---|
| no hole | 91.5 |
| one camera still for 0.5 s where the hand is fastest, in every take | 92.8 |
| the whole PC still for 0.5 s at that place, in every take | 75.0 |
| the same for 0.4 s | 73.8 |
| the same for 0.35 s | 80.8 |
| natural pauses, every take kept | 85.5 |
| the same recordings, thrown away by today's rule (27 and 36 of 50 left) | 77.8 |
| … by a limit of 0.35 s (32 and 36 left) | 79.8 |
| … by a limit of 0.4 s (33 and 36 left) | 68.3 |

## Options
- 0.25 s, as it is.
- 0.5 s. Only if the worst case, the hole at the fastest place of every take, lay at most 10 below „no hole“, and „every take kept“ not below today's rule. It lies 16.5 below; the second held.
- 0.35 or 0.4 s. Only if the worst case lay at most 10 below „no hole“ and the natural pauses at least 5 above today's rule, in neither set below it. 0.35 s: 10.8 below, 2.0 above, below it in one set. 0.4 s: 17.8 below, 9.5 worse.
- A judgement of where in the take a hole lies, or a limit of its own for the cameras. Not wanted: one number.

The bar for 0.5 s was written down before anybody had looked at a number of ACT (some of its trainings had ended by then), those for 0.35 and 0.4 s before any of theirs had ended.

## Decision
The conductor's (2026-12-28): the first. The owner's rule stands.

## Consequences
- **It is the jump that harms, not the hole.** While the whole PC stands still the leader's hand moves on, and the arm's row leaps behind the hole (0.63 rad after 0.35 s, 0.86 after 0.5 s). A camera's hole of the same length at the same place, without a leap, cost nothing.
- With natural pauses, keeping every take came out best (85.5). It fell on the worst case, which is a hard test: a PC does not pause at the fastest place of every take. Two trainings of one row lay up to 23 apart, so differences of a few points say nothing.
- Not shown: pictures (the trainings saw positions), a real arm, and how often a school's PC pauses. Trigger to look again: a bench or a class in which an ordinary PC throws many takes away.
- The code of the longer limit, with the sentence that tells a pupil of a short hole, stays unmerged on the branch `feat/native-short-holes`.
