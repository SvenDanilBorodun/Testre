---
id: D-20261225-window-through-com
date: 2026-12-25
status: accepted
decided-by: conductor
title: The native app's window is our own, with WebView2 through its COM interface
supersedes:
superseded-by:
amends:
amended-by:
---

# The native app's window is our own, with WebView2 through its COM interface

## Context
Spec C's C4-12 named pywebview (the owner's choice of 2026-11-20, with a small native host as the way out) and asked for a trial of a C#
host before the package commits to one. The trial ran three candidates against the same script on GitHub's Windows machine (run 51690425697,
2026-12-25). Decided by the conductor under `D-20261224-the-conductor-decides`; the owner finds it in the list before the release.

## Options
- **pywebview 6.2.1**: eight packages, their .NET parts unsigned. It refuses a logoff, sends crash dumps to Microsoft with no way to stop it that
  was found, and its Windows part was rewritten since the pinned release, so the module that reaches into it breaks at the next bump. 61 MB.
- **A C# window**: Microsoft's own wrapper, no mistake of ours can hurt the memory. A second language and build, one more program to sign,
  and the host's logic either written again or behind a third process. 28 MB.
- **WebView2 through COM from Python (`ctypes`), in a Win32 window of our own**: one file of Microsoft's (195 KB, signed), no package, one language.
  14 MB. A mistake in the glue ends the process instead of raising an error.
- Not tried: Edge's app mode (no lock on where it goes, no question at the X), Qt WebEngine, CEF and Electron (each brings a browser of its
  own that we would have to keep safe), wxPython (the same COM interface behind a 19 MB library).

## Decision
The third. The conductor, 2026-12-25: „Yes: WebView2 through its COM interface, in our own Win32 window.“

- The glue (`native/host/edubotics_host/webview2_com.py`) is built so that the mistakes that kill cannot be made in it: it gives nothing back, frees nothing, refuses what was only lent once the call is over,
  and its table of numbers is made out of Microsoft's description and held to their C header.
- **Ours, not `comtypes` 1.5.1** (measured beside it on a real WebView2 with the mistakes planted in both, run 51699759560). A reference given
  back twice (0xC0000005) and a handler freed too early (exit 1) end the process with either, but only ours has no line that could do it: `comtypes`
  gives references back whenever Python's garbage collector runs, on whichever thread. A call from another thread „works“ there by luck and is refused
  in ours; an error in a handler left no word there and a whole one here. It costs 31 modules and 0.09 s at each start, ours 0.01 s. A wrong number
  of a method was caught by `ctypes` in both, and by nothing else: that is why the table is made and compared, never typed.
- A window that vanishes is not silent: whoever started the app says one sentence and offers to open it again (C7-01's launcher).

## Consequences
- What the rest of the host knows of the window are the calls named in `host.py`; a test holds that nothing else imports the glue. That is the way
  back to a C# window.
- **It is taken when** a second crash inside the glue is seen in the field (`host.log`: „did not come to its own end“ and a crash report naming `webview2_com.py`), or when the
  window needs something `ctypes` cannot do.
- What a glue that gives nothing back leaves behind: ten reopened windows cost 0.12 MB and about ten handles, no thread, and no process of the
  browser (run 51704181549). A day of broken windows is no reason to begin giving back.
- The first start of WebView2 on a PC takes seconds whichever window asks (8.8 s for ours in the first run, 4.3 and 8.1 s for the C# one when it was
  first in the second): our own window stands there meanwhile.
- WebView2 itself is updated by Microsoft on every PC, as with each of the other two; its interfaces are never changed once released.
