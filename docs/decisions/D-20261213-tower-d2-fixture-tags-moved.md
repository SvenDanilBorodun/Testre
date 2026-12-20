---
id: D-20261213-tower-d2-fixture-tags-moved
date: 2026-12-13
status: accepted
decided-by: owner
title: Tower D2: fixture tags 481 → (−46.5, 121.0) mm and 480 → (−75.0, 157.5) mm
---

# Tower D2: fixture tags 481 → (−46.5, 121.0) mm and 480 → (−75.0, 157.5) mm

## Context
With the real lens (D1) the fixture tag 481 sits at the picture's bottom edge. The first pick, (−48, 124) / (−79, 159), was wrong: the two 35.3 mm pockets overlapped by 0.3 mm (the pair search checked only the centre distance; the CAD agent caught it). The pair was re-derived on the `Option_E1_Final` foot with exact plan distances and a no-overlap constraint (`probe_e1_pairs.py`, `probe_e1_pareto.py`).

## Options
- Two tags moved (baseline 46.3 mm, today 74.3).
- A third tag (rejected: a non-goal).
- 20 mm tags (rejected).

## Decision
Owner (revised 2026-12-13): two fixture tags, 25 mm black (35 mm labels), ids 480/481 kept: 481 → (−46.5, 121.0) mm, 480 → (−75.0, 157.5) mm in F. Worst real-like margin 162.2 / 71.2 px, Monte Carlo loss 0 % / 0.01–0.14 %. No third tag.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. Not in `main`'s code yet: `scene_fixture.FIXTURE_TAGS_F` is still {480: (−0.09, 0.165), 481: (−0.14, 0.11)}. It changes `contract_hash()` (every calibration is refused once, intended) and every `classroom_kit/` print. The D29 gate re-checked these places against the rig's lens: 480 ≥ 97 px. A failing gate reopens D2.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-13)“.
