---
id: D-20261221-final-verification-fewer-agents
date: 2026-12-21
status: accepted
decided-by: owner
title: The final verification runs with fewer agents, each handling several packages
amends: D-20261213-verifier-grouping
---

# The final verification runs with fewer agents, each handling several packages

## Context
Round 2 of the review fixes ran five re-verifiers in parallel. The final verification of round 3 was to be planned.

## Options
- One verifier per group, as in round 2.
- Fewer verifiers, each handling several packages.

## Decision
Owner: „Make the final verification so less agents run and handle multiple“. The conductor's plan: two final verifiers (Opus, effort xhigh): FV-MAIN, every main-chain package with a MAJOR/MINOR or arm/data/release fix; FV-REL+P15, the release chain's round-3 commits and the bench hold tool's second fix round. NIT-only fixes are the conductor's (`D-20261221-reverify-only-major-minor`).

## Consequences
Fewer agents in parallel, each with a wider brief; the group rule of `D-20261213-verifier-grouping` applies within it.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked, the main checkout's plan folder), „2026-12-21, how the final verification runs“.
