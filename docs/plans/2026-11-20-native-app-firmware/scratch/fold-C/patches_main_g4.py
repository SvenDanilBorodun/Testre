import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')

# ---------- §5 ----------
d.rep("""| A second OpenCV provider | S16 fails |
| numpy / Python moves for the WSL images | `release/2.41` only |""",
"""| A native WebView2 host in place of pywebview (the exit ramp of the owner's host choice, F-14) | pythonnet blocks a CPython move, OR `webview2_native.py`'s internal attribute path breaks on two pywebview bumps, OR signing every pythonnet / clr binary becomes a burden |
| Setting the session cookie through WebView2's cookie manager instead of the one-time key in a URL | the navigation module (C4-12) has proven stable across one pywebview bump; then `/__session` becomes the fallback |
| A separate desktop for student programs (a window a program creates is visible today) | the owner asks for it after reading the sandbox sign-off's residual (C6-04) |
| A per-tab secret on top of the lan session's client-address rule | a school network puts iPads and the PC behind one address (NAT), where the address proves nothing |
| TLS on the lan zone | owner reverses Q23 |
| Smaller updates (a runtime pack keyed by the lock's hash + an app pack per release) | after the pilot; the versioned directories of C7-01 are the layout it needs |
| Running the differential suite on a schedule against the reference image | the owner approves a scheduled trigger (R13 pre-approves pull requests, pushes and dispatch only) |
| Torque-off or any other action by the app on an arm it finds torqued at APP START | never without a student's „Stoppen" (the board's own 5-minute rule covers the abandoned arm, owner R5) |
| A reproduced 5.0 s call cut-off in the rosbridge subset | never by this plan (owner R14); the owner reverses it |
| numpy / Python moves for the WSL images | `release/2.41` only |""")
d.rep("""| TLS on the lan zone | owner reverses Q23 |
| A persisted erasure queue, the student export button, other open cloud work | unrelated; `docs/KNOWN-ISSUES.md` |""",
"""| A persisted erasure queue, the student export button, other open cloud work | unrelated; `docs/KNOWN-ISSUES.md` |""")

