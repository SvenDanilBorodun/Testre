---
id: D-20261225-b16-hold-neither-presses-nor-sinks
date: 2026-12-25
status: accepted
decided-by: conductor
title: B16: after a trip the arm holds at its reading and the hang its weight explains, taken twice
---

# B16: after a trip the arm holds at its reading and the hang its weight explains, taken twice

## Context
The stop took over the OMX rule: goal := reading, three times in 0.7 s. The V1's servos have no integral term, so an arm hangs below its goals by what it carries, and each bare reading gives one hang away. Simulated, the claw sank by 4 cm for an arm that hangs as designed and by 9 for a soft one, onto whatever was under it. The three times were there for a ROS message that could be lost.

## Options
- One bare reading: a third of the way, and part of the press stays on what was met.
- The reading plus the hang measured before the trip: by then it contains the press, and 21 N of it would stay.
- The reading plus the hang of the stop's own weight model.

## Decision
The third, taken twice (at the trip and 0.35 s later), built before the bench so that the bench signs the stop as it will be. The goal stays inside the joint's window. The same rule for STOP „hold measured" and, in the spec, for the tracking stop. The numbers it needs, ticks a load unit for joints 2 to 4, are design values until B6's maps have measured them. In the same decision: a moving press in sitting 6 (`touch`), and every text says what the stop does not do.

## Consequences
The claw stays within a few millimetres and a hand under it carries less than half a newton (simulated, `test_native_collision_arms.py::AfterATrip`). An arm that carries something the model does not know still sinks, 2 cm with 100 g in the claw. While the model is not fitted the bare reading is held: with the URDF's weights the arm would rise. The hold is as right as its numbers: a model that hangs twice as far as the arm lifts the claw by 1.1 cm in each of the two holds. So the maps count a servo's dead zone out, `press` fails when the claw goes up by more than 1 cm, and before the first school gets the stop a second arm goes through its load maps; of the two the smaller hang ships at each joint, because an arm that sinks a little is the harmless side (conductor, 2026-12-25). Whether the stop should also judge a joint that moves is open until `touch` has its numbers (`SPEC-B-proofs-firmware-armlink.md`, IDEA-B1).

## Source
The conductor's answer to the bench builder's design note of 2026-12-25 (plan folder `2026-12-24-b16-bench`, untracked). It amends MD7's „stay HOLD_MEASURED" in what that hold is, not in which stop takes it.
