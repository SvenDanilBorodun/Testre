---
id: D-20261220-direct-deletion-acts-while-requested
date: 2026-12-20
status: accepted
decided-by: owner
title: While the student's own request is open, the teacher's direct deletion also erases in the student's account
amends: D-20261215-erasure-reaches-hf-datasets
---

# While the student's own request is open, the teacher's direct deletion also erases in the student's account

## Context
A student's deletion is carried out by the teacher's or the admin's confirmation of the request, or by the teacher's
„Schüler löschen" (`DELETE /teacher/students/{id}`). The owner's words of 2026-12-15 were „a teacher's direct
deletion never touches the student's HF account"; the build acts there whenever the request is open, whichever route
carries it out.

## Options
- A: yes, while the request is open (the open request is the student's instruction).
- B: no, only the two confirmation routes act there; a direct deletion reports.

## Decision
Owner, 2026-12-20, OQ-2: A. While the student's own deletion request is open, a teacher's direct „Schüler löschen"
also acts in the student's Hugging Face account, with the same strict scope (`D-20261220-own-hf-erasure-scope`).
Without an open request, no route acts there.

## Consequences
`routes/teacher.py::_own_namespace_plan` reads only the open request, not the route. Tested through the direct route
in `robotis_ai_setup/cloud_training_api/app/tests/test_erasure_own_namespace.py`.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked), „2026-12-20, answers after the four
verifiers"; `VERIFY-V-PROD.md` (untracked), OQ-2.
