# SPEC C — Appendix 3: every CLAUDE.md invariant the native app keeps, changes or retires, and the CLAUDE.md rewrite plan

Belongs to `SPEC-C-native-app.md`. **K** = kept as written. **C** = kept in substance, mechanism or
wording changes (the new fence is named). **R** = retired on `main` by the package named, with the
owner decision that retires it; an R row never means "stop caring on `release/2.41`", where the WSL
product keeps every rule until that branch ends (PLAN §2.3, §2.5 "Branches"). A row with **⚠** touches
an ask-first path of CLAUDE.md and is listed again in §7 of the main file.

Owner decisions are cited as P§x (PLAN.md section), Qn (VERIFICATION.md §7 answer), Q-Cn or Rn
(`SPEC-DECISIONS.md`).

**Revision 4 (2026-11-28, review fold; main file §14).** Changed rows: the boot gate and the new
owner-decided stops (R4–R7), the pin sites and locks, CI (R13, R15), the kit and user state (R8), the
token's hub fence, the lan zone (R12), the capture bridge, the Daten sidecar, the rosbridge call rule
(R14), managed training's two additive keys; four more unfenced invariants in C4; the rewrite plan's
ask-first additions in C5. **Owner decisions of 2026-11-29:** R17 (one calibration folder per Windows
account in the kit root; the newest admitted arm check of any account) and R18 (every board latch ends
a cloud run, owner-confirmed).

**Revision 6 (2026-12-02, motion design; owner „Yes" to the staged plan of
`docs/plans/2026-12-02-smooth-motion/RESEARCH.md` revision 2, `SPEC-DECISIONS.md` MD1–MD14).** Changed rows: Rule §2's
Cloud-Inferenz sentence (the board interpolates between consecutive rows and adds nothing else), the owner-decided
„a far goal is executed as is" (kept while spec B's tracker is off; overturned only if it is switched on after X1),
and the C5 rewrite plan's Rule §2 row. New unfenced invariant C4 13 (the servo dynamics the tower guard does not
model, measured by X7).

## C1. The six non-negotiable rules

