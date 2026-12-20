---
id: D-20261214-tower-d9-pockets-35-00
date: 2026-12-14
status: accepted
decided-by: owner
title: Tower D9: the fixture-tag pockets are 35.00 mm square
amends: D-20261213-tower-d3b-pocket-walls
---

# Tower D9: the fixture-tag pockets are 35.00 mm square

## Context
Round 1 cut 35.3 mm pockets; E1's own design had 35.00 (`PART1_tag_pockets_35.00`).

## Options
- 35.00 mm, zero play for the 35.0 mm labels.
- 35.30 mm.

## Decision
Owner: the fixture-tag pockets are 35.00 mm square (E1's own choice), not 35.30: zero play for the 35.0 mm labels.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. Walls then 481 → edge 1.50 / rib ≈ 1.24, 480 → chamfer ≈ 1.2, gap 1.50 (D3b holds).

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-14, after the round-1 CAD and my independent check `cad/VERIFY-COORDINATOR.md`)“.
