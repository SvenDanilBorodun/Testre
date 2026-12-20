---
id: D-20261213-no-tight-budgets
date: 2026-12-13
status: accepted
decided-by: owner
title: Every infrastructure bound is at least twice the measured worst case
---

# Every infrastructure bound is at least twice the measured worst case

## Context
The C4-01 Windows server suite needed 3,582 s against a 3,600 s bound and looked like a hang; earlier, B14's wall budget had about 7 % headroom and a tower-guard wiring test failed at 1.54 s against 1.5 s.

## Options
- Bounds close to the measurement (before).
- At least 2× the measured worst case on the slowest runner.

## Decision
Owner: "In the future dont set any budget too tight." CI timeouts, wall and CPU ceilings, test-time budgets and waits are at least 2× the measured worst case on the slowest runner they run on, measured, and the code says where the number came from.

## Consequences
Owner-decided product performance bars (for example the tower guard's p99 75 ms) are not infrastructure bounds and stay as decided.

## Source
The owner's instruction of 2026-12-13, recorded in `docs/plans/2026-11-20-native-app-firmware/AGENT-WORKFLOW.md` (untracked, the main checkout's plan folder; „Budgets“).
