import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-appendix-wp-phase6-7.md')

d.rep("""# Phase 6 — Roboter Studio and the sandbox
""", """**Revision 4 (2026-11-28/29, review fold; the main file's §14 has one row per fix).** C6-02, C6-03 and
C6-04: the sandbox's five gaps and the installed-path self-test (F-26). C7-01: its dependencies (F-4),
the interpreter's two stages and the VC++ runtime (F-7, owner R10), the pilot preconditions (F-27),
versioned install directories and 64-bit mode (F-28, F-31). C7-02: the manifest defined and signed
whole, two keys (owner R11), the firmware-update card (F-29). C7-03: pairing, the client address,
maintenance at the PC only (owner R12, F-30). C7-06: the client-contract fence is C4-00's, Dependabot
and the registry-retention rule (F-9, F-10, F-32). `SPIKE-RUN` is called `PROOF-RUN` (owner R13).

# Phase 6 — Roboter Studio and the sandbox
""")

# ---------- C6-01 ----------
d.rep("""  through `_end_inference(text, end_reason='robot_error')` — and is called by `arm_bridge/events.py`.
  Today a refused trajectory only logs in the driver and the program "finishes green"; from here it
  fails loud.""",
"""  through `_end_inference(text, end_reason='robot_error')` — and is called by `arm_bridge/events.py`.
  Today a refused trajectory only logs in the driver and the program "finishes green"; from here it
  fails loud. The same consequence serves the stops the board decides on its own in spec B's
  revision 4: the HAT's BOOT key (`stop_key`, owner R4: stop and hold), a board that restarted and
  adopted a held arm (`restart_hold`), and a refused rail message (`link_stale`, `traj_too_large`) —
  each ends what owns the arm with spec B's sentence, and only a student's new activation clears a
  latch (C4-09).""")
d.rep("""(6) The manual home glide's tower
  refusal and `/edubotics/home_glide_state` behave as in the node's existing tests.""",
"""(6) The manual home glide's tower
  refusal and `/edubotics/home_glide_state` behave as in the node's existing tests. (7) A `stop_key`
  event in the middle of a program, of a jog and of a replay ends each with phase `error` (or the
  manual notice) and spec B's sentence, sends no further `traj`, and the next start is refused
  `latched` until `/edubotics/activate`; an activate while the key is still held fails with the
  sentence of `stop_key_held`. (8) On a kit without a leader (owner R6) every case above passes
  unchanged, and leader-mode Vormachen is not offered (`has_leader` false at the bridge).""")

# ---------- C6-02 ----------
d.rep("""  `ctypes` (`CreateNamedPipeW` with an explicit security descriptor and
  `FILE_FLAG_FIRST_PIPE_INSTANCE`, overlapped I/O for the timeouts).""",
"""  `ctypes` (`CreateNamedPipeW` with an explicit security descriptor, `FILE_FLAG_FIRST_PIPE_INSTANCE`
  and `PIPE_REJECT_REMOTE_CLIENTS`, overlapped I/O for the timeouts). **Where the pipes live and who
  may open them (F-26; PLAUSIBLE from Microsoft's AppContainer documents as read by the reviewer's
  agent, proven by gate `B-S4`):** an AppContainer process reaches named pipes through its own
  named-object namespace, so the DATA pipe — the one the student process opens — is created by the
  server at the path `GetAppContainerNamedObjectPath` gives for the sandbox's package SID
  (`\\\\.\\pipe\\Sessions\\<n>\\AppContainerNamedObjects\\<package SID>\\edubotics-rpc-<run id>`) and opened
  by the client as `\\\\.\\pipe\\LOCAL\\edubotics-rpc-<run id>`; its security descriptor is the constant
  `DATA_PIPE_SDDL` = `D:P(A;;GA;;;<user SID>)(A;;GRGW;;;<package SID>)S:(ML;;NW;;;LW)`. The CONTROL pipe
  is created OUTSIDE that namespace with `CONTROL_PIPE_SDDL` = `D:P(A;;GA;;;<user SID>)` — the package
  SID is never on it. The package SID is a pure function of the container's name; the station derives
  it once and hands it to the robot tier in its environment.""")
