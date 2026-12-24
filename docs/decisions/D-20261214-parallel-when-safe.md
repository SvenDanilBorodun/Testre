---
id: D-20261214-parallel-when-safe
date: 2026-12-14
status: accepted
decided-by: owner
title: Run independent packages in parallel; keep a 10 % usage reserve
---

# Run independent packages in parallel; keep a 10 % usage reserve

## Context
Ready, independent packages waited only for pacing.

## Options
- Serialise.
- Run in parallel when safe.

## Decision
Owner: "remember if anything can run safely in paralel do it". Safe means no unverified base, no two writers on the same code files, no ask-first action, at most about eight agents. Full parallel until about 90 % of the weekly usage, then start nothing new.

## Consequences
Suspended until the bench results by `D-20261215-hold-until-bench`, except the work it releases; in force again since `D-20261223-native-build-before-bench`.

## Source
The owner's instructions of 2026-12-14.
