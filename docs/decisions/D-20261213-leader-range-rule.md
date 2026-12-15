---
id: D-20261213-leader-range-rule
date: 2026-12-13
status: accepted
decided-by: owner
title: The leader reading is stateless; a joint far past its window ends teleop
---

# The leader reading is stateless; a joint far past its window ends teleop

## Context
B14's re-checks found the continuous leader map and its PREPARE-only re-centring could flip a goal half a turn or carry a stale state across a gap.

## Options
- A (chosen): stateless window-centre rule, plus a LOST end beyond 10° past the window end.
- The continuous map with re-centring only at PREPARE (withdrawn after the final re-check's probes).

## Decision
Option A: each leader tick is read from the middle of its joint's window, nothing carried between readings; teleop ends LOST `leader_out_of_range` (joint n) when a joint reads more than 10° past its window end, and nothing is sent for that reading.

## Consequences
A new teleop stop; choosing it is the Rule §2 sign-off. It replaces the continuous map and the PREPARE-only rule.

## Source
`DECISIONS-R1.md` (untracked, the main checkout's plan folder), „Leader range rule (owner, 2026-12-13)".
