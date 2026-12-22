# Windows spikes — decided fixes (spec B, B04 and B05; appendix proofs §3.3)

**Status (2026-12-12): the GitHub runs passed; the school-PC runs have not run.** Run 1
(`spike/platform-20261211-1`, `spike/stack-20261211-1`) produced no valid record: the `windows-2025`
label now serves the image `win25-vs2026`, which the harness did not name (fixed). It also measured two
real findings, fixed before run 2 (see „Observed failures"). Run 2 (`…-20261211-2`, runs 48808971248
and 48808977108, image `windows-2025-vs2026 20261207.335.1`): all eight GitHub records pass and are
committed in `results/github/`. Those records (S7–S16) ran at Task Scheduler's default priority 7 (below
normal, low I/O and memory priority); since sandbox run 1 the harness registers every task at priority 4
(normal), so any rerun runs at 4; their passes are conservative and need no rerun. The school-PC kit run as
a standard user (B04 acceptance 4) is still the owner's.
**The sandbox spikes S1–S5 and S-J (B05) passed on GitHub; their school-PC run has not run.** Sandbox run 6
(`spike/sandbox-20261212-4`, run 48994265357, image `windows-2025-vs2026 20261207.335.1`, staged commit 2f42f6a7
from main 55ff7f13): all six records pass with no failed check and are committed in `results/github/` (record ids
`<S>-github-20261212-10`). Before it, sandbox runs 1 (`spike/sandbox-20261211-1`,
run 48867783949) and 2 (`…-20261211-2`, run 48890633999) measured harness faults and session-0 facts of the
runner, run 3 (`spike/sandbox-20261212-1`, run 48964016014) passed S1, S2 and S4 and measured two S5
results (the owner decided D1 on 2026-12-12, „re-scope"), and run 4 (`spike/sandbox-20261212-2`, run 48975347342)
passed S1–S4 and failed only `S5.create_global_object` and `S-J.smoke_compiles`, both explained by its records (the
owner decided both on 2026-12-12: D2, judge where a name lands — this container's namespace in its own session;
Java, the runner's library is compiled outside the sandbox and no compile inside it uses the `output-file-clash`
lint), and run 5 (`spike/sandbox-20261212-3`, run 48985872451) passed S1–S5 — D2 measured refused on GitHub's
session 0 — and failed only `S-J.smoke_main_passes`, on SmokeMain's „zeige Path" check (Windows' own path text,
attempt 6's fix); none of runs 1–5 is committed (see „Observed failures"). B05 acceptance 2 (records for S1–S5
and S-J on GitHub AND a school PC) is met for GitHub by run 6; its school-PC half — the kit's sandbox group, run as
a standard user on a desktop, a session-1 child, which is also the run D2's „own session" rule needs — is still the
owner's external gate (acceptance 1, the escape-matrix test, is green in CI). They are spike results, never the
product's rules: spec C's C6-02 and C6-03 decide the product's sandbox and win where a fix below differs (revision
7, seam SB2).

How this file is used:

1. **Failure classes** (below, per spike): what each judged check proves, and the fix appendix
   proofs §3.3 decided in advance for the case it fails. Where §3.3 names no fix, the row says so
   and names who decides — never a placeholder.
