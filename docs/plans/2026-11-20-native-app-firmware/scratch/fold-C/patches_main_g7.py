import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')
d.rep("ONE module, pywebview pinned by hash in the host lock, each hook proven on the Windows leg, a start that cannot install a hook REFUSES to show the page (German sentence) instead of running unlocked; the exit ramp (a small native WebView2 host) is named in §5 with its trigger |",
      "ONE module, pywebview pinned by hash in the host lock, each hook proven on the Windows leg, a test that fails loudly when the attribute path moves, and at run time a start that cannot attach the navigation lock or the new-window hook ends with `HOST_SHELL_UNLOCKED_DE` before the first navigation instead of showing the page in an unlocked window (C4-12 acceptance 5); the exit ramp (a small native WebView2 host) is named in §5 with its trigger |")
d.rep("every reader goes through `dataset_paths.dataset_dir`, AST-fenced (`test_dataset_dir_is_the_only_resolver`); POSIX keeps today's layout byte for byte; the Windows Daten smoke runs with a second process holding files open |",
      "every reader goes through `dataset_paths.dataset_dir`, AST-fenced (C5-05 acceptance 6); POSIX keeps today's layout byte for byte; the Windows Daten smoke runs with a second process holding files open |")
d.rep("C4-01 names the budget (Linux leg ≤ 25 min, Windows leg ≤ 35 min, expected cost per run stated there), the Windows leg runs only for `native/**`, the server package and the workflow itself, PR runs cancel their predecessor; a leg over its budget is a finding, not a retry |",
      "C4-01 names the budget: timeouts 60 min (Linux leg) and 90 min (Windows leg, per base); ESTIMATED about 30 billed minutes more than today for a pull request that touches neither `native/**` nor the server, about 130 for one that does; the first three runs' measured durations replace the estimates in `native/ci/README.md`, and a Linux leg over 45 minutes is split into two shards with no test dropped. The Windows leg runs only for `native/**`, the server package and the workflow itself |")
d.rep("every start runs the cheap half of `--selftest` (the compiled-module import list); a block is one German sentence naming the module and the IT sheet's paragraph (`POLICY_BLOCK_DE`), never a traceback; the per-PC sheet records the state at install |",
      "a child that Windows refuses to create under an application-control policy is reported as `POLICY_BLOCK_DE` (one German sentence naming Smart App Control or the school's policy and the IT sheet's paragraph), never a traceback; `--selftest` (every compiled module of every site directory) runs at install and at the first start of each new version, and a failing one falls back to the previous version; the per-PC sheet records the state at install (C7-01). A module blocked only at a later start surfaces through the same sentence when its process fails to start — which module is then in the log only |")
d.rep("the bridge publishes nothing for them (a follower gap, which the recorder's existing gap rule judges); the System page's diagnosis line shows the count | C4-09 |",
      "the bridge publishes nothing for them (a follower gap, which the recorder's existing gap rule judges); the count is `/status.arm.partial_samples` and, when it rose, one English log line | C4-09 |")
d.rep("shown with spec B's sentence; cleared only by the student's activation; `stop_key_held` is displayed and the activation stays `failed`; a recording take is discarded like a collision's (the arm was stopped under it) | C4-09, C5-03, C6-01 |",
      "ends what owns the arm (a program, a jog, a replay, a cloud run) with spec B's sentence; cleared only by the student's activation, which fails with the sentence of `stop_key_held` while the key is pressed; in teleop the bridge stops publishing `/leader/action`, so a running recording ends by the recorder's own source-stop rule | C4-09, C5-02, C6-01 |")
d.rep("no code is special-cased: every displayed code goes through C4-09's one sentence path, every non-displayed one is logged in English only (`test_every_displayed_code_has_a_surface` reads the flag, so a code spec B adds later needs no edit here).",
      "no code is special-cased: every displayed code goes through C4-09's one sentence path, every non-displayed one is logged in English only (`test_arm_bridge_events.py` iterates every code spec B marks as displayed, so a code spec B adds later needs no edit here).")
d.rep("not used this round; trigger: the first support case where a stop happened while the PC was away and STATE's latch does not explain it — then the System page's diagnosis line prints the ring | §5 |",
      "not used this round (§5 names the trigger) | §5 |")
d.rep("| A reproduced 5.0 s call cut-off in the rosbridge subset | never by this plan (owner R14); the owner reverses it |",
      "| A reproduced 5.0 s call cut-off in the rosbridge subset | never by this plan (owner R14); the owner reverses it |\n| Reading the board's last 10 s of state (`ArmLinkClient.read_state_ring()`, optional in spec B's revision 4) | the first support case where the arm stopped while the PC was away and the latch in STATE does not explain it; then `/status.arm` gains the ring, read-only |")
d.rep("""   validating function (`external_links.open_if_safe`: https only, a host allowlist built from the
   legal links, the Hugging Face and GitHub hosts), not through a station endpoint — an endpoint that
   opens URLs is one more thing a page could call.""",
"""   validating function (`external_links.open_if_safe`: `https://` only, a host, no credentials,
   printable ASCII, at most 2048 characters — the cloud's `legal_links` rules — then the default
   browser), not through a station endpoint: an endpoint that opens URLs is one more thing any page on
   the origin could call.""")
d.save()

a = Doc('SPEC-C-appendix-wp-phase4-5.md')
a.rep("""    station is the supervisor's business). A test fails loudly when the attribute path it uses moves.""",
"""    station is the supervisor's business). A test fails loudly when the attribute path it uses moves,
    and at run time the module fails CLOSED: when the navigation lock or the new-window hook cannot
    be attached, `install()` returns `False` and the host ends with `texts_de.HOST_SHELL_UNLOCKED_DE`
    („EduBotics kann das Fenster auf diesem PC nicht sicher öffnen. Bitte EduBotics neu installieren
    oder die IT ansprechen.") and exit code 3 BEFORE the first navigation — the page is never shown in
    a window that could leave the station's origin.""")
a.rep("""  characters; a simulated `ProcessFailed` reloads. (6) `test_host_supervisor.py`: every child of the""",
"""  characters; a simulated `ProcessFailed` reloads; with the hook attachment made to fail,
  `install()` is `False`, no URL is ever given to the window and the host exits 3 with
  `HOST_SHELL_UNLOCKED_DE`. (6) `test_host_supervisor.py`: every child of the""")
a.save()

b = Doc('SPEC-C-appendix-wp-phase6-7.md')
b.rep("""switch, the WebSocket after the iPad slept, the login after seven days without use (Safari clears
  script-writable storage then — PLAUSIBLE, WebKit), and the wording""",
"""switch, the WebSocket after the iPad slept, the login after seven days without use (Safari's
  Intelligent Tracking Prevention, ITP, clears script-writable storage then — PLAUSIBLE, WebKit), and the wording""")
b.save()
