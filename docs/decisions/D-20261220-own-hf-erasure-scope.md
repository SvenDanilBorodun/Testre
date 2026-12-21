---
id: D-20261220-own-hf-erasure-scope
date: 2026-12-20
status: accepted
decided-by: owner
title: The erasure in a student's own Hugging Face account deletes only what EduBotics recorded for that student
amends: D-20261215-erasure-reaches-hf-datasets
amended-by: D-20261220-own-hf-erasure-reverification
---

# The erasure in a student's own Hugging Face account deletes only what EduBotics recorded for that student

## Context
`D-20261215-erasure-reaches-hf-datasets` has the confirmed deletion delete "the datasets the student's own account
created (the registry rows)". The registry is more than that: the dataset sweep and „Synchronisieren" register every
PUBLIC dataset of the account, and several EduBotics accounts may store a token of one (class) account. Built as
first specified, the erasure deleted a classmate's recording and every public non-EduBotics dataset of the account
(verifier finding VP-1, reproduced).

## Options
- A: only datasets EduBotics recorded for this student: the recorder's name shape, named by no other EduBotics
  account, registered before the request; nothing in an account another EduBotics account also stores.
- B: every registry row of the student (as first built).
- C: no automatic deletion in personal accounts.

## Decision
Owner, 2026-12-20, OQ-1: A. Delete only datasets EduBotics recorded for this student: the `<konto>/<robotertyp>_<aufgabe>`
name shape (derived from the recorder's naming code), named by no other EduBotics account's `datasets` or `trainings`
rows, registered before the deletion request. If any other EduBotics account stores the same Hugging Face name, delete
nothing in that account and tell the teacher why, in German. The dataset sweep and „Synchronisieren" skip a student
with an open deletion request.

## Consequences
`routes/teacher.py::_own_namespace_plan` decides per repo and reports every kept one with its German reason; the
recorder's robot types and task rule are held to the recorder's own by
`robotis_ai_setup/cloud_training_api/app/tests/test_erasure_own_namespace.py`. A student on a shared class account
keeps everything there and is told to delete it on huggingface.co.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked), „2026-12-20, answers after the four
verifiers"; `VERIFY-V-PROD.md` (untracked), OQ-1, VP-1.
