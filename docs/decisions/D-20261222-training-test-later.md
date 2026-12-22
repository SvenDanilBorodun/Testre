---
id: D-20261222-training-test-later
date: 2026-12-22
status: accepted
decided-by: owner
title: The training test with 100 demonstrations comes later
---

# The training test with 100 demonstrations comes later

## Context
No success rate of a trained policy was ever recorded on any arm. The study both architects of the 2026-12-21 review rely on (arXiv 2610.37170) trained every model for 100,000 steps; a managed training here makes 10,000 in one hour and at most 35,000 in three.

## Options
- Run one test now: 100 demonstrations on the OMX, models of 10,000, 35,000 and 100,000 steps, 20 runs each (about two hours, $2 to $6).
- Run it later.

## Decision
Owner: „Will be done later.“

## Consequences
The number of demonstrations and the training length the app recommends stay unproven until then. The longest training and the app's advice are not changed before the test. No date was set.
