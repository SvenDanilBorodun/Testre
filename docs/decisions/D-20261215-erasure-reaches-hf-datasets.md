---
id: D-20261215-erasure-reaches-hf-datasets
date: 2026-12-15
status: accepted
decided-by: owner
title: A confirmed deletion also deletes the student's own Hugging Face datasets
amended-by: D-20261215-keep-token-until-confirmed, D-20261220-own-hf-erasure-scope, D-20261220-direct-deletion-acts-while-requested, D-20261221-p21-merge-after-final-verification
---

# A confirmed deletion also deletes the student's own Hugging Face datasets

## Context
A confirmed account deletion removed the student's EduBotics data but left the recordings in the student's own Hugging Face account (KNOWN-ISSUES G.2).

## Options
- Delete the registry datasets the student's own account created, with the stored token, then the token.
- Tell the student to delete them on huggingface.co.

## Decision
Q9, owner: yes. A confirmed deletion also deletes the datasets the student's own account created (the registry rows), with the stored token, then the token.

## Consequences
Irreversible by design. New package P21; a cloud change whose merge is asked first. The token's
lifetime is `D-20261215-keep-token-until-confirmed`; its reach is `D-20261220-own-hf-erasure-scope` and
`D-20261220-direct-deletion-acts-while-requested`.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` and `QUESTIONS.md` (untracked), Q9.