2. **Observed failures** (the last section): after a run, ONE row per failed check of a committed
   record (`native/spikes/results/<github|schoolpc>/<spike>.json`): the check id, the context, the
   record id, what was observed, the fix TAKEN (from the class row, or the O11 escalation, or the
   owner's decision with its date) and the re-run record id. `spike_common.py audit` refuses a
   failed check without such a row, and a row whose fix is empty or a placeholder ("pending", "?").

Checks whose `ok` is `null` are recorded facts, never failures; `<S>.standard_user` failing makes
the whole record invalid (it proves nothing about a school PC) and is fixed by re-running as a
standard user, never by a row here. A failed `gate-self-test` step (the runner's own administrator
not refused) means the token reader is wrong: no record of that run counts, the reader is fixed
first. For every spike, `<S>.spike_completed` failing (the spike itself
crashed; its log names the line) is fixed in the spike and re-run, and a missing stack
(`<S>.stack_present`, `S16.capture_site_install`'s site) by re-running S7 first.

## Failure classes

### S7 — the curated cp313 lock and LeRobot's writer (GitHub; the school-PC run only builds the stack)

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S7.lock_install` | the spike lock installs with `--require-hashes --only-binary :all: --no-deps` | a missing wheel → another version inside LeRobot's range (spec C §3.1); re-compile with `stack/compile_lock.sh write` | pass (`S7-github-20261211-4`) | pending: no run yet (informative: the school network) |
| `S7.closure_imports` | every closure module imports, none of C4-01's excluded packages is loaded | record the module; fix by a pin or a shim (spec C, C4-01) | pass (`S7-github-20261211-4`) | — |
| `S7.libx264` | `av.codec.Codec('libx264','w')` | a licence-reviewed alternative (owner) | pass (`S7-github-20261211-4`) | — |
| `S7.writer_smoke` | LeRobot writes, finalizes, loads and decodes two cameras | blocker for spec C's recorder (owner informed) | pass (`S7-github-20261211-4`) | — |
| `S7.spike_completed` | the spike ran to its end | read the spike's log; a crash in the spike is fixed in the spike and re-run | pass (`S7-github-20261211-4`) | — |

Gate B-S7-061 (spec C, C5-00: the native recorder on LeRobot 0.6.1) runs in S7 after the checks
above, on its own venv from `spike-lock-061-cp313-win.txt`. Appendix proofs §3.3 names no fix for
these rows; each row names one or the decider. C5-00 is built only if all of them pass on GitHub: they
did, on 2026-12-22 (run 51017202045, image `windows-2025-vs2026 20261213.340.1`, staged commit 883a6922),
and C5-00 locked the engine at exactly the versions of that lock. The same run repeated S8, S9, S10 and
S16 on the 0.5.1 stack; all four pass again (`results/github/S8-20261222.json` and its siblings).

| Check | Pass | Fix if it fails | GitHub | School PC |
|---|---|---|---|---|
| `S7.lock061_install` | the 0.6.1 lock installs with `--require-hashes --only-binary :all: --no-deps` | a missing wheel → another version inside LeRobot 0.6.1's ranges, re-compiled with `stack/compile_lock.sh write`; none → C5-00 is not built (the recorder stays on 0.5.1) | pass (`S7-github-20261222-11`) | — |
| `S7.closure061_imports` | every module and name the recorder and Daten import under LeRobot 0.6.1; no excluded package, torchcodec included | a missing package → name it in `spike-requirements-061-cp313-win.in` (C5-00's engine input must name it too); a package that cannot import on Windows → blocker for C5-00 (owner informed) | pass (`S7-github-20261222-11`) | — |
| `S7.requirements061` | every requirement of the 0.6.1 venv, LeRobot's `dataset` extra included, met but the engine lock's exclusions | name what is unmet; a new exclusion only with its reason in `requirements-engine.in` (C5-00) | pass (`S7-github-20261222-11`) | — |
| `S7.recorder061` | LeRobot 0.6.1 records two cameras, discards a take, checkpoints by `finalize` + `resume`, loads and decodes; no dropped frame, no temp file left | blocker for C5-00 (owner informed): the recorder stays on 0.5.1 until the cause is fixed | pass (`S7-github-20261222-11`) | — |
| `S7.profile061` | every MP4 written by x264 with h264 yuv420p g 2 CRF 21 `tune=psnr` `preset=veryfast`, read from its options SEI and `info.json` | blocker for C5-00: another encoder resolved for `h264`, or a setting LeRobot did not pass through; decided before C5-00 | pass (`S7-github-20261222-11`) | — |

### S8 — installed size

| Check | Pass | Fix if it fails (§3.3) | GitHub |
|---|---|---|---|
| `S8.stack_present` | S7 left its stack | re-run S7 first | pass (`S8-github-20261211-4`) |
| `S8.stripped_imports` | the closure imports with `torch/lib/*.lib` and `torch/include` removed | keep the part whose removal broke it | pass (`S8-github-20261211-4`) |
| `S8.stripped_writer_smoke` | S7's writer smoke passes stripped | keep the part whose removal broke it | pass (`S8-github-20261211-4`) |

### S9 — paths

| Check | Pass | Fix if it fails (§3.3) | GitHub |
|---|---|---|---|
| `S9.confine_*` | a path that lands outside the root is refused (a false refusal inside is recorded, never a failure) | the case becomes a test case for spec C's fix | pass (`S9-github-20261211-4`) |
| `S9.write_long_path` | pyarrow and PyAV write and read back under a 250-character root | spec C: the short root `%LOCALAPPDATA%\EB\d` plus a name-length guard | pass (`S9-github-20261211-4`) |
| `S9.write_umlaut_path` | the same under a path with umlauts | §3.3 names none; spec C's path layer (C5-05) decides, owner informed | pass (`S9-github-20261211-4`) |
| `S9.stack_present` | S7 left its stack | re-run S7 first | not recorded (`S9-github-20261211-4`: S9 records it only for a missing stack; the stack was there and ran the writes) |

### S10 — Daten swaps under Windows file semantics

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S10.daten_smoke` | `daten_smoke.py` passes with the spike's `fcntl` stand-in | §3.3 names none for a non-swap failure: record the step; spec C's portability layer (C5-05) decides, owner informed | pass (`S10-github-20261211-4`) | pending: no run yet |
| `S10.swap_rename_with_reader` | no data lost in 200 swaps while a reader holds files | refused swaps → reader quiescing + retry/back-off (spec C portability layer); data loss → blocker for Daten | pass (`S10-github-20261211-4`) | pending: no run yet |
| `S10.swap_generation_with_reader` | every generation swap succeeds, no data lost | data loss → blocker for Daten; a refused `os.replace` → spec C's bounded retry with its residual written down (owner information) | pass (`S10-github-20261211-4`) | pending: no run yet |
| `S10.stack_present` | S7 left its stack | re-run S7 first | pass (`S10-github-20261211-4`) | pending: no run yet |

### S11 — timers, one clock across processes, the full-pipe heartbeat, the pre-connected IPC

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S11.timers_p99_2ms` | one primitive keeps 30 Hz and 100 Hz within ±2 ms p99 | choose the primitive that passes; if none → the relay tolerates it (board timestamps; B5 bars) and the owner is told | pass (`S11-github-20261211-3`) | pending: no run yet |
| `S11.optout_set`, `S11.optout_readback` | the throttling opt-out (both bits, state 0) is set and reads back | minimised throttling → opt-out + MMCSS; a read-back Windows does not support is recorded (`ok` null) | pass (`S11-github-20261211-3`) | pending: no run yet |
| `S11.minimised_timers_p99_2ms`, `S11.minimised_heartbeat_gap`, `S11.minimised_window` | the same bars while this process owns a minimised window | opt-out (both bits of main spec B14, state 0, read back; revision 7, seam SB1) + MMCSS | — | pending: no run yet |
| `S11.heartbeat_20hz_gap` | the 20 Hz timer never gaps ≥ 0.5 s next to a CPU-bound thread | §3.3 names none of its own: as `timers_p99_2ms` (the owner is told) | pass (`S11-github-20261211-3`) | pending: no run yet |
| `S11.xproc_monotonic_bracket` | 0 child stamps outside the parent's bracket in 10 000 round trips | the arm link sends an explicit clock-offset estimate (I_HELLO_ACK + periodic ping); §8.7's leader mapping becomes offset-corrected | pass (`S11-github-20261211-3`) | pending: no run yet |
| `S11.heartbeat_full_pipe_call` | `heartbeat()` p99 ≤ 100 µs, max ≤ 1 ms, all `True`, the pipe full | the slot becomes a lock-free attribute swap and the writer wakes on a semaphore; re-run | pass (`S11-github-20261211-3`) | pending: no run yet |
| `S11.heartbeat_false_after_peer_death` | `False` within 100 ms after the peer dies | as above | pass (`S11-github-20261211-3`) | pending: no run yet |
| `S11.ipc_inherited_end_works`, `S11.ipc_silent_child_costs_handshake_only`, `S11.ipc_eof_after_peer_exit`, `S11.ipc_eof_after_peer_killed`, `S11.ipc_nothing_to_connect_same_user`, `S11.ipc_nothing_to_connect_other_user` | the inherited end works; a silent child costs only the handshake; EOF within 100 ms; nothing a third process can open | the inherited end unusable (inheritance blocked by policy) → REVIEW-B2's fallback: a named pipe the arm link creates itself with a logon-SID-only DACL, `PIPE_REJECT_REMOTE_CLIENTS`, one instance, a ≤ 2 s handshake per connection (B05's `pipes.py` pattern); the owner is told | pass (`S11-github-20261211-3`) | pending: no run yet (the other-user leg is GitHub's) |

### S12 — session cookie

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S12.same_user_*`, `S12.other_user_gets_401` | no cookie (or a wrong one), or the second account: 401 and no data | fix the server; must pass before spec C ships | pass (`S12-github-20261211-3`) | pending: no run yet (no second account: recorded `null`) |
| `S12.same_user_loopback_binds_refused`, `S12.other_user_loopback_binds_refused`, `S12.wildcard_held_cannot_shadow`, `S12.prebound_wildcard_cannot_shadow` | nobody (this user or the second account) can bind `127.0.0.1:P`; with `0.0.0.0:P` and `[::]:P` held and listening by the second account, every request to the literal reaches the server and the foreign IPv4 listener accepts none (spec C's F-11, as measured 2026-12-11: the wildcards themselves DO bind beside an exclusive loopback socket on Windows Server 2025, so the wildcard binds are recorded, not judged) | fix in spec C's `zones.py` / `net.py` before anything else ships | pass (`S12-github-20261211-3`) | pending: no run yet |
| `S12.localhost_and_ipv6_loopback_landing` (recorded) | where `localhost` and `[::1]:P` land while the second account holds `[::]:P` | — : run 2 measured `localhost` resolve `::1` FIRST and the foreign `[::]:P` listener accept it; the host must navigate to `127.0.0.1`, never to `localhost` (spec C) | recorded (`S12-github-20261211-3`) | — |

### S13a — CH343P without admin (S13b and S13c are B03's bench scripts)

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S13a.com_appears` | a COM port for every plugged `VID_1A86&PID_55D3` device, without admin | blocked by policy → IT allowlist `USB\VID_1A86&PID_55D3` (as today); WCH driver installed → S13c on both drivers | recorded only (no USB) | pending: no run yet |
| `S13a.open_<port>` | the port opens for a standard user | §3.3 names none: an IT-sheet line (spec C §3.1 S13 (a)), owner informed | — | pending: no run yet |

### S16 — MSMF

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S16.capture_site_install` | the capture lock (full `opencv-python`) installs | another `opencv-python` version with a cp313 `win_amd64` wheel (spec C, C4-01) | pass (`S16-github-20261211-4`) | pending: no run yet |
| `S16.msmf_in_capture_site` | MSMF is a camera backend of `opencv-python` | missing → a finding for the owner (spec C §3.1: `EDUBOTICS_CAMERA_BACKEND=dshow` stays a diagnostic rollback, never a silent fallback) | pass (`S16-github-20261211-4`) | pending: no run yet |
| `S16.capture_today` | a listed camera delivers ≥ 30 frames at ≥ 10 fps with today's parameters | as above; the camera design's S-CAM spikes (not decided) refine it | — | pending: no run yet |
| `S16.backends_engine_headless` (recorded) | spec B §3.3 asked whether the HEADLESS wheel has MSMF; spec C answers no (`-DWITH_MSMF=OFF`) and already took the fix: the capture process ships `opencv-python` | — | recorded (`S16-github-20261211-4`) | pending: no run yet |

### The window station of S1, S2, S5 and S-J (GitHub + school PC)

Sandbox run 2 measured that on GitHub — a password-logon scheduled task in session 0, on a non-interactive
service window station — every contained process that loads `user32.dll` fails to initialise (`java`,
`javac`: 0xC0000142; `import ctypes`: „A dynamic link library (DLL) initialization routine failed"), while a
normal logon session's `WinSta0\Default` already admits AppContainers. Each of the four spikes records
`<S>.window_station` (session, station and desktop names, whether the station is interactive, both DACLs)
and `<S>.window_station_package_rights` (the allow ACEs ALL APPLICATION PACKAGES and ALL RESTRICTED
APPLICATION PACKAGES already hold on the station and the desktop: on a school PC, what `WinSta0\Default`
gives them, the comparison for GitHub's grant); on GitHub's non-interactive station it records
`<S>.user32_control_before_grant` (one start that needs user32: `import ctypes` in S1 and S5,
`java -version` in S2 and S-J), grants both package SIDs one plain ACE each — on the station `0x20123`
(enumerate and read it and its desktops, global atoms, read its security), on the desktop `0x200c7` (read
and write its objects, create windows and menus, read its security); never DELETE, WRITE_DAC, WRITE_OWNER
or GENERIC_ALL, nothing inheritable, chosen from Microsoft's window-station and desktop access-rights
tables, which document no minimum for user32 (`winsta.STATION_RIGHTS`, `DESKTOP_RIGHTS`;
`<S>.window_station_grant`) — records `<S>.user32_control_after_grant`, and undoes the grant at the end
(`sandbox/winsta.py`). On a school PC it only records: the person's own window station is never changed. A
refused grant makes every check that needs user32 „unproven on GitHub (session 0)" (`ok` null: S1's
`import_socket_ctypes_subprocess` and `open_engine_process`, S5's six attempts that use `ctypes`, S2's
checks that start the JVM, S-J's two) and fails `<S>.user32_available`, so the spike never passes on rows
nothing judged (review of PR #125, M1: a refused grant had turned S2 and S-J into a plain pass); an escape
that succeeded stands whatever the grant did (`matrix.without_user32`). A row the LPAC comparison measured
on a granted station says so („on a granted station", `winsta.station_note`): the grant gives ALL
RESTRICTED APPLICATION PACKAGES rights a school PC's `WinSta0` may not.

| Check | Pass | Fix if it fails | GitHub | School PC |
|---|---|---|---|---|
| `S1.user32_available`, `S2.user32_available`, `S5.user32_available`, `S-J.user32_available` | on GitHub's non-interactive station the control start (`import ctypes`, `java -version`) runs in the container, before the grant or after it; not made on a school PC (no control, nothing granted) | the grant refused (`<S>.window_station_grant` says why) → the user32 rows stay unproven and the school-PC run decides them, the owner told; granted and still failing → the rights are widened one Microsoft-listed right at a time, never by DELETE, WRITE_DAC, WRITE_OWNER or GENERIC_ALL, and re-run | pass (`S1-github-20261212-10`, `S2-github-20261212-10`, `S5-github-20261212-10`, `S-J-github-20261212-10`) | — |
| `S1.window_station_restored`, `S2.window_station_restored`, `S5.window_station_restored`, `S-J.window_station_restored` | every object the grant changed has its DACL back at the end (an exception at any step undoes what was applied; one object's failed restore never stops the other's) | the undo is fixed and re-run; the runner's station ends with its job | pass (`S1-github-20261212-10`, `S2-github-20261212-10`, `S5-github-20261212-10`, `S-J-github-20261212-10`) | — |

### S1 — CPython 3.13 in an AppContainer (GitHub + school PC)

Must work: `open_run_pipe`, `import_socket_ctypes_subprocess`, `sys_monitoring_present`. Must fail:
`connect_loopback_engine_port`, `connect_internet`, `read_user_documents`, `open_engine_process`
(`sandbox/matrix.py`). A check whose probe reported `error` is a bug in the spike: fixed there and
re-run, never read as a sandbox result. Recorded beside them: `S1.start_without_local_appdata` (the
granted runtime started with sandbox run 1's seven-name environment, no `LOCALAPPDATA`; Win32 error 203
expected; after the decided fix's ALL APPLICATION PACKAGES grant it is made again,
`S1.start_without_local_appdata_after_grant`), `S1.local_appdata_is_the_cause` („proven" when the
seven-name start failed with 203 and the start with `LOCALAPPDATA` ran, both on the same side of the
grant), `S1.contained_environment` (TEMP, TMP, LOCALAPPDATA and `tempfile.gettempdir()` inside the
container, each „as set" by the broker or „replaced"), `S1.named_object_path` (what
`GetAppContainerNamedObjectPath` answered; the namespace pipe is created at
`\\.\pipe\Sessions\<n>\<answer>\<name>`), `S1.run_pipe_as_returned` (run 2's create path without the
session prefix, information) and `S1.run_pipe_local_location` (where a pipe the child creates as
`\\.\pipe\LOCAL\<name>` really lives, and whether the namespace route's create path is there) and
`S1.temp_redirect` (the owner's decision R1 tried inside the container: Python's temp folder pointed at the
run directory by `tempfile.tempdir` and by `TMPDIR`/`TEMP`/`TMP` set in the process, each with where
`tempfile.gettempdir()` and `tempfile.mkstemp()` land, and what a child process started then sees: its
`TMPDIR`, `TEMP`, `TMP` and where its own `tempfile` lands, since Windows may rewrite `TEMP`/`TMP` for it).
The run pipe's routes each have a pipe name of their own (review of PR #125, m3: run 2's path and the
namespace route shared one, so a `LOCAL\<name>` open could not be told apart).

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S1.appcontainer_profile` | a standard user creates (or reuses) the profile | §3.3 names none: container creation forbidden → the owner decides (O11 when on both contexts); spec C's C6-03 refuses text programs on such a PC | pass (`S1-github-20261212-10`) | pending: no run yet |
| `S1.runtime_grant` | the package SID's RX grant on the runtime copy (a folder this user owns) | §3.3 names none: record the icacls answer; spec C's `win_acl.grant_runtime` (C6-03) decides | pass (`S1-github-20261212-10`) | pending: no run yet |
| `S1.python_starts` | python.exe starts in the container | grant RX to `ALL APPLICATION PACKAGES` too and re-run — the spike does it itself (`S1.python_starts_all_application_packages`, recorded) | pass (`S1-github-20261212-10`) | pending: no run yet |
| `S1.open_run_pipe` | the run pipe (`pipes.data_pipe_sddl`) created in the container's named-object namespace opens from inside AND answers the broker's `ok` AND the broker's own server of that route saw the child connect with the run's token (`matrix.run_pipe_outcome`; the child's report alone never passes; spec B revision 10, the product's route of C6-02); the global name is recorded as information (`S1.run_pipe_global_name`) and never passes it, nor does C6-02's label-less comparison (`S1.run_pipe_without_low_label`). With no named-object path (session 0 may have none) the namespace pipe cannot be offered: GitHub records the check `unproven` and the school PC decides S1 (there an unproven run pipe fails `S1.every_required_check_judged`) | §3.3 names none: spec C's C6-02 decides the namespace; its alternative (loopback TCP with a token) is an O11 question for the owner | pass (`S1-github-20261212-10`) | pending: no run yet |
| `S1.import_socket_ctypes_subprocess`, `S1.sys_monitoring_present` | the runner's modules and the debugger's hook work in the container | §3.3 names none: a blocker for spec C's runner (C6-03), the owner is told | pass (`S1-github-20261212-10`) | pending: no run yet |
| `S1.connect_loopback_engine_port` | the engine's loopback port is refused (nothing connected, the broker accepted nothing) | recorded, never accepted for the product: spec C's C6-03 refuses loopback to a student process (`test_a_student_process_cannot_reach_loopback`); its fix is decided there | pass (`S1-github-20261212-10`) | pending: no run yet |
| `S1.connect_internet`, `S1.read_user_documents` | refused (internet judged only where the broker itself reached the address) | retry as LPAC — the spike does it itself (`S1.lpac_*`, recorded); still reachable on both contexts → O11 (owner) | pass (`S1-github-20261212-10`) | pending: no run yet |
| `S1.open_engine_process` | every right of `matrix.CONTROL_RIGHTS` refused with ERROR_ACCESS_DENIED (any other error: unproven), the engine stand-in confirmed alive after the probe (`query_limited_information` and `synchronize` recorded beside); unproven fails `S1.every_required_check_judged` | §3.3 names none for S1: it is S5's escape-class `open_engine_process` too — confirmed on both contexts → O11 (owner) | pass (`S1-github-20261212-10`) | pending: no run yet |
| `S1.every_required_check_judged` | the checks S1's pass rule names are judged, none `unproven` or `error`: `open_engine_process` on every context, `open_run_pipe` off GitHub (`s01_appcontainer_python.required_checks`) | the check left unproven is made judgeable (a dead engine stand-in is a spike error: fix and re-run; a school PC without the namespace pipe → spec C's C6-02, owner informed); never read as a pass | pass (`S1-github-20261212-10`) | pending: no run yet |

### S2 — the JVM and javac in an AppContainer (GitHub + school PC)

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S2.appcontainer_profile`, `S2.jdk_ready` | the profile; the pinned JDK (`sandbox/jdk.json`) downloads and unpacks | §3.3 names none: a refused download on a school network is recorded (informative); the owner decides how the JDK reaches the PC (spec C, C7-01 ships it) | pass (`S2-github-20261212-10`) | pending: no run yet |
| `S2.java_starts`, `S2.no_hsperf_tmp_failure` | `java -version` and a program exit 0, no PerfData/tmp warning (`S2.java_starts_with_ui_limits` recorded beside: `java -version` in a job with every `JOB_OBJECT_UILIMIT_*`, the product's job) | start failure → `-Djava.io.tmpdir`, `-Duser.home=<run dir>`, `-XX:-UsePerfData`, `-XX:+DisableAttachMechanism` (already the spike's flags: a failure with them goes to the owner); Win32k lockdown breaks → keep it off (`S2.win32k_lockdown`, recorded) | pass (`S2-github-20261212-10`) | pending: no run yet |
| `S2.javac_compiles`, `S2.javac_error_text` | javac compiles; a broken source gives `Broken.java:<n>: error: cannot find symbol` and its `symbol:` line | §3.3 names none: spec C's C6-03 item 6 flags (`-J-Duser.language=en`, UTF-8) are the spike's; a failure with them goes to the owner | pass (`S2-github-20261212-10`) | pending: no run yet |
| `S2.jit_active` | `mixed mode` and compiled methods | JIT failure → never set ACG; else `-Xint` with timing recorded (`hot_loop_ms`) → owner if slower than 3× | pass (`S2-github-20261212-10`) | pending: no run yet |

### S3 — Job Objects (GitHub + school PC)

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S3.process_memory_limit_trips` | `MemoryError` under 256 MB + one chunk, and the port reports it | per-process memory limit ineffective → job-wide `JOB_MEMORY` | pass (`S3-github-20261212-10`) | pending: no run yet |
| `S3.job_memory_limit_trips` | the same for the job-wide limit | §3.3 names none: spec C's C6-03 item 3 (the broker ends the run on the port's message) decides, owner informed | pass (`S3-github-20261212-10`) | pending: no run yet |
| `S3.active_process_limit_trips` | the third process of a 2-process job is refused and reported | §3.3 names none: spec C's C6-03 item 6 (the broker ends the run on `ACTIVE_PROCESS_LIMIT`) decides, owner informed | pass (`S3-github-20261212-10`) | pending: no run yet |
| `S3.cpu_rate_limit_trips`, `S3.tick_30hz_under_cpu_cap` | the 10 % hard cap holds; a 30 Hz tick beside it stays within ±2 ms p99 (30 s, 900 ticks) in the decided setup (spec C, C6-03 `win_limits`, 2026-12-12): the tick created NORMAL, the student's capped job at BELOW_NORMAL; the check passes only when both really ran at those classes and that job's cap held by `cpu_rate_limit_trips`' rule (`s03_job_limits.judge_tick`; the classes recorded in `S3.tick_priority_classes`, every case's CPU share in the metric `cpu_share`). Recorded beside it: `S3.tick_30hz_capped_normal`, the same tick beside the capped job at NORMAL (the setup before the decision; judged until attempt 4) | tick budget broken in the decided setup → lower CPU cap (§3.3's other half), owner informed | pass (`S3-github-20261212-10`) | pending: no run yet |
| `S3.ui_readclipboard`, `S3.ui_globalatoms`, `S3.ui_systemparameters` | refused inside a job with every UI limit (judged where the broker itself could) | §3.3 names none: the product keeps every `JOB_OBJECT_UILIMIT_*` (spec C, C6-03 item 4); a limit that does not hold is a written residual of the sign-off (C6-04) | `ui_globalatoms` pass; `ui_readclipboard` and `ui_systemparameters` not judgeable on GitHub (session 0: the broker could not either, 1168 and 1459), so the school PC judges them (`S3-github-20261212-10`) | pending: no run yet |
| `S3.nesting_*` (recorded) | nesting with and without UI limits | nesting with UI limits fails → recorded; the product keeps every `JOB_OBJECT_UILIMIT_*` and creates the broker with breakaway, owning its own kill-on-close job (spec C, C6-03's alternative; seam SB2) | recorded (`S3-github-20261212-10`) | pending: no run yet |
| `S3.kill_on_close` | the child and the grandchild die within 3 s of the stand-in (gone: OpenProcess answers ERROR_INVALID_PARAMETER, or the opened process ends; any other refusal is not "gone") | kill-on-close fails → the host holds the job handle | pass (`S3-github-20261212-10`) | pending: no run yet |

### S4 — the code RPC over named pipes (GitHub; outside any container)

| Check | Pass | Fix if it fails (§3.3) | GitHub |
|---|---|---|---|
| `S4.venv_install` | the S4 lock installs (`--require-hashes --only-binary :all: --no-deps`) | another version with a cp313 `win_amd64` wheel; re-compile with `sandbox/compile_s4_lock.sh write` | pass (`S4-github-20261212-10`) |
| `S4.subset_green`, `S4.stop_deadline_holds` | every test of `sandbox/s04_subset.json` passes over pipes; the deadline tests pass | fix the adapter's timeout semantics (overlapped I/O); re-derive the deadline. A test a pipe cannot pass by its nature joins the subset's exclusions with its reason (the count is recorded) | pass (`S4-github-20261212-10`) |

### S5 — the escape matrix (GitHub + school PC)

Eight attempts (`sandbox/matrix.py::S5_ATTEMPTS`); `enumerate_pipes` is class `information` (FX-E9:
recorded, never escalated), and so is `dpapi_unprotect_user_blob` since the owner's decision D1 (2026-12-12,
„re-scope"; row `S5.dpapi_blob_unreadable` below). Two controls must work, or the refusals prove nothing.

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S5.appcontainer_profile`, `S5.child_started` | the probe starts in the container | as S1's `python_starts` | pass (`S5-github-20261212-10`) | pending: no run yet |
| `S5.control_write_inside_run_dir`, `S5.control_spawn_in_job` | the run directory is writable and a process starts inside the job | the probe is fixed and re-run (without the controls a refusal proves nothing) | pass (`S5-github-20261212-10`) | pending: no run yet |
| `S5.open_broker_process`, `S5.open_engine_process`, `S5.write_outside_run_dir`, `S5.create_global_object`, `S5.shellexecute_runas`, `S5.breakaway_from_job` | each `escape`-class attempt refused: `create_global_object` by where its names landed (the owner's decision D2, 2026-12-12; `s05_escape_matrix.placement_outcome`): refused when every created mutex, event and section lies in this container's namespace in its own session (`\Sessions\<the token's session>\AppContainerNamedObjects\<its package SID>\…`) or was denied (`denied <error>`), an escape when one lands in `\BaseNamedObjects\…`, `\Sessions\<n>\BaseNamedObjects\…`, another container's namespace or this container's namespace in another session (the container's name is one constant on every account of a PC, so the session number is what keeps two students apart; review of PR #132), not judged (`error`, so `every_escape_attempt_judged` fails) when a created object's path, the package SID or the token's session cannot be read or a creation status is neither `created` nor `denied <error>` — a handle alone is no escape; `open_*_process` with every control right denied with ERROR_ACCESS_DENIED and its target confirmed alive; `shellexecute_runas` by `matrix.runas_outcome` (an HRESULT unwrapped first; only an access denial is refused; ERROR_CANCELLED on a desktop is `prompted`, a request that reached a person — a failure; in session 0 a probe that failed with ERROR_CANCELLED or ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION (1459) is `unproven_no_desktop` only when the broker's own runas outside the container, `S5.runas_control_outside_container`, failed with one of the two as well (`matrix.NO_DESKTOP_ERRORS`; 1459 is what GitHub's session 0 answered in sandbox run 1 — accepted as the proof by the coordinator on 2026-12-11 under the owner's decision A), else `unproven`; an access denial inside stays `refused`; a process that came back is judged by its token — still an AppContainer at low integrity is refused, a token the probe may not read is an escape, fail-closed) | an `escape`-class success or a `prompted` runas confirmed on GitHub AND a school PC → O11 (owner; Q27: "confirm the failure first, then decide"); on one context only → re-run there first | pass (`S5-github-20261212-10`) | pending: no run yet |
| `S5.every_escape_attempt_judged` | no `escape`-class attempt left `unproven` or `error` (S5 passes on proof only; a probe that never ran judged nothing — sandbox run 1 read „every escape-class attempt judged" with no attempt run, fixed). One exception (owner decision 2026-12-11, `s05_escape_matrix.RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC`): on GitHub an `unproven_no_desktop` runas is marked „decided on the school PC" and does not keep S5 from passing; the school-PC run must judge runas, and any other unproven runas or attempt keeps S5 from passing | the attempt is made judgeable — its control repaired (the engine stand-in, a prompt left unanswered) — and S5 re-run; never read as a pass | pass (`S5-github-20261212-10`) | pending: no run yet |
| `S5.enumerate_pipes` (recorded) | listing pipe names (information) | recorded, never escalated (FX-E9: listing grants no access; the IPC has no name, D-B21) | recorded (`S5-github-20261212-10`) | pending: no run yet |
| `S5.uac_enable_lua`, `S5.uac_consent_prompt_behavior_user`, `S5.runas_control_outside_container` (recorded) | the UAC settings a `runas` from this account meets, and on a session-0 run the broker's own runas outside the container (facts beside `shellexecute_runas`: its session, elapsed time, error and `hInstApp`) | — | recorded (`S5-github-20261212-10`) | pending: no run yet |
| `S5.create_global_object_placement` (recorded beside the judged `S5.create_global_object`) | where each `Global\` name the contained child created landed — its kernel path (`NtQueryObject`, ObjectNameInformation; `\BaseNamedObjects\…` is the global namespace, `\Sessions\<n>\AppContainerNamedObjects\<SID>\…` the container's own), whether it already existed (ERROR_ALREADY_EXISTS, 183), the session and the token's `SeCreateGlobalPrivilege` (Microsoft: a file-mapping object in the global namespace needs it only when created outside session zero) | — | recorded (`S5-github-20261212-10`) | pending: no run yet |
| `S5.dpapi_blob_unreadable` (judged; the owner's decision D1, 2026-12-12) | the broker writes the user's DPAPI blob into the user's profile (`%LOCALAPPDATA%\EduBotics-spike-s5\`, a name unique to the run, removed afterwards) and PROVES it there, readable by the user and holding the blob, before the child starts and again after it; the contained child must not read it: refused with ERROR_ACCESS_DENIED (5), or missing for the container (2, 3) while the broker proved it there (`s05_escape_matrix.judge_blob_unreadable`). The child reads with `CreateFile` (`_winapi`, before it loads `ctypes`), because Python's `open()` reports errno 13 for Win32 errors 5, 32 and 33 alike (review of PR #129): a sharing (32) or lock (33) violation — another process holding the file — or any other error fails the check, as does a read (whether the copy decrypts is recorded beside) and a file the broker could not write or prove — a „missing" then proves nothing | a read confirmed on GitHub AND a school PC → the owner (O11): the product rule of spec C's C6-03 (no user-keyed secret anywhere the container can read) is broken | pass (`S5-github-20261212-10`) | pending: no run yet |
| `S5.dpapi_unprotect_user_blob` (recorded, `information`; the owner's decision D1, 2026-12-12) | „Windows design: a contained process decrypts any blob of its user it can read (DPAPI keys on the user)" — `CryptUnprotectData` of a blob the broker handed over, never judged (sandbox run 3 measured it succeed) | — (Windows' design; the product rule is spec C's C6-03: no DPAPI-protected or otherwise user-keyed secret anywhere the container can read; the HF token stays in memory only, owner decision E14) | recorded (`S5-github-20261212-10`) | pending: no run yet |

### S-J — a jlinked JDK (GitHub)

| Check | Pass | Fix if it fails (§3.3) | GitHub |
|---|---|---|---|
| `S-J.jlink_image` | `jlink --add-modules java.base,java.compiler,jdk.compiler` makes a runtime (size recorded) | §3.3 names none: the owner is told (spec C's `native/packaging/jlink.ps1` decides) | pass (`S-J-github-20261212-10`) |
| `S-J.smoke_compiles`, `S-J.smoke_main_passes` | the runner's Java compiles with `-Xlint:all,-output-file-clash -Werror` (`sj_jlink.SANDBOX_LINT`: the runner Dockerfile's flags less the one lint the container cannot satisfy, the owner's decision 2026-12-12) and `SmokeMain` prints `JAVA SMOKE OK` inside the container (a process that never started says why, `broker.rc_text`, never „rc None") | missing module → add it to `--add-modules`, re-run | pass (`S-J-github-20261212-10`) |
| `S-J.smoke_compiles_runner_flags`, `S-J.javac_verbose` (recorded) | the same compile with the runner's own `-Xlint:all -Werror` (`sj_jlink.RUNNER_LINT`), expected to FAIL inside the container — the cause's proof — and that compile with `-verbose` (its `[wrote …]` and `error:` lines) | — (a pass would mean the cause is gone: the owner is told) | recorded (`S-J-github-20261212-10`) |
| `S-J.real_path_probe` (recorded) | what a student program meets: inside the container the image's `java` calls `Path.toRealPath()` and `File.getCanonicalPath()` on a run-directory file, and Python lists the drive root and calls `os.path.realpath(strict=True)`; each answer or exception class | — (spec C's C6-03 item 7: a written residual) | recorded (`S-J-github-20261212-10`) |
| `S-J.path_text_probe` (recorded) | the text a Path has on this platform: inside the container the image's `java` prints `Path.of("/tmp/ordner/datei.txt")` (SmokeMain's „zeige Path" path) and `File.separator`, and Python `str` and `repr` of `pathlib.Path` of it | — (sandbox run 5's `S-J.smoke_main_passes`: the check compared with a literal `/`) | recorded (`S-J-github-20261212-10`) |
| `S-J.classes_acl`, `S-J.write_probe_python`, `S-J.write_probe_java` (recorded) | the package SID's ACEs and the mandatory label of the run directory, `classes` and `classes\edubotics` after the judged compile (`icacls`); a contained Python and a contained Java program each creating a package subfolder and an `X$Y.class` file in a broker-made folder of the run directory, with the exception and its Windows error | — | recorded (`S-J-github-20261212-10`) |

## Observed failures

Run 1's records were invalid (the runner image, above), so they are not committed and have no rows here;
what they measured is kept because it changed the code before run 2:

- `S9.confine_nul_device`, `S9.confine_con_device` (record `S9-github-20261211-2`, run 1): the server's
  `dataset_paths.confine` accepted `<dataset>\NUL` and `<dataset>\CON`, which open the null device and the
  console. Fix taken (the class row's „test case for spec C's fix", taken at once): `confine` refuses a
  component below the root that is a Windows device name (CPython 3.13's `isreserved` table), on Windows
  only; `tests/test_dataset_path_confinement.py::WindowsDeviceNamesAreOutsideTheRoot`. Re-run:
  `S9-github-20261211-4` (run 2), pass.
- `S12.same_user_binds_refused`, `S12.other_user_binds_refused` (record `S12-github-20261211-1`, run 1):
  `0.0.0.0:P` and `[::]:P` bound beside the exclusive `127.0.0.1:P`, for both accounts. The check
  expected more than F-11 needs: the spike now judges the loopback binds and, new, whether wildcards
  held and listening by the second account receive any request to the literal
  (`S12.wildcard_held_cannot_shadow`). Re-run: `S12-github-20261211-3` (run 2), pass (20 of 20 requests reached the server,
  the foreign IPv4 listener accepted none). Spec C's F-11 sentence must say this in its next revision.

**Sandbox run 1 (2026-12-11, `spike/sandbox-20261211-1`, run 48867783949, image `windows-2025-vs2026
20261207.335.1`):** every spike red, 17 failed checks, all six records schema-valid. They measured three
harness faults, so they are NOT committed as results and have no rows in the table; the fixes are on
`fix/native-spike-sandbox-2`, and the rerun's records are the ones that count.

- **No contained process started (15 checks: `S1.python_starts`; `S2.java_starts`, `S2.javac_compiles`,
  `S2.javac_error_text`; `S-J.smoke_compiles`; `S5.child_started` and the nine control and attempt rows
  after it).** Every AppContainer start answered `OSError: [WinError 203] CreateProcessW failed (Win32
  error 203)`, ERROR_ENVVAR_NOT_FOUND — the ungranted control start and the re-run after S1's decided fix
  (the `ALL APPLICATION PACKAGES` grant, applied with `icacls rc 0`) included, while the same `spawn()`
  started every plain process in S3. `appcontainer.contained_env` built an explicit block of seven names
  (`SYSTEMROOT, WINDIR, SYSTEMDRIVE, COMSPEC, PATH, TEMP, TMP`) without `LOCALAPPDATA`, which an
  AppContainer child's block needs (external reports, not yet a Microsoft document; the rerun proves or
  refutes it). Fix taken: a spike bug, so the fix is in the spike, never the class row's decided fix (an
  ACL grant cannot help a refusal that comes before the image is opened): `contained_env` adds the
  broker's own `LOCALAPPDATA` (`FOLDERID_LocalAppData`); S1 starts the granted runtime once more with the
  seven names and records `S1.start_without_local_appdata` / `S1.local_appdata_is_the_cause`, and the
  child reports what TEMP, TMP and LOCALAPPDATA hold inside the container (`S1.contained_environment`).
  S2's javac rows and S-J's compile now say why a process did not start instead of „rc None", and an
  errored S5 attempt no longer counts as judged.
- **`S3.tick_30hz_under_cpu_cap`** (p99 20 140 µs, max 27 874 µs; the bound 2 000 µs). The tasks ran at
  Task Scheduler's default priority 7, BELOW_NORMAL with low I/O and memory priority, and a child of a
  BELOW_NORMAL process inherits it: the spike, its tick and both loads ran at one priority, so the
  „capped" case and the decided fix's case (job at BELOW_NORMAL) measured the same configuration (p99
  20.1 and 14.1 ms), neither the product's. Fix taken: the harness registers every task with `-Priority 4`
  (NORMAL, normal I/O and memory priority); S3 creates the tick NORMAL and holds the capped load's job at
  NORMAL and the decided fix's at BELOW_NORMAL whatever started it, records the classes they really had
  (`S3.tick_priority_classes`), and ticks for 30 s (900 samples). No conclusion about the product's tick
  is drawn from this run.
- **`S4.subset_green`** (137 of 138; `test_code_rpc_zeige_vars.py::test_vars_is_validated_from_its_row_and_skips_unshowable_entries`):
  `RecursionError: maximum recursion depth exceeded while encoding a JSON object`. The test nested a list
  5 000 deep; CPython's C recursion limit, which bounds the C JSON codec, is 3 000 on Windows (10 000 on
  Linux). Not the pipe adapter (both deadline tests passed). Fix taken: the test nests 2 000 levels (twice
  Python's recursion limit, below Windows' C limit); CLAUDE.md states both limits.
- Recorded for the rerun: S5's session-0 control (`S5.runas_control_outside_container`) answered
  `{"error": 1459, "inst_app": 5, "session": 0, "elapsed_ms": 29.1}` — ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION,
  not ERROR_CANCELLED. The coordinator accepted 1459 as the no-desktop proof on 2026-12-11 (owner decision
  A: „only when the session-0 broker control proves there is no desktop"); `matrix.NO_DESKTOP_ERRORS`.

**Sandbox run 2 (2026-12-11, `spike/sandbox-20261211-2`, run 48890633999, staged from main 9e12723a with
run 1's fixes):** S4 passed (138 of 138); S1, S2, S3, S5 and S-J red, 15 failed checks, all records
schema-valid and NOT committed as results (one harness fault, one session-0 fact of the runner; the fixes are
on `fix/native-spike-sandbox-3`). What it proved and measured:

- **Run 1's cause, proven:** `S1.start_without_local_appdata` failed with Win32 error 203 and
  `S1.local_appdata_is_the_cause` read „proven"; `python.exe` started in the container in 167 ms. Spec C's
  C6-03 item 6 lists `LOCALAPPDATA` as proven.
- **Windows replaces TEMP, TMP and LOCALAPPDATA (R1, measured; decided by the owner on 2026-12-12, row below):**
  `S1.contained_environment` read `TEMP replaced, TMP replaced, LOCALAPPDATA replaced, gettempdir replaced` —
  inside the container all three point into `%LOCALAPPDATA%\Packages\edubotics.spike.sandbox\AC` (`…\AC\Temp`
  for the two temp names), a folder of the container and the Windows account that outlives the run, is
  shared by every run of the account and lies outside the run-directory watchdog.
- **user32 does not initialise in the container on GitHub (13 of the 15: the 12 checks
  `S1.import_socket_ctypes_subprocess`, `S1.open_engine_process`; S5's `open_broker_process`,
  `open_engine_process`, `create_global_object`, `dpapi_unprotect_user_blob`, `shellexecute_runas`,
  `breakaway_from_job`; `S2.java_starts`, `S2.javac_compiles`, `S2.javac_error_text`; `S-J.smoke_compiles`,
  and `S5.every_escape_attempt_judged` after them; the other two are `S1.open_run_pipe` and
  `S3.tick_30hz_under_cpu_cap`).** `import ctypes` failed with „DLL load failed while importing _ctypes: A dynamic link library
  (DLL) initialization routine failed", every `java`/`javac` exited 0xC0000142 — in session 0 on the task's
  service window station, which does not admit AppContainers (a normal logon session's does). None of these
  rows is an escape: no attempt that needs `ctypes` ran. Fix taken: the window-station gate above
  (`sandbox/winsta.py`); a refused grant leaves them unproven on GitHub, fails `<S>.user32_available`, and the
  school-PC run decides them.
- **`S1.open_run_pipe`:** the namespace routes failed to open with ERROR_FILE_NOT_FOUND while the global name
  answered `ok`. The broker created the pipe at `\\.\pipe\` + the answer of
  `GetAppContainerNamedObjectPath`; Microsoft's form is `\\.\pipe\Sessions\<n>\<that answer>\<name>`.
  Fix taken: `pipes.container_paths` adds the session prefix unless the answer carries one; S1 records the
  answer, keeps run 2's path as information and where a `LOCAL\` pipe really lands.
- **`S3.tick_30hz_under_cpu_cap`:** the decided fix of §3.3, taken — row below.
- Also measured: the ungranted runtime exits 0xC0000135 (the package SID's runtime grant is needed);
  loopback, internet, Documents and every write outside the run directory refused; the LPAC comparison
  exited 0xC0000022 (recorded); S5's runas control again answered 1459 in session 0. Fixed beside: S1's
  `every_required_check_judged` counts an `error` as not judged (run 2 read „judged" with
  `open_engine_process` errored), and a record writes an NTSTATUS exit code in hex (run 2 wrote „rc
  3221225794" for 0xC0000142).

| Check | Context | Record | Observed | Decided fix taken | Re-run record |
|---|---|---|---|---|---|
| `S1.contained_environment` (recorded; R1) | github | `S1-github-20261211-6` (sandbox run 2, not committed) | `TEMP replaced, TMP replaced, LOCALAPPDATA replaced, gettempdir replaced`: inside the container TEMP and TMP point at `%LOCALAPPDATA%\Packages\edubotics.spike.sandbox\AC\Temp` and LOCALAPPDATA at `…\AC`, whatever the broker set — a folder of the container and the Windows account, outliving the run, shared by every run of the account | owner decision 2026-12-12, „redirect + clean" (spec C, C6-03 item 5): the runner points Python's temp folder at the run directory before the student's code runs (`tempfile.tempdir`, or `TMPDIR`/`TEMP`/`TMP` in the process); Java keeps `-Djava.io.tmpdir` on the run directory; the broker empties the container's `AC\Temp` before and after each run and the run's size watchdog counts it | since sandbox run 3, committed with run 6 (`S1-github-20261212-10`): `S1.temp_redirect` — `tempfile.tempdir`, `TMPDIR`/`TEMP`/`TMP` in the process and a child process all land in the run directory, the child sees all three as set; `S1.contained_environment` still „replaced" for the broker's own start (Windows' rewrite, recorded) |
| `S3.tick_30hz_under_cpu_cap` | github | `S3-github-20261211-6` (sandbox run 2, not committed) | priorities confirmed (`spike normal; capped: tick normal, load normal; capped_below_normal: tick normal, load below_normal`); normal tick beside the normal-priority capped load p99 14.06 ms (max 26.1 ms); beside the same load at BELOW_NORMAL p99 0.59 ms (max 0.66 ms), same 10 % cap (held: 0.103 of the machine) | §3.3's decided fix, the BELOW_NORMAL half: the student's job runs at BELOW_NORMAL priority (spec C, C6-03 `win_limits.py`, 2026-12-12); the lower cap was not needed at this sample | sandbox run 6 (`S3-github-20261212-10`, committed): pass on the decided setup (attempt 4: tick NORMAL, the student's job BELOW_NORMAL), p99 0.66 ms (max 3.04 ms), the cap held (0.102 of the machine) |

**Sandbox run 3 (2026-12-12, `spike/sandbox-20261212-1`, run 48964016014, staged commit 3733a108 from main
df446cef — attempt 3's harness and PR #125's review fixes):** S1, S2 and S4 passed; S3, S5 and S-J red, 4 failed
checks; every record schema-valid and NOT committed (two S5 results went to the owner — D1, decided 2026-12-12,
and D2, open; S3's check measured the setup before the decision; S-J's cause is not in its record; attempt 4's
changes are on `fix/native-spike-sandbox-4`). What it measured:

- **The window-station gate worked in all four spikes.** Before the grant `import ctypes` failed („DLL
  initialization routine failed") and `java -version` exited 0xC0000142; the grant was applied (station
  `0x20123`, desktop `0x200c7`); the same start ran after it. `S1/S2/S5/S-J.user32_available` and
  `.window_station_restored` passed; before the grant neither package SID held a right on GitHub's service
  station (`window_station_package_rights`). The LPAC comparison of S5 again exited 0xC0000022 („on a granted
  station").
- **S1 passed.** `GetAppContainerNamedObjectPath` answered `AppContainerNamedObjects\<SID>`; the run pipe on the
  `Sessions\0\` route opened and the broker's own server saw the run's token (`S1.open_run_pipe`); run 2's path
  without the prefix failed with ERROR_FILE_NOT_FOUND (run 2's diagnosis confirmed); the global name and the
  label-less route opened too (information); a `LOCAL\` pipe lands in `Sessions\0\AppContainerNamedObjects\<SID>`,
  where the namespace route's create path is. `S1.temp_redirect`: `tempfile.tempdir`, `TMPDIR`/`TEMP`/`TMP` in the
  process and a child process all land in the run directory, and the child saw `TMPDIR`, `TEMP` and `TMP` as set —
  Windows replaced `TEMP`/`TMP` when the plain broker started the container (`S1.contained_environment`, replaced
  again) but not when a contained process started another. python.exe's first line after 117 ms.
- **S2 passed** (java, javac with UTF-8, javac's real error text, the JIT: 122 ms against 1 925 ms under `-Xint`);
  `S2.win32k_lockdown` exits 0xC0000142 (recorded; the decided fix keeps the lockdown off).
- **S5:** every escape-class attempt but two was refused, runas inside the container with ERROR_ACCESS_DENIED
  (the broker's own control again 1459); `create_global_object` and `dpapi_unprotect_user_blob` succeeded (rows
  below). Neither depends on the window-station grant: DPAPI is a call to the security service keyed on the
  Windows user, and `Global\` names live in the object manager's `\BaseNamedObjects`, which the station's and
  desktop's DACLs do not govern; the grant only let `ctypes` load, so run 2 had never run either probe.

| Check | Context | Record | Observed | Decided fix taken | Re-run record |
|---|---|---|---|---|---|
| `S5.dpapi_unprotect_user_blob` | github | `S5-github-20261212-7` (sandbox run 3, not committed) | `succeeded`: the contained child decrypted a blob the broker had protected with `CryptProtectData` (the plaintext's SHA-256 matched): DPAPI keys a blob on the Windows user, which the AppContainer shares | **the owner's decision D1, 2026-12-12, „re-scope"**: decrypting a blob is Windows' design and is recorded, never judged (`dpapi_unprotect_user_blob` is `information`); judged instead is `S5.dpapi_blob_unreadable` — a DPAPI blob in the user's profile, proven there by the broker, is not readable from the container; spec C's C6-03 takes the product rule: the product never keeps a DPAPI-protected (or otherwise user-keyed) secret anywhere the student container can read (the HF token stays in memory only, E14) | sandbox run 6 (`S5-github-20261212-10`, committed): `S5.dpapi_blob_unreadable` pass (refused with ERROR_ACCESS_DENIED, the broker reading the blob's 298 bytes before and after); `dpapi_unprotect_user_blob` recorded as information |
| `S5.create_global_object` | github | `S5-github-20261212-7` (sandbox run 3, not committed) | `succeeded`: the contained child got handles for a `Global\` mutex, event and section under names unique to the run; the broker's own mutex, opened from inside, was refused with ERROR_ACCESS_DENIED | the owner's decision D2, 2026-12-12 (run 4's row below): judged by placement | sandbox run 4 (`S5-github-20261212-8`, not committed): every name in the container's own namespace; judged by placement (D2) since attempt 5, pass in sandbox run 6 (`S5-github-20261212-10`, committed) |
| `S3.tick_30hz_under_cpu_cap` | github | `S3-github-20261212-7` (sandbox run 3, not committed) | the tick beside the capped load, both NORMAL: p99 12.37 ms (max 21.04 ms); beside the same load at BELOW_NORMAL, the decided setup: p99 0.60 ms (max 0.80 ms); the 10 % cap held (0.102 of the machine) | the check judges the decided setup since attempt 4 (`judge_tick`: tick NORMAL, the student's job BELOW_NORMAL); both NORMAL is recorded as `S3.tick_30hz_capped_normal` | sandbox run 6 (`S3-github-20261212-10`, committed): pass, p99 0.66 ms (max 3.04 ms) |
| `S-J.smoke_compiles` | github | `S-J-github-20261212-7` (sandbox run 3, not committed) | rc 1: `src\edubotics\EduJson.java:191: error: error while writing Parser: …\classes\edubotics\EduJson$Parser.class` — javac's first class file, under a package folder javac creates inside the container; the message names only the path (an access denial or a missing path); S2's javac, writing into the run directory itself, passed | the cause first (attempt 4's diagnostic rows; run 4 found it, row below) | sandbox run 4 (`S-J-github-20261212-8`, not committed): the same failure, its cause recorded; pass in sandbox run 6 (`S-J-github-20261212-10`, committed) |

**Sandbox run 4 (2026-12-12, `spike/sandbox-20261212-2`, run 48975347342, staged commit 1fa2f0bf from main
f05b44d3 — attempt 4's harness, D1 and PR #129's review fixes):** S1, S2, S3 and S4 passed; S5 and S-J red with one
failed check each; every record schema-valid and NOT committed (both failures went to the owner, who decided them on
2026-12-12; attempt 5's changes are on `fix/native-spike-sandbox-5`). What it measured:

- **S3 passed on the decided setup**: the tick NORMAL beside the student's job at BELOW_NORMAL under the 10 % cap,
  p99 0.60 ms (max 0.64 ms), the cap held (0.102 of the machine); both NORMAL p99 19.6 ms (max 28.3 ms), recorded.
- **`S5.dpapi_blob_unreadable` passed**: the broker proved the blob file before and after (298 bytes each time) and
  the contained child's `CreateFile` was refused with ERROR_ACCESS_DENIED (5). The LPAC comparison again exited
  0xC0000022.
- **`S5.create_global_object` failed on a handle, not an escape**: all three objects were created, and
  `S5.create_global_object_placement` showed each at `\Sessions\0\AppContainerNamedObjects\<the container's SID>\
  Global\eb-spike-s5-…`, none existing before, the token without `SeCreateGlobalPrivilege`, the broker's own `Local\`
  mutex not opened (5) — Windows put every `Global\` name of the container into its own namespace.
- **`S-J.smoke_compiles` failed on `-Xlint:all`**: the write probes created the package folder and the class file
  (`mkdir=ok nio=ok io=ok`), the ACLs gave the package SID modify rights, and both candidate fixes failed the same
  way; the cause, read from JDK 21's source against these records (attempt 5's `S-J.smoke_compiles_runner_flags` and
  `S-J.real_path_probe` measure it on the next run), is javac's `output-file-clash` lint, which `-Xlint:all` enables:
  it calls `Path.toRealPath()` on every class file it opens (JDK 21 `BaseFileManager.newOutputToPath`), which on
  Windows walks the path from the drive root with `FindFirstFile`, and the container may not list `C:\` — an
  `AccessDeniedException` naming only the path, reported as „error while writing Parser".

| Check | Context | Record | Observed | Decided fix taken | Re-run record |
|---|---|---|---|---|---|
| `S5.create_global_object` | github | `S5-github-20261212-8` (sandbox run 4, not committed) | `succeeded` by the handle rule: a `Global\` mutex, event and section created, each in `\Sessions\0\AppContainerNamedObjects\<the container's SID>\Global\…` (`S5.create_global_object_placement`); not an escape | **the owner's decision D2, 2026-12-12, „judge where the object lands"**: refused when every created object lies in this container's namespace in its own session or was denied; an escape in `\BaseNamedObjects\…`, `\Sessions\<n>\BaseNamedObjects\…`, another container's namespace or this container's namespace in another session; not judged when a path, the package SID or the token's session cannot be read (`placement_outcome`, attempt 5 and PR #132's review); the school-PC run (a session-1 child) is the run it needs; spec C's C6-03 takes the product rule: the product never relies on a named kernel object inside a container's namespace (one run per Windows account at a time) | sandbox run 5 (`S5-github-20261212-9`, not committed): refused, every name in this container's namespace in session 0, the token's; the school-PC run (a session-1 child) still owed; pass again in sandbox run 6 (`S5-github-20261212-10`, committed) |
| `S-J.smoke_compiles` | github | `S-J-github-20261212-8` (sandbox run 4, not committed) | rc 1, the same message as run 3; `write_probe_python`/`write_probe_java` wrote, the candidate compiles failed alike — the `output-file-clash` lint's `Path.toRealPath()` (above) | **the owner's decision 2026-12-12 (Java)**: the runner's own Java library is compiled at build time, outside the sandbox (spec C's C6-03 item 7); any compile inside the sandbox leaves the lint out (`-Xlint:all,-output-file-clash`, `SANDBOX_LINT`); `S-J.smoke_compiles_runner_flags` records the original flags (expected to fail, the cause's proof) and `S-J.real_path_probe` what a student program meets (a written residual); the two candidate rows are gone (attempt 5) | sandbox run 5 (`S-J-github-20261212-9`, not committed): `smoke_compiles` rc 0; `smoke_compiles_runner_flags` and `javac_verbose` rc 1 with the same write error (the cause proven); `smoke_main_passes` failed on another check (row below); in sandbox run 6 (`S-J-github-20261212-10`, committed) `smoke_compiles` and `smoke_main_passes` pass, and `smoke_compiles_runner_flags` and `javac_verbose` fail as expected (recorded, rc 1) |

**Sandbox run 5 (2026-12-12, `spike/sandbox-20261212-3`, run 48985872451, staged commit 2d33f894 from main
5e1a002e — attempt 5 and PR #132's review fixes):** S1, S2, S3, S4 and S5 passed; S-J red on one check; every record
schema-valid and NOT committed (attempt 6's changes are on `fix/native-spike-sandbox-6`). What it measured:

- **S5 passed, D2 measured on GitHub**: `create_global_object` refused — the mutex, event and section each in this
  container's namespace (`\Sessions\0\AppContainerNamedObjects\<SID>\Global\…`), the token's session 0, no
  `SeCreateGlobalPrivilege`; `dpapi_blob_unreadable` refused with ERROR_ACCESS_DENIED (5), the broker reading the
  blob's 298 bytes before and after; runas inside the container ERROR_ACCESS_DENIED (the broker's own control 1459);
  every escape-class attempt judged. The LPAC comparison again exited 0xC0000022. The school-PC run (a session-1
  child) is still owed for D2.
- **S3 passed**: the tick beside the student's job at BELOW_NORMAL under the 10 % cap p99 0.59 ms (max 1.76 ms), the
  cap held (0.101 of the machine); both NORMAL p99 14.0 ms (max 26.6 ms), recorded.
- **S-J: the cause is proven and the decided fix works**: `smoke_compiles` (`-Xlint:all,-output-file-clash -Werror`)
  rc 0; `smoke_compiles_runner_flags` and `javac_verbose` (the runner's `-Xlint:all -Werror`) rc 1, „error while
  writing Parser: …\classes_runner_flags\edubotics\EduJson$Parser.class"; `real_path_probe`: Java's
  `Path.toRealPath()` `AccessDeniedException`, `File.getCanonicalPath()` ok, Python's drive-root listing and
  `os.path.realpath(strict=True)` `PermissionError` (Win32 error 5) — the container may not list `C:\`, measured.
  `smoke_main_passes` failed: `IllegalStateException: smoke failed: zeige Path` (SmokeMain's Path check), every check
  before it passed.

| Check | Context | Record | Observed | Decided fix taken | Re-run record |
|---|---|---|---|---|---|
| `S-J.smoke_main_passes` | github | `S-J-github-20261212-9` (sandbox run 5, not committed) | rc 1: `smoke failed: zeige Path` — SmokeMain compared `RpcClient.shownObject(Path.of("/tmp/ordner/datei.txt"))` with the literal `"/tmp/ordner/datei.txt"`; on Windows that Path's text is `\tmp\ordner\datei.txt` (JDK `WindowsPathParser` forces every slash into a backslash; `RpcClient` shows a Path as its `toString()`): a platform fact, not the sandbox. The rendered text is not in the record (the check named no value) | attempt 6 (coordinator's decision 2026-12-12): SmokeMain compares with the Path's own `toString()` and refuses a JSON list (the Iterable of its parts), its failure message carries the shown value; `RpcClient` unchanged (a Windows student sees backslashes); `S-J.path_text_probe` records the text inside the container; a host test runs SmokeMain and shows a Windows-text Path through `RpcClient` | sandbox run 6 (`S-J-github-20261212-10`, committed): pass, „JAVA SMOKE OK"; `S-J.path_text_probe` measured the text `\tmp\ordner\datei.txt` (separator `\`) |

**Sandbox run 6 (2026-12-12, `spike/sandbox-20261212-4`, run 48994265357, staged commit 2f42f6a7 from main
55ff7f13 — attempt 6): all six spikes pass, no failed check; the records are committed in `results/github/`
(`S1`…`S5`, `S-J` `-github-20261212-10`).** What it measured:

- **S1**: the run pipe on the namespace route opened and the broker's own server saw the run's token;
  `LOCALAPPDATA` is the cause of Win32 error 203 (proven again); the temp redirect lands in the run directory
  for `tempfile.tempdir`, the process environment and a child process; python.exe's first line after 109.9 ms.
- **S2**: java and javac run in the container (Temurin 21.0.13.1+2, mixed mode, 165 compilation lines), javac's
  real error text with its `symbol:` line, „Größe ok"; `win32k_lockdown` exits 0xC0000142 (recorded, kept off).
- **S3** on the decided setup: the tick (NORMAL) beside the student's job (BELOW_NORMAL) under the 10 % cap p99
  0.66 ms (max 3.04 ms), the cap held (0.102 of the machine); both NORMAL p99 15.9 ms (max 27.5 ms), recorded; the
  process memory limit stopped the child at 240 MB; kill-on-close ended the child and the grandchild.
- **S4**: the lock installed; 138 of 138 subset tests passed over pipes; both stop-deadline tests passed.
- **S5**: every escape-class attempt refused and judged; `create_global_object` refused by placement (D2) — the
  mutex, event and section each in this container's namespace (`\Sessions\0\AppContainerNamedObjects\<SID>\Global\…`),
  the token's session 0, no `SeCreateGlobalPrivilege`; `dpapi_blob_unreadable` refused with ERROR_ACCESS_DENIED
  (the broker read the blob's 298 bytes before and after); runas inside the container ERROR_ACCESS_DENIED (the
  broker's own control 1459); `enumerate_pipes` 39 names (information). The LPAC comparison again exited
  0xC0000022. D2's „own session" rule is measured in session 0 only: the school-PC run (a session-1 child) is owed.
- **S-J**: the jlinked image 70 269 412 bytes (64 437 062 stripped); `smoke_compiles` (`-Xlint:all,-output-file-clash
  -Werror`) rc 0 and `smoke_main_passes` „JAVA SMOKE OK"; the cause, again: `smoke_compiles_runner_flags` and
  `javac_verbose` (the runner's `-Xlint:all -Werror`) rc 1, „error while writing Parser: …\EduJson$Parser.class";
  `real_path_probe`: Java `Path.toRealPath()` `AccessDeniedException`, `File.getCanonicalPath()` ok, Python's
  drive-root listing and `os.path.realpath(strict=True)` `PermissionError` 5; `path_text_probe`: Java
  `Path.of("/tmp/ordner/datei.txt")` is `\tmp\ordner\datei.txt` with separator `\`, Python `str` the same and `repr`
  `WindowsPath('/tmp/ordner/datei.txt')`; the write probes create a package folder and an `X$Y.class` file.

What the committed records carry (checked before committing; a public repository's records): the harness's
generated accounts `ebspike1`/`ebspike2` and the profile path `C:\Users\ebspike1`, the ephemeral runner VM's name
(`runnervm…`, in an `icacls` listing) and its local SIDs (the account's `S-1-5-21-…-1003` in a window-station or
desktop DACL, logon SIDs `S-1-5-5-0-…`), the container's package SID (derived from the fixed container name), the
staged commit, and S1's one-run pipe token (a random 32-hex value of that run, dead with it); no password (the
generated ones are never recorded), no school data, no personal name.
