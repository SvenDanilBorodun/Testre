---
id: D-20261214-tower-d16-four-locating-pins
date: 2026-12-14
status: accepted
decided-by: owner
title: Tower D16: four locating pins (variant B), round 7 kept as variant A
amends: D-20261214-tower-d15-printed-pins
amended-by: D-20261217-tower-d26-final-part-four-pins, D-20261220-tower-d28-final-mount
---

# Tower D16: four locating pins (variant B), round 7 kept as variant A

## Context
Round 7 gave a worst axis error of 0.30 mm; the older plate reached about 0.17 mm.

## Options
- Free fit plus a spring push: 0.13 / 0.20 mm.
- A closer fit on R and S: 0.18 / 0.26 mm.
- Four locating pins like the older plate: about 0.18 mm, with a jam / no-fit risk.

## Decision
Owner: „Change the pin design. Orientated on the older plate. I want the worst position error at about 0.17 millimeters, like in the older design.“ He chose four locating pins, „but save the todays design so i can test both“: variant A = round 7 kept; variant B = round 8, all four pins in round holes with the older 0.30 mm gap, one plate for both bases.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. Round 8 reached a worst axis of 0.23 mm, not 0.17. D28 closed the A/B test: base B.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-14, after the round-1 CAD and my independent check `cad/VERIFY-COORDINATOR.md`)“.