# ---------- §6 ----------
d.rep("""| No rosbridge client can publish, advertise or serve | `test_rosbridge_subset.py` (Appendix 1 A5 row 10, CONFIRMED hole in real rosbridge) |""",
"""| No rosbridge client can publish, advertise or serve | `test_rosbridge_subset.py` (Appendix 1 A5 row 10, CONFIRMED hole in real rosbridge) |
| The subset differs from rosbridge 2.4.2 only where `INTENTIONAL.py` says so; a slow call never delays another (owner R14: no call time limit) | the 23 transcript rows; `::test_a_ninth_slow_call_does_not_delay_a_stop` |
| A camera view asks for the bare topic and gets `<topic>/compressed` | `test_mjpeg_source.py::test_reacts_three_url_shapes` |
| No listener of the app binds anything but `127.0.0.1` unless `LanMode = 1`; every listener is our own exclusive socket; `SO_REUSEADDR` is never set on Windows | `test_exclusive_listener.py` (+ its AST fence), `test_sidecar_lifecycle.py`, `SRV/test/test_daten_http_server_native.py` |
| The host navigates only to the port the station reported; a taken port is never left silently | `test_host_session.py::test_the_host_navigates_only_to_the_reported_port`, `test_stable_port.py` |
| Every child process is started by `spawn_child` (no console window, defined handles, secrets on stdin); every process ends when its parent is gone | `test_spawn_child.py` (+ its AST fence), `test_host_supervisor.py::test_killing_the_host_leaves_no_process_and_frees_the_port` |
| The Daten sidecar has an owner: started, respawned and stopped by the robot tier, loopback only, behind the internal header | `test_sidecar_lifecycle.py` |
| The capture process and the engine each have exactly one OpenCV; the capture site's has Media Foundation | `test_capture_sites.py` |
| A camera is never open in two workers: previews stop before the probe and before the bridge | `test_capture_handover.py` |
| A V1 without a leader starts, activates to HOME and runs programs; only recording and „Leader an" are refused (owner R6) | `test_system_api_contract.py::test_hardware_ready_needs_no_leader`, `test_teleop_gates.py::test_a_kit_without_a_leader_activates_to_home_and_runs_a_program` |
| A dead or hung robot tier never leaves the arm energised behind a closed app without the question (owner R7) | `test_stop_flow.py::test_a_dead_tier_still_ends_with_torque_off_or_the_question` |
| The kit's state is the PC's, a user's data is the account's; the WebView profile never leaves the account (owner R8) | `test_kit_state.py`, `test_policy.py` |
| A stored arm check whose parameters lie outside the arm check's own bounds never reaches the node | `test_kit_admit.py` |""")
d.rep("""| The token is in no file | `test_hf_token_memory.py` |""",
"""| The token is in no file, and no hub call is silently anonymous | `test_hf_token_memory.py`, `test_hub_calls_carry_a_token.py`, the Daten smoke's private-dataset scenario |
| A dataset swap on Windows renames no directory | the Daten smoke with a foreign reader (C5-05), `test_platform_compat.py` |
| `contract_hash()` does not move for the rest pose (owner R9) | `test_scene_fixture.py::test_the_rest_pose_does_not_move_the_contract_hash` |
| A model whose robot is unknown is refused on the V1 | `test_cloud_inference_node.py::test_an_unknown_model_is_refused_on_the_v1`, `test_inference_dataset_robot.py` |
| Text programs run in the full sandbox or not at all | C6-03's self-test rows; `test_selftest.py` |
| An update is acted on only from signed bytes, under one of two embedded keys, and not after its expiry | `test_update_manifest.py` |
| Maintenance and both updates are refused on a lan session; a lan session needs pairing and its own client address (owner R12) | `test_front_lan_zone.py`, `test_pairing.py` |
| Signing off ⇔ the PSF-signed interpreter, signing on ⇔ the signed python-build-standalone one (owner R10) | `test_packaging_shape.py` |
| Every PE of the stage finds its DLLs inside the stage or in Windows | `test_stage_imports.py` |""")
d.rep("""| The cloud keeps serving 2.41.x clients | `test_legacy_client_contract.py`, `test_version_native_keys.py` |""",
"""| The cloud keeps serving 2.41.x clients — fenced from the commit that makes the two products diverge | `test_legacy_client_contract.py` (C4-00, recorded from `v2.41.3`), `test_legacy_version_keys.py`, `test_version_native_keys.py` |
| Every package the first installer needs is an ancestor of C7-01 | `scratch/fold-C/probes/p02_index_closure.py` over this spec (§4.2) |""")
d.rep("""`_sensor_alive_mono` as the heartbeat's input; a free executor worker; the nanosecond truncation of
`_trajectory_publisher`.
**Still unfenced after this spec:** the Windows budget of the tower guard (no number exists; C4-01
only records it); real camera capture on Windows (GitHub runners have no camera; `SCHOOL-PC` / rig);
the lan zone's plain HTTP (accepted by the owner).""",
"""`_sensor_alive_mono` as the heartbeat's input; a free executor worker; the nanosecond truncation of
`_trajectory_publisher`; and, found in revision 4, that `autocal/store.py::read` checks no parameter
of a stored arm check (C4-11's `admit_arm_check`).
**Still unfenced after this spec:** the Windows budget of the tower guard (no number exists; C4-01
only records it); real camera capture on Windows (GitHub runners have no camera; `SCHOOL-PC` / rig);
the lan zone's plain HTTP (accepted by the owner); what an account can do to the kit files of a
shared PC INSIDE the arm check's bounds (OQ-1, §12.3); a window a student program creates (a written
residual of the sandbox sign-off).""")

