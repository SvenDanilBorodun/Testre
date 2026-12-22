---
id: D-20261222-keep-cheapest-training-first
date: 2026-12-22
status: accepted
decided-by: owner
title: Training stays on today's ladder, the cheapest GPU first
---

# Training stays on today's ladder, the cheapest GPU first

## Context
The review recommended RunPod's secure servers in the EU first (at most about $1.25 more per training), because RunPod takes no new hosts for its cheap tier. `D-20261215-keep-training-ladder` had kept today's order a week before.

## Options
- Secure EU servers first.
- Keep today's order: Community in any region, then Secure in the EU, then Secure in any region.

## Decision
Owner: „I want to stay on the training method we have today, so the cheapest possible.“

## Consequences
`RUNPOD_LADDER` is not changed; `D-20261215-keep-training-ladder` stands, now also with the news about the cheap tier known. A student's training usually runs outside the EU. When the cheap tier has no GPU, the next rung is taken as today.
