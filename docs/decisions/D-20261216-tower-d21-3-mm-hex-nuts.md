---
id: D-20261216-tower-d21-3-mm-hex-nuts
date: 2026-12-16
status: accepted
decided-by: owner
title: Tower D21: the hex pocket fits the owner's 3 mm high M5 nuts
amends: D-20261215-tower-d20-hex-nut-variant
amended-by: D-20261216-tower-d22-hex-floor-0-2-play
---

# Tower D21: the hex pocket fits the owner's 3 mm high M5 nuts

## Context
The owner's hex nuts are 3 mm high (AF 8), not ISO 4032.

## Options
- Raise the floor so a 3 mm nut is flush with the rim (round 12c).
- Keep the ISO 4032 pocket.

## Decision
Owner: „the nut is actually 3 millimeters“, then „Yes“: round 12c, the floor raised from 0.6 to 2.4, the pocket 3.0 high: the nut stands on the floor and is flush with the rim.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. D22 changed the floor to leave 0.2 mm play.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D21.
