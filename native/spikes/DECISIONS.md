# Windows spikes — decided fixes (spec B, B04; appendix proofs §3.3)

**Status: no spike has run yet (2026-12-08).** Every row below is `pending: no run yet`. Nothing
here is a result: the build session that wrote the harness had no Windows machine. The first runs
are the owner's external gate (B04 acceptance 4): the `spike/platform-*` and `spike/stack-*`
pushes and the school-PC kit run as a standard user (`native/spikes/README.md`).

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
| `S7.lock_install` | the spike lock installs with `--require-hashes --only-binary :all: --no-deps` | a missing wheel → another version inside LeRobot's range (spec C §3.1); re-compile with `stack/compile_lock.sh write` | pending: no run yet | pending: no run yet (informative: the school network) |
| `S7.closure_imports` | every closure module imports, none of C4-01's excluded packages is loaded | record the module; fix by a pin or a shim (spec C, C4-01) | pending: no run yet | — |
| `S7.libx264` | `av.codec.Codec('libx264','w')` | a licence-reviewed alternative (owner) | pending: no run yet | — |
| `S7.writer_smoke` | LeRobot writes, finalizes, loads and decodes two cameras | blocker for spec C's recorder (owner informed) | pending: no run yet | — |
| `S7.spike_completed` | the spike ran to its end | read the spike's log; a crash in the spike is fixed in the spike and re-run | pending: no run yet | — |

### S8 — installed size

| Check | Pass | Fix if it fails (§3.3) | GitHub |
|---|---|---|---|
| `S8.stack_present` | S7 left its stack | re-run S7 first | pending: no run yet |
| `S8.stripped_imports` | the closure imports with `torch/lib/*.lib` and `torch/include` removed | keep the part whose removal broke it | pending: no run yet |
| `S8.stripped_writer_smoke` | S7's writer smoke passes stripped | keep the part whose removal broke it | pending: no run yet |

### S9 — paths

| Check | Pass | Fix if it fails (§3.3) | GitHub |
|---|---|---|---|
| `S9.confine_*` | a path that lands outside the root is refused (a false refusal inside is recorded, never a failure) | the case becomes a test case for spec C's fix | pending: no run yet |
| `S9.write_long_path` | pyarrow and PyAV write and read back under a 250-character root | spec C: the short root `%LOCALAPPDATA%\EB\d` plus a name-length guard | pending: no run yet |
| `S9.write_umlaut_path` | the same under a path with umlauts | §3.3 names none; spec C's path layer (C5-05) decides, owner informed | pending: no run yet |
| `S9.stack_present` | S7 left its stack | re-run S7 first | pending: no run yet |

