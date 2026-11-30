import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')

# ---------- §10 item 16 release number ----------
d.rep("`…\\EduBotics\\wsl\\ext4.vhdx` from 2.41.1 on.", "`…\\EduBotics\\wsl\\ext4.vhdx` from 2.41.3 on (Phase 0; revision 3 wrote 2.41.1, which became the arm-check fix alone).")

# ---------- §12.1 risks ----------
d.rep("""| K5 | The station is a new network-facing program (lan zone) written by us | High | it ports `pi_auth.py` rather than re-inventing it; lockstep test; the listener exists only under an admin-written policy |""",
"""| K5 | The station is a new network-facing program (lan zone) written by us | High | it ports `pi_auth.py` rather than re-inventing it; lockstep test; the listener exists only under an admin-written policy, behind a scoped firewall rule, and (owner R12) serves a robot session only to an iPad that was paired at the PC; maintenance, app and firmware updates never over it |""")
d.rep("""| K19 | The pilot firmware binary is not in the repository; a build depends on a fetched file | Low | the sha256 comes only from the committed, owner-signed manifest; a mismatch stops the build (C7-01) |
""",
"""| K19 | The pilot firmware binary is not in the repository; a build depends on a fetched file | Low | the sha256 comes only from the committed, owner-signed manifest; a mismatch stops the build (C7-01) |
| K21 (rev. 4) | The pilot's interpreter can never be patched: python.org's last 3.13 Windows binary is 3.13.17 (P40), and owner R10 keeps the PSF-signed embeddable build while the app is unsigned | Medium | `python.pin` has two stages and BOTH are staged, import-checked and run through the proof from C4-01 on, so the move to python-build-standalone is a pin change, not a port; trigger to move early: a CPython 3.13 advisory that touches what the app exposes (the lan zone's HTTP parsing, `zipfile`/`tarfile` on downloaded files, `ssl`) — then the owner chooses between the unsigned standalone build under his own R10 rule and a 3.14 embeddable build (every wheel of the three locks must exist for cp314 first; `test_stack_lock.py` would say) |
| K22 (rev. 4) | Kit state is one set of files for every account of a PC (owner R8), and a standard user can write it: a hand-edited `arm_check.json` moves where the arm model and the tower guard believe the arm is | High (Rule §2 surface) | `admit_arm_check` (C4-11) re-runs the arm check's own gates on every load and refuses anything outside them with „Bitte den Arm-Check erneut ausführen"; `owner.lock` and the atomic writer keep two sessions from interleaving; what a value INSIDE the gates can still do is the open owner question OQ-1 (§12.3) |
| K23 (rev. 4) | `webview2_native.py` reaches the WebView2 object behind pywebview (navigation lock, `ProcessFailed`, `NewWindowRequested`, downloads off): not public pywebview API | Medium | ONE module, pywebview pinned by hash in the host lock, each hook proven on the Windows leg, a start that cannot install a hook REFUSES to show the page (German sentence) instead of running unlocked; the exit ramp (a small native WebView2 host) is named in §5 with its trigger |
| K24 (rev. 4) | Generation directories (C5-05) change what „the dataset's folder" is on Windows: a reader that joins `<root>/<name>` itself reads nothing or a stale generation | Medium | every reader goes through `dataset_paths.dataset_dir`, AST-fenced (`test_dataset_dir_is_the_only_resolver`); POSIX keeps today's layout byte for byte; the Windows Daten smoke runs with a second process holding files open |
| K25 (rev. 4) | The proof on every pull request (owner R13) costs runner minutes, and a private repository's runners have 2 vCPU | Low | C4-01 names the budget (Linux leg ≤ 25 min, Windows leg ≤ 35 min, expected cost per run stated there), the Windows leg runs only for `native/**`, the server package and the workflow itself, PR runs cancel their predecessor; a leg over its budget is a finding, not a retry |
| K26 (rev. 4) | A pilot PC whose Smart App Control or AppLocker state changes AFTER install blocks an unsigned module at the next start | Medium (accepted with R10) | every start runs the cheap half of `--selftest` (the compiled-module import list); a block is one German sentence naming the module and the IT sheet's paragraph (`POLICY_BLOCK_DE`), never a traceback; the per-PC sheet records the state at install |
| K27 (rev. 4) | The detector in the native app is `pupil-apriltags 1.0.4.post11`, in the WSL product `1.0.4` (no cp313 Windows wheel exists for it, P35) | Low | the real-detector tests and the calibration goldens run on post11 in the native proof from C4-01 (`EDUBOTICS_REQUIRE_PUPIL=1`); a golden that moves is a finding for the owner before any kit is calibrated natively. That the two builds detect alike is PLAUSIBLE (same upstream C library release line) until that run |
""")

