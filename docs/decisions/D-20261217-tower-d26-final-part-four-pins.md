---
id: D-20261217-tower-d26-final-part-four-pins
date: 2026-12-17
status: accepted
decided-by: owner
title: Tower D26: the final part carries round 12g's nut pockets and four identical pins
amends: D-20261214-tower-d16-four-locating-pins, D-20261215-tower-d19-embedded-square-nuts, D-20261217-tower-d25-roof-hole-5-6
amended-by: D-20261217-tower-d27-pins-5-6
---

# Tower D26: the final part carries round 12g's nut pockets and four identical pins

## Context
Round 7/8 had pins of two heights (R 3.3, S/C1/C2 2.7).

## Options
- Four identical Ø5.5 pins, 5.2 mm tall.
- The older plate's Ø5.0 × 6.0 (needs a new base, weakest).
- Round 6's steel dowels.

## Decision
Owner: „implement the newest nut hole design into the final part and change the pins to the very first ones. The longer pins, which were exactly the same on all 4 pins“, then chose „4 × Ø5.5, 5.2 mm tall“: round 13.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. Trade-off accepted: about twice the lever, so on a loose base the 100 N case drops from SF ~1.1 to ~0.5. D27 made the pins Ø5.6.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D26.
