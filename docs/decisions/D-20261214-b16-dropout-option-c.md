---
id: D-20261214-b16-dropout-option-c
date: 2026-12-14
status: accepted
decided-by: owner
title: B16: a missed servo reply is judged per answering joint (option C)
---

# B16: a missed servo reply is judged per answering joint (option C)

## Context
B16's verifier found the collision detector's behaviour on a missed reply undefined.

## Options
- Stop judging every joint on any miss.
- Treat a miss as contact.
- C (chosen): judge each joint that answered.

## Decision
Option C: a joint that answered keeps its count and is judged on the other joints' last positions while each is at most `COLLISION_STALE_CYCLES` (3) cycles old; a joint whose own reply is missed is not judged.

## Consequences
The design is signed under Rule §2; its values are set at the owner's B6 bench. B16 stays unmerged until B6, X11 and the owner's sign-off.

## Source
`HANDOFF-2026-12-14.md` §5 (untracked, the main checkout's plan folder); B16's branch `feat/native-r3-b16` (PR #161, held).
