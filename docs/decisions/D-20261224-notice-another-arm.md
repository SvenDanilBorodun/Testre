---
id: D-20261224-notice-another-arm
date: 2026-12-24
status: accepted
decided-by: owner
title: The native app notices when another V1 is connected to the PC and asks for a new arm check
supersedes:
superseded-by:
amends:
amended-by:
---

# The native app notices when another V1 is connected to the PC and asks for a new arm check

## Context
An arm check belongs to one arm, one tower and one camera; its record lies on the PC. Nothing asks today whether the arm at the cable is the one it was measured with. The mat check looks at mat, tower and camera only: in simulation 11 to 15 % of exchanged V1 kits pass it, and another arm on the same plate it cannot see at all. The student then reads that the calibration is fine, grasps miss by one to three centimetres, the claw can go up to 2.5 cm too low, and about one exchanged arm in ten is further off than the tower guard allows for (package C4-11a, builder's report §6 and its checker). The V1's board has a number of its own (HELLO). A check is a new refusal, so it was the owner's to decide (Rule §2).

The question as it was put to the owner: „Should the new app notice when another arm is connected? Yes (my recommendation): the app remembers which control board the arm check was made with. With a different one, it asks for a new arm check … The downside: this also happens once if only the board on the same arm is replaced. No: it stays as today.“

## Options
- Yes: the board's number is kept with the record and compared.
- No: as today.

## Decision
Owner, 2026-12-24: „Yes“.

## Consequences
- With another board the real arm runs no Roboter Studio program until a new arm check; the student reads why, in one sentence.
- A replaced board on the same arm costs one arm check.
- V1 on the native app only; the OMX and today's product have no such number and stay as they are.
