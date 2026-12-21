---
id: D-20261213-tower-d1-keep-u20cam-lens
date: 2026-12-13
status: accepted
decided-by: owner
title: Tower D1: keep the InnoMaker U20CAM-1080P-S1 as it comes
---

# Tower D1: keep the InnoMaker U20CAM-1080P-S1 as it comes

## Context
The tower camera's real field is about 20 % narrower than its datasheet: the rig measured f ≈ 1250 px, the contract (`scene_fixture.LENS_NOMINAL`) assumes 1037.8 px from the manual. With the longer lens tag 481 is lost or marginal and the V1 zone leaves the recorded window (the plan folder's `README.md` §2, `probe_*.py`).

## Options
- Keep the camera and move the tags and the window (D2, D4).
- Swap the lens, raise or re-aim the tower.

## Decision
Owner: keep the InnoMaker U20CAM-1080P-S1 as it comes. No lens swap; the tower keeps its height and aim.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. Not in `main`'s code yet: `scene_fixture.LENS_NOMINAL` still carries f 1037.8 px. A different camera or lens, a higher tower or a re-aim stay non-goals of the tower work.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-13)“.
