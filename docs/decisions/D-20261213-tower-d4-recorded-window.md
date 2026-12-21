---
id: D-20261213-tower-d4-recorded-window
date: 2026-12-13
status: accepted
decided-by: owner
title: Tower D4: the recorded scene window becomes 1440 × 1080, reduced 2.25:1 to 640 × 480
amended-by: D-20261220-tower-d30-build-spec-accepted
---

# Tower D4: the recorded scene window becomes 1440 × 1080, reduced 2.25:1 to 640 × 480

## Context
With the real lens (D1) the V1 zone leaves the recorded 1280 × 960 window on the right side.

## Options
- The largest 4:3 window at full height.
- Keep 1280 × 960 and move the zone.

## Decision
Owner: the recorded scene window becomes the largest 4:3 window, 1440 × 1080, full height, reduced 2.25:1 to 640 × 480 (today 1280 × 960 at (320, 60), 2:1), for both arms.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. Not in `main`'s code yet: `scene_fixture.OUTSIDE` is still 1280 × 960 at (320, 60). Both `scene_split.py` copies, the goldens and `profile_id` change with it (a dataset recorded under the old split is not appended to). The D29 gate recommends x0 = 280 (owner signs). A failing gate reopens D4.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-13)“.
