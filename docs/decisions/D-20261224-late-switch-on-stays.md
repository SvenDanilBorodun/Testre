---
id: D-20261224-late-switch-on-stays
date: 2026-12-24
status: accepted
decided-by: owner
title: The native app does not switch the arm off by itself after a switch-on nobody confirmed
supersedes:
superseded-by:
amends:
amended-by:
---

# The native app does not switch the arm off by itself after a switch-on nobody confirmed

## Context
V1, native app only. When the arm link's process, or the way from the PC to the board, stands still for more than two seconds just as the torque is switched on, the app gives up and the student reads that the board is busy. The order can still reach the board when things move again: the limp arm then comes under power seconds later without a press. Forced in simulation: 8 of 91 tries with the process standing still, 11 of 23 with the line standing still; a joint turned by hand meanwhile was turned back by 30 degrees; an „Off“ pressed after the refusal was lost in 1 of 7. How often a school PC stands still that long is unknown; nothing of it was seen on a real arm or on Windows.

A remedy was tried: the arm link sends a torque-off right behind a torque-on that was never answered, and only if the arm was entirely limp before (0 late switch-ons in 76 tries). It is an order to the arm by itself, so it was the owner's to decide (Rule §2). The question as it was put to the owner: „Should the new app switch the arm off again by itself in that case? Yes (my recommendation) … No: it stays as it is, and the arm can very rarely switch on late.“

## Options
- Yes: the torque-off behind the unanswered torque-on.
- No: as it is.

## Decision
Owner, 2026-12-24: „No“.

## Consequences
- No such order is built. The page says truthfully that the arm is under power as soon as it is.
- The risk stands in `docs/KNOWN-ISSUES.md`. Reopened by: a school or the bench sees it once.
