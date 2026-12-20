---
id: D-20261220-pi-start-and-tower-text-in-2-41-13
date: 2026-12-20
status: accepted
decided-by: conductor
title: The Pi's idempotent „Umgebung starten“ and the tower stop text's fix go into 2.41.13 and main
amends: D-20261220-arm-falls-warnings-now
---

# The Pi's idempotent „Umgebung starten“ and the tower stop text's fix go into 2.41.13 and main

## Context
Two pre-existing defects surfaced while building REL-Q1's warnings (round 2) and were confirmed by both re-verifiers (`VERIFY-RV2-PROD.md` RV2P-3, RV2P-4; `VERIFY-RV2-REL.md` §5): the Orange Pi agent's „Umgebung starten“ recreated a running robot tier (the arm falls, and „Leader abschalten“ is undone), reachable from a page whose status is stale or whose tier is half up; and the V1 tower's „Stoppen“ dialog sent students to „Roboter Studio → Steuern → Grundstellung“, a control that never existed (on `main`, `release/2.41` and the fleet's 2.41.12 alike). The verifier of 2.41.13 proposed 2.41.14.

## Options
- Fix both in the tower release (2.41.14) and on `main`.
- Fix both in this round, in 2.41.13 and on `main`.

## Decision
Conductor: both in this round, on `main` and in 2.41.13 (the release waits for this round anyway, and the warning round's own RV2P-1 must reach 2.41.13 too). The start becomes idempotent inside the agent's existing lifecycle lock (no change to the lock order), recreating a running arm container only after the page's warning; the stop text points to the Startseite's „Grundstellung erneut anfahren“.

## Consequences
The agent's start answers `already_running`, `status_unknown` (503) and `arm_running` (409); an old page that does not send `arm_falls_confirmed` gets the 409 in the half-up state and must reload (the fleet updates page and agent together). The tower release (2.41.14) does not touch these texts.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/BUILD-LOG.md` „Re-verification round 2“ and `FIX-ROUND-3.md` (untracked, the main checkout's plan folder).
