---
id: D-20261213-signed-installer-for-pilot
date: 2026-12-13
status: accepted
decided-by: owner
title: The pilot schools' managed PCs need a signed installer
---

# The pilot schools' managed PCs need a signed installer

## Context
Pilot-school PCs are IT-managed; IT may approve each app (AppLocker / App Control for Business), and a signed installer lets IT approve by publisher rule.

## Options
- Ship unsigned.
- Sign before the pilot.

## Decision
The certificate (which needs the legal entity first) stays needed before the pilot; it is not an emergency for first tests.

## Consequences
Code signing waits on the legal entity (`D-20261215-legal-entity-deferred`).

## Source
`DECISIONS-R1.md` (untracked, the main checkout's plan folder), „Owner answers 2026-12-13 (afternoon)".
