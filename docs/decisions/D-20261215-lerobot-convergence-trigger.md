---
id: D-20261215-lerobot-convergence-trigger
date: 2026-12-15
status: accepted
decided-by: conductor
title: Rule §5's amendment for the native recorder carries its convergence trigger
---

# Rule §5's amendment for the native recorder carries its convergence trigger

## Context
C5-00 lets the native engine's lock name LeRobot 0.6.1 for the recorder while training and inference stay on 0.5.1
(owner N3, 2026-12-11). The reason they stay is LeRobot's resume-order defect, whose fix (huggingface/lerobot PR #4692)
was open and unmerged on 2026-12-15 (E2E-21). Without a written trigger the split has no end.

## Options
- No trigger: revisit when someone remembers.
- The trigger written into Rule §5's amendment.

## Decision
The architect's design (the review spec's P16 item 5), which the owner released together with the
whole spec ("give an extreme precise agent the task to do all fixes from the spec",
`D-20261215-review-fixes-released`) without deciding it item by item: C5-00's amendment carries, verbatim: „When a LeRobot release contains the resume-order fix (PR #4692 or an equivalent,
proven by `runpod_training/proof`'s resume comparison), ONE PR moves every pin site and the training lock to that
version.“

## Consequences
The text lands in `rule-5-lerobot-pins.md` with C5-00; until then Rule §5 states one version, 0.5.1.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/SPEC.md` P16 item 5 (untracked); VERIFY E2E-21.
