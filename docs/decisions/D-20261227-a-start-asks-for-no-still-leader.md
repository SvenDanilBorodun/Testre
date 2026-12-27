---
id: D-20261227-a-start-asks-for-no-still-leader
date: 2026-12-27
status: accepted
decided-by: conductor
title: The arm goes to a leader that somebody holds in the hand, whatever its speed; how far it has moved decides
supersedes:
superseded-by:
amends:
amended-by:
---

# The arm goes to a leader that somebody holds in the hand, whatever its speed; how far it has moved decides

## Context
Decided under `D-20261224-the-conductor-decides`; V1, native app only, no school has it yet. The plan's review of 2026-12-11 (`SPEC-DECISIONS.md` N2, taken by the owner with „take all recommendations“) let the slow way to the leader begin only when no joint of it moves faster than 0.05 rad/s, and gave a student 5 s for that. Both numbers were assumptions. A student holds the leader in the hand, and no hand rests: with a simulated one, going to and fro by 0.03 rad/s on average in each joint, 10 of 10 starts went through, by 0.05 8 of 10, by 0.08 none of 9.

What the bar was there for is that the leader is not somewhere else when the arm arrives. That is a distance, not a speed: a hand that goes to and fro is fast and stays where it is. And the distance is looked at after the way anyway: PREPARE asks again where the leader is, and the arm link follows only within 0.30 rad, in three looks (`D-20261224-first-step-of-a-teleop-start`).

## Options
- A higher bar, 0.3 rad/s: every simulated hand passes, and it still stands for nothing that is not looked at afterwards.
- No bar.

## Decision
No bar: one rule and two unmeasured numbers less.

## Consequences
- The arm goes to where the leader was when the way began. If the leader is more than 0.30 rad away when the arm is there, the student reads „Bitte den Leader-Arm ruhig halten.“, and the arm goes once more, three times in all (`SYNC_RETRIES`); then the start ends with that sentence. So a leader that somebody moves on and on is followed slowly to three places, where before nothing moved and the student waited for 5 s. Each way is planned over the table and beside the tower, at 1 rad/s at most.
- Of the owner's N2 the rest stands: the bound by the servos' `Acceleration`, and the two repetitions.
- X12 and the bench's list ask for neither number any more. How far a real hand wanders in the seconds of such a way nobody has measured; X12 writes 30 s of one down.
- Reopened by: the bench or a school sees starts refused with that sentence although the leader was held in one place.
