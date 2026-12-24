---
id: D-20261215-tower-d20-hex-nut-variant
date: 2026-12-15
status: accepted
decided-by: owner
title: Tower D20: an embedded hex-nut variant beside the square nut
amends: D-20261215-tower-d19-embedded-square-nuts
amended-by: D-20261216-tower-d21-3-mm-hex-nuts, D-20261221-tower-2-41-14-screws-hand-tight
---

# Tower D20: an embedded hex-nut variant beside the square nut

## Context
The owner wanted the same embedded zero-clearance principle for ISO 4032 M5 hex nuts.

## Options
- A switchable hex variant (round 12).
- Square nuts only.

## Decision
Owner: „Now a version with hex nut. After the same principles.“: round 12, rim/pause plane 5.40, roof 1.8, floor 0.6, six ribs. Weaker than the square nut (worst-case safety 1.2 at 0.5 N·m), so the hex version is allowed only at 0.5 N·m, never 1.0.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. D21–D25 refined the hex pocket; the final part (D26) carries it, so the kit's rule is 0.5 N·m.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D20.
