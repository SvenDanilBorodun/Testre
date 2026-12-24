---
id: D-20261224-tower-distances-signed
date: 2026-12-24
status: accepted
decided-by: owner
title: The tower guard's distances for the real lens are signed, and release 2.41.14 is built with them
supersedes:
superseded-by:
amends:
amended-by:
---

# The tower guard's distances for the real lens are signed, and release 2.41.14 is built with them

## Context
The camera tower's guard keeps the arm away from the tower by a residual (how far the real tower may stand from where the software believes it is) and a bound on the arm's sag. With the real U20CAM lens (contract revision 7) and the base mounted anew, the same simulated kits need larger values. They are safety constants (Rule §2), so the owner signs them.

| `workflow/scene_fixture.py` | before | now |
|---|---|---|
| `TOWER_RESIDUAL_SERVER_M` (after the arm check), V1 / OMX | 13.0 / 10.0 mm | 14.5 / 11.5 mm |
| `TOWER_RESIDUAL_UNCALIBRATED_M` (before it), V1 / OMX | 26.0 / 19.5 mm | 29.0 / 23.5 mm |
| `TOWER_RESIDUAL_DRIVER_M`, the V1 driver's twin | 26.0 mm | 29.0 mm |
| `TOWER_DROOP_KAPPA`, OMX (the V1's 2.6 stays) | 1.8 | 2.0 |

Each constant is the largest value of a 300-arm sample plus 0.5 mm, no bound: `docs/KNOWN-ISSUES.md`, R32, names the simulated arms beyond them. The question as it was put to the owner: „May I build release 2.41.14 with the new distances to the camera tower? Yes: I build it, you test it with the kit, and only you start the update for the schools. Not yet: everything stays as it is.“

## Options
- Yes: the values are signed, 2.41.14 is tagged and built; no school is offered it before the owner's kit test and his own start of W6.
- Not yet.

## Decision
Owner, 2026-12-24: „Yes“.

## Consequences
- The same values stand on `release/2.41` (2.41.14) and on `main`.
- The kit test measures the OMX's fingertip offset and the lens on the finished build; a number that changes ships as 2.41.15.
- A constant may only grow on what the first five kits per arm show (RG-T1R, RG-T1S, RG-DROOP).
