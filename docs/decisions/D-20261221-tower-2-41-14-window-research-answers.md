---
id: D-20261221-tower-2-41-14-window-research-answers
date: 2026-12-21
status: accepted
decided-by: conductor
title: Tower 2.41.14: the window research answers the conductor gave (EXIF fix, x0 300 kept, three deferrals, P6 on every camera)
---

# Tower 2.41.14: the window research answers the conductor gave (EXIF fix, x0 300 kept, three deferrals, P6 on every camera)

## Context
The window research (2026-12-21) recommended keeping the recorded window 1440 × 1080 at (300, 0) → 640 × 480 and asked seven questions; the owner answered Q1 and Q3 (their own records), the conductor the rest and two items of the research's work packages.

## Options
Per item, the research's recommended answer or its alternative (`RESEARCH-WINDOW-2.41.14.md` §7).

## Decision
The conductor (2026-12-21; not the owner's answers): WP-1, every product decode of a camera picture ignores the EXIF orientation (`IMREAD_IGNORE_ORIENTATION`, the cloud decode's rule); Q2, x0 stays 300 (the band's coverage optimum, plateau 280–310); Q4, no framing check at the Cloud-Inferenz reserve yet (non-goal N3 stands); Q5, no per-kit camera calibration stored with the datasets now; Q6, the Pi's outside JPEG stays at q 95; Q7, the production check (P6) measures every camera (already D-M4). And the corrections: R1, R4 and R5 are one rig camera calibrated three times, `LENS_NOMINAL`'s f is the midpoint of R1 and R5 and its cx placed by choice, and the bench before the print-shop order measures at least 3 units (the build spec's D5, not met).

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). KNOWN-ISSUES carries each deferral with its trigger (Q4: a model trained on a w1280×960 dataset reserved, or any further window change; Q5: the first camera-conditioned policy or world model, or models shared across kits; Q6: a Pi classroom's uplink limiting Cloud-Inferenz). The contract and `contract_hash` 533f01ad are unchanged.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder): `RESEARCH-WINDOW-2.41.14.md` and its `research_window/` probes; the conductor's round-4 message of 2026-12-21.