# ---------- §12.2 seam ----------
d.rep("### 12.2 Seam points with spec B and spec A (state after the revisions of 2026-11-25)",
      "### 12.2 Seam points with spec B and spec A (state after spec B's revision 4, 2026-11-28)")
d.rep("""| M7 | Spike workflows | C's branches are `spike/c-…` and copy only C's file |""",
"""| M7 | Spike workflows | Revision 4 (owner R13): C's proof is ONE workflow on `main`, `.github/workflows/native-proof.yml`, called by `ci.yml`; `spike/c-**` pushes and dispatches still start it. No copy of it exists anywhere. Spec B's own spike workflow is untouched |""")
d.rep("""| M10 | Who starts the arm link, and scans with the robot tier down | The station starts it; a scan uses a short-lived process. B's "one client" rule allows it |""",
"""| M10 | Who starts the arm link, and scans with the robot tier down | The station starts it — first, with one end of a pipe pair it created; the robot tier gets the other end — and restarts the two **as a pair** (M21). A scan with the tier down and owner R7's fallback use a short-lived arm-link process paired with the station itself |""")
d.rep("""| M11 | Firmware update: consent and "arm laid down" are the engine's; the allowlist | Adopted in C7-02; the allowlist is generated from the owner-signed `SIGNED-MANIFEST.json` |""",
"""| M11 | Firmware update: consent and "arm laid down" are the engine's; the allowlist | Adopted in C7-02; the allowlist is generated from the owner-signed `SIGNED-MANIFEST.json`. Revision 4: the call is streamed (M29), started only from the PC's own window (owner R12), and shown by the System page's card (RC-14) |""")
d.rep("""| M20 | Where the signed pilot binary is fetched from, and its file name | **Settled** (SPEC-B §8.11): release `hat-a-fw-b<n>`, asset `edubotics-hat_a-prod-b<n>.bin` in the public release channel, uploaded by the owner; `firmware.pin` is exactly `none` or the build number; the URL is derived; the build calls spec B's `fwcheck.verify_signed_image`, never a check of its own (C7-01) |
""",
"""| M20 | Where the signed pilot binary is fetched from, and its file name | **Settled** (SPEC-B §8.11): release `hat-a-fw-b<n>`, asset `edubotics-hat_a-prod-b<n>.bin` in the public release channel, uploaded by the owner; `firmware.pin` is exactly `none` or the build number; the URL is derived; the build calls spec B's `fwcheck.verify_signed_image`, never a check of its own (C7-01) |

**Spec B's revision 4.** Every term below is taken from `scratch/fold-seam.md` (status FINAL, re-read on
2026-11-29 after its last change; where it and SPEC-B §8 ever differ, §8 wins). None is "pending".

| # | Point | What spec C does with it | Where |
|---|---|---|---|
| M21 | IPC: one pre-connected duplex pipe per arm-link process, created by the station (`multiprocessing.Pipe(duplex=True)`), the end handed down by inheritance and named in argv (`--ipc-handle <int>`); no name, no listener, no authkey; one client per process, restart as a pair | the station creates the pair, starts the arm link first, then the robot tier with the other end, then closes both of its own copies (else a dead peer is never seen); the tier uses `ArmLinkClient.from_handle`, the station's short-lived client `from_connection`; `spawn_child(inherit_handles=[h])` is the one place a handle is inherited | Appendix 4 B1.3; C4-05, C4-08a, C4-09 |
| M22 | `boot_id` in HELLO_ACK and in every `FollowerSample`; event `boot` before the first sample of a new `boot_id` | the arm bridge replaces the follower's `ClockMap` on (a) another `boot_id`, (b) a lower `board_us`, (c) the follower leaving `ok` and returning; the recorder sees a source gap, never a time that runs backwards | C4-09 (`state.py`), C5-01 |
| M23 | Latch `RESTART_HOLD` (clear key `'restart_hold'`, event `restart_hold` 123) after a boot that adopted a torqued arm | activation state `failed` with spec B's sentence; cleared only inside the student's activation, like every latch; the station does nothing by itself for an arm found torqued at app start (decided by me, §12.3) | C4-09, C5-03 |
| M24 | Samples with a non-zero `missed_mask` are never delivered; `stats()['partial_samples']`, `Health.partial_samples` | the bridge publishes nothing for them (a follower gap, which the recorder's existing gap rule judges); the System page's diagnosis line shows the count | C4-09 |
| M25 | CONFIG is sent once per `ArmLinkClient`; the arm link re-applies it after every board session | C5-03 sends each `config_tighten` once at robot-tier start and never again after `boot` (FX-E8, as spec B folded it) | C5-03 |
| M26 | Collision: latch `COLLISION` (clear key `'collision'`), event `collision` (110); in TELEOP `on_teleop_state(LOST, 'collision')` | revision 3's `COLLISION_HOLD` / `collision_stop` are renamed; the recovery flow is unchanged | C5-03 |
| M27 | BOOT key (owner R4): latch `STOP_KEY` (clear key `'stop_key'`), event `stop_key` (121), `clear_latch` refused `stop_key_held` (35) while pressed, `on_teleop_state(LOST, 'stop_key')` | shown with spec B's sentence; cleared only by the student's activation; `stop_key_held` is displayed and the activation stays `failed`; a recording take is discarded like a collision's (the arm was stopped under it) | C4-09, C5-03, C6-01 |
| M28 | Torque off after `T_IDLE_TORQUE_OFF_S` = 300 without a heartbeat (owner R5): latch `IDLE_TORQUE_OFF`, event `idle_torque_off` (122) | a returning engine reads the latch from STATE: activation `failed` with the latch's sentence, NO automatic energise (the activation energises); the dead-tier path of owner R7 relies on it as the floor when the station itself is gone | C4-09; Appendix 4 B1.4 |
| M29 | `firmware_update(image, sha256, build_number, progress_cb)` streamed, `FW_UPDATE_TIMEOUT_S` = 120, update-only session, `DFU_CONFIRM` sent by the arm link; refusals `dfu_rejected` (36), `update_only_session` (38), `wrong_variant` (37), event `dfu_aborted` (124) | C7-02's job thread (never the heartbeat group, never `REQUEST_TIMEOUT_S`); progress to `/firmware/update/status/<id>`; C calls `torque_off()` first and asks for „Arm abgelegt"; C sends no confirm; every refusal through the generic sentence path | C7-02; Appendix 4 B4; RC-14 |
| M30 | A V1 without a leader (owner R6): `on_link_state(leader='absent', code='leader_absent')`, events `leader_ok` (not displayed) / `leader_lost`, `teleop_prepare()` → `code='leader_absent'`, `teleop_on()` → `leader_absent` | `hardware_ready` needs no leader; activation is `home` only and ends `active` with teleop off; `has_leader` in `/roboter-studio/status` follows the arm link live; `leader-enable` answers 409 and START_RECORD is refused with `LEADER_MISSING_START_DE` | C4-08a, C4-09, C5-01, C5-02 |
| M31 | Boot energise (spec B §8.3): physical `edge`, `wrongway`; retryable `read`, `read_after_energise`, `not_probed`, `busy`; waiting `provision_fault` (+ sub-code), `bad_mode`; energise again each time the probe heals | the bridge's boot retry is 3 attempts 1.0 s apart for the retryable codes only, shows a physical code at once, waits on a waiting code and energises again when `kernel_state` leaves PROVISION_FAULT / BUS_SILENT into LIMP, until the first activation; activation is refused until one energise succeeded | C4-09 |
| M32 | New refusals `link_stale` (34), `traj_too_large` (71), `leader_out_of_range` (72), `port_silent` (73), `teleop_prepare_stale` (65), `challenge_expired` (39), `schema_mismatch` (70); event `ipc_overflow` (125, not displayed); `Health.ipc_dropped`; the `displayed` flag in `codes.py` | no code is special-cased: every displayed code goes through C4-09's one sentence path, every non-displayed one is logged in English only (`test_every_displayed_code_has_a_surface` reads the flag, so a code spec B adds later needs no edit here). `port_silent` is the scan's „anderer USB-Anschluss" answer; `link_stale` and `traj_too_large` refuse a rail message with their sentence and the running motion goes on | C4-09, C4-08a |
| M33 | `ArmLinkClient.read_state_ring()` (optional for C) | not used this round; trigger: the first support case where a stop happened while the PC was away and STATE's latch does not explain it — then the System page's diagnosis line prints the ring | §5 |
""")
d.rep("""touches it. Of spec A I read WP-A8, §12 and the decisions D-A3, D-A8, D-A12 and D-A13; of spec B the main file's §8 in full, B04,
B10, B13, B14, §9, §11–§13 and the code and watchdog parts of its protocol appendix.""",
"""touches it. (4) Revision 4: owner R15's Dependabot edit lives in `main`'s `.github/dependabot.yml`
only (the file Dependabot reads is the default branch's); it makes the WSL ecosystems open their pull
requests against `release/2.41` and takes the frozen directories off `main`'s own list. Nothing on
`release/2.41` is edited by a package of C, and C4-00's legacy fence is RECORDED from the tag
`v2.41.3`, never from the branch head. Of spec A I read WP-A8, §12 and the decisions D-A3, D-A8, D-A12
and D-A13; of spec B, for revisions 2 and 3, the main file's §8 in full, B04, B10, B13, B14, §9,
§11–§13 and the code and watchdog parts of its protocol appendix; for revision 4 its published seam
terms (`scratch/fold-seam.md`) — spec B's own revision-4 text was still being written while I folded,
so I did not read it.""")