| Invariant (CLAUDE.md) | | What happens | Package | Fence afterwards |
|---|---|---|---|---|
| §1 German UI / English code; the `[TECHNIK]` exception | K | every new sentence is German with literal umlauts, in ONE module per package (`edubotics_station/texts_de.py`, `edubotics_robot/texts_de.py`, `edubotics_host/texts_de.py`) | all | `german_detail_lint.py::SCAN_SCOPES` gains the station's `message=` scope (C4-08a); `native/tests/test_texts_de.py` applies the lint's `TRANSLITERATIONS` and `GERMAN_WORDS` to every constant of the three modules (the `test_credit_texts_de.py` pattern) |
| §2 Xacro Dynamixel limits, ros2_control YAML, `entrypoint_omx.sh` torque-disable and phases, the torque-free OMX leader | R | gone with the OMX | C7-07 | owner: P§1, P§2.3 "OMX retired" |
| §2 Recording-side guards: source stop, gap re-record, `MAX_REDOS_PER_EPISODE`, error-stop finalize, disk floors | K | unchanged code on the runtime | C4-05, C5-01 | existing server tests + `record_fsm_smoke.py` on Windows (C5-08) |
| §2 "Boot motion is GATED", four agreeing layers | C ⚠ | ONE layer: `arm_bridge/activation.py`. Torque comes up at „Umgebung starten" (firmware keeps holding), nothing moves before `/edubotics/activate`. The boot energise keeps the driver's retry rule in spec B's codes (three attempts 1.0 s apart for a retryable code, a physical one shown at once, energise again when the board's probe heals; F-18). **On a kit without a leader (owner R6) the sequence is `home` only**: it ends `active` with teleop off | C4-09, C5-02 | `native/tests/test_activation_bridge.py::test_nothing_is_sent_before_activate`, `::test_a_refused_boot_energise_retries_three_times_and_is_shown`; `test_teleop_gates.py::test_a_kit_without_a_leader_activates_to_home_and_runs_a_program`; owner: P§2.4 "Energise", "Boot", R6 |
| §2 the one-variable rollback `EDUBOTICS_REQUIRE_ACTIVATION=0` (the arm homes at container start) | **R** | RETIRED in the native app — **owner decision Q-C6, 2026-11-25 (`SPEC-DECISIONS.md`): "Not carried. Nothing moves until a student activates the robot."** No setting, no environment variable and no policy key moves the arm unattended; the name is in `robot_env.RETIRED`, so a value in the environment is ignored and logged once. It stays what it is on `release/2.41` | C4-08a (`RETIRED`), C4-09 | `native/tests/test_robot_env.py::test_the_activation_rollback_is_retired_and_ignored`; `test_activation_bridge.py::test_no_setting_starts_a_motion_at_start` (every key of `settings.json`, of `kit.json` and of the policy varied, and every `EDUBOTICS_*` name: the link sees no `traj`; C4-09 acceptance 1) |
| §2 The teleop force/collision e-stop (OMX detector, thresholds, gating, two-step recovery) | R + new ⚠ | OMX detector retires (C7-07). The V1 gets board-side detection (spec B) and the engine keeps the two-step recovery (C5-03) | C5-03, C7-07 | owner: P§2.4 "Collision stop" — in principle, conditional on the collision bench and on O10 (scope). Not blanket |
| §2 The second execution path and its four conditions | C ⚠ | conditions 1–3 unchanged code; condition 4 becomes "a different PRINCIPAL" (AppContainer + Low IL, Job Object) instead of a different uid; stop = `TerminateJobObject` | C6-02 … C6-04 | `code_e2e_smoke.py` on Windows as a standard user; owner sign-off after S1–S5 (P§2.4 "Student-code sandbox", O11 if they fail) |
| §2 Cloud-Inferenz drives the arm on the same rail and adds nothing (one end rule joins, owner-confirmed: 2026-11-25 for `setpoint_lost`, and 2026-11-29, R18, for EVERY latch the board sets during a run — `setpoint_lost`, `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key`, `idle_torque_off`; main file §7) | C | **Revision 6 (owner MD1, 2026-12-02), the V1's text:** „Cloud-Inferenz drives the arm on the same rail; the board interpolates between consecutive rows and adds nothing else." The cloud tick still publishes on `/leader/joint_trajectory` — on `v1_studio` `[row_e @ 0, row_{e+1} @ 1/fps]` through `Schedule.next_row()` (C5-07), on any other profile today's one point; the arm bridge turns a 2-point message into ONE setpoint with the slope to the next row and a 1-point message into a rest frame; the board interpolates `q + v_ff·min(age, span)` (spec B). Nothing is buffered beyond one row (P§2.5 "Inference", amended); the blend, hold, stall, blind cap and end rules are unchanged | C4-09, C5-07 | `test_cloud_inference_node.py` (`::test_the_v1_tick_sends_the_next_row`, `::test_the_omx_tick_is_unchanged`) + `native/tests/test_arm_bridge_rail.py::test_one_point_is_one_setpoint`, `::test_two_points_are_one_setpoint_with_its_slope`; spec B's `RowInterpolation` |
| §2 "A live leader refuses / ends a cloud run", HIGH-6, the manual leader block | C ⚠ | one predicate, re-keyed on "teleop is on" (P§2.4 "Teleop on blocks …", Q31) | C5-02 | `native/tests/test_teleop_gates.py` (every one of the five node call sites and the trip gate) |
| §2 The Roboter-Studio tower guard | K | unchanged | C4-05 | `test/test_tower_guard.py` |
| §2 The V1 driver's tower check; a refused glide leaves the arm torqued | C | same functions, called by the arm bridge before anything is sent | C4-09 | Appendix 2 T13 |
| §2 new, owner-decided (P§2.4): link-loss stop-and-hold; resume only by a student action + sync glide; a far goal is executed as is; tracking / wrong-way watchdog; orderly end glides to a rest pose | new ⚠ | firmware half: spec B. Engine half: C5-02, C5-04. **Revision 6 (owner MD5–MD7, 2026-12-02):** „a far goal is executed as is" (Q10) holds while spec B's tracker (`BP_TRACKER`) is off; it is overturned for TELEOP and SETPOINT only if the tracker is switched on after hardware gate X1 and the owner's sign-off (then through its per-joint limits); `Acceleration` 254 in TELEOP/SETPOINT likewise waits for X1, X8 and the sign-off. Deliberate stops (BOOT key, heartbeat watchdog, MODE HOLD) stay HOLD_COMMANDED; the tracker's brake serves only a stale stream. The engine changes for none of them | C5-02, C5-04 | each conditional on its bench (P§2.4 header); spec B appendix proofs §2.1 (X1–X12) |
| §2 new, owner-decided on 2026-11-28: the HAT's BOOT key stops and holds (R4); torque off after 5 minutes without a heartbeat (R5); a board that restarts holding a torqued arm latches (`RESTART_HOLD`) | new ⚠ | all three are the BOARD's (spec B). The engine only shows them and never clears a latch outside a student's activation; after the 5-minute torque-off it does not energise by itself. Spec B's general rule (final): EVERY latch set in TELEOP or SETPOINT ends that mode — so teleop reads `LOST` with that code, and a Cloud-Inferenz run is ENDED once with that code's sentence (the same one-shot as for `setpoint_lost`; owner R18) | C4-09, C5-02, C6-01 | `test_arm_bridge_events.py` (every displayed code reaches a surface); `test_activation_bridge.py` (the latch keys, `stop_key_held`) |
| §2 new, owner R7: the robot tier is dead or hung at „Stoppen" or at app close | new ⚠ | the station opens a short-lived arm-link client of its own, reads the fall direction, shows today's tower question, then `torque_off`. It sends no motion. With the station gone too, the board's 5-minute rule is the floor | C4-09 (`arm_fallback.py`), C4-08a, C5-04, C4-12 | `test_stop_flow.py::test_a_dead_tier_still_ends_with_torque_off_or_the_question`, `test_arm_fallback.py` |
| §2 the fixture contract's hash (`contract_hash()`), which every stored arm check and every kit sheet carries | K | unchanged: the rest pose stands in the contract block but outside `CONTRACT_NAMES` (owner R9), so the hash does not move | C5-04 | `test_scene_fixture.py`: the block's sha256 changes, `contract_hash()` equals today's pinned value |
| §3 physical-ai-server COPY-wholesale; open-manipulator overlay chain; code-runner image; `image-source-parity`; the Orange Pi bases | R | on `main` by C7-06. Their rule "the shipped thing is the repo" continues as **the installed app is the repo**: the build stages named source trees and `app_source_parity.py` diffs the staged app against HEAD | C7-01, C7-06 | `native/packaging/app_source_parity.py`, run by the native build workflow; owner: P§1 "The OMX and the WSL/Docker/ROS stack are retired at the end" |
| §3 edubotics-trainer image, the lock and handler hashes | K | cloud side, untouched | — | unchanged |
| §4 Service-role key, ownership asserts, default-deny, the ledger, worker tokens | K | no migration in this spec; two additive API changes (C5-07, C7-02) touch no table | C5-07, C7-02 | the cloud suite; `test_platform_token_scope.py` gains the new anonymous `info.json` read |
| §5 LeRobot pin sites | C | a SIXTH robot-side site joins: `native/packaging/requirements-engine.in` (`lerobot==0.5.1`, no extras). The three server Dockerfiles leave `main` at C7-06 | C4-01, C7-06 | `tests/test_lerobot_pin_lockstep.py` reads the new site |
| §6 "install only hash-locked files" (E1) | C | four native locks join the same tool (`python_locks.sh`): engine, capture (the FULL `opencv-python`, pinned to the WSL GUI's version — the engine keeps the headless wheel, and no process imports both), host (one sdist exception, `proxy-tools`, as in W5) and test. The detector is `pupil-apriltags==1.0.4.post11` (1.0.4 has no cp313 Windows wheel). The interpreter is pinned by URL and sha256 in `python.pin`, in two stages (owner R10) | C4-01, C4-12 | `ci.yml::python-locks`; `test_python_hash_locks.py`; `native/tests/test_stack_lock.py` |
| §5 `numpy==1.26.4` cap, `scipy<1.18` in server images | R on `main` | the cap exists only for ROS `cv_bridge`; the engine runs numpy 2.x (P§2.5 "Runtime") | C4-01 | the server suite on the native lock (C4-01); decode parity vs cv_bridge (C4-05) |
| §5 No torchcodec; PyAV is the decoder | K | LeRobot's marker already excludes torchcodec on Windows; the lock test asserts its absence | C4-01 | `native/tests/test_stack_lock.py` |
| §6 W1, W2, W3, W6, the approval gate, the pinned CLIs, the hash locks | K | untouched, except one additive W6-like workflow for the native channel (C7-02) | C7-02 | `tests/test_deploy_approval_gate.py` gains the new production job |
| §6 `ci.yml`'s validator jobs | C | one job joins (owner R13, pre-approved): it calls `.github/workflows/native-proof.yml` — the server suite on the native lock and `native/tests` on Linux for every pull request, the Windows leg by path. It writes nothing to production and names no environment | C4-01 | `tests/test_native_proof_workflow.py` |
| §6 Dependabot (the compensating control of a private repository) | C | owner R15, pre-approved: the WSL ecosystems open their pull requests against `release/2.41`, the frozen directories leave `main`'s list, `native/packaging` joins, deleted directories go at C7-06; the `ignore` lists are unchanged | C4-00, C4-01, C7-06 | `tests/test_ci_supply_chain_pins.py` |
| Server packaging: the `GUI_VERSION` drift WARNING at API boot | C | re-keyed (R15): `main`'s `VERSION` is `3.0.N` while the fleet's `GUI_VERSION` stays 2.41.x, which is not drift | C4-00 | a boot test with both pairs |
| §6 (new, owner Q-C13 = b) "a tag on `main` releases the cloud only" from C4-00 until C7-01 | new | the committed marker `.github/release-mode` (`cloud-only`) decides; `release.yml` then runs W1, W2a, W2b, W2, W3 and skips W4, W5, W5b; `VERSION` on `main` is `3.0.N`; no GitHub Release exists for such a tag, so W6 cannot advertise it; CLAUDE.md Rule §3's coupling holds (a handler or lock edit ships with such a tag) | C4-00, C7-01 | `test_deploy_approval_gate.py` (cloud-only arrivals, four mutations, `test_a_cloud_only_release_cannot_run_w4_w5_w5b`, the executed `ReleaseProductIsDecidedByTheMarker`), `test_main_cloud_only_release.py` |
| §6 W4 (`docker-publish.yml`), W5 (`release-installer.yml`), the Pi tarball job, `version-preflight`'s four sites | R on `main` | replaced by the native build workflow and a native preflight | C7-01, C7-06 | `tests/test_native_release_shape.py` |

## C2. Critical architectural choices

| Invariant | | What happens | Package |
|---|---|---|---|
| No Docker Desktop; WSL distro; usbipd; pinned Docker; `start-dockerd.sh`; keepalive; elevated repairs; finalize; rootfs gate; `.reboot_required`; the virtualization verdict | R | on `main` at C7-06 (owner: P§1; Phase 0's fix lives on `release/2.41`, spec A) | C7-06 |
| "The GUI is the sole owner of the container lifecycle"; every early return below the teardown | C | "the station is the sole owner of the robot tier": nothing but `POST /environment/start` starts it; the station stops a robot tier it finds running at its own start | C4-08a (`native/tests/test_station_lifecycle.py`) |
| Compose boot order, health gates, `mem_limit`, published ports | R | process start order is the station's: arm link → robot tier (its `ready` carries the ingest port) → the capture bridge, which is told that port; the capture PROCESS itself lives for the whole app session (scan, preview, probe). Stop order: the recorder's sources outlive the robot tier (VA-07). No listener of the app is bound to anything but `127.0.0.1` unless the lan policy is set, and every listener is exclusive | C4-08a, C4-10, C4-06 |
| WebView2 child process, `_v=`, `?cloud=1`, `?fresh=<nonce>`, `has_live_window`, the exit callback and session generation | C | the host IS the window process; it navigates — only to `http://127.0.0.1:<the port the station reported>` — with `_v=<version>` and ONE `fresh=<nonce>` per app start; when the window ends the engine ends with it (EOF on the control channel, a kill-on-close Job one level down, `station.lock` for a survivor), which clears the in-memory token and ends a cloud run through the node's own `finally` | C4-12 |
| The GUI-managed `.env`, `MANAGED_KEYS`, registries, `versions.env`, IMAGE/COMPOSE coupling | R | replaced by the kit state under `%ProgramData%\EduBoticsStation\kit\` in the per-machine install (owner R8: `kit.json` with camera roles, scene-camera profile, wrist-camera flag and `station_id`, one per PC; and — owner R17 — the arm check in ONE calibration folder per Windows account, `calib\<sid>\`, writable only by its creator, the kit using the newest admitted arm check of any account), the user state (`settings.json`, datasets, login, WebView profile — per account under `%LOCALAPPDATA%\EduBoticsStation`) and the policy key (Appendix 4 B6). The native app never reads or writes `%LOCALAPPDATA%\EduBotics\` (the WSL product's `.env`, and since 2.41.3 each account's WSL disk). Every candidate arm check is re-gated before the node sees it and its author is named (`admit_arm_check`; OQ-1 answered by R17) | C4-08a, C4-11, C7-01, C7-06 |
| (new) What the WSL product holds on a PC — datasets, calibration, settings inside the distro and its volumes | **not carried** | **owner decision Q-C3, 2026-11-25: no copy, upload first.** The native app imports nothing, starts no `wsl.exe`, and only tells a school that still has the old product to upload its datasets before removing it; the arm check runs once more in the native app | C7-05 |
| The Hugging Face token belongs to the account; encrypted relay; `enc1:` envelopes; one slot; busy-queued clear | K | wire and node logic unchanged | C5-06 |
| "…writes it atomically to the tmpfs file `$HF_TOKEN_PATH` … no consumer passes a token"; compose must never set `HF_TOKEN`, `HF_HUB_DISABLE_IMPLICIT_TOKEN` | C | the slot is process memory, and so the rule turns round: EVERY hub call passes its token explicitly. The fence covers every entry point, not only `HfApi(` (F-20): `snapshot_download`, `hf_hub_download`, `upload_large_folder`, `upload_folder`, `create_repo`, `whoami`, `token=True`; the token reaches a child by push, never by a file; `HF_HUB_DISABLE_IMPLICIT_TOKEN=1` and a private `HF_HOME` come from the STATION's environment and are asserted in every process (owner: P§2.5 "HF token: in memory only") | C5-06 (`test_hf_token_memory.py`, the AST fence; the smoke that syncs a PRIVATE dataset against a hub refusing anonymous requests) |
| Per-machine `ROS_DOMAIN_ID` | R | no DDS | C7-06 |
| The Orange Pi agent, robot login, firewall, self-repair | R on `main`, alive on `release/2.41` | the Pi is frozen (P§2.3). Its robot login is PORTED (not shared) into the station for the lan zone, **with two rules the Pi does not have (owner R12)**: an iPad gets a robot session only after it was PAIRED by the QR code shown in the PC's own window, and factory reset, app update and firmware update are answered `local_only` on a lan session whatever the role (this replaces Q-C7's "teacher or admin"). The firewall rule is scoped to the program, the port, the Domain and Private profiles and the local subnet, and the uninstaller removes it | C7-03, C7-06 |
| `NOTHING MOVES AT CONTAINER START` | C | see C1 | C4-09 |
| `/leader/joint_trajectory` is the command rail; anything publishing there drives the follower | K | in-process bus topic; the arm bridge is its only subscriber; a rosbridge client cannot publish (Appendix 1 A5 row 10) — the VB-03 class closes by construction | C4-06, C4-09 |
| rosbridge as the page's wire (not a CLAUDE.md rule; found by the reviews): the amd64 image's rosbridge 2.4.2 cuts every service call at 5.0 s | C, INTENTIONAL | the native subset has NO time limit (owner R14): calls are awaited without a bounded pool, React's own 10 s timer decides, and calls of 5–10 s that fail today succeed. Listed in Appendix 1 A7 with its user-visible change | C4-06 |
| React dual build; teacher-web CSP; Blockly media | K | plus a third build mode `cloud` (C7-04) | C7-04 |
| Native camera capture bridge, `>BIQ` wire, crop to aspect, `_halt` events | C | same code in the capture process, which has its own site directory with the FULL `opencv-python` (the headless wheel has no Media Foundation backend); TCP stays, bound exclusively to loopback on an ephemeral port, with a preamble secret; the tower-camera probe is release 2.41.2's and its reason reaches the page unchanged | C4-10 |
| The scene-camera profile; the tower camera's fixed mode | K | Appendix 2 | C4-10, C4-11 |
| `usb_cam`; identical-serial defenses 1 and 2 (Linux) | R | Windows PnP filter (defense 3) stays | C7-06 |
| `EDUBOTICS_*` reach a container only through a compose list; `env-forwarding-guard`; `compose-env-parity` | C | the station passes ONE table `edubotics_station/robot_env.py::FORWARDED` to the robot tier; a test fails for any `EDUBOTICS_*` name the server package reads that is in neither `FORWARDED` nor `RETIRED` | C4-08a |
| Robot type is setup-time and hardset; the registry exists three times | C | one robot type; the server registry is the only one after C7-07; the station derives its row from it by import | C5-01, C7-07 |
| The profile-aware setup wizard on both platforms; family conflict | C | the React System page only; one family | C4-08a |
| `v1_studio` — every geometry, IK, HOME, claw and reach rule | K | unchanged | — |
| `v1_studio` — "follower-only, Roboter Studio only", `inferable` false, `has_leader` false, `collision_enabled=False` | C ⚠ | P§1, P§2.4, P§2.5: recordable, trainable, inferable, leader, board collision stop. **A kit without a leader stays a full Roboter-Studio and Cloud-Inferenz kit (owner R6)**: `hardware_ready` needs no leader, `has_leader` at the bridge follows the arm link live, recording and „Leader an" are refused in German | C5-01, C5-02, C5-03 |
| `v1_studio` — the driver (`feetech_arm_node.py`): probe, edge refusal, post-energise abort, tick clamp, register 40, read-fail latch | → spec B | firmware; the German sentence of every board and arm-link code is spec B's (`edubotics_boardproto.texts_de`, byte-equal to today's driver strings where the meaning is unchanged) and reaches the page through `Result.sentence_de` unchanged; the engine's own decisions (floor, tower, activation) keep the driver's and the activation agent's sentences | C4-09 (use), spec B (guards, texts) |
| `.s6-keep`, the s6-agent strip | R | gone with the containers | C7-06 |
| Daten 2.0: sidecar, link tokens, download worker, leases, one guarded commit, the lossless engine | K | behind a portability layer; POSIX behaviour byte-identical. The sidecar is started, respawned and stopped by the ROBOT TIER (the launch file did it), bound to `127.0.0.1` on an ephemeral port behind the station's proxy, and checks an internal header before any link token (C4-05c; without `--native` it is byte for byte today's). On Windows a dataset is a generation directory behind a pointer file, so a swap never renames a directory a reader holds open | C4-05c, C5-05 |
| Single uvicorn worker; boot schema fingerprint; `/health`; `/version` | K | `/version` gains two additive keys, `native_manifest` and `native_manifest_sig` (C7-02): the manifest is signed as a whole by the owner (two embedded Ed25519 keys, `issued_at`, `expires_at`, `min_version`; owner R11), and the client verifies before it reads a field | C7-02 |
| HF identity anchor; deletion requests; Art. 15 export | K | untouched | — |

## C3. Roboter Studio, recording, inference, React, cloud

| Invariant | | What happens | Package |
|---|---|---|---|
| Everything under "Roboter Studio (layer 9)": the arbiter and lock order, the motion-lock policy, IK, floors, destinations, grasp rules, calibration, perception, replay, simulator, zones, the interpreter, editor invariants | K | the code runs unchanged; its tests are the fence | C6-01 |
| "Two sockets in `code_runner_ipc`, and the split is the security model"; the sandbox compose keys | C ⚠ | two named pipes with explicit security descriptors; the keys become AppContainer + Job limits (Appendix 1 does not cover this; see C6-02, C6-03) | C6-02, C6-03 |
| "The Pi starts three robot-tier containers" | R | `release/2.41` only | C7-06 |
| Recording FSM, slot sampler, one recorder lock, D14/D7/D4, dataset names, disk floors, `/edubotics/signal_status`, D58 | K | unchanged; the leader source changes (P§2.5 "Recorded action") | C5-01 |
| "An environment stop finalizes a running recording; the signal chain and its budget" | C | the chain is: station → control message → `Context.shutdown()` → `spin()` ends (it returns, or raises what `ros_shutdown.ended_by_shutdown` accepts — `main` since `c34c142e`) → the same `finally`. Budgets, four named constants held in order by `test_stop_budget.py` (C4-08a): node 30 s < `ROBOT_TIER_STOP_BUDGET_S` 40 s < `STATION_STOP_BUDGET_S` 120 s < `STATION_PARENT_GONE_BUDGET_S` 130 s. A Windows session end has no such time: no glide, what fits is finalized, the board holds | C4-05, C4-08a, C5-08, C4-12 |
| Local GPU inference: `InferenceManager`, START_INFERENCE, the processor allowlist `validate_processor_steps`, S17 on the robot | R | owner: P§2.5 "Removed". The shared parts stay (the `'inference'` timer name, `operation_mode`, `on_inference`, `_preflight_contract`, `PHASE_INFERENCE_LOADING`) | C4-02 |
| rosbag recording; the seven dead services; the seven unserved `.srv`; `/dataset/edit`; MyModels' robot download; the OMX joystick; the phone camera | R | owner: P§2.5 "Removed", Q20. `TaskInfo.record_rosbag2` stays | C4-02 |
| Cloud-Inferenz: contract across five places, HTTPS only, schedule, ceilings, reserve/arm/connect | K | plus the cross-robot refusal (P§2.4 "Models from another robot") | C5-07 |
| "A student window that ends on its own clears the robot's token / stops a cloud run" (`docker exec` scripts) | C | there is no window without the engine; closing the app ends both | C4-12 |
| Managed ACT training | K | untouched, except two additive keys `/trainings/start` writes into `training_params` (`dataset_robot_type`, `dataset_joint_names`) and the same two in the `edubotics_model_meta.json` the API itself publishes (C5-07); no migration, no handler or lock edit, so no trainer-image coupling | C5-07 |
| React: Sucher, icons, storage partition, sign-out order, login gate, Daten tab, Aufnahme page | K | only Appendix 4 B5's named changes | the packages Appendix 4 B5 names |
| "Pi mode … fail-closed on the page's own host" | K | the lan zone relies on exactly this; the local zone is a loopback page with marker `pi: false` | C4-08b, C7-03 |
| Windows GUI + installer section (diagnostics leaf, usbipd, PS 5.1 traps, finalize marker, Schritt colours) | R | replaced by host + packaging; the behaviours research/03 §3.3 lists are each mapped in C4-08a, C4-12, C7-01, C7-02 | C7-06 |
| Cloud stack: rate limits, CORS allowlist, `/me/hf-token`, migrations | K | the native page's origin `http://127.0.0.1:<P>` is an unlisted origin and is served by `_ANY_ORIGIN_BEARER_ROUTES` exactly like a Pi's LAN origin (PLAUSIBLE: same mechanism; proven in C4-12's end-to-end login step). What the 2.41.x fleet needs from the cloud is fenced from C4-00 on (`test_legacy_client_contract.py`, recorded from tag `v2.41.3`) | C4-00, C4-12 |

## C4. Invariants this spec relies on that NOTHING fences today

1. **`/task/status` is not latched.** Only a code reading shows it. Fenced from C4-06 by the transcript
   case `task_status_is_not_replayed`.
2. **The node file's path and method names.** 41 tests depend on them; nothing says so in one place.
   Fenced from C4-04 by `native/tests/test_node_file_is_where_tests_expect.py` (path exists; the AST
   loaders' method list resolves).
3. **`feetech_arm_node.py` is importable as a library** (module-level decisions and German builders).
   `tests/ros_stubs.py` proves it for five test modules today; fenced from C4-09 by importing it under
   the real shim.
4. **Monotonic time is comparable across processes on one PC** (the arm link stamps both arm sources
   in its process, the engine uses those stamps as its own time). Spec B states it now (SPEC-B §8.4):
   CONFIRMED on macOS by spec B's probe, proven on Windows by spike S11's bracket test (gate
   `B-S11-XPROC`); fenced on every CI leg by C5-01's two-process test.
5. **The default callback group's mutual exclusion is load-bearing for the collision FSM and the
   samplers** (R2, R3). Fenced by Appendix 1's scenarios, and by AST tests that the node creates those
   timers with no `callback_group=`.
6. **`PhysicalAIServer._sensor_alive_mono` is stamped before every `spin_once` of the sensor loop.**
   A private attribute, read today only by the signal status; from C4-09 it decides whether the
   board gets a heartbeat (SPEC-B §8.5). Fenced by an AST check in `test_arm_bridge_heartbeat.py`.
7. **The main executor always has a free worker for a short callback.** Today only the 1 Hz
   heartbeat's own group and the comment above `MultiThreadedExecutor(num_threads=8)` say so; nothing
   counts what can block at once. From C4-09 a starved heartbeat stops the arm, so the budget gets
   its table and three tests (`thread_budget.py`, `test_heartbeat_budget.py`).
8. **`_trajectory_publisher` truncates `time_from_start` to whole nanoseconds** (`int((t − int(t))·1e9)`),
   and the driver reads it back as `sec + nanosec·1e-9`. Nothing pins it; spec B's parity with the
   driver depends on the exact values. Fenced from C4-0R by the fixture's regeneration test.
9. **`autocal/store.py::read` examines no calibration parameter** (schema, fixture id, contract hash,
   profile, image size only; main file P41). Harmless while the file is one account's own; with kit
   state per PC it would be the tower guard's input from a shared, writable file. Since owner R17
   each account's arm check lies in a folder only that account can write, and the kit uses the newest
   ADMITTED one of any account. Fenced from C4-08a by `test_kit_calib_folders.py` and the two-account
   probe on the Windows leg, from C4-11 by `test_kit_admit.py`. What remains, as decided: a forged
   file of one's own, inside the bounds, under one's own name.
10. **The page sends the BARE camera topic to `/video/stream` in four shapes** (the fourth since 2.41.4: the
    Kamera-Tafel's live picture, Appendix 2 T25) and relies on the
    server appending `/compressed` (main file P34). Nothing pins the shapes. Fenced from C4-06 by the
    four-URL test.
11. **Two listeners the app reuses set `SO_REUSEADDR`** (`daten/http_server.py`, `camera_ingest_node.py`;
    main file P47), which on Windows lets another process bind the same address and port. Fenced from
    C4-06 by `test_exclusive_listener.py` (every listener of the app is made by `listen_exclusive`).
12. **Today's product fails every service call that takes longer than 5.0 s** (rosbridge 2.4.2's
    default; main file P38), and nothing in the repository says so. The native subset drops the limit
    on purpose (owner R14); the transcript rows of Appendix 1 A5 record the reference's behaviour so
    the difference stays a listed one.
13. **The tower guard judges the COMMANDED path, and its allowance has no term for servo dynamics** (revision 6,
    research §2.7, owner MD14). Simulated on today's V1 driver under the `vc` planner model, a program leg's executed
    path deviates from the commanded one by up to about 22 mm at the fingertip and costs at most 1.4 mm (2.6 mm with
    heavier joints 2 and 3) of the guard's margin at its binding points. Nothing fences it; X7 measures it on today's
    product (spec B appendix proofs §2.1), and the same question returns with the native board at `Acceleration` 50
    (`docs/KNOWN-ISSUES.md`).

## C5. CLAUDE.md rewrite plan, section by section (executed by C7-11; interim notes by C4-13, C5-10, C6-05)

Interim rule: while Phases 4–6 are in flight CLAUDE.md gains ONE section, „Native app (in progress)",
directly under „What this is", maintained by the phase documentation packages. It states which
sentences of the rest of the file are true only for `release/2.41`. The final package removes it.

| CLAUDE.md section | Final treatment (C7-11) |
|---|---|
| Header paragraph, companion table, maintenance rules | keep; add this spec to the "folded in from" list; point `docs/plans/` readers to the three specs |
| What this is | rewrite: V1 follower on a HAT with firmware, leader on a plain adapter, one native Windows 11 app, no WSL/Docker/ROS, cloud unchanged; the WSL product is `release/2.41` |
| Repository topology | rewrite the table: `native/` packages, spec B's trees (names from spec B), `physical_ai_tools/physical_ai_server` (engine logic), `physical_ai_manager`, `cloud_training_api`, `modal_*`, `runpod_training`, `supabase`; remove `open_manipulator/`, `gui/`, `installer/`, `wsl_rootfs/`, `docker/`, `pi_agent/` |
| Licensing | keep; add the JDK runtime's licence and the native lists (who generates `THIRD_PARTY_PYTHON.txt` now) |
| Big-picture architecture | rewrite the layer list (firmware · arm link · engine: station + robot tier · capture · host · sandbox · React · cloud · inference · Roboter Studio) and the diagram (PLAN §1's) |
| Rule §1 | keep; replace the pi_agent scope sentence by the station scope |
| Rule §2 | rewrite the lead list: firmware guards (spec B's names), engine guards (tower guard, floor ladder, teleop gates, recovery FSM, rest-pose end); delete the xacro / entrypoint / OMX e-stop bullets; keep the four conditions with the Windows mechanism; keep the Cloud-Inferenz and tower-guard paragraphs verbatim where still true — revision 6: the Cloud-Inferenz paragraph's lead becomes „drives the arm on the same rail; the board interpolates between consecutive rows and adds nothing else" (owner MD1), and the register table per mode, `BP_TRACKER`'s state and the X7 result are stated as they then are (MD5–MD7, MD14) |
| Rule §3 | rewrite as "the installed app must reflect the repo" (staging list, `app_source_parity.py`, the generated-at-import messages); keep the trainer paragraph |
| Rule §4 | keep; add the two additive routes' sentences |
| Rule §5 | rewrite the site list; delete the numpy cap; keep the lock paragraph |
| Rule §6 | rewrite: cloud workflows as today; the native build, the native W6, what a tag does on `main`; the proof workflow and its calling job (R13); Dependabot's two branches until C7-06 (R15); the update manifest's two keys, its expiry and `min_version` (R11) |
| Windows host, WSL2, container lifecycle | replace by „Host, station and robot tier" (process tree and who owns which child, the three zones with pairing, exclusive listeners and the reported port, start/stop order, the ends: dead tier, session end, host killed; budgets) |
| Configuration, registries, version coupling | replace by „Kit state per PC with one calibration folder per account, user state per account, policy, update channel, N / N−1" |
| The Orange Pi agent | delete; one sentence: frozen on `release/2.41` |
| Robot control, cameras, env forwarding | rewrite: activation (with and without a leader), teleop relay and gates, the rail, the board's own stops as the engine shows them (BOOT key, restart hold, 5-minute torque-off), capture process and its own OpenCV, profile, tower camera |
| Robot type + ArmProfile registry; setup wizard | shrink to one profile and the System page |
| v1_studio | rewrite around the firmware seam; keep geometry, IK, HOME, claw, reach |
| Server packaging + cloud invariants | keep the cloud bullets; replace the server ones by the engine's (sidecar, portability layer, token accessor) |
| Roboter Studio | keep; replace the two-sockets and sandbox-keys bullets |
| Recording, data, inference | keep; edit the shutdown bullet, the leader source, remove local inference |
| Cloud-Inferenz; Managed ACT training | keep; add the cross-robot refusal |
| React manager app | keep; add station mode (RC-1 … RC-15), the cloud build mode; the rosbridge call rule (no server-side time limit) |
| Windows GUI + installer | replace by „Packaging, installers, updater" (the interpreter pin's two stages, the app-local VC++ runtime, versioned directories, Smart App Control and AppLocker as pilot preconditions, the self-test) |
| Cloud stack | keep; `/version` keys |
| Common commands; CI guardrails | rewrite with re-measured counts and the job list as it then is |
| When to ask the user | keep; add: writing the policy key or the firewall rule, changing `LAN_PORT`, rotating or bypassing the iPad pairing, pushing a firmware update, changing the fixture contract's rest pose, writing or replacing a kit's stored arm check by anything but the arm check itself, changing the kit root's two ACLs or the folder-trust rule (owner R17), moving `python.pin` to its signed stage, changing the proof workflow's triggers, anything that touches the update-manifest keys or `native/KEYS.md` (owner Q-C4 and R11: he holds both keys offline and signs by hand; no agent creates, receives or holds a private key); remove the WSL and Docker items |
