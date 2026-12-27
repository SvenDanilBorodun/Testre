---
id: D-20261225-late-arm-readings-are-a-hole
date: 2026-12-25
status: accepted
decided-by: conductor
title: The recorder waits a second for readings that are late, and only what is missing then is a hole
supersedes:
superseded-by:
amends:
amended-by:
---

# The recorder waits a second for readings that are late, and only what is missing then is a hole

## Context
In the native app the V1's readings carry their own time (SPEC-B §8.7, spec C C5-01). The recorder decides a frame at the latest 0.1 s after its instant, and gives up what is a quarter of a second overdue. When the way of the readings stands still while the record tick goes on, the frames of that time are decided with the last reading there was. The readings come afterwards, each with its own time, so there is no hole between them, and the rule of spec C, which looks at the holes between the readings alone, keeps the take: with an arm that stands still in the dataset and then jumps, while the pictures go on.

Such stalls are no accident of one PC: on GitHub's Windows (four processors, no graphics card) the robot tier stood still for 0.25 to 0.40 s several times in an ordinary lesson (C4-12b), and the owner's word is that a slow PC interrupts nobody.

A second case is the arm link's own stand-still between its question to the leader and the answer: the middle of the two, by which spec B dates the reading, is then wrong by up to half of the stall, and nothing behind it can see that.

## Options
- Spec C's rule as it is: such a take is kept, with only the timing column showing it.
- Record the take again when a frame's arm data was `SOURCE_GAP_S` (0.25 s) old: no wrong take is kept, and a slow PC loses take after take although nothing was lost.
- Wait: the sampler is given a moment that stays behind the present while something is under way, a second at most, and then the frames it would have made on a quick PC. What is still missing after that second is a hole, by the second option's rule.

## Decision
The conductor's (2026-12-25), on the builder's report: the third, with the second behind it as the last resort. `GridSampler` stays as it is (OQ-C3).

## Consequences
- Only for a robot whose leader is stamped (the V1 in the native app). Every other robot is decided by the present, byte for byte as before.
- One second, because the board stops the arm when it hears nothing from the robot tier for that long, and then nobody leads any more. The rings hold two.
- A take ends by its number of frames, so after a stall it ends up to a second later. „Jetzt speichern“ and „Beenden“ in that second count for the moment they were pressed: every frame up to it is in the take, and none after it (`Patience.press`).
- Pictures wait as well: the capture process's socket takes 6 MB of each camera's, a second of detailed ones of 200 kB (`KEPT_BYTES`; the 2 MB of the first version held a third of a second of those), and such a robot's cameras have a clock that believes a picture's own time for a second and a half (`LateClockMap`; every other robot's half a second stays). A picture as old as a hole is a hole, also at the beginning of a take.
- A leader's reading carries how sure its time is, half of what its answer took, and the rule judges by the worst it can be: a stand-still of the arm link between question and answer is a hole then. A bound on the answer's time (20 ms, then 100) was tried first and made holes of its own on a full Windows PC.