# ---------- §12.3 owner questions ----------
d.rep("""| Q-C7 | Maintenance on a lan session: teacher or admin only | conductor | C7-03, Appendix 4 |
| Q-C8 | No `ci.yml` change now; spike runs; asked again before C4-12 | conductor | C4-01b, C4-12 (`OWNER-CI-REASK`) |""",
"""| Q-C7 | Maintenance on a lan session: teacher or admin only — **amended by R12 (below)**: no maintenance on a lan session at all | conductor, then owner | C7-03, Appendix 4 |
| Q-C8 | No `ci.yml` change now; spike runs; asked again before C4-12 — **reversed by R13 (below)**; the gate `OWNER-CI-REASK` is gone | conductor, then owner | C4-01 |""")
d.rep("""**No owner question is open.** For the record, Q-C13 as it was asked in revision 2:""",
"""**Answered on 2026-11-28** (`SPEC-DECISIONS.md` R6–R15, after the two reviews); each wins over
everything older in this spec.

| Id | Answer (owner) | Folded into |
|---|---|---|
| R6 | A V1 without a leader: activation glides to HOME and stays, teleop off; programs, jog, hand-guide and Cloud-Inferenz work; recording and „Leader an" are refused in German; `hardware_ready` needs no leader | C4-08a, C4-09, C5-01, C5-02; Appendix 4 B4, RC-6, RC-13, RC-15; §3.2 R-16; §7 |
| R7 | Robot tier dead or hung at „Stoppen" / app close: the station opens a short-lived arm-link client, reads the fall direction, shows today's tower question, then torque off | C4-08a (`arm_fallback.py`, the supervisor), C5-04, C4-12; Appendix 4 B1.4; Appendix 2 T17; §7 |
| R8 | Kit state per PC under `%ProgramData%\\EduBoticsStation\\kit\\`; personal data per account | Appendix 4 B6; Appendix 2 T5, T12; C4-08a, C4-11, C4-12, C7-01; §6 |
| R9 | `REST_POSE` in the contract block, outside `CONTRACT_NAMES` | C5-04; Appendix 2 T8, T22; §6; P39 |
| R10 | Unsigned pilot; Smart App Control / AppLocker checked and recorded per PC; `--selftest` imports every compiled module; python.org's PSF-signed 3.13 embeddable build while unsigned, python-build-standalone with the first signed release | C4-01 (`python.pin`, both stages), C4-13 (`docs/NATIVE-SCHOOL-PC.md`), C7-01; K21, K26; §7 |
| R11 | Two Ed25519 keys, both embedded; every manifest field signed incl. `issued_at`, `expires_at`, `min_version`; Inno Setup's licence checked and recorded | C7-02, `native/KEYS.md`'s reserved section, C7-01 (`OWNER-INNO-LICENCE`); §7 |
| R12 | iPad: pairing by the QR code shown at the PC; factory reset, app update and firmware update only from the PC; the firewall rule scoped and removed at uninstall | Appendix 4 B2, B4; C7-03, C7-02, C7-01; RC-7, RC-14; §7 |
| R13 | The native proof runs in CI on `main` from C4-01 (pre-approved CI edit, exactly this one) | C4-01 (C4-01b merged into it); §4.1 T-WIN, `PROOF-RUN`; §7 |
| R14 | No time limit in the native rosbridge subset; an INTENTIONAL difference from rosbridge 2.4.2; calls awaited without a bounded pool | Appendix 1 A5 rows 5, 15, A7; C4-06; §10 item 25 |
| R15 | Dependabot across `main` and `release/2.41`; the `GUI_VERSION` drift guard re-keyed (pre-approved CI config edit, exactly this one) | C4-00 (edits 7, 8), C4-01, C7-06; §7 |

**One owner question is open: OQ-1.** It does not block Phase 4 (C4-11 folds the safe default); it
must be answered before the first school PC with two accounts uses a kit (`SCHOOL-PC`).

| Id | Question | Options | Folded default | Why it needs the owner |
|---|---|---|---|---|
| OQ-1 | With kit state per PC (R8) every account of a PC can write `arm_check.json`. The arm model and the tower guard read it. `admit_arm_check` refuses anything outside the arm check's own gates (offsets ≤ 3°, tilts ≤ 1.5°, the mount, lens, mat and fixture bounds, the droop envelope, the contract hash), so a hand-edited file can move the believed arm by at most what a legitimate arm check could have found — but inside that range one student can spoil another's lesson or make the tower guard misjudge by the difference (bounded by the guard's own residual allowance, which was sized for exactly that range). Is that enough? | (a) accept the default: re-gate on every load, plus a provenance line (account, time, the solve's RMS) shown on the System page; (b) only a teacher or admin session may run or replace the arm check, and the file is written by a small elevated task so a standard user cannot edit it (needs an installer change and UAC on each arm check); (c) keep the arm check per ACCOUNT after all (every account of a PC runs its own; contradicts R8 for this one file) | (a) | it is the Rule §2 surface (the tower guard's input) on a shared PC, and (b) changes who may calibrate — a classroom-process decision |

For the record, Q-C13 as it was asked in revision 2:""")
d.rep("""default-group one-shot and also sets the activation state to `failed`, so that only a student's new
activation clears a latch.""",
"""default-group one-shot and also sets the activation state to `failed`, so that only a student's new
activation clears a latch.

**Decided by me in revision 4, listed so the owner can overrule them** (each is a deviation from the
reviews' wording or a point they left open; §14 has the reason beside its fix):
1. F-8: ONE proof workflow on `main` (`native-proof.yml`, called by `ci.yml`), no copied file, and
   C4-01b is merged into C4-01 — a copy was the only reason both existed.
2. F-30: the lan zone binds a robot session to the pairing cookie AND the client's address, instead of
   a per-tab secret beside the cookie: a per-tab secret needs every fetch, the WebSocket and every
   `<img>`/`<video>` URL of the SPA to carry it (a React change in `piAuth.js` and in three stream
   builders), and it does not survive the reload Safari forces after a sleep. The residual (another
   page in the same Safari on the same iPad) is stated in the IT sheet.
3. F-14: external links leave the window through the host's `NewWindowRequested` hook into ONE
   validating function (`external_links.open_if_safe`: https only, a host allowlist built from the
   legal links, the Hugging Face and GitHub hosts), not through a station endpoint — an endpoint that
   opens URLs is one more thing a page could call.
4. F-15: a scan while the tier runs is REFUSED with 409 and the stop key beside it (today's Pi
   behaviour), instead of a confirm dialog with a body key; `cloud_only` stays page state as on the Pi
   and is not stored by the station.
5. F-24: a refused recovery glide uses the collision modal's existing hint line and its existing
   „Trotzdem fortsetzen (Notentriegelung)" path; no new modal branch in React.
6. F-29: the firmware update is a card on the System page (RC-14), local zone only, not a host-native
   dialog — it needs the progress stream and the German consent text the page already has patterns for.
7. F-7: BOTH interpreter stages are staged and proven from C4-01 on, so R10's later switch is a pin
   change; `pynput` (required by LeRobot, used by nothing the app runs) is left out of the curated
   lock by name, with its two Linux build dependencies, and `test_stack_lock.py` asserts that no
   staged module imports it.
8. Seam: the station does nothing by itself for an arm it finds torqued at app start (spec B's
   `RESTART_HOLD` / the 5-minute rule of R5 are the board's; a new automatic torque-off or glide at
   start would be a third stop rule nobody decided).
9. The transcripts' reference image is the released amd64 tag `2.41.3` resolved to a digest (the
   release `release/2.41` is cut from), never `:latest`.
10. Windows keeps `REPLACE_RETRY_S` = 5.0 s for the pointer swap and names errors 5, 32 and 33 as the
    retried ones; anything else fails at once with `DATASET_FILE_BUSY_DE`.""")

# ---------- §12.4 tree check ----------
d.rep("""`scratch/architect-C/` (probes, logs, the revision-1 copies and the patch scripts of revision 2).""",
"""`scratch/architect-C/` (probes, logs, the revision-1 copies and the patch scripts of revision 2).

**Revision 4.** The tree moved twice while I folded (P50): I started on `fix/sigint-spin-race` at
`75f544d5` (one commit past `main`: the executor shutdown fix), and from 2026-11-29 the checkout is
`main` at `c34c142e` with that fix merged as PR #70 and release 2.41.2 tagged. This revision is written
against `c34c142e`; the one thing the move changed in the spec is Appendix 1's rule 2 and row R14
(§10 item 38). `git status --porcelain` at the end shows, inside the plan folder, my seven SPEC-C files
and — modified by others — `PLAN.md`, `SPEC-DECISIONS.md` and spec B's two files; nothing outside the
plan folder. I modified no code, no test, no workflow, no other document; staged, committed, pushed
and dispatched nothing; pulled no Docker image (P37 and P38 ran in images already on this machine).
What I wrote besides the seven files is under `scratch/fold-C/`: the revision-3 copies
(`rev3-copies/`), the patch scripts, the probes and their logs.""")
d.save()
