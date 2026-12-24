---
id: D-20261221-tower-2-41-14-m5-omx-p1-tail-cause
date: 2026-12-21
status: accepted
decided-by: conductor
title: Tower 2.41.14: the OMX P-1 tail is not caused by the boxes or the frames; the commit message stays
---

# Tower 2.41.14: the OMX P-1 tail is not caused by the boxes or the frames; the commit message stays

## Context
The 2.41.14 changelog story (`docs/changelog/2026-12-20-tower-on-the-real-lens.md`) and the report's deviation 1 said the OMX P-1 tail came from the tower boxes or the frames; the verifier showed it does not (finding M5). The commit that brought P-1, „test(proofs): P-1, revision 6 reproduced on the old contract; replicates and the comparison tool“ (ab779e88 on the release branch and aec45f23 on the port when the finding was made; a rebase gives it a new hash), carries the wrong sentence in its message.

## Options
- Correct the documents and keep the history.
- Rewrite the commit message (a history rewrite of shared review heads).

## Decision
Corrected in the changelog story and the report's deviation 1; the commit message is not rewritten. The conductor's fix-round-1 instruction of 2026-12-21; not the owner's answer.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). A reader of that commit's message finds the correction in `docs/changelog/2026-12-20-tower-on-the-real-lens.md` and in this record.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `VERIFY-REPORT-2.41.14.md` M5, `IMPLEMENTATION-REPORT-2.41.13.md` §9.
