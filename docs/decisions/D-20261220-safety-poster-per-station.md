---
id: D-20261220-safety-poster-per-station
date: 2026-12-20
status: accepted
decided-by: owner
title: The classroom safety rules are a printable one-page poster at every robot station
amends: D-20261215-kits-ship-measure-later
amended-by: D-20261220-safety-poster-print-shop-a3
---

# The classroom safety rules are a printable one-page poster at every robot station

## Context
The rules lived only in `tools/classroom_kit_README.md`, a file in a repository that may become
private; nothing proved they reach a teacher (verifier finding VP-8), and they missed the moments the
arm moves on its own or goes limp in normal use (VP-7).

## Options
- A: a one-page printable PDF in `classroom_kit/`, generated from the guide's section, posted at every
  station.
- B: the kit guide handed to every school as today.
- C: also a link on the app's Startseite for teachers.

## Decision
Owner, 2026-12-20, OQ-3: A. The rules become a printable one-page PDF, generated into `classroom_kit/`
the way the other kit prints are, posted at each robot station and kept in the kit guide.

## Consequences
`tools/generate_safety_page.py` renders the guide's subsection „Sicherheit an der Roboterstation“ into
`classroom_kit/sicherheit_im_unterricht.pdf` (A4, one page); the kit's content table lists it, one per
station. `robotis_ai_setup/tests/test_classroom_kit_safety_page.py` holds the PDF to the guide, the
page to one sheet and every label it quotes to a string the app or the window shows. A change of the
rules is a change of the guide plus a new print.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked), „2026-12-20, answers after the
four verifiers"; `VERIFY-V-PROD.md` (untracked), OQ-3, VP-7, VP-8, VP-10.
