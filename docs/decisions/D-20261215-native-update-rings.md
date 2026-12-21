---
id: D-20261215-native-update-rings
date: 2026-12-15
status: accepted
decided-by: conductor
title: Native releases reach the pilot ring before stable (a channel per PC)
---

# Native releases reach the pilot ring before stable (a channel per PC)

## Context
A fleet release reaches every school at once and has no way back for a PC that updated (E2E-04). The native update
channel (spec C, C7-02) already signs a `channel` field (`pilot` | `stable`) into its manifest and refuses a manifest of
another channel, but named no per-PC setting and served one manifest.

## Options
- One global manifest (today's fleet model).
- A channel per PC and one signed manifest pair per channel.

## Decision
The architect's design (the review spec's P16 item 2), which the owner released together with the
whole spec ("give an extreme precise agent the task to do all fixes from the spec",
`D-20261215-review-fixes-released`) without deciding it item by item: C7-02 carries the rings: a per-PC `channel` (machine policy, default `stable`), one manifest pair per channel in
`/version` (additive keys), a client that reads only its own channel's pair, and a release that reaches the pilot's
PCs first. The WSL fleet keeps W6 as it is (`D-20261215-w6-unchanged`).

## Consequences
C7-02's index row and appendix 6 entry say so; the cost is in C7-02's own build.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/SPEC.md` P16 item 2 (untracked); VERIFY E2E-04.
