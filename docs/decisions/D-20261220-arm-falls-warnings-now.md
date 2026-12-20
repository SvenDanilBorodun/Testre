---
id: D-20261220-arm-falls-warnings-now
date: 2026-12-20
status: accepted
decided-by: owner
title: The presses that make the arm fall warn on screen, in 2.41.13 and on main
amended-by: D-20261220-stop-stays-unwarned, D-20261220-pi-start-and-tower-text-in-2-41-13
---

# The presses that make the arm fall warn on screen, in 2.41.13 and on main

## Context
Whatever stops or restarts the robot environment takes the arm's torque off and the arm falls
(`entrypoint_omx.sh`'s cleanup on SIGTERM). Only „Stoppen" warned, and only on the V1 under the
tower (`TowerStopDialog`); the leader toggle, „Arme scannen"/„Arm scannen" and the Pi's „Jetzt
aktualisieren" said nothing at the press (re-verifier RV-REL, RVR-1, question REL-Q1).

## Options
- Now: the warning in 2.41.13 and on `main`.
- In the next release, the poster alone until then.

## Decision
Owner, 2026-12-20: „4 now" (REL-Q1 = now). The on-screen warning that the arm falls goes into
2.41.13 and `main`: the leader toggle („Leader abschalten (Roboter Studio)" / „Leader verbinden"),
„Arme scannen" / „Arm scannen", and the Pi's „Jetzt aktualisieren", like the tower dialog already
warns for „Stoppen". Warning-only (Rule §2), no new guard.

## Consequences
`components/ArmFalls/ArmFallsDialog.jsx` (the tower dialog's shell, which `TowerStopDialog` now
composes) asks before „Leader abschalten (Roboter Studio)" and, while the robot tier runs, before the
Pi's scans and updates (System tab and update gate); „Leader verbinden" and the Pi's „Daten
zurücksetzen" (found while fencing the poster) say it in their own confirmation; the Windows window's
scan question names the fall while an environment with the arm runs. „Abbrechen" does nothing; the
other button runs the press unchanged.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked), „2026-12-20, answers after the
re-verifiers"; `VERIFY-RV-REL.md` (untracked), RVR-1 and §8 Q1.
