---
id: D-20261222-native-parts-without-bench-start
date: 2026-12-22
status: accepted
decided-by: owner
amends: D-20261215-hold-until-bench
amended-by: D-20261223-native-build-before-bench
title: Five native packages that need no bench result start before the bench results
---

# Five native packages that need no bench result start before the bench results

## Context
Since 2026-12-15 every native package waited for the owner's bench results. The architect review of 2026-12-21 checked each package's dependencies against the spec and `main`: five need no bench result, and waiting costs about three weeks by its estimate.

## Options
- Keep the hold until the bench results are in.
- Start C4-07 (with P17 right after it), C5-00 (its Windows check first), C5-05 (then C5-06), C6-02 and the leader half of B11 now.

## Decision
Owner, asked whether these five start now: „1 yes.“

## Consequences
The hold of `D-20261215-hold-until-bench` stays for every other native package. C5-05 is built before C4-11 and C6-02 before C6-01, against the spec's order: no file is shared, and the parts that need the later package's environment wait for it. C5-00 stops and reports when its Windows check fails. B11's board transport still waits for B10. The proofs on a school PC (session B) stay open for all of them.
