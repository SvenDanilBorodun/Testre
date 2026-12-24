---
id: D-20261223-student-programs-same-desktop
date: 2026-12-23
status: accepted
decided-by: owner
title: Student programs stay on the user's own desktop
supersedes:
superseded-by:
amends:
amended-by:
---

# Student programs stay on the user's own desktop

## Context
The native app's sandbox runs a student's Python and Java program in an AppContainer inside a Job Object, on the desktop of the logged-on user (`native/sandbox/edubotics_sandbox/win_spawn.py`). GitHub's Windows machine showed on 2026-12-23 (run 51416650373) that a program can find our window there (`FindWindowW`); what it can do with it is refused by the job (a message to it ends in error 1400). Windows does not keep the windows of one desktop apart, so a program can also open one of its own through Windows' calls, and Java can when it takes back the flag that gives it no screen. The independent checker of the package proposed a desktop of the programs' own, as Chromium's sandbox has.

## Options
- A desktop of their own: a program finds no window of ours and can lay none over the app. No lesson loses anything, because tkinter is not in the student's Python and Java runs without a screen, as in today's container. The cost is one more object to make, to give the container a right on and to close, on every PC, unproven beside school policies.
- The same desktop: nothing more to build. A program can find our window, and may be able to lay one of its own over it.

## Decision
Owner, 2026-12-23: „keep the same. Note it so we will test it on the bench“.

## Consequences
Nothing is built for it, no switch and no spare code. The matrix records what a program can tell of our window (`native/tests/test_sandbox_escape_matrix.py::test_what_a_student_process_can_tell_of_our_window`); what it can do to it stays judged. Left open: whether a program can cover the app or imitate it, take the keyboard or read the screen. That is tried by a person on a school PC with one command, `native/tests/tools/sandbox_at_the_screen.py` (`docs/KNOWN-ISSUES.md`). The question is opened again when that test shows that a program can cover the app or imitate it.
