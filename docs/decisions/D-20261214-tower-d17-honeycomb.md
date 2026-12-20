---
id: D-20261214-tower-d17-honeycomb
date: 2026-12-14
status: accepted
decided-by: owner
title: Tower D17: a honeycomb on the plate's foot
amends: D-20261213-tower-d3-foot-changes
---

# Tower D17: a honeycomb on the plate's foot

## Context
PrusaSlicer at the kit's settings showed that no honeycomb on the crowded foot saves more than about 1 % of material; a base-sized 6 mm honeycomb would cost +4.4 g and +2 h per plate.

## Options
- A: nine 14 af cells, the plate's own honeycomb as the foot had before round 1 filled it.
- A fine 6 mm honeycomb.
- No honeycomb.

## Decision
Owner: „Add the honeycomb to the plate so the design will look better and we use less material“; choice A: nine 14 af cells (0.5 mm top chamfer); the neck and the clamp area stay solid.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. Built in round 9 (whole plate 174.41 g, 16 h 09); outline, contract boxes, pins, nut pockets and tag pockets unchanged.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D17, and `cad/CAD-REPORT.md` Round 9.
