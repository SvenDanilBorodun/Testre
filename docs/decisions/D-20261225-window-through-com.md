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

- The glue (`native/host/edubotics_host/webview2_com.py`) is built so that the mistakes that kill cannot be made in it: it gives nothing back, frees nothing,
  and its table of numbers is made out of Microsoft's description and held to their C header.
- A window that vanishes is not silent: whoever started the app says one sentence and offers to open it again (C7-01's launcher).

## Consequences
- What the rest of the host knows of the window are the calls named in `host.py`; a test holds that nothing else imports the glue. That is the way
  back to a C# window.
- **It is taken when** a second crash inside the glue is seen in the field (`host.log`: „the last window crashed“ naming `webview2_com.py`), or when the
  window needs something `ctypes` cannot do.
- WebView2 itself is updated by Microsoft on every PC, as with each of the other two; its interfaces are never changed once released.
