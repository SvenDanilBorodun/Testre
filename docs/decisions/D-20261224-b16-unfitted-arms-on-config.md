---
id: D-20261224-b16-unfitted-arms-on-config
date: 2026-12-24
status: accepted
decided-by: conductor
title: B16: until B6 has fitted its model, the collision stop is armed only where CONFIG asks for it
---

# B16: until B6 has fitted its model, the collision stop is armed only where CONFIG asks for it

## Context
The stop compares each servo's load with a gravity model of the arm. `COLLISION_FIT_RECORD` is `None`: the model takes the URDF's link masses, 1.52 kg, where the weight calculation of 2026-12-14 says 0.71 to 0.86. On the bench's simulated arms, which have the calculated weights, the missing load read as a push: every one of the seven sound arms stopped itself in TELEOP after the same two of X5's stops, and at rest in 28 % of 4,000 poses above the table (joint 2). With the right weights in the model none of them did.

## Options
- A: an unfitted model judges only what CONFIG key 1 names (SETPOINT, PROGRAM).
- B: the motion gates run on images without the stop, and only B6 and X11 on this branch's: the owner flashes two sets.
- C: the CAD masses first: they wait for the scale (D-20261214-arm-masses-merge-after-c0), and the gain stays a guess.

## Decision
A, with three conditions: a fitted model is armed in its whole scope without anybody asking, and „unfitted" is one value that is rendered with the constants and turned by the fit's sign-off; a production image with an unfitted model does not build; every program that moves the arm on such an image says that the collision stop is not armed, and so do the sittings' pages.

## Consequences
TELEOP has no collision stop on a bench image until B6's fit, as on every V1 today. The fit begins with the weighed masses (C0): while the model still has the URDF's, B6's numbers are not taken over. `test_native_collision_arms.py::SoundArms::test_what_the_fit_has_to_reach` is the bar: none of the seven sound arms is taken for a collision.

## Source
The conductor's answer to the bench builder's finding of 2026-12-24 (reproduction in the plan folder `2026-12-24-b16-bench`, untracked).
