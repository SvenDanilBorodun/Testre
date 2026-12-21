---
id: D-20261214-ci-validation-edits-approved
date: 2026-12-14
status: accepted
decided-by: owner
title: Standing approval for CI validation edits that close a gap
---

# Standing approval for CI validation edits that close a gap

## Context
A verifier's fix needed paths added to `native-proof.yml`'s `differential` filter.

## Options
- Ask for every CI edit.
- Approve validation edits that close or tighten a gap.

## Decision
Owner: "Yes i aprove and everything similar which can come up during future work." Edits to `ci.yml`, `native-proof.yml` and their test-only scripts that close or tighten a verification gap need no question.

## Consequences
Still asked: anything that deploys or touches production, environment gates, secrets and variables, rulesets, the release channel, and loosening or removing a check.

## Source
The owner's approval of 2026-12-14 on the C4-04 verifier's MAJOR-3 fix.
