---
id: D-20261220-p15-bench-tool-answers
date: 2026-12-20
status: accepted
decided-by: owner
title: The V1 bench hold tool: warning bars unchanged and named, Ctrl+C at HOME asks, every preset asks once
amended-by: D-20261220-p15-sag-growth-rule
---

# The V1 bench hold tool: warning bars unchanged and named, Ctrl+C at HOME asks, every preset asks once

## Context
The verifier of the bench hold tool for C1b (`rg_h1_hold_home.py`, P15; `VERIFY-P15.md`) asked four questions: per-model current and temperature bars (Q1), the sag bound of a new live stop rule (Q2), whether Ctrl+C at HOME asks before the torque goes off and what „away from HOME“ covers (Q3), and one question before the first torque-on of every preset (Q4).

## Options
- Q1: per-model bars at or below each servo's continuous rating (STS3250 1.4 A, STS3215 0.9 A), or keep 1.5 A and 60 °C and name the gap.
- Q2: the design droop envelope (0.027, 0.025, 0.010) rad for joints 2–4, or wait for the bench.
- Q3: Ctrl+C at HOME switches off at once, or asks first; „away“ is the fall poses only, or every pose other than HOME.
- Q4: ask before the first torque-on of every preset, or only of some.

## Decision
Owner: „1. Just name it in known issues / Else recommended“.
- Q1: the bars stay (1.5 A for all, 60 °C); the gap (per-model continuous ratings, the wrist's overload near 1.73 A below the 1.81 A warning, 60 °C unmeasured) is named in KNOWN-ISSUES, trigger: the first RG-H1 run's measured plateau or the owner. Per-model thresholds are not built.
- Q2: the sag bound is the design droop envelope (0.027, 0.025, 0.010) rad for joints 2–4 until the bench measures the sag at 0/20/50/100 g.
- Q3: Ctrl+C at HOME asks before the torque goes off; „away“ is every pose other than HOME, the fall poses' far reach included.
- Q4: every preset asks once before the first torque-on.

## Consequences
The tool's fixes are built on `fix/p15-bench-hold-tool` (its own builder and verifier, not the review-fix chain). The conductor keeps the Present_Load reading as a fix (a missing reading, not a threshold). Q2 was replaced the same day by the growth rule (`D-20261220-p15-sag-growth-rule`).

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked, the main checkout's plan folder), „2026-12-20, answers to VERIFY-P15.md's questions“, and `VERIFY-P15.md` §5.
