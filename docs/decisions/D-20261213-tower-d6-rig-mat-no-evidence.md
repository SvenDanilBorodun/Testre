---
id: D-20261213-tower-d6-rig-mat-no-evidence
date: 2026-12-13
status: accepted
decided-by: owner
title: Tower D6: the rig's taped A4 mat is no evidence about the product's limits
---

# Tower D6: the rig's taped A4 mat is no evidence about the product's limits

## Context
The rig's mat is A4 tiles taped together; its mat residual is 1.0–1.2 px.

## Options
- Judge the product's mat limits from the rig.
- Treat the rig mat as a workaround.

## Decision
Owner: the rig's mat is A4 tiles taped together: its 1.0–1.2 px mat residual is not evidence about the product's limits.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. No product limit changes because of the rig mat; the hardware gate (WP-H) uses a print-shop mat. A4-tiled mats as a product option stay a non-goal (trigger: the owner wants to ship them, then the mat gates must model tile errors).

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-13)“.
