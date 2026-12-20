---
id: D-20261214-tower-d12-base-located-by-pins
date: 2026-12-14
status: accepted
decided-by: owner
title: Tower D12: the arm base is located by pins again, with screws
amended-by: D-20261214-tower-d14-mount-concept
---

# Tower D12: the arm base is located by pins again, with screws

## Context
E1's four M5 screws alone let the arm base sit up to 0.323 mm / ±0.25° off. The V1 and OMX bases share the same four Ø5.3 holes at (−39.25 / 40.75, ±62.5) and the same footprint.

## Options
- Pins plus screws.
- Screws alone (as E1).

## Decision
Owner: the arm base is LOCATED by pins again, with screws, „so the robot sits precisely“. One dedicated agent finds the best possible solution (research, tolerance stack, both arms, printability, assembly) and builds it in `Option_E1_Final`.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. The open choice of the solution was fixed by D14 (and rounds 4–5's cone studs dropped).

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-14, after the round-1 CAD and my independent check `cad/VERIFY-COORDINATOR.md`)“.