# ---------- §7 ----------
d.rep("""| Editing CI/CD config | C4-00 | **Approved**: owner Q-C1 = yes (stop building the WSL product) and Q-C13 = (b) (the cloud-only release mode), for exactly the edits C4-00 lists: the `push` trigger of `docker-publish.yml`; in `release.yml` one output line, one step, one appended `if:` line and one new job; the marker file |
| | C4-01b | **Not now** (Q-C8, conductor: spike-branch proof runs); asked again before C4-12 (`OWNER-CI-REASK`) |
| | C7-01, C7-02, C7-04, C7-06 | **Not approved yet**: gate `OWNER-CI-EDIT` on each, raised when the package is due |""",
"""| Editing CI/CD config | C4-00 | **Approved**: owner Q-C1 = yes (stop building the WSL product), Q-C13 = (b) (the cloud-only release mode) and **R15** (Dependabot across `main` and `release/2.41`), for exactly the edits C4-00 lists: the `push` trigger of `docker-publish.yml`; in `release.yml` one output line, one step, one appended `if:` line and one new job; the marker file; the Dependabot file's `target-branch` entries |
| | C4-01 | **Approved: owner R13** (it reverses Q-C8) for exactly this: the new workflow `.github/workflows/native-proof.yml` and ONE job in `ci.yml` that calls it — the Linux leg on every pull request, the Windows leg on pull requests that touch `native/**` or the server, with the timeouts and the expected cost C4-01 names. Later packages add jobs to that same file (C4-04, C4-05b, C5-08, C6-04) within the same approval; nothing else in `ci.yml` or any other workflow is covered |
| | C7-01, C7-02, C7-04, C7-06 | **Not approved yet**: gate `OWNER-CI-EDIT` on each, raised when the package is due (C7-06's Dependabot clean-up is inside R15) |""")
d.rep("""| `git push` | T-WIN runs | Pre-approved for `spike/*` branches only, by the build session; never by a coder or by me |
| Safety paths: the activation gate | C4-09 | In principle (P§2.4 "Boot", "Energise"), signed after the rig run. The `=0` rollback: **decided, owner Q-C6: not carried** |""",
"""| `git push` | T-WIN runs | Pre-approved for `spike/*` branches only, by the build session; never by a coder or by me. A pull request's own run needs the branch pushed: that is the build pipeline's owner-gated CI round, as for every feature |
| Safety paths: the activation gate | C4-09 | In principle (P§2.4 "Boot", "Energise"), signed after the rig run. The `=0` rollback: **decided, owner Q-C6: not carried** |
| Safety paths: the activation sequence of a V1 WITHOUT a leader | C4-09, C5-02 | **Decided, owner R6 (2026-11-28)**: activation glides to HOME and stays there with teleop off; programs, jog, hand-guide and Cloud-Inferenz work; recording and „Leader an" are refused with a German sentence; `hardware_ready` needs no leader. Signed with the rig run of `OWNER-SIGNOFF-TELEOP-GATES` |
| Safety paths: torque-off by the STATION when the robot tier is dead or hung | C4-09, C5-04 | **Decided, owner R7 (2026-11-28)**: a short-lived arm-link client reads the fall direction, the page shows today's tower question, then torque off. Nothing else may make the station touch the torque; in particular not an arm it merely finds torqued at app start |
| Safety paths: what the board does on its own (the BOOT key stops and holds; torque off after 5 minutes without a heartbeat; the latch after a restart with a held arm) | spec B's (R4, R5); C4-09 and C6-01 only show the state and clear a latch inside a student's activation | no decision of this spec; the user guide says that a V1 left alone goes limp after five minutes and may fall back toward the tower (the owner accepted it with R5) |""")
d.rep("""| Safety paths: the fixture contract (the rest pose) and every constant the guards read | C5-04 | The rest pose joining the contract: yes (P§2.4 "Orderly end"). Its VALUE and the resulting `contract_hash()` change: owner signs (`OWNER-SIGNOFF-REST-POSE`) |""",
"""| Safety paths: the fixture contract (the rest pose) and every constant the guards read | C5-04 | The rest pose joining the contract: yes (P§2.4 "Orderly end"). **Decided, owner R9: it stands in the contract block but OUTSIDE `CONTRACT_NAMES`, so `contract_hash()`, every stored arm check and the printed kit sheets stay valid.** Its VALUE: owner signs (`OWNER-SIGNOFF-REST-POSE`). No constant a guard reads is touched |
| Safety-adjacent: which stored arm check the node is given | C4-11 (`admit_arm_check`), C4-08a (the kit root) | Owner R8 put the arm check per PC. The native code only ever WITHHOLDS a stored calibration (one outside the arm check's own bounds); it edits nothing under `workflow/`. What a shared, user-writable kit file can still do inside those bounds is **open: OQ-1** (§12.3) |""")
d.rep("""| Production secrets | C7-02 (the update manifest's Ed25519 key) | **Decided, owner Q-C4**: he creates and holds the key offline and signs by hand; no CI secret; no agent creates, receives or holds a private key. `OWNER-UPDATE-KEY` is his action. The firmware keys are spec B's (Q-B3, same custody, `native/KEYS.md`) |""",
"""| Production secrets | C7-02 (the update manifest's Ed25519 keys) | **Decided, owner Q-C4 and R11**: he creates and holds TWO pairs offline (a main and a backup key, on different media) and signs by hand; both public keys are embedded; no CI secret; no agent creates, receives or holds a private key. `OWNER-UPDATE-KEY` is his action. The firmware keys are spec B's (Q-B3, same custody, `native/KEYS.md`) |
| Unsigned pilot builds | C7-01 | **Decided, owner R10**: unsigned first, on PCs whose Smart App Control and AppLocker state was checked and recorded before the install; the pilot's interpreter is python.org's PSF-signed 3.13 embeddable, the python-build-standalone one comes with the first signed release. If a CPython security advisory is rated exploitable in the pilot before signing exists, the owner is asked (C4-01) — no agent switches the base |""")
d.rep("""| Writing the policy key and a firewall rule | C7-03 (the per-machine installer, run by IT) | Yes in substance (P§2.3) |""",
"""| Writing the policy key and a firewall rule | C7-03 (the per-machine installer, run by IT) | Yes in substance (P§2.3); **owner R12** fixes the rule's scope (program, port, Domain and Private profiles, local subnet; removed at uninstall), the pairing secret, and that maintenance, the app update and the firmware update are done at the PC only |
| A merge to `main` that deploys the cloud API | C4-00 (the drift guard), C5-07, C7-02 | **Owner action** each time (`OWNER-MERGE-CLOUD`, `docs/deploy/MERGE-CHECKLIST.md`); all three are additive, no migration |""")
d.rep("""| A merge to `main` that deploys the cloud API (W2 fires on the path) | C5-07, C7-02 | **Owner action** (`docs/deploy/MERGE-CHECKLIST.md`); both changes are additive, no migration |
""", "")
d.rep("""Blockers that still need the owner before their package: `OWNER-CI-EDIT` (C4-01b, C7-01, C7-02, C7-04,
C7-06), the `OWNER-SIGNOFF-*` set (C4-09's now includes the new cloud-run end rule), `O5-geometry`,
`OWNER-FW-CI` (spec B's, before any firmware can be embedded) and `OWNER-GO-REMOVAL`. No owner
question is open. None of the blockers stops C4-0R, or C4-00 … C4-08b once spec A's WP-A8 and the
branch cut exist.""",
"""Blockers that still need the owner before their package: `OWNER-CI-EDIT` (C7-01, C7-02, C7-04,
C7-06), `OWNER-MERGE-CLOUD` (C4-00, C5-07, C7-02), the `OWNER-SIGNOFF-*` set (C4-09's includes the
cloud-run end rule and the leaderless activation), `OWNER-UPDATE-KEY`, `OWNER-INNO-LICENCE`,
`O5-geometry`, `OWNER-FW-CI` (spec B's, before any firmware can be embedded) and `OWNER-GO-REMOVAL`.
**One owner question is open: OQ-1** (§12.3; it blocks no package — the safe default is built).
None of the blockers stops C4-0R, or C4-00 … C4-08b once spec A's WP-A8 and the branch cut exist
(C4-00 needs the owner's merge for its one cloud edit).""")

