---
id: D-20261221-tower-2-41-14-omx-base-deferred
date: 2026-12-21
status: accepted
decided-by: owner
title: Tower 2.41.14: the OMX's base for plate 13b is deferred until after the software round
amends: D-20261214-tower-d13-location-v1-only
amended-by: D-20261222-omx-kits-first
---

# Tower 2.41.14: the OMX's base for plate 13b is deferred until after the software round

## Context
D13 designed the pin location for the V1 only; OMX kits wait for the owner's new OMX base. The 2.41.14 software covers both arms (the contract, the guard, the prints).

## Options
- Design the OMX base now.
- Defer it; the guide says the OMX mount follows.

## Decision
Owner (2026-12-21, as relayed by the conductor): the OMX's base for the plate is deferred; the owner works on it after the software part is done. Nothing is designed for it in this round.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). KNOWN-ISSUES keeps one open item (OMX base for plate 13b: after the 2.41.14 software round); the guide says plainly that the OMX mount follows. V1 kits can ship first. Amends D13.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), the conductor's message of 2026-12-21.
