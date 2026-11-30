import pathlib
p = pathlib.Path('SPEC-C-appendix-system-api.md')
t = p.read_text(encoding='utf-8')
def rep(old, new, count=1):
    global t
    assert t.count(old) == count, (t.count(old), old[:70])
    t = t.replace(old, new)
rep("### B1.4 The five ways a session ends (F-13; the third column is the fence)",
    "### B1.4 How a session ends: the healthy end, and the five ends that were unspecified (F-13; the third column is the fence)")
rep("""- start: after the node's `DatenService` published the link-token secret (the sidecar reads it), as a
  low-priority child (`edubotics_proc.spawn_child(…, low_priority=True)`; C5-05's `spawn_low_priority`
  takes over the priority part on Windows) with `--host 127.0.0.1 --port 0`;""",
"""- start: when the robot tier starts, before the node's `main()` runs and independent of it (the
  link-token secret file is created by whichever of the two comes first,
  `link_tokens.load_or_create_secret`, unchanged), as a low-priority child
  (`edubotics_proc.spawn_child(…, low_priority=True)`; C5-05's `spawn_low_priority` takes over the
  priority part on Windows) with the two NEW arguments `--host 127.0.0.1 --port 0` of
  `http_server.main()`;""")
rep("""| host ↔ station | `shutdown {reason: window_closed \\| session_end \\| update}`, `rebind {new_port: bool}` | `port {port}` (after a successful bind, before `ready`), `bind_failed {port, in_use_by_other: bool}`, `ready`, `close` (the orderly end is done: the host may exit), `update {version}`, `open_url {url}` is NOT one of them (external links never come from the station, C4-12) |""",
"""| host ↔ station | `shutdown {reason: window_closed \\| session_end \\| update}`, `rebind {new_port: bool}` | `port {port}` (after a successful bind, before `ready`), `bind_failed {port}`, `ready`, `close` (the orderly end is done: the host may exit), `update {version}`. There is no event that makes the host open a URL: external links are the host's own business (C4-12) |""")
rep("""- The inbound firewall rule (the per-machine installer's task, C7-03) is scoped to the program
  (`…\\app-*\\python\\python.exe` is not stable across versions, so the rule names the launcher-started
  station by SERVICE-less program path of the CURRENT version and is re-written by every per-machine
  install), the protocol TCP, the local port `LAN_PORT`, the profiles Domain and Private (never Public)
  and the remote address `LocalSubnet`; uninstall removes it together with the policy key.""",
"""- The inbound firewall rule (the per-machine installer's task, C7-03) has ONE name („EduBotics Station
  (iPad)") and is scoped to the program (the station's interpreter of the installed version,
  `{app}\\app-<version>\\python\\python.exe`; the path changes with every version, so every per-machine
  install re-writes the rule — updates of that channel are IT's installs anyway), the protocol TCP, the
  local port `LAN_PORT`, the profiles Domain and Private (never Public) and the remote address
  `LocalSubnet`; uninstall removes it together with the policy key.""")
p.write_text(t, encoding='utf-8')
print('ok')
