---
id: D-20261220-own-hf-erasure-reverification
date: 2026-12-20
status: accepted
decided-by: owner
title: The own-account erasure needs the upload registration, may go on without Hugging Face and lists every dataset
amends: D-20261220-own-hf-erasure-scope
amended-by: D-20261220-register-only-own-uploads
---

# The own-account erasure needs the upload registration, may go on without Hugging Face and lists every dataset

## Context
The re-verification of the own-account erasure (VERIFY-RV-P21) found three gaps that need the owner. RVD-2: once a
classmate's EduBotics account is gone, a class account no longer reads as shared, and a recording the sweep had
registered for the student too was deleted. RVD-7: a dataset the Hub keeps failing blocked the account deletion with
no way forward inside Art. 12(3)'s month. RVD-1: the teacher web showed one sentence and no reason per dataset.

## Options
- OQ-RV1: (yes) delete only rows the student's own upload registration wrote (`datasets.robot_type` set); (no) keep
  OQ-1's three rules alone.
- OQ-RV2: (yes) the teacher or admin may explicitly go on without Hugging Face; (no) the deletion waits for the Hub.
- OQ-RV3: (list) the teacher web lists every dataset with its reason; (summary) the server's sentence alone.

## Decision
Owner, 2026-12-20: OQ-RV1 yes, OQ-RV2 yes, OQ-RV3 list. Conductor's note to OQ-RV3: the list names repository ids
of the student's own Hugging Face namespace only, never another EduBotics account, user or school.

## Consequences
`routes/teacher.py::_own_namespace_plan` keeps a row without `robot_type` (`_OWN_NOT_UPLOADED_DE`); a student's own
recording whose live registration failed stays too, and is reported. Every student deletion route takes
`proceed_without_hub`: nothing is sent to the Hub, the account goes, and the answer lists the datasets left there.
Every answer carries `hf_repos`, which the teacher web's `components/teacher/StudentDeletionDialog.js` lists.
Held by `robotis_ai_setup/cloud_training_api/app/tests/test_erasure_own_namespace.py` and the dialog's tests.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked), „2026-12-20, answers after the
re-verifiers"; `VERIFY-RV-P21.md` (untracked), RVD-1, RVD-2, RVD-7.
