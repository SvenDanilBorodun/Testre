---
id: D-20261214-tower-d10-f2-trimmed-f1-deferred
date: 2026-12-14
status: accepted
decided-by: owner
title: Tower D10: the rib (F2) is trimmed, TW3_Top's bridge root (F1) is deferred
amends: D-20261213-tower-d3-foot-changes
amended-by: D-20261220-tower-d30-build-spec-accepted
---

# Tower D10: the rib (F2) is trimmed, TW3_Top's bridge root (F1) is deferred

## Context
Two CAD bodies reach outside the camera-tower guard's boxes: F2, the rib, 0.55 mm outside `rib_a`; F1, TW3_Top's bridge root, 4.02 mm outside the `block`/`bridge` boxes. Round 2 trimmed both, but the F1 cut opened the camera's Ø14 cable duct (6.8 mm window, 0.9–1.0 mm walls at the bridge root).

## Options
- For F1: grow `block`'s −y face 126.3 → 119.0 mm (the real guard, `probe_k1_box_growth.py`: HOME↔OBS, the route and every hover via HOME unchanged for both arms), re-route the duct, or a cover clip.
- Trim F1 in CAD (reversed).

## Decision
Owner (revised 2026-12-14): F2 is trimmed in CAD (round 2, kept). F1's trim is REVERSED and F1 is deferred („will be treated later“).

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. F1 is a Rule §2 item (the guard's boxes, ask-first) and must be closed before the tower release; the options above stay open. Trigger: the owner takes it up.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-14, after the round-1 CAD and my independent check `cad/VERIFY-COORDINATOR.md`)“.
