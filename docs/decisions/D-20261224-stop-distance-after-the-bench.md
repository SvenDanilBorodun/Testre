---
id: D-20261224-stop-distance-after-the-bench
date: 2026-12-24
status: accepted
decided-by: owner
title: How far the V1 may run on after a STOP is decided on the bench, with the real number in hand
supersedes:
superseded-by:
amends:
amended-by:
---

# How far the V1 may run on after a STOP is decided on the bench, with the real number in hand

## Context
Bench gate X5 (spec B, appendix proofs §2.1) measures how far a joint runs on after a STOP. Its bar was 1.3 times the distance the research computed. The check of package B17 showed that a sound but slow servo misses that bar, because the distance is v²/2A + v·τ and healthy servos differ in both. Computed for a stop from 3 rad/s at 34 cm reach, about 1 m/s at the claw: about 7 cm with the servo that was calculated with, up to 17 cm with a slow but sound one, and 23 to 32 cm with today's `Acceleration` 50. Nothing of this has been measured on a real V1.

The question as it was put to the owner had three choices: „A: limit 17 cm (my advice)“, „B: a stricter limit, for example 10 cm“, „C: decide after the bench: the test only shows you the measured distance and doesn't say ‚passed‘. The new app can't be released until then.“

## Options
- A: 17 cm. Every sound servo passes.
- B: stricter. A sound but slow servo may fail; then a servo is replaced or the arm is made slower.
- C: measure first, decide then.

## Decision
Owner, 2026-12-24: „For the choice, I choose to test it on the bench.“ That is C.

## Consequences
- X5 records the distance per joint and speed, in degrees and in centimetres at the claw, and says in plain words that the owner has to decide. It gives no pass and no failure for the absolute distance.
- The other half stays a bar of its own: an arm that stops clearly worse than its own measured servos can (1.3 times v²/2A + v·τ from X1 and X2) fails.
- The open limit blocks a release until he has decided. His number gets a decision of its own that amends this one.
- How hard the arm brakes does not depend on it.