# ---------- §8 ----------
d.rep("""| The cloud suite on CI's pins (here 7 failures on Python 3.13 without FastAPI) | C5-07, C7-02 → CI |""",
"""| The cloud suite on CI's pins (here 7 failures on Python 3.13 without FastAPI) | C4-00, C5-07, C7-02 → CI |
| The Windows facts the review fold rests on and nobody ran: the socket bind matrix (exclusive, wildcard, another account), AppContainer's file and pipe access in a per-user install, loopback inside a container, what the job memory limit does to a JVM, Smart App Control and AppLocker against an unsigned stage, a directory rename under a real-time scanner, `os.kill(pid, 0)`, the timer resolution of a windowless process, session end and sleep | C4-06, C4-07, C5-05, C6-02, C6-03, C7-01, C4-12 → spec B's spikes as extended in §3.1, `PROOF-RUN`, `SCHOOL-PC` |
| The amd64 server image of 2.41.x (its rosbridge version is CONFIRMED only on 2.38.0 of the same base pin) | C4-04, C4-06 → C4-04's first step |
| LeRobot 0.5.1's own hub call sites; `huggingface_hub`'s behaviour with the guard variable | C5-06 → the Daten smoke's private-dataset scenario |
| The VC++ runtime on a PC without it; the capture site on an N edition | C7-01, C4-10 → `SCHOOL-PC` |
| The pairing flow and the client-address rule on a real school network (NAT, client isolation, a second VLAN) | C7-03 → `SCHOOL-LAN`, `IPAD` |""")

