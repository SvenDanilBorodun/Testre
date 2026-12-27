---
id: D-20261227-studio-repairs-before-the-tower-kits
date: 2026-12-27
status: accepted
decided-by: owner
title: Roboter Studio's three lesson faults are repaired in 2.41.17, before the tower kits are used
supersedes:
superseded-by:
amends:
amended-by: D-20261227-the-student-takes-the-arm-out-of-the-picture
---

# Roboter Studio's three lesson faults are repaired in 2.41.17, before the tower kits are used

## Context
A review of Roboter Studio on 2026-12-27 played whole programs from the picture to the cube in the claw. The measuring was exact; three ordinary things failed around it, in the schools' version 2.41.16 as well as on `main` (the handlers are the same):
1. The arm at the Grundstellung stands before 18 % (V1) and 23 % (OMX) of the printed zone. A cube there is not seen, „Greife“ waits for ever and asks for a cube that lies there.
2. Of two cubes side by side about half are lost, because the open claw reaches into the neighbour, and the program ends with „fertig“.
3. A cube still in a student's hand ends the wait of „Greife“, often with „zu weit weg“.

The schools' tower kits, which Roboter Studio on the real robot waits for, have an OMX.

## Options
- Repair the three first, in a 2.41.17, and use the tower kits with that.
- Keep 2.41.16 for the kits and bring the repairs later.

## Decision
Owner, asked whether to repair first or to keep 2.41.16: „Yes, repair first“.

The check then found an older fault: an event block that moves the arm beside a main program that moves it makes the arm jump by up to 1.6 rad. Owner, asked the same day whether its repair goes into 2.41.17 too, though it changes how every moving command takes the lock: „Yes, repair it too“.

## Consequences
- The three repairs are commits of their own that apply to `release/2.41` too, the smallest change that solves each for a class, proven on both branches and for the OMX as well as the V1.
- No new command for Python and Java in 2.41.17, unless a program there cannot see a cube at all without one; a new command belongs to `main`.
- The movement the first repair adds is planned and checked like „Grundstellung“, never happens with something in the claw that would be lost, and the program's lines say why the arm moves.
- The jump is a commit of its own, so that it can be read and judged alone.
- The rest of the review (mat check, the refused way at the tower, Java's and Python's sentences, a tag number twice, the simulator) is for `main` only.
- Offering 2.41.17 to the schools (W6) stays the owner's own step.