d.rep("""(4) A
  half-written frame followed by silence ends in `ReadAbandoned` within the same timeout as on a
  socket.""",
"""(4) A
  half-written frame followed by silence ends in `ReadAbandoned` within the same timeout as on a
  socket. (5) The two SDDL constants are what the pipes are created with (read back with
  `GetSecurityInfo` on the Windows leg): the data pipe grants the package SID read and write and
  carries the low-integrity label, the control pipe names the user only; a second instance of either
  name cannot be created; a remote client is rejected.""")

# ---------- C6-03 ----------
d.rep("""  `pipes.py`, `job.py`) is the starting point; it is COPIED into the product package and reviewed —
  the product never imports `native/spikes`.""",
"""  `pipes.py`, `job.py`) is the starting point; it is COPIED into the product package and reviewed —
  the product never imports `native/spikes`.
  **Five things revision 3 left open, each of which decides whether a student program runs at all
  (F-26; the facts are PLAUSIBLE from Microsoft's and Chromium's documents as read by the reviewer's
  agent, and each is a row of the matrix below, proven on Windows):**
  1. **The container must be able to read its own runtime.** `ALL APPLICATION PACKAGES` has read and
     execute on Program Files by default but nothing under `%LOCALAPPDATA%\\Programs\\…`, and hardened
     images strip it. So `win_acl.py::grant_runtime(package_sid)` grants the container's PACKAGE SID
     read and execute, inheritable, on exactly the runtime the student process needs — the Python
     runtime directory and its stdlib, the runner's `lib`, the trimmed JDK — and nothing else: the
     per-machine installer runs it for Program Files, the broker's first start for the per-user
     install (a standard user owns those files and may edit their DACL). Never rely on the default.
  2. **Pipes**: C6-02's namespace and SDDL.
  3. **The memory limit has a named mechanism.** `JOB_OBJECT_LIMIT_JOB_MEMORY` makes an allocation
     FAIL; nothing "is ended" by Windows. CPython then raises `MemoryError` (today's `memory`
     sentence); the JVM is started with `-Xmx` (and `-XX:MaxRAM`) BELOW the job limit so that it
     throws `OutOfMemoryError` instead of dying on a failed commit with an `hs_err` file; and the
     broker listens on the job's completion port and ends the run with `TerminateJobObject` on
     `JOB_OBJECT_MSG_JOB_MEMORY_LIMIT`, so a program that swallows the error is ended too.
  4. **The user interface is closed as far as a Job can close it.** Every `JOB_OBJECT_UILIMIT_*`
     flag is set (handles, clipboard read and write, global atoms, system parameters, display
     settings, desktop, exit windows). What a Job cannot stop — a window the student program itself
     creates is visible on the user's desktop — is a WRITTEN residual of the sign-off document
     (C6-04); a separate desktop is not built in this round (trigger: the owner asks for it).
  5. **What must WORK is tested too**: `asyncio.run()` and `socket.socketpair()` (on Windows both use
     loopback TCP to themselves, which a capability-less container may block), `tempfile` (`TEMP` /
     `TMP` point into the per-run directory), `threading`, and for Java `-Djava.io.tmpdir`,
     `-XX:-UsePerfData` (the JVM otherwise writes `hsperfdata_<user>` into `TEMP`) and
     `Selector.open()`. If loopback-to-self is refused, the decision is per item and written down
     („asyncio steht in Schülerprogrammen nicht zur Verfügung") — a network capability is never
     handed to the container.
  **The fallback is a runtime rule, not only an owner question.** `broker.py::self_test()` runs at
  every broker start: read one runtime file from inside a container, then one Python and one Java
  program through the whole path. When it fails on a PC (ACLs stripped, an application-control policy
  refuses the runtime, container creation forbidden), the broker stays down, the station reports
  `/status.sandbox = {ok: false, message: SANDBOX_UNAVAILABLE_DE}` („Auf diesem PC können Python- und
  Java-Programme nicht sicher ausgeführt werden. Blöcke funktionieren weiter. Bitte die IT
  informieren.") and the node refuses text programs with today's `runner_down` sentence. **Never a
  weaker sandbox** (a restricted token cannot cut the network without an administrator's firewall
  rule). An LPAC variant is added to spike S5 as a recorded comparison, not as a first-release need.""")
