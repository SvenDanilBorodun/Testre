---
id: D-20261220-stop-stays-unwarned
date: 2026-12-20
status: accepted
decided-by: conductor
title: „Stoppen“ and closing the window stay unwarned outside the V1 tower case; a stop is never delayed
amends: D-20261220-arm-falls-warnings-now
---

# „Stoppen“ and closing the window stay unwarned outside the V1 tower case; a stop is never delayed

## Context
REL-Q1 put an on-screen warning that the arm falls before the leader toggle, the scans and the Pi's update, „like the tower dialog already warns for „Stoppen““. That tower dialog asks only on the V1 under the camera tower, in a pose whose limp arm would fall back toward the tower. The re-verifier of 2.41.13 (`VERIFY-RV2-REL.md`, OQ-1) asked whether „Stoppen“ on every arm, and closing the EduBotics window, should ask too.

## Options
- Ask before every „Stoppen“ and before closing the window.
- Leave them as they are: the poster names both, and the V1 tower case keeps its dialog.

## Decision
Conductor, on the verifier's recommendation, within REL-Q1's list (which did not name them): leave them unwarned. „Stoppen“ is the control a student reaches for when something goes wrong; a question in front of it delays the one press that ends the motion. The classroom poster names both („Stoppen“, closing or reopening the window).

## Consequences
No change to „Stoppen“ or the window's close button beyond the V1 tower dialog. Reopened by the owner, or by an incident where an unwarned stop let an arm fall onto a hand.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/VERIFY-RV2-REL.md` §10 OQ-1 and `BUILD-LOG.md` „Re-verification round 2“ (untracked, the main checkout's plan folder).
