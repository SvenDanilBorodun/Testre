---
id: D-20261215-tower-d19-embedded-square-nuts
date: 2026-12-15
status: accepted
decided-by: owner
title: Tower D19: the square nut is embedded at the print pause with zero clearance
supersedes: D-20261215-tower-d18-bottom-loaded-square-nuts
amended-by: D-20261215-tower-d20-hex-nut-variant, D-20261217-tower-d26-final-part-four-pins
---

# Tower D19: the square nut is embedded at the print pause with zero clearance

## Context
Round 10 (D18) let the nut sit free under the plate.

## Options
- Embed the nut at a print pause (round 11).
- Round 10 as built.

## Decision
Owner: „The nut has to be fixed permanently and very tight“: round 11, the DIN 557 M5 square nut is EMBEDDED at the print pause with zero clearance (pocket 8.20 from the floor top 1.20 up to the pause plane z 5.20, pressed flush, the 2.0 mm roof printed onto it, four ribs gripping 0.10–0.28 per side).

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. D20 added a hex variant; the final part (D26) carries the hex design.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D19.
