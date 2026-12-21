---
id: D-20261221-tag-2-41-13-after-final-verification
date: 2026-12-21
status: accepted
decided-by: owner
title: The conductor may push the tag v2.41.13 once the final verification passes and the three installer proof runs are green
amends: D-20261220-p19b-port-before-2-41-13
---

# The conductor may push the tag v2.41.13 once the final verification passes and the three installer proof runs are green

## Context
2.41.13 (`fix/e2e-p9-release-2.41.13`) carries the review fixes' fleet half and the W5 split, which ships only after three green runs (`D-20261220-p19b-port-before-2-41-13`). A tag is ask-first. The conductor asked for the go (question 4).

## Options
- (a) The conductor pushes the tag once the final verification passes and the three runs are green.
- (b) The owner tags himself.

## Decision
Owner: „1B 2a 3a, 4a." Question 4 = (a). The three runs are W5 on `main` from a branch, the canary, and W5 on the release branch, never on a tag.

## Consequences
The conductor pushes `v2.41.13` alone (never all tags) after both. W6 stays the owner's call after his hardware test.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked, the main checkout's plan folder), „2026-12-21, answers to the conductor's four open questions“.
