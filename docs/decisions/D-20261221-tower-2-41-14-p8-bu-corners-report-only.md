---
id: D-20261221-tower-2-41-14-p8-bu-corners-report-only
date: 2026-12-21
status: accepted
decided-by: conductor
title: Tower 2.41.14: P-8's band-corner criterion for the Kamera-Tafel spots is reported, not a pass bar
---

# Tower 2.41.14: P-8's band-corner criterion for the Kamera-Tafel spots is reported, not a pass bar

## Context
The P-8 proof re-screens the Kamera-Tafel spots P4 / R1 / R3 on the real lens. Its "BU corners" criterion asked ≥ 20 tags at the band's corners; there the minimum is 15 (P4, R3 about 15), and no spot plan meets 20.

## Options
- Hold the criterion and move the spots again (no plan meets it).
- Report the band-corner minimum; the pass bar is the production population's.

## Decision
The implementer's deviation (report deviation 11), accepted by the verifier (finding m8) and carried into this record by the conductor on 2026-12-21; not the owner's answer.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). The sign-off table states the band-corner minimum of 15 tags. Reopens if the bench measurement re-centres `LENS_BAND`.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `IMPLEMENTATION-REPORT-2.41.13.md` §3 deviation 11, `VERIFY-REPORT-2.41.14.md` m8.
