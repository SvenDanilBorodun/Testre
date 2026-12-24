---
id: D-20261221-tower-2-41-14-stop-condition-1-on-merits
date: 2026-12-21
status: accepted
decided-by: conductor
title: Tower 2.41.14: P-1's stop condition fired by the letter and is accepted on the merits
---

# Tower 2.41.14: P-1's stop condition fired by the letter and is accepted on the merits

## Context
The build spec's stop condition 1 asked P-1 to reproduce revision 6's residual maxima within ±0.5 / ±1.0 mm, else stop and ask. Three of four maxima lay outside; the implementer went on and flagged it afterwards. The verifier re-ran revision 6's own scripts: over seeds 0–5 its calibrated V1 maximum spans 11.44–13.66 mm, so the spec's tolerance rejects revision 6 itself; the port agrees with revision 6's distribution.

## Options
- Treat it as a failed reproduction and stop.
- Accept the reproduction on the merits; the tolerance was the faulty part.

## Decision
Accepted on the merits (verify report §1 A), in the conductor's message of 2026-12-21 that relayed the owner's decisions on the limits and M2–M4; the owner's own words on this item are not recorded. The process deviation (not stopping) stands as recorded.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). No value changes. A later reproduction compares against a seed spread, not a single maximum.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `VERIFY-REPORT-2.41.14.md` §1 A and P1.
