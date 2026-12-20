---
id: D-20261215-tower-d18-bottom-loaded-square-nuts
date: 2026-12-15
status: superseded
decided-by: owner
title: Tower D18: bottom-loaded DIN 557 square nuts without a print pause
superseded-by: D-20261215-tower-d19-embedded-square-nuts
---

# Tower D18: bottom-loaded DIN 557 square nuts without a print pause

## Context
On the printed plate the embedded nuts moved in the free height above them, got out of position and turned, so the screws no longer went in; the floor (0.4) and roof (0.8) were too thin. The Fusion document was lost in a restart (never saved); the latest geometry is `~/Downloads/24356.step`.

## Options
- Bottom-loaded square nuts, no pause (round 10).
- Keep the hex nuts with crush ribs.

## Decision
Owner: „Build the best possible nut solution in the step“: round 10, bottom-loaded DIN 557 M5 square nuts, pocket 8.20 square open at the bottom up to a ceiling at z 5.20 (roof 2.0), four crush ribs, no print pause.

## Consequences
Superseded by D19 on the same day. Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D18, and `cad/CAD-REPORT.md` Round 10.
