---
id: D-20261221-tower-2-41-14-limits-loose-until-bench
date: 2026-12-21
status: accepted
decided-by: owner
title: Tower 2.41.14: the guard residuals stay 14.5 / 11.5 mm (29.0 / 23.5 uncalibrated, κ OMX 2.0), loose until the bench results
---

# Tower 2.41.14: the guard residuals stay 14.5 / 11.5 mm (29.0 / 23.5 uncalibrated, κ OMX 2.0), loose until the bench results

## Context
The P-2 proof re-derived the tower guard's calibrated residual `scene_fixture.TOWER_RESIDUAL_SERVER_M` for the real lens: V1 13.0 → 14.5 mm, OMX 10.0 → 11.5 mm; uncalibrated `TOWER_RESIDUAL_UNCALIBRATED_M` 26.0 → 29.0 / 19.5 → 23.5 mm (with the V1 driver's mirror); `TOWER_DROOP_KAPPA` OMX 1.8 → 2.0. On 600 held-out arms per arm 2.41.12's 13 / 26 mm leave 19 / 7 arms over. After the arm check's guarded lens band (`D-20261221-tower-2-41-14-arm-check-guarded-lens-band`) the re-run sample holds one V1 design-cell arm at 14.90 mm (`inl02`, seed 0 trial 128, newly accepted by the guard band) and one OMX stress arm at 11.57 mm (`zero2x`, seed 1 trial 124); the build spec's stated rule would then give 15.5 / 12.5 mm. The held-out arms are unchanged (V1 3 of 600 over 14.5, stress cells only, max 15.12 mm; OMX 0, max 10.61 mm). The implementer stopped and asked.

## Options
- Keep the built values (a).
- Apply the stated rule after the lens-band change: 15.5 / 12.5 mm (b).
- Revert to 2.41.12's 13 / 26 mm (19 / 7 of 600 held-out arms over).

## Decision
Owner, on the limits: „I will do bench tests anyway so for now i want relatively loose rules until the results are in.“ On the implementer's stop: option (a). `TOWER_RESIDUAL_SERVER_M` stays V1 14.5 / OMX 11.5 mm; `TOWER_RESIDUAL_UNCALIBRATED_M` 29.0 / 23.5 mm and κ OMX 2.0 are kept as built.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). No Rule §2 value moved for it; the contract comment, the memory, KNOWN-ISSUES R32 and the changelog story (`docs/changelog/2026-12-20-tower-on-the-real-lens.md`) state the 14.90 / 11.57 mm arms and the 15.5 / 12.5 mm the rule would give. The owner's signature of the Rule §2 sign-off table before the tag still covers these values. Reopens when the owner's bench results are in.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `VERIFY-REPORT-2.41.14.md` §5.1 and its re-check of fix round 2, `IMPLEMENTATION-REPORT-2.41.13.md` §10 items 7–8; the conductor's messages of 2026-12-21.
