import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')

# ---------- header ----------
d.rep("""**Release numbers amended again 2026-11-28 (owner: „do the release so students get the fix“, `SPEC-DECISIONS.md` Q1-B):** the tower-camera probe fix shipped alone as **2.41.2**; Phase 0 ships as **2.41.3**, and `release/2.41` is cut from `v2.41.3`. In the note below, read every „2.41.2“ as „2.41.3“, and every release it names before Phase 0 as „2.41.2“.

**Release numbers amended 2026-11-26 (owner, `SPEC-DECISIONS.md` Q1-A):** spec A's release is 2.41.2 (the arm-check fix shipped alone as 2.41.1); `A-BRANCH-CUT` and `A-WP-A8` therefore mean `v2.41.2`. Every „2.41.1" below that names spec A's release or the cut reads „2.41.2".
""",
"""**Status: revision 4 (2026-11-28/29) — both review rounds are folded in (§14).** `REVIEW-C.md` and
`REVIEW-C2.md` left 32 fixes (3 blockers, 21 majors, 8 minor bundles; `FIXES.md`); the owner answered
the ones that needed him on 2026-11-28 (`SPEC-DECISIONS.md` R6–R15). Every fix is in this revision —
§14 has one row per fix id, my own findings, the deviations and the one open owner question. Base of
this revision: `main` @ `c34c142e` (release 2.41.2 plus the shutdown fix of PR #70). The spec has 44
work packages: C4-01b is merged into C4-01 (owner R13), C4-05c is new (F-1).

**Release numbers, as they now are** (`SPEC-DECISIONS.md` Q1-A, Q1-B): 2.41.1 was the arm check's
stillness fix, 2.41.2 the tower-camera probe fix, each shipped alone. **Phase 0 (spec A) is 2.41.3,
and `release/2.41` is cut from `v2.41.3`**; `A-BRANCH-CUT` and `A-WP-A8` mean that tag. Since revision
4 every number in this spec and its appendices is written as it is — nothing has to be "read as"
another.
""")

d.rep("""**Claim labels.** CONFIRMED = I observed it on 2026-11-25 (§11 lists command and observation).
PLAUSIBLE = argued from code or a document. ASSUMPTION = taken as given, a named gate proves it.
Nothing in this spec ran on Windows, on an iPad or on a robot.""",
"""**Claim labels.** CONFIRMED = I observed it (§11 lists command and observation: P1–P32 on
2026-11-25, P33–P50 for revision 4). PLAUSIBLE = argued from code or a document, or read in a primary
source by a reviewer's agent (`scratch/review-C2/research-agent-report.md` has the URLs) and not
re-observed by me. ASSUMPTION = taken as given, a named gate proves it.
Nothing in this spec ran on Windows, on an iPad or on a robot.""")

d.rep("""| `SPEC-C-appendix-tower-kit.md` (Appendix 2) | Every 2.41.0 tower-kit piece: today's home, native home, carrying package, tests |""",
"""| `SPEC-C-appendix-tower-kit.md` (Appendix 2) | Every tower-kit piece (release 2.41.0 as amended by 2.41.1 and 2.41.2): today's home, native home, carrying package, tests |""")
d.rep("""| `SPEC-C-appendix-system-api.md` (Appendix 4) | Process tree, trust zones, the station's paths, the `/api/system` contract route by route, every named React change (RC-1 … RC-12), settings and policy |""",
"""| `SPEC-C-appendix-system-api.md` (Appendix 4) | Process tree, who owns every child, how a session ends, trust zones, the station's paths, the `/api/system` contract route by route, every named React change (RC-1 … RC-15), kit state, settings and policy |""")
d.rep("""| `SPEC-C-appendix-wp-phase4-5.md` (Appendix 5) | Work packages C4-0R, C4-00 … C5-10 in full |""",
"""| `SPEC-C-appendix-wp-phase4-5.md` (Appendix 5) | Work packages C4-0R, C4-00 … C5-10 in full (C4-05c among them) |""")

# ---------- §1 ----------
d.rep("""spike. **Out (spec A's):** today's WSL installer, 2.41.1, cutting `release/2.41`.""",
"""spike. **Out (spec A's):** today's WSL installer, 2.41.3, cutting `release/2.41`.""")
d.rep("""**The cut inside "the engine".** PLAN §1 draws one engine box. This spec builds it as two processes,
a **station** (HTTP front, `/api/system`, sessions; always up) and a **robot tier** (today's node on
the runtime, rosbridge subset, arm bridge, capture ingest; up only between „Umgebung starten" and
„Stoppen").""",
"""**The cut inside "the engine".** PLAN §1 draws one engine box. This spec builds it as two processes,
a **station** (HTTP front, `/api/system`, sessions, the owner of every other process; always up) and
a **robot tier** (today's node on the runtime, rosbridge subset, arm bridge, capture ingest, and —
since revision 4 — the owner of the Daten sidecar; up only between „Umgebung starten" and „Stoppen").
The capture process is the station's child for the whole app session (setup needs the cameras before
the environment starts).""")

