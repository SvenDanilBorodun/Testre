---
id: D-20261224-usb-stick-open-to-programs
date: 2026-12-24
status: accepted
decided-by: owner
title: Python and Java programs may run while a USB stick is plugged in, although they can reach it
supersedes:
superseded-by:
amends:
amended-by:
---

# Python and Java programs may run while a USB stick is plugged in, although they can reach it

## Context
In the native Windows app a student's Python or Java program runs in a closed container (spec C, C6-03, Windows' AppContainer). The container reaches no file of the PC, of the app or of another account, because Windows asks a drive's access lists. A drive WITHOUT access lists (FAT, FAT32, exFAT: nearly every stick and memory card, probably also a micro:bit or Calliope) has nobody to ask, so no container can close it: a program can read, change and delete what lies on it. Seen on a real Windows machine with such a drive. NTFS sticks, phones, CDs and network drives are not concerned. In today's WSL product a program reaches no drive of the PC at all, so this is a step back from today.

The cure was built and tested (no program starts beside such a drive, one that is plugged in ends the program with a German sentence). Its price: Python and Java stop for the whole class as long as a stick is plugged in, and on a PC with Google Drive's own drive letter they would never run. Block programs are not concerned: they run in our own interpreter.

The question as it was put to the owner: „May Python and Java programs run while a normal USB stick is plugged in? A: no, not until it's unplugged (my advice), B: yes, but a program could then read or delete files on it.“

## Options
- A: programs are blocked while such a drive is there; block programs go on.
- B: programs run; the gap is known and accepted.

## Decision
Owner, 2026-12-24: „2b“, that is B.

## Consequences
- The gap is an accepted residual, not an open point, and no longer blocks a release (C6-04's sign-off `OWNER-SIGNOFF-SANDBOX`). The matrix keeps a row that says what is true, so nobody takes it for closed.
- The program still has no network, no robot port and no other file of the PC, so it can read or destroy what is on a stick, but send it nowhere by itself.
- The page for teachers says it plainly: no stick with important files in the PC while students' programs run.
- The built cure (`n10-drives.patch`) stays out of the product. Reopened by: a school or a data-protection officer that asks for it, or a real loss.
