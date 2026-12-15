---
id: D-20261214-arm-masses-merge-after-c0
date: 2026-12-14
status: accepted
decided-by: owner
title: The CAD arm-mass update merges only after the C0 weighing
---

# The CAD arm-mass update merges only after the C0 weighing

## Context
A CAD-based mass update (moving arm 0.705 kg) was prepared on `feat/v1-cad-masses`.

## Options
- Merge the CAD masses now.
- Prepare now, merge after the scale reading.

## Decision
Prepare the CAD update now; merge it ONLY after the owner's C0 scale reading.

## Consequences
The branch stays unmerged; it gets a final verification after the C0 correction.

## Source
`HANDOFF-2026-12-14.md` §5 (untracked, the main checkout's plan folder).