### S10 — Daten swaps under Windows file semantics

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S10.daten_smoke` | `daten_smoke.py` passes with the spike's `fcntl` stand-in | §3.3 names none for a non-swap failure: record the step; spec C's portability layer (C5-05) decides, owner informed | pending: no run yet | pending: no run yet |
| `S10.swap_rename_with_reader` | no data lost in 200 swaps while a reader holds files | refused swaps → reader quiescing + retry/back-off (spec C portability layer); data loss → blocker for Daten | pending: no run yet | pending: no run yet |
| `S10.swap_generation_with_reader` | every generation swap succeeds, no data lost | data loss → blocker for Daten; a refused `os.replace` → spec C's bounded retry with its residual written down (owner information) | pending: no run yet | pending: no run yet |
| `S10.stack_present` | S7 left its stack | re-run S7 first | pending: no run yet | pending: no run yet |

### S11 — timers, one clock across processes, the full-pipe heartbeat, the pre-connected IPC

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S11.timers_p99_2ms` | one primitive keeps 30 Hz and 100 Hz within ±2 ms p99 | choose the primitive that passes; if none → the relay tolerates it (board timestamps; B5 bars) and the owner is told | pending: no run yet | pending: no run yet |
| `S11.optout_set`, `S11.optout_readback` | the throttling opt-out (both bits, state 0) is set and reads back | minimised throttling → opt-out + MMCSS; a read-back Windows does not support is recorded (`ok` null) | pending: no run yet | pending: no run yet |
| `S11.minimised_timers_p99_2ms`, `S11.minimised_heartbeat_gap`, `S11.minimised_window` | the same bars while this process owns a minimised window | opt-out (both bits of main spec B14, state 0, read back; revision 7, seam SB1) + MMCSS | — | pending: no run yet |
| `S11.heartbeat_20hz_gap` | the 20 Hz timer never gaps ≥ 0.5 s next to a CPU-bound thread | §3.3 names none of its own: as `timers_p99_2ms` (the owner is told) | pending: no run yet | pending: no run yet |
| `S11.xproc_monotonic_bracket` | 0 child stamps outside the parent's bracket in 10 000 round trips | the arm link sends an explicit clock-offset estimate (I_HELLO_ACK + periodic ping); §8.7's leader mapping becomes offset-corrected | pending: no run yet | pending: no run yet |
| `S11.heartbeat_full_pipe_call` | `heartbeat()` p99 ≤ 100 µs, max ≤ 1 ms, all `True`, the pipe full | the slot becomes a lock-free attribute swap and the writer wakes on a semaphore; re-run | pending: no run yet | pending: no run yet |
| `S11.heartbeat_false_after_peer_death` | `False` within 100 ms after the peer dies | as above | pending: no run yet | pending: no run yet |
| `S11.ipc_inherited_end_works`, `S11.ipc_silent_child_costs_handshake_only`, `S11.ipc_eof_after_peer_exit`, `S11.ipc_eof_after_peer_killed`, `S11.ipc_nothing_to_connect_same_user`, `S11.ipc_nothing_to_connect_other_user` | the inherited end works; a silent child costs only the handshake; EOF within 100 ms; nothing a third process can open | the inherited end unusable (inheritance blocked by policy) → REVIEW-B2's fallback: a named pipe the arm link creates itself with a logon-SID-only DACL, `PIPE_REJECT_REMOTE_CLIENTS`, one instance, a ≤ 2 s handshake per connection (B05's `pipes.py` pattern); the owner is told | pending: no run yet | pending: no run yet (the other-user leg is GitHub's) |

### S12 — session cookie

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S12.same_user_*`, `S12.other_user_gets_401` | no cookie (or a wrong one), or the second account: 401 and no data | fix the server; must pass before spec C ships | pending: no run yet | pending: no run yet (no second account: recorded `null`) |
| `S12.same_user_binds_refused`, `S12.other_user_binds_refused`, `S12.prebound_wildcard_cannot_shadow` | no bind takes or shadows the exclusive `127.0.0.1:P` (spec C's F-11) | fix in spec C's `zones.py` / `net.py` before anything else ships | pending: no run yet | pending: no run yet |

### S13a — CH343P without admin (S13b and S13c are B03's bench scripts)

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S13a.com_appears` | a COM port for every plugged `VID_1A86&PID_55D3` device, without admin | blocked by policy → IT allowlist `USB\VID_1A86&PID_55D3` (as today); WCH driver installed → S13c on both drivers | recorded only (no USB) | pending: no run yet |
| `S13a.open_<port>` | the port opens for a standard user | §3.3 names none: an IT-sheet line (spec C §3.1 S13 (a)), owner informed | — | pending: no run yet |

### S16 — MSMF

| Check | Pass | Fix if it fails (§3.3) | GitHub | School PC |
|---|---|---|---|---|
| `S16.capture_site_install` | the capture lock (full `opencv-python`) installs | another `opencv-python` version with a cp313 `win_amd64` wheel (spec C, C4-01) | pending: no run yet | pending: no run yet |
| `S16.msmf_in_capture_site` | MSMF is a camera backend of `opencv-python` | missing → a finding for the owner (spec C §3.1: `EDUBOTICS_CAMERA_BACKEND=dshow` stays a diagnostic rollback, never a silent fallback) | pending: no run yet | pending: no run yet |
| `S16.capture_today` | a listed camera delivers ≥ 30 frames at ≥ 10 fps with today's parameters | as above; the camera design's S-CAM spikes (not decided) refine it | — | pending: no run yet |
| `S16.backends_engine_headless` (recorded) | spec B §3.3 asked whether the HEADLESS wheel has MSMF; spec C answers no (`-DWITH_MSMF=OFF`) and already took the fix: the capture process ships `opencv-python` | — | pending: no run yet | pending: no run yet |

## Observed failures

| Check | Context | Record | Observed | Decided fix taken | Re-run record |
|---|---|---|---|---|---|
