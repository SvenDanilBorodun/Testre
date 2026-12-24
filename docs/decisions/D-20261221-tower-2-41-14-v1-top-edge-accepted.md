---
id: D-20261221-tower-2-41-14-v1-top-edge-accepted
date: 2026-12-21
status: accepted
decided-by: owner
title: Tower 2.41.14: the V1's HOME gripper and high lifts over its far zone edge may leave the recorded frame's top
---

# Tower 2.41.14: the V1's HOME gripper and high lifts over its far zone edge may leave the recorded frame's top

## Context
The window research found the recorded picture's binding edge is the top (the camera's aim, D1): the V1's HOME TCP sits 38.5 px above the recorded 640 × 480 frame (outside pixel (250, −38.5)), and a point over the far zone edge's middle leaves the top at 11.8 cm above the mat, at −45° at 14.2 cm (the nominal camera; the verifier measured 11.82 / 14.15 cm), and a hover at 7.5 cm is in (v 22.5) while 15 cm is out (v −18.6). The research's „~9.5 cm“ is not supported by its own probe (those two points interpolate to about 11.6 cm). Of the simulated V1 kits that lose part of the zone, 66 % lose it at the top. `v1_studio` is not recordable, trainable or inferable today, so no dataset or model sees its outside frame.

## Options
- Accept it until V1 recording opens, with the re-aim (D1) as the trigger (question Q3).
- Re-aim the tower now (a new contract, CAD and kit prints).

## Decision
Owner (2026-12-21, as relayed by the conductor: „Q3: accept that the V1's HOME gripper and objects lifted ≥ ~9.5 cm over the far zone edge leave the recorded frame's top. Write this into KNOWN-ISSUES with its trigger.“). The heights this record stands behind are the measured 11.8 / 14.2 cm above.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). KNOWN-ISSUES holds the entry. Trigger: V1 recording opens (a V1 leader ships, or the native app's MD9 / O4), or the production check's data (P6) show the top margin failing on real kits; then the tower is re-aimed (D1).

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder): `RESEARCH-WINDOW-2.41.14.md` and its `research_window/` probes; the conductor's round-4 message of 2026-12-21.