# ---------- §9 ----------
d.rep("""| 5 | `wrist_camera = false` (settings) returns to one camera; `EDUBOTICS_ARM_TRIM=0` and `EDUBOTICS_HOME_FLOOR_TOL_M=0` keep working (they are in `robot_env.FORWARDED`). The cloud reserve's two keys are additive: revert + W2 |""",
"""| 5 | `wrist_camera = false` (the kit state; `POST /wrist-camera` at the PC) returns to one camera; `EDUBOTICS_ARM_TRIM=0` and `EDUBOTICS_HOME_FLOOR_TOL_M=0` keep working (they are in `robot_env.FORWARDED`). The cloud's two reserve keys, the two `training_params` keys and the two model-meta keys are additive: revert + W2 (rows written meanwhile keep their extra keys, which nothing else reads). The generation layout of Windows datasets is not rolled back by a revert: a dataset stored as `<name>.gen-<n>` stays readable only by a build that knows the pointer — which is why C5-05 lands before any pilot data exists |""")
d.rep("""| 7 | Per-user install: run the previous installer. An advertised version: start `publish-native-version` with the previous version. `LanMode = 0` closes the lan zone. `UpdateMode = managed` stops self-updates. A firmware is never rolled back by the app (owner Q25): spec B's roll-forward rule. A lost or exposed update key: a new key pair and a new app build carrying the new public key, installed by hand once (`native/KEYS.md`) — an installed app cannot be told to trust another key |""",
"""| 7 | Per-user install: the previous version is still on disk (`app-<previous>\\`): the launcher goes back to it by itself when a new version's self-test fails, and by hand through the pointer file or the previous installer. An advertised version: start `publish-native-version` with the previous version's signed manifest. `LanMode = 0` closes the lan zone; „Neuen iPad-Code erzeugen" throws every iPad out. `UpdateMode = managed` stops self-updates. A firmware is never rolled back by the app (owner Q25): spec B's roll-forward rule. **A lost or exposed MAIN update key** (owner R11): the next release is signed with the backup key and carries a new pair — no PC is touched by hand; only when BOTH keys are lost is a new build installed by hand once (`native/KEYS.md`) |""")
d.save()