# ---------- §2 ----------
d.rep("""    edubotics_runtime/    the rclpy-shaped runtime (Appendix 1)                              C4-04
    edubotics_robot/      robot tier: bootstrap, control, rosbridge, mjpeg, internal_http,
                          capture_ingest, orderly_end, texts_de, arm_bridge/                 C4-05 … C5-04
    edubotics_station/    station: front, zones, session, ports, static, proxy, system_api,
                          settings, policy, supervisor, robot_env, robot_login,
                          legacy_product (read-only notice, no import)                       C4-07 … C7-05
    edubotics_sources.py  the table of repo paths the native packages import from            C4-05""",
"""    edubotics_runtime/    the rclpy-shaped runtime (Appendix 1)                              C4-04
    edubotics_proc/       how every process is started and talked to: spawn_child, channel,
                          jobs, net (exclusive listeners), win_timing — stdlib only          C4-04 … C4-06
    edubotics_robot/      robot tier: bootstrap, control, sidecar, rosbridge, mjpeg,
                          internal_http, capture_ingest, kit_state, orderly_end, texts_de,
                          arm_bridge/                                                        C4-05 … C5-04
    edubotics_station/    station: front, zones, session, ports, static, proxy, system_api,
                          settings, kit_state, policy, supervisor, robot_env, protokoll,
                          arm_fallback, robot_login, pairing, firmware_job,
                          legacy_product (read-only notice, no import)                       C4-07 … C7-05
    edubotics_sources.py  the table of repo paths the native packages import from            C4-05""")
d.rep("""  host/edubotics_host/           window, supervisor, session bootstrap, updater, close guard C4-12, C7-02
  sandbox/edubotics_sandbox/     broker, AppContainer + Job backend                          C6-03
  packaging/                     locks, build.ps1, launcher, installer, sign.ps1, parity     C4-01, C7-01
  ci/native-proof.yml            the proof workflow's SOURCE (not a workflow on main)        C4-01""",
"""  host/edubotics_host/           window, webview2_native, supervisor, session bootstrap,
                                 external_links, updater, close guard, selftest              C4-12, C7-01, C7-02
  sandbox/edubotics_sandbox/     broker, AppContainer + Job backend, win_acl                 C6-03
  packaging/                     locks (engine, capture, host, test), python.pin,
                                 vcruntime.pin, build.ps1, launcher, installer, sign.ps1,
                                 parity                                                      C4-01, C4-12, C7-01
  ci/                            README (measured run times) and results/ only; the proof
                                 workflow itself is .github/workflows/native-proof.yml,
                                 on main from C4-01 (owner R13)                              C4-01""")
d.rep("""Data flow of one recording frame: capture process → `>BIQ` over loopback TCP with a preamble secret →
`NativeCameraIngest` → bus topic → sensor node → `Communicator` history → `SlotSampler`; arm link →
`on_follower` / `on_leader` → `/joint_states` and `/leader/action` on the bus, each stamped with
the sample's own time on the engine's monotonic clock (SPEC-B §8.7) → the same histories.
One command: node → `/leader/joint_trajectory` on the bus → `arm_bridge/rail.py` → the message
unchanged into `traj(joint_names, points, …)`, or its last point into `setpoint()` during inference. One browser message: WebView2 → station (cookie, Host, Origin) → relay → rosbridge subset
→ bus.""",
"""Data flow of one recording frame: capture process → `>BIQ` over loopback TCP with a preamble secret →
`NativeCameraIngest` → bus topic → sensor node → `Communicator` history → `SlotSampler`; arm link →
`on_follower` / `on_leader` → `/joint_states` and `/leader/action` on the bus, each stamped with
the sample's own time on the engine's monotonic clock (SPEC-B §8.7) → the same histories.
One command: node → `/leader/joint_trajectory` on the bus → `arm_bridge/rail.py` → the message
unchanged into `traj(joint_names, points, …)`, or its last point, mapped by joint name, into
`setpoint()` during inference. One browser message: WebView2 → station (cookie, Host, Origin) → relay
→ rosbridge subset → bus. One camera view: `<img>` → station → relay → the robot tier's MJPEG source,
which serves the bus topic `<topic>/compressed`. One Daten request: page → station → relay with the
internal header → the Daten sidecar on its reported loopback port.

Order of the processes: at app start the host starts the station, which reports its bound port and
starts the capture process (idle). „Umgebung starten": arm link → robot tier (which starts the
sidecar and reports its ports) → the capture bridge. „Stoppen": robot tier (the recorder finalizes) →
capture bridge → arm link (Appendix 4 B1).""")
d.save()
