---
id: D-20261220-register-only-own-uploads
date: 2026-12-20
status: accepted
decided-by: owner
title: A page registers only the uploads it started itself; rows registered before keep their ambiguity
amends: D-20261220-own-hf-erasure-reverification
---

# A page registers only the uploads it started itself; rows registered before keep their ambiguity

## Context
OQ-RV1 made the student's own upload registration (`datasets.robot_type`, set only by the live `POST /datasets`) the mark of what a confirmed erasure may delete in the student's own Hugging Face account. The re-verifier (`VERIFY-RV2-P21.md`, RV2D-2, OQ-RV2-1) showed that every signed-in page registered every upload it saw finish on `/huggingface/status`, not only its own: on a robot shared by a group whose students share one class account, a classmate's recording could carry another student's mark.

## Options
- (a) The next client release registers only uploads the page started itself; existing rows and the 2.41.x fleet until it updates keep the ambiguity, named in KNOWN-ISSUES (recommended).
- (b) Accept the residual as it is.

## Decision
Owner: „yes, both recommended“ (the same answer took Q-RV1's growth rule): (a). A page registers only an upload it started itself (its own record session's repo or its own Daten transfer), on `main` and in 2.41.13; existing rows keep the ambiguity, named in KNOWN-ISSUES.

## Consequences
`useRosTopicSubscription.js` registers an upload only for its own record session's repo (remembered past the finish card) or its own Daten upload transfer. A reloaded page no longer registers the upload its predecessor started; the sweep or „Synchronisieren“ registers it without the mark, so the erasure keeps it and says so. Reopened when EduBotics-controlled storage (non-goal N-1) or the legal entity's decision changes the erasure.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked, the main checkout's plan folder), „2026-12-20, late“, and `VERIFY-RV2-P21.md` §8.
