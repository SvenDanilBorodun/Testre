# Decision record

One file per owner decision, tracked, written when the decision is taken (MADR-style:
<https://adr.github.io/madr/>). This folder holds every owner decision from 2026-12-13 on, and an
older one a later decision amends (`D-20261005-aufnahme-public-default`);
`docs/specs/2026-11-20-native-app-firmware/SPEC-DECISIONS.md` stays the historic table of the
native plan's decisions up to 2026-12-12. The 2026-12-13 to 2026-12-20 decisions that were
recorded only in untracked plan files were backfilled here on 2026-12-15 and 2026-12-20, among
them the tower work's D1–D30 and D3b, each titled `Tower <name>: …` with its spec's short
name; a decision is recorded as soon as it is taken, and a later answer that changes one is its
own file that amends or supersedes it.

Why one file per decision: two branches that each record a decision never conflict, and a
decision has one place a later session finds by `git log` and `grep`.

## The id rule

- The id is `D-YYYYMMDD-<slug>`: the date the decision was taken, then a short lowercase slug
  (`a-z`, `0-9`, single hyphens). The file is `<id>.md`.
- Ids are globally unique and never reused, also after a decision is superseded. A new
  decision on the same question gets a new id and points back with `supersedes:`.
- Older documents give decisions short names (`N7`, `Q-B3`, `D49`). Such a name is never a
  decision id here. Two of them collided: KNOWN-ISSUES' „Owner decision N7" is the public
  Aufnahme default (`D-20261005-aufnahme-public-default`), while SPEC-DECISIONS' row
  „N7 = O10" is the V1 collision stop's scope. The two are unrelated. Likewise „D26": the tower-kit
  spec's D26 (spec 40 WP-03: the kit's print files are made by a print shop and shipped with each
  kit) is not the tower work's „Tower D26" (the final part's four pins).

## The template

```markdown
---
id: D-YYYYMMDD-short-slug
date: YYYY-MM-DD
status: accepted
decided-by: owner
title: One line, what was decided
supersedes:
superseded-by:
amends:
amended-by:
---

# One line, what was decided

## Context
The question, why it came up, and the facts it was decided on (cite code symbols and files).

## Options
The options that were on the table, each with its one-line consequence.

## Decision
What was decided, verbatim where the owner's words are short.

## Consequences
What changes, what is irreversible, what it unblocks or parks, and the trigger that reopens it.
```

- `status` is one of `proposed`, `accepted`, `superseded`. A `superseded` decision names its
  successor in `superseded-by:`.
- `decided-by` is `owner` only for a question the owner answered himself; the Decision quotes
  his words. Everything else is `conductor`: a residual the owner left to the conductor, or a
  design item of a spec (an architect's) that the owner released together with the whole spec
  without deciding it item by item; its Decision names that release and says whose design it is,
  so a later session never mistakes it for the owner's own answer.
- `supersedes`, `superseded-by`, `amends` and `amended-by` hold comma-separated decision ids
  and may stay empty; both ends of a reference carry it (`amends: X` here, `amended-by: <this>`
  in X).
- `robotis_ai_setup/tests/test_docs_decisions.py` holds every file to this template.
