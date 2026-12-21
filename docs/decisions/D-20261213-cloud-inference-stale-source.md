---
id: D-20261213-cloud-inference-stale-source
date: 2026-12-13
status: accepted
decided-by: owner
title: Cloud-Inferenz stops sending observations from a stale camera or follower
---

# Cloud-Inferenz stops sending observations from a stale camera or follower

## Context
A frozen or unplugged camera or a stopped follower JointState stream kept feeding the model old data (camera: a warning after 5 s; follower: nothing).

## Options
- Keep the warning only.
- The recording rule: no new observation while a source has not arrived within 0.5 s; a source silent for 2 s ends the run like „Stoppen".

## Decision
Owner, "Approve as proposed" (Rule §2 sign-off): the robot sends no new observation while a camera the model uses or the follower has not arrived within 0.5 s (adopted actions drain, at most the blind cap of 50, then the arm holds); a source silent for `signal_status.SOURCE_STOPPED_S` (2 s) ends the run like „Stoppen" with one German sentence naming the source. A frozen picture with fresh arrivals stays warn-only.

## Consequences
Shipped in 2.41.12.

## Source
`DECISIONS-R1.md` (untracked, the main checkout's plan folder), „Owner answers 2026-12-13 (evening)".
