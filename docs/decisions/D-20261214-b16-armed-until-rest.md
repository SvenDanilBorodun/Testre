---
id: D-20261214-b16-armed-until-rest
date: 2026-12-14
status: accepted
decided-by: owner
title: B16: the stop stays armed until rest; overload ending teleop accepted
---

# B16: the stop stays armed until rest; overload ending teleop accepted

## Context
Open B16 design questions after its verifier: when the detector disarms, how the arm reacts, and an overload pose that ends teleop.

## Options
- Disarm when a motion ends.
- Stay armed until the arm is at rest after a motion ends.

## Decision
The stop stays armed until rest after a motion ends; the compliant reaction is decided at the B6 bench; a pose whose overload ends teleop is accepted.

## Consequences
Part of B16's Rule §2 design; B16 merges only after B6, X11 and the sign-off.

## Source
`HANDOFF-2026-12-14.md` §5 (untracked, the main checkout's plan folder).
