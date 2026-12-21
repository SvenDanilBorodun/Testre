---
id: D-20261215-keep-token-until-confirmed
date: 2026-12-15
status: accepted
decided-by: owner
title: The stored Hugging Face token stays from the deletion request until the confirmed erasure
amends: D-20261215-erasure-reaches-hf-datasets
---

# The stored Hugging Face token stays from the deletion request until the confirmed erasure

## Context
`D-20261215-erasure-reaches-hf-datasets` has the confirmed deletion delete the student's own datasets
with the stored token. But a student's request (`POST /me/delete`) deleted that token at once (the
rule the build's notes call M9), so by the teacher's confirmation nothing could act in the student's
account, and even the proven account name was gone with the token row.

## Options
- Keep M9: delete the token at the request; the own datasets can then never be deleted.
- Keep the encrypted token from the request until the confirmed erasure has used it.

## Decision
Owner, 2026-12-15 night: "Keep until confirmed". M9 is superseded: `/me/delete` keeps the stored
token; the confirmed erasure uses it, and the account deletion's cascade then removes it. A withdrawn
request leaves the token where it is; the student can remove it under „Hugging-Face-Token" at any time.

## Consequences
The encrypted token of a student who asked for deletion is retained up to the confirmation (at most
Art. 12(3)'s month); the privacy notice must say so (legal, deferred by
`D-20261215-legal-entity-deferred`). Built by P21.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked), „2026-12-15 night".
