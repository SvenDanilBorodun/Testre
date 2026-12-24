---
id: D-20261220-tower-d30-build-spec-accepted
date: 2026-12-20
status: accepted
decided-by: owner
title: Tower D30: the tower build spec's recommendations P1–P9 are accepted as a whole
amends: D-20261213-tower-d4-recorded-window, D-20261214-tower-d10-f2-trimmed-f1-deferred, D-20261220-tower-d28-final-mount, D-20261220-tower-d29-skip-lens-campaign
amended-by: D-20261221-tower-2-41-14-arm-check-guarded-lens-band, D-20261221-tower-2-41-14-production-check-capture-px, D-20261221-tower-2-41-14-p9-mat-tag-radii, D-20261221-tower-2-41-14-stage2-linear
---

# Tower D30: the tower build spec's recommendations P1–P9 are accepted as a whole

## Context
The tower work's build spec (`BUILD-SPEC-2.41.13.md`, written by the spec architect on 2026-12-20; the tower release is now planned as 2.41.14) left nine items open, each with a recommendation and its evidence: the lens band and the window's x0 (P1, after the gate of D29), the re-mount error (P2, D28's open R7-O2), the `block` box over `TW3_Top` (P3, D10's deferred F1) and six smaller items.

## Options
- Accept the recommendations as a whole.
- Decide P1–P9 item by item.

## Decision
Owner: „If the recommended are the best possible, most reliable solutions, then I accept.“ Every recommendation P1–P9 is accepted; each is the spec architect's design, released by this answer as a whole, not decided item by item:
- P1: the lens band f 1150–1300, cx 979.5 ± 60, cy ± 40, aspect ± 1.5 %, k1 −0.20…−0.05, k2 ± 0.05; nominal f 1251, cx 979.5, k1 −0.135; the window 1440 × 1080 at x0 300 (amends D4 and D29);
- P2: the base's re-mount error is budgeted in the guard's residuals; an arm check after a re-mount is advised, not required (closes D28's R7-O2);
- P3: the `block` box's −y face moves to 119.0 mm (closes D10's F1; a Rule §2 box);
- P4: one per-axis `LENS_BAND` gate;
- P5: the Kamera-Tafel limit and spots kept, its checks re-run;
- P6: a per-camera production check;
- P7: the arm-check poses kept;
- P8: the framing provenance is built;
- P9: the mat tags move only if the field-tag proof fails.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. Not in `main`'s code yet: `scene_fixture.LENS_NOMINAL` f 1037.8, `LENS_BAND` f 965–1120, `OUTSIDE` 1280 × 960 at (320, 60), the `block` −y face at 126.3 mm. Still owner-gated: the Pi benchmark W-G1 before the reduction is frozen; the sign-off of every changed Rule §2 value, old → new, before the tag; the tag and W6. Process (owner): one implementation agent builds it, then one zero-trust verify agent verifies it.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D30, and `BUILD-SPEC-2.41.13.md` §2.2 beside it.
