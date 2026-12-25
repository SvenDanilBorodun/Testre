---
id: D-20261225-window-in-its-own-process
date: 2026-12-25
status: accepted
decided-by: conductor
title: The native app's window gets a process of its own before the first release
supersedes:
superseded-by:
amends:
amended-by:
---

# The native app's window gets a process of its own before the first release

## Context
Since `D-20261225-window-through-com` the window speaks to WebView2 through a glue of our own, in the process that owns the station. The mistakes that kill were made impossible in it, but what a security
product puts into our process, or a fault in Microsoft's loader, is nobody's to prevent, and such a crash ends the lesson: the station saves and ends in order, the robot stops, and the arm is let go within 300 s.
The checker of C4-12a proposed to separate the two; its builder judged the idea with measurements. Decided by the conductor under `D-20261224-the-conductor-decides`; the owner finds it in the list before the release.

## Options
- **One process, and C7-01's launcher asks after a crash whether to open the app again.** Nothing to build; the lesson is over all the same.
- **The window in a process of its own**: a crash costs the window, which comes back while the robot goes on. One more Python (13 MB), one more start before the first panel, and four things that get harder:
  the logoff, a host that hangs at the X, the focus, the states.
- **The same after the first crash in a school**: the same work, with an update of every PC on top of it.

## Decision
The second, as a small package of its own (C4-12c): after C4-12b and C5-04, which change the same file, and before C7-01, whose launcher waits for a process.

## Consequences
- The package and its acceptance, the four things that get harder among them, stand in `docs/specs/2026-11-20-native-app-firmware/SPEC-C-appendix-wp-phase4-5.md` (C4-12c). C7-01 depends on it.
- The seam is what a test already holds: the nine calls in `native/host/edubotics_host/host.py`. Nobody adds a tenth without need until then.
- The way back to a C# window becomes the swap of one program; its trigger in `D-20261225-window-through-com` stays.
- It is reopened if the trial on the Windows leg shows that the logoff cannot be held for a host without a window.
