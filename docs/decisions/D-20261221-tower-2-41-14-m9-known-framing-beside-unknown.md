---
id: D-20261221-tower-2-41-14-m9-known-framing-beside-unknown
date: 2026-12-21
status: accepted
decided-by: conductor
title: Tower 2.41.14: a dataset merge keeps its one known framing beside sources of unknown framing
---

# Tower 2.41.14: a dataset merge keeps its one known framing beside sources of unknown framing

## Context
`scene_provenance.copy_stamp` merged the scene-camera framing stamp of several datasets: one known framing alone kept its id, but one known framing beside a source with an unknown id became null (verify finding m9).

## Options
- Null whenever any source is unknown.
- Keep the one known framing; refuse two different known framings; null only when every source is unknown.

## Decision
The second option (the verifier's m9 and the conductor's fix-round-2 instruction of 2026-12-21; not the owner's answer): one known framing, also with several qualities or beside unknown ids, keeps the first known id; two known framings refuse the merge (ValueError); only unknown ids give null.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). The provenance, merge-check and Daten-engine tests hold the rule; the memory states it (`daten-datasets.md`).

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `VERIFY-REPORT-2.41.14.md` m9, `IMPLEMENTATION-REPORT-2.41.13.md` §10.
