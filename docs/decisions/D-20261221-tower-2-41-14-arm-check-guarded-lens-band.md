---
id: D-20261221-tower-2-41-14-arm-check-guarded-lens-band
date: 2026-12-21
status: accepted
decided-by: owner
title: Tower 2.41.14: split lens acceptance: LENS_BAND for the production check and the Kamera-Tafel, a guarded band for the arm check
amends: D-20261220-tower-d30-build-spec-accepted
---

# Tower 2.41.14: split lens acceptance: LENS_BAND for the production check and the Kamera-Tafel, a guarded band for the arm check

## Context
D30 P4 made `scene_fixture.LENS_BAND` the one per-axis lens gate, the arm check's included. The arm check's lens solve scatters by 10–23 px in f, so it refused 1.4–1.8 % (V1) and 5.6–8.2 % (OMX) of genuine production cameras `lens` (verify finding M3).

## Options
- (0) as built;
- (1) split acceptance: the strict band at production (P6) and the Kamera-Tafel, the arm check a band widened by its measured estimation error, no k2 band (JCGM 106 guarded acceptance);
- (2) k2 held at `LENS_NOMINAL` in the free solve;
- (3) k2 ungated in the arm check only;
- (4) an envelope gate on r(θ).

## Decision
Owner (2026-12-21, as relayed by the conductor: „verifier §5.2 option (1), split acceptance“): option (1). `arm_check.ARM_CHECK_LENS_GUARD` widens each key by at least 2 × the larger of p99 and max of |solved − true| over both production populations (V1: f 52 px, cx 21 px, cy 17 px, aspect 0.007, k1 0.045; OMX: 62 px, 21 px, 26 px, 0.009, 0.050), no k2 band, the valid-field check kept; `arm_check_lens_band(kind)` is the arm check's band, the handheld step keeps `lens_band_gates`.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). The arm check's lens refusals of default kits fall to 0 on both populations. The arm check no longer enforces `LENS_BAND` (a true f of 1350 px passes 42 / 60 V1 and 52 / 60 OMX arm checks): the production check (P6) and the Kamera-Tafel are its only enforcement, so a replacement tower camera comes only from EduBotics, measured like every kit camera (the kit guide says so). RG-2's pass check reads `arm_check_lens_band(kind)`. Amends D30's P4.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `VERIFY-REPORT-2.41.14.md` M3, §5.2 and m12, `IMPLEMENTATION-REPORT-2.41.13.md` §10.