d.rep("""- **files.may** `native/sandbox/edubotics_sandbox/**`, `RUN/supervisor.py`, `RUN/runner_limits.py`,
  `RUN/sandbox_exec.py` (import placement and path overrides only), `native/packaging/jlink.ps1`,
  `native/engine/edubotics_station/supervisor.py` (start the broker with the robot tier),""",
"""- **files.may** `native/sandbox/edubotics_sandbox/**` (`win_acl.py` among it), `RUN/supervisor.py`,
  `RUN/runner_limits.py`, `RUN/sandbox_exec.py` (import placement and path overrides only),
  `native/packaging/jlink.ps1`, `native/engine/edubotics_station/supervisor.py` (start the broker with
  the robot tier), `system_api.py` (`/status.sandbox`), `texts_de.py`,""")
d.rep("""  And each of these works: the data pipe with the run's token; `import socket, ctypes, subprocess`;
  `sys.monitoring`; `javac` with its real message on a broken `Main.java`; the Java smoke. A program
  that allocates past the memory limit, forks past the process limit, or fills the run directory is
  ended and the run reports the existing German sentence (`memory`, `killed`). The broker dying kills
  every student process.""",
"""  And each of these works: the data pipe with the run's token; `import socket, ctypes, subprocess`;
  `sys.monitoring`; `javac` with its real message on a broken `Main.java`; the Java smoke;
  `asyncio.run()`, `socket.socketpair()`, `tempfile.TemporaryFile()`, a thread; Java's
  `Selector.open()` and a temp file (or, for each one that the container refuses, its written
  residual and German note — never a capability). **New refusal rows (F-26):** reading and writing the
  clipboard; `FindWindow` / `PostMessage` / `SendInput` aimed at the app's window;
  `SetWindowsHookEx(WH_KEYBOARD_LL)`; a screen grab (`GetDC(NULL)` + `BitBlt`); opening the control
  pipe by its real name; reading a file of the INSTALL directory outside the granted runtime.
  **Memory:** a Python program that allocates past the limit ends with the `memory` sentence; a Java
  one with `OutOfMemoryError` and the same sentence, and no `hs_err` file is left in the run
  directory; a program that catches the error and goes on allocating is ended by the completion-port
  path within 2 s. A program that forks past the process limit, or fills the run directory, is ended
  and the run reports the existing German sentence (`killed`). The broker dying kills every student
  process. **Self-test:** with the runtime's ACL removed in the test, `self_test()` fails, the broker
  does not start, `/status.sandbox.ok` is false and a `language: python` start is refused with the
  `runner_down` sentence while a Blockly start runs; after `grant_runtime` it passes — in the
  per-user layout (`%LOCALAPPDATA%`) AND the per-machine layout.""")

# ---------- C6-04 ----------
d.rep("""- **Summary.** Give `.github/scripts/code_e2e_smoke.py` a native mode (robot tier + broker instead of
  two containers), add the job `native-code-e2e-windows` (standard user) to `native/ci/native-proof.yml`, and write""",
"""- **Summary.** Give `.github/scripts/code_e2e_smoke.py` a native mode (robot tier + broker instead of
  two containers), add the job `native-code-e2e-windows` (standard user) to
  `.github/workflows/native-proof.yml`, and write""")
d.rep("""- **files.may** `.github/scripts/code_e2e_smoke.py`, `native/ci/native-proof.yml` (plus its copy if C4-01b has landed),""",
"""- **files.may** `.github/scripts/code_e2e_smoke.py`, `.github/workflows/native-proof.yml` (the one job),""")
d.rep("""  The smoke's Java/Python fault matrix, every Methoden example in both languages in the simulator and
  the Python put-back case pass.""",
"""  The smoke's Java/Python fault matrix, every Methoden example in both languages in the simulator and
  the Python put-back case pass. The sign-off document lists the residuals of F-26 as they are (a
  window a student program creates is visible; what the container refuses of `asyncio` / loopback, if
  anything) with a signature line each. This smoke runs from a CHECKOUT; that one Python and one Java
  program also run in the sandbox from the INSTALLED location, in both installers, is C7-01's
  `--selftest` (acceptance 1 and 2 there).""")
d.save()
