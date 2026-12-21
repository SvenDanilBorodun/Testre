---
id: D-20261005-aufnahme-public-default
date: 2026-10-05
status: accepted
decided-by: owner
title: The Aufnahme form starts public
amended-by: D-20261215-keep-public-default
---

# The Aufnahme form starts public

## Context
Managed training reads a dataset from the Hugging Face Hub anonymously (`routes/training.py::_dataset_check`, `dataset_preflight.resolve_v3_commit` with `token=False`), so a private dataset cannot be trained. KNOWN-ISSUES calls this decision „Owner decision N7"; that name collides with SPEC-DECISIONS' unrelated row „N7 = O10" (the collision stop's scope), so this record is its id.

## Options
- Private by default: classroom video stays off the internet, but a default recording cannot be trained.
- Public by default: every default recording trains; classroom video is public on the internet by default.

## Decision
The Aufnahme form starts PUBLIC: `features/tasks/taskSlice.js::defaultTaskInfo.privateMode` is `false`. The wire default stays private (`TaskInfo.msg` `bool private_mode true`, for a client that sends no choice); „Privat" is one click away.

## Consequences
A recording made with the defaults is public on huggingface.co. Reaffirmed on 2026-12-15 (`D-20261215-keep-public-default`).

## Source
`docs/KNOWN-ISSUES.md`, the „Owner decision N7" entry (2026-10-05, done 2026-10-06).
