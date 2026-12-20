---
id: D-20261214-read-every-failure-whole
date: 2026-12-14
status: accepted
decided-by: owner
title: Read every failure whole (rule W)
---

# Read every failure whole (rule W)

## Context
PR #146's Windows leg failed with three differences in one assertion; only the first was fixed, which cost a second 30-minute CI round.

## Options
- Fix from the first failure line.
- Read the whole failure, fix every difference, prove none remains.

## Decision
Owner: "The problem happened before can never happen again. Always work extreme deep and precise." A failure is read whole (junit XML or the complete log block), every difference listed and fixed, none left proven; a check that fails on every platform is added for a missing case.

## Consequences
Every builder and verifier brief carries rule W.

## Source
`docs/plans/2026-11-20-native-app-firmware/AGENT-WORKFLOW.md` (untracked, the main checkout's plan folder), rule W.
