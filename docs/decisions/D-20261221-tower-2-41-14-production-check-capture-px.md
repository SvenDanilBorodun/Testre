---
id: D-20261221-tower-2-41-14-production-check-capture-px
date: 2026-12-21
status: accepted
decided-by: owner
title: Tower 2.41.14: the per-camera production check counts its margins in capture pixels
amends: D-20261220-tower-d30-build-spec-accepted
---

# Tower 2.41.14: the per-camera production check counts its margins in capture pixels

## Context
D30 P6 introduced a per-camera production check of every tower camera (the owner's lens campaign tool outside the repository). Its two view margins, the fixture tags' quiet zone and the zone inside the window, had no stated unit (verify finding M4): the recorded window is scaled by 2.25 from capture to stage-2 pixels.

## Options
- Capture pixels, through the product's own functions.
- Stage-2 (recorded) pixels.

## Decision
Owner (2026-12-21, as relayed by the conductor: „D-M4, production check: capture pixels.“): (b) the fixture tags' quiet zone ≥ 60 capture px (`mat_check.contract_camera` / `project`) and (c) the zone ≥ 30 capture px inside the window (`arm_check.zone_in_window` × 2.25), both written into every kit record of `lens_campaign.py`.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). The guide, the kit README and KNOWN-ISSUES state the unit. The rig's ONE camera, calibrated three times (R1 stock; R4 refused; R5 with the photo limit loosened to 0.65), read (b) 480 / 481: R1 111.4 / 191.4, R4 100.1 / 181.6, R5 97.6 / 179.8; (c) V1 / OMX: R1 79.7 / 185.5, R4 70.7 / 173.0, R5 67.5 / 166.1. Amends D30's P6.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `VERIFY-REPORT-2.41.14.md` M4, `IMPLEMENTATION-REPORT-2.41.13.md` §10; `~/Desktop/EduBotics_lens_campaign/lens_campaign.py`.
