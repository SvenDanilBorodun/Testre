---
id: D-20261222-one-leader-servo-of-each-type
date: 2026-12-22
status: accepted
decided-by: owner
title: One leader servo each of C001, C044 and C046 is measured before a set is ordered
---

# One leader servo each of C001, C044 and C046 is measured before a set is ordered

## Context
The leader design names the ST3215-C001 for all six joints (owner, 2026-12-12). Its 1:345 gearing is the stiffest of the three; the SO-101 leader uses it on one joint only, with 1:191 (C044) and 1:147 (C046) elsewhere.

## Options
- Order a set of C001 servos as designed.
- Buy one of each type, measure the force it takes to turn them, then order.

## Decision
Owner, on the recommendation to buy one each before ordering a set: „I agree on 5.“

## Consequences
No set is ordered before the comparison (about €45). `docs/specs/2026-11-20-native-app-firmware/LEADER-DESIGN-O4.md` keeps C001 on every joint until the measurement; a different choice is a new decision and changes that file.
