---
id: D-20261221-tower-2-41-14-n5-refocus-rms-at-product-limit
date: 2026-12-21
status: accepted
decided-by: conductor
title: Tower 2.41.14: the three refocus checks bound the RMS at the product's 0.6 px, not 0.7 px
---

# Tower 2.41.14: the three refocus checks bound the RMS at the product's 0.6 px, not 0.7 px

## Context
Verify finding n5 asked to raise the three refocus tests' RMS bound to 0.7 px. The product's mat check answers `inconsistent` above `mc.RMS_MAX_PX` (0.6 px = 1.8 × the measured 0.33 px) first, so a larger bound could never fail on its own.

## Options
- 0.7 px as asked.
- The product's limit, 0.6 px.

## Decision
The implementer bound the three tests at `mc.RMS_MAX_PX`; accepted by the verifier and carried into this record by the conductor on 2026-12-21; not the owner's answer.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). Test-only. If `RMS_MAX_PX` changes, the tests follow it.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `IMPLEMENTATION-REPORT-2.41.13.md` §9.
