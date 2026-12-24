---
id: D-20261220-tower-d28-final-mount
date: 2026-12-20
status: accepted
decided-by: owner
title: Tower D28: the mount is final: plate 13b with base B
amends: D-20261214-tower-d16-four-locating-pins, D-20261217-tower-d27-pins-5-6
amended-by: D-20261220-tower-d30-build-spec-accepted, D-20261221-tower-2-41-14-base-b-is-the-v1s-own
---

# Tower D28: the mount is final: plate 13b with base B

## Context
The owner printed and tested plate 13b with the round-8 base B (four round holes).

## Options
- Base A (round 7, two locating pins).
- Base B (round 8, four locating pins).

## Decision
Owner: „I choose the both files which are open in Fusion 360. I tested them and they work good.“ The mount is plate 13b (`E1_Plate_round13b.step`) with base B (`V1_base_variant_B_round8_four_round_holes.step`).

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. R8-O2 is closed (B). Still open: R7-O2, the arm check after every mounting or a mounting error budget in the guard (Rule §2, ask-first).

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D28, and `REMAINING-2026-12-20.md` beside it.
