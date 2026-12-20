---
id: D-20261214-tower-d15-printed-pins
date: 2026-12-14
status: accepted
decided-by: owner
title: Tower D15: the pins are printed as part of E1_Plate
amends: D-20261214-tower-d14-mount-concept
amended-by: D-20261214-tower-d16-four-locating-pins
---

# Tower D15: the pins are printed as part of E1_Plate

## Context
Round 6 realised D14 with four steel dowels ISO 2338 pressed into the plate (axis max 0.138 mm calibrated).

## Options
- Printed pins, like the older plates.
- Steel dowels (round 6).

## Decision
Owner: „Switch to printed“: the pins are printed as part of `E1_Plate`; no steel dowels, no press holes. Kept from round 6: the R / S / C1 / C2 places, the four screws in the corner holes, the crush-rib nut pockets with the pause, the Ø6.40 screw holes, the nest. Addendum: „Make sure the pins are not too tight. Orientation on the older pin design.“ (the older 0.30 mm diametral clearance).

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. Round 7 built Ø5.50 pins (worst axis 0.30 mm calibrated); D16 then asked for about 0.17 mm.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-14, after the round-1 CAD and my independent check `cad/VERIFY-COORDINATOR.md`)“.
