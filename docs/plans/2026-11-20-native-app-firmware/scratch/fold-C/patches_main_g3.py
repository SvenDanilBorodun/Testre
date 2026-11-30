import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')

# ---------- §4.1 ----------
d.rep("""| T-NATIVE | `python -m pytest native/tests -q -p no:cacheprovider` (+ the paths a package names); interpreter = Python 3.13 with `native/packaging/requirements-engine.*.lock` installed; the dependency-free subset also runs as `cd robotis_ai_setup && python -m unittest discover -s tests -p "test_native_c_suite.py"` |""",
"""| T-NATIVE | `python -m pytest native/tests -q -p no:cacheprovider` (+ the paths a package names); interpreter = Python 3.13 with `native/packaging/requirements-engine.*.lock` and `requirements-test.lock` installed (on a workstation: `bash native/packaging/make_dev_venv.sh`, C4-01 — the one command behind every "a venv with LeRobot 0.5.1" of this spec); the dependency-free subset also runs as `cd robotis_ai_setup && python -m unittest discover -s tests -p "test_native_c_suite.py"` |""")
d.rep("""| T-WIN | the `native-windows` leg (and the named job) of `native/ci/native-proof.yml`: on `main` once C4-01b has landed, otherwise on a branch `spike/c-<package>-<yyyymmdd>-<n>` = the package head + ONE commit that copies the file to `.github/workflows/` (message `spike: enable the native proof workflow (never merge)`). Pushed by the build session (owner pre-approved spike pushes; no merge, tag or deploy); the run's summary is copied to `native/ci/results/<package>/` |""",
"""| T-WIN | the `native-windows` leg (and the named job) of `.github/workflows/native-proof.yml`, which is on `main` from C4-01 (owner R13): the run of the package's pull request (`ci.yml` calls the workflow; the Windows leg runs when the pull request touches `native/**`, the server package, the interfaces or a smoke script), or — before a pull request exists — a push of the package head to `spike/c-<package>-<yyyymmdd>-<n>` (the workflow's own trigger; no extra commit is needed any more), or a `workflow_dispatch`. Spike pushes are made by the build session (owner pre-approved; no merge, tag or deploy); the run's summary is copied to `native/ci/results/<package>/`. Budget: Linux leg about 30 runner-minutes on every pull request, Windows leg about 50 (billed 2×) where it runs — estimates until C4-01 has measured three runs; timeouts 60 and 90 minutes |""")

d.rep("""| `A-BRANCH-CUT`, `A-WP-A8`, `A-RELEASE-241-GREEN` | spec A: 2.41.1 shipped and `release/2.41` cut; WP-A8 (CI on `release/**`, the maintenance mode of `release.yml`) is merged on `main` and so in `v2.41.1` (revision 1 called this `A-Q3-PIPELINE`); a 2.41.x tag there builds without `main` |""",
"""| `A-BRANCH-CUT`, `A-WP-A8`, `A-RELEASE-241-GREEN` | spec A: 2.41.3 shipped and `release/2.41` cut from `v2.41.3`; WP-A8 (CI on `release/**`, the maintenance mode of `release.yml`) is merged on `main` and so in `v2.41.3` (revision 1 called this `A-Q3-PIPELINE`); a 2.41.x tag there builds without `main` |""")
d.rep("""| `OWNER-CI-EDIT`, `OWNER-CI-REASK`, `OWNER-MERGE-CLOUD`, `OWNER-UPDATE-KEY`, `OWNER-POLICY`, `OWNER-RAILWAY-SERVICE`, `OWNER-RENDER-TOOL`, `OWNER-GO-REMOVAL` | owner decisions or actions of §7 and §12.3. `OWNER-CI-REASK`: Q-C8 is put to the owner again before C4-12. `OWNER-UPDATE-KEY`: he generates the Ed25519 pair offline and hands over the public key (Q-C4). `OWNER-RAILWAY-SERVICE`: he creates the new service (Q-C9). `OWNER-GO-REMOVAL` carries Q-C12 (`pi_agent/` on `main`). Gone since revision 1: `OWNER-INSTALLER-TECH` (Q-C2 decided), `OWNER-IMPORT-SCOPE` (Q-C3 decided), `OWNER-LICENCE-REVIEW` (Q-C10: a condition of non-pilot distribution, not of a package) |
| `SPIKE-RUN` | a T-WIN run on a spike branch (build session pushes) |
| `RIG-V1-HAT`, `SCHOOL-PC`, `SCHOOL-LAN`, `IPAD` | needs the converted V1 with the HAT and the tower kit; a locked-down school PC with a standard account; a school network; an iPad 9 and a USB-C iPad |""",
"""| `OWNER-CI-EDIT`, `OWNER-MERGE-CLOUD`, `OWNER-UPDATE-KEY`, `OWNER-INNO-LICENCE`, `OWNER-POLICY`, `OWNER-RAILWAY-SERVICE`, `OWNER-RENDER-TOOL`, `OWNER-GO-REMOVAL` | owner decisions or actions of §7 and §12.3. `OWNER-CI-EDIT` now stands only on C7-01, C7-02, C7-04 and C7-06: the proof workflow of C4-01 and the Dependabot file are pre-approved (R13, R15). `OWNER-UPDATE-KEY`: he generates the main AND the backup Ed25519 pair offline and hands over both public keys (Q-C4, R11). `OWNER-INNO-LICENCE`: Inno Setup's licence terms are read and the result recorded before the first installer is handed out (R11). `OWNER-RAILWAY-SERVICE`: he creates the new service (Q-C9). `OWNER-GO-REMOVAL` carries Q-C12 (`pi_agent/` on `main`). Gone: `OWNER-CI-REASK` (answered by R13), and since revision 1 `OWNER-INSTALLER-TECH` (Q-C2 decided), `OWNER-IMPORT-SCOPE` (Q-C3 decided), `OWNER-LICENCE-REVIEW` (Q-C10: a condition of non-pilot distribution, not of a package) |
| `PROOF-RUN` (revision 3: `SPIKE-RUN`) | a T-WIN run of the package head: its pull request's run, a spike-branch push or a dispatch |
| `RIG-V1-HAT`, `SCHOOL-PC`, `SCHOOL-LAN`, `IPAD` | needs the converted V1 with the HAT and the tower kit; a locked-down school PC with a standard account — its ONE record sheet is `docs/NATIVE-SCHOOL-PC.md` (C4-13): per PC the Windows edition, the Smart App Control and application-control state recorded BEFORE the install (owner R10), WebView2, the self-test on a clean image without the VC++ redistributable, the tower camera on the capture site's OpenCV, the tick jitter minimised and on battery, a dataset swap under the school's scanner, the sandbox self-test, and the heartbeat soak against a bar the owner writes down first; a school network (incl. a check from another VLAN, C7-03); an iPad 9 and a USB-C iPad |""")

# ---------- §4.2 index ----------
d.rep("""| C4-00 | `main` stops building the WSL product; a tag on `main` is a cloud-only release (owner Q-C1, Q-C13 = b) | — | `A-BRANCH-CUT`, `A-WP-A8` | high | M, O |
| C4-01 | Native Python stack: hash lock, proof workflow, server suite green on it | C4-00 | `B-S7`, `B-S8`, `B-STDUSER-HARNESS`, `SPIKE-RUN` | high | W (+M for the shape tests) |
| C4-01b | The proof workflow runs on `main` | C4-01 | `OWNER-CI-EDIT` (Q-C8: not now) | high | M, O |
| C4-02 | Remove what the owner removed | C4-01 | — | high | M, L |""",
"""| C4-00 | `main` stops building the WSL product; a tag on `main` is a cloud-only release (owner Q-C1, Q-C13 = b); the 2.41.x client-contract fence; Dependabot for two branches | — | `A-BRANCH-CUT`, `A-WP-A8`, `OWNER-MERGE-CLOUD` | high | M, L, O |
| C4-01 | Native Python stack: hash locks, the interpreter pin (two stages), the proof workflow ON `main` (R13), server suite green on it | C4-00 | `B-S7`, `B-S8`, `B-STDUSER-HARNESS`, `PROOF-RUN` | high | W, L (+M for the shape tests) |
| C4-02 | Remove what the owner removed | C4-01 | — | high | M, L |""")
d.rep("""| C4-04 | The compatibility runtime and its differential proof | C4-03 | `B-S11`, `SPIKE-RUN` | high | M (Docker), L, W |
| C4-05 | The robot tier boots: today's node on the runtime | C4-04 | `SPIKE-RUN` | high | M (a venv with LeRobot 0.5.1), W |
| C4-05b | The recorder and Daten smokes on the native stack (Linux leg) | C4-05 | `SPIKE-RUN` | medium | M (a venv with LeRobot 0.5.1), W (Linux leg) |
| C4-06 | The rosbridge subset and the MJPEG source | C4-05 | `SPIKE-RUN` | high | M (Docker), W |
| C4-07 | The station front: zones, sessions, static files, proxies | C4-06 | `B-S12`, `SPIKE-RUN` | high | M, L, W |
| C4-08a | The station's `/api/system`, settings, ownership of the robot tier | C4-07 | — | high | M, L |
| C4-08b | React: station mode (RC-1 … RC-6) | C4-08a | — | medium | M |
| C4-09 | The arm bridge (heartbeat, rail, stamps, thread budget; a lost link ends a cloud run) | C4-05, C4-08a | `B-ARMLINK-API`, `B-SOFTBOARD`, `OWNER-SIGNOFF-BOOT`, `RIG-V1-HAT` | high | M (fake + soft board), R, O |
| C4-10 | The capture process and its ingest | C4-08a | `B-S16`, `SPIKE-RUN`, `O5` | high | M (fakes), W, S |
| C4-11 | The tower kit is whole: inventory gate | C4-09, C4-10 | `RIG-V1-HAT` | medium | M, R |
| C4-12 | The host; the Phase 4 end-to-end run | C4-08b, C4-11 | `SPIKE-RUN`, `SCHOOL-PC`, `RIG-V1-HAT`, `OWNER-CI-REASK` | high | W, M (logic + Playwright), S, R |""",
"""| C4-04 | The compatibility runtime and its differential proof | C4-03 | `B-S11`, `PROOF-RUN` | high | M (Docker), L, W |
| C4-05 | The robot tier boots: today's node on the runtime; how every process is spawned | C4-04 | `PROOF-RUN` | high | M (a venv with LeRobot 0.5.1), L, W |
| C4-05b | The recorder and Daten smokes on the native stack (Linux leg) | C4-05 | `PROOF-RUN` | medium | M (a venv with LeRobot 0.5.1), L |
| C4-05c | The Daten sidecar under the robot tier (new, F-1) | C4-05 | `PROOF-RUN` | high | M, L, W |
| C4-06 | The rosbridge subset (contract: rosbridge 2.4.2; no call time limit, R14) and the MJPEG source | C4-05 | `PROOF-RUN` | high | M (Docker), L, W |
| C4-07 | The station front: zones, sessions, the reported port, static files, proxies | C4-05c, C4-06 | `B-S12`, `PROOF-RUN` | high | M, L, W |
| C4-08a | The station's `/api/system`, kit and user state, policy, ownership of every child | C4-07 | — | high | M, L |
| C4-08b | React: station mode (RC-1 … RC-6) | C4-08a | — | medium | M |
| C4-09 | The arm bridge (heartbeat, rail, stamps, thread budget, the boot energise; a kit without a leader; a lost link ends a cloud run; the station's short-lived client) | C4-0R, C4-05, C4-08a | `B-ARMLINK-API`, `B-SOFTBOARD`, `OWNER-SIGNOFF-BOOT`, `RIG-V1-HAT` | high | M (fake + soft board), R, O |
| C4-10 | The capture process (whole app session, its own OpenCV) and its ingest | C4-08a | `B-S16`, `PROOF-RUN`, `O5`, `SCHOOL-PC` | high | M (fakes), W, S |
| C4-11 | The tower kit is whole: inventory gate; the kit's arm check admitted at start | C4-09, C4-10 | `RIG-V1-HAT` | medium | M, R |
| C4-12 | The host (its channel, its failure modes, the host lock); the Phase 4 end-to-end run | C4-08b, C4-11 | `PROOF-RUN`, `SCHOOL-PC`, `RIG-V1-HAT` | high | W, M (logic + Playwright), S, R |""")
d.rep("""| C5-02 | Teleop is a state: `home → sync → teleop`, gates, link loss, the leader's limp check shown | C5-01 | `B-BENCH-LINKLOSS`, `OWNER-SIGNOFF-TELEOP-GATES`, `RIG-V1-HAT` | high | M (sim), R, O |
| C5-03 | The collision stop's engine half | C5-02 | `B-BENCH-COLLISION`, `O10`, `OWNER-SIGNOFF-COLLISION` | high | M (sim), R, O |
| C5-04 | The orderly end: rest pose, then torque off | C5-02 | `O7/RG-H1`, `OWNER-SIGNOFF-REST-POSE`, `RIG-V1-HAT` | high | M (planner proof), R, O |
| C5-05 | Daten and the recorder on Windows: portability layer | C4-11 | `B-S10`, `B-S9`, `SPIKE-RUN` | high | M (POSIX unchanged), W |""",
"""| C5-02 | Teleop is a state: `home → sync → teleop`, gates, link loss, a kit without a leader (R6), the leader's limp check shown; RC-13, RC-15 | C5-01 | `B-BENCH-LINKLOSS`, `OWNER-SIGNOFF-TELEOP-GATES`, `RIG-V1-HAT` | high | M (sim), R, O |
| C5-03 | The collision stop's engine half (and its refused recovery glide) | C5-02 | `B-BENCH-COLLISION`, `O10`, `OWNER-SIGNOFF-COLLISION` | high | M (sim), R, O |
| C5-04 | The orderly end: rest pose (outside the contract hash, R9), then torque off; the end with a dead robot tier (R7) | C5-02 | `O7/RG-H1`, `OWNER-SIGNOFF-REST-POSE`, `RIG-V1-HAT` | high | M (planner proof), R, O |
| C5-05 | Daten and the recorder on Windows: portability layer, generation directories | C4-11 | `B-S10`, `B-S9`, `PROOF-RUN`, `SCHOOL-PC` | high | M (POSIX unchanged), W, S |""")
d.rep("""| C5-08 | Recorder and Daten smokes on Windows as a standard user | C4-05b, C5-05, C5-06 | `B-STDUSER-HARNESS`, `SPIKE-RUN` | medium | W |""",
"""| C5-08 | Recorder and Daten smokes on Windows as a standard user | C4-05b, C5-05, C5-06 | `B-STDUSER-HARNESS`, `PROOF-RUN` | medium | W |""")
d.rep("""| C6-02 | The code RPC over named pipes on Windows | C6-01 | `B-S4`, `SPIKE-RUN` | high | M (POSIX), W |
| C6-03 | The Windows sandbox: broker, AppContainer, Job, JDK | C6-02 | `B-S1`, `B-S2`, `B-S3`, `B-S5`, `B-SJ`, `O11`, `OWNER-SIGNOFF-SANDBOX`, `SPIKE-RUN`, `SCHOOL-PC` | high | W, S, O |
| C6-04 | Rule §2's four conditions re-proven; code smoke on Windows | C6-03 | `B-STDUSER-HARNESS`, `OWNER-SIGNOFF-SANDBOX`, `SPIKE-RUN` | high | W, O |
| C6-05 | Phase 6 documentation | C6-04 | — | low | M |
| C7-01 | Packaging: one build, two installers, signing hook, parity gate, the embedded pilot firmware | C5-07, C5-08, C6-04 | `B-PROTOCOL-FREEZE`, `B-S7`, `B-S8`, `B-SJ`, `B-FIRMWARE-ARTIFACT`, `OWNER-FW-CI`, `OWNER-CI-EDIT`, `SCHOOL-PC` | high | W, S, O |
| C7-02 | Update channel (owner-signed manifest), N / N−1, firmware updates | C7-01 | `OWNER-MERGE-CLOUD`, `OWNER-CI-EDIT`, `OWNER-UPDATE-KEY`, `B-FIRMWARE-UPDATE`, `B-FIRMWARE-ARTIFACT`, `OWNER-FW-CI`, `SCHOOL-PC` | high | M (cloud, logic), W, S, O |
| C7-03 | iPad as the station's screen: the lan zone | C7-01 | `IPAD`, `SCHOOL-LAN`, `OWNER-POLICY` | high | M (logic), I, O |""",
"""| C6-02 | The code RPC over named pipes on Windows (the container's pipe namespace) | C6-01 | `B-S4`, `PROOF-RUN` | high | M (POSIX), W |
| C6-03 | The Windows sandbox: broker, AppContainer, Job, JDK; its self-test and the per-PC fallback | C6-02 | `B-S1`, `B-S2`, `B-S3`, `B-S5`, `B-SJ`, `O11`, `OWNER-SIGNOFF-SANDBOX`, `PROOF-RUN`, `SCHOOL-PC` | high | W, S, O |
| C6-04 | Rule §2's four conditions re-proven; code smoke on Windows | C6-03 | `B-STDUSER-HARNESS`, `OWNER-SIGNOFF-SANDBOX`, `PROOF-RUN` | high | W, O |
| C6-05 | Phase 6 documentation | C6-04 | — | low | M |
| C7-01 | Packaging: one build, versioned directories, two installers, the VC++ runtime, signing hook and the pilot's preconditions (R10), parity gate, the embedded pilot firmware | C4-12, C5-03, C5-04, C5-07, C5-08, C6-04 | `OWNER-INNO-LICENCE`, `B-PROTOCOL-FREEZE`, `B-S7`, `B-S8`, `B-SJ`, `B-FIRMWARE-ARTIFACT`, `OWNER-FW-CI`, `OWNER-CI-EDIT`, `SCHOOL-PC` | high | W, S, O |
| C7-02 | Update channel (a manifest signed whole, two keys, R11), N / N−1, firmware updates and their screen (RC-14) | C7-01 | `OWNER-MERGE-CLOUD`, `OWNER-CI-EDIT`, `OWNER-UPDATE-KEY`, `B-FIRMWARE-UPDATE`, `B-FIRMWARE-ARTIFACT`, `OWNER-FW-CI`, `SCHOOL-PC` | high | M (cloud, logic), W, S, O |
| C7-03 | iPad as the station's screen: the lan zone (pairing; the PC keeps the upkeep, R12) | C7-01 | `IPAD`, `SCHOOL-LAN`, `OWNER-POLICY` | high | M (logic), I, O |""")
d.rep("""| C7-06 | Remove the WSL stack from `main` (whole-file moves; spec B's path readers carried) | C7-02, C7-05 | `TRIAL-PASSED`, `OWNER-GO-REMOVAL` (with Q-C12), `A-RELEASE-241-GREEN`, `OWNER-CI-EDIT` | high | M, L, W, O |""",
"""| C7-06 | Remove the WSL stack from `main` (whole-file moves; spec B's path readers carried) | C5-10, C7-02, C7-03, C7-05 | `TRIAL-PASSED`, `OWNER-GO-REMOVAL` (with Q-C12), `A-RELEASE-241-GREEN`, `OWNER-CI-EDIT` | high | M, L, W, O |""")

d.rep("""Lenses: every `high` package gets `correctness, delivery, regression`; `medium` the lenses its
appendix entry names; `low` gets `combined`.""",
"""Lenses: every `high` package gets `correctness, delivery, regression`; `medium` the lenses its
appendix entry names; `low` gets `combined`.

**The first native release is built from everything it needs (F-4).** The build workflow follows
`dependsOn`, the phase gates are prose — so the index itself must make C7-01 (the first installer)
depend on the window host (C4-12, and through it C4-08b), the collision recovery (C5-03) and the
orderly end (C5-04). The rule, checked by a script over this table and the two work-package appendices
(`scratch/fold-C/probes/p02_index_closure.py`; §11 P46): every package is an ancestor of C7-01, or is
on the list below; no `dependsOn` names an unknown id; there is no cycle; each appendix states the
same `dependsOn` as the index.

**Not ancestors of C7-01, by rule:** C4-13, C5-10 and C6-05 (phase documentation; C5-10 is a
dependency of C7-06 instead, because it holds the trial protocol); C5-09 (the V1 pictures: a named
release condition in `docs/deploy/NATIVE-RELEASE.md`, gated on the owner's render tool); C7-02, C7-03,
C7-04, C7-05, C7-06, C7-07, C7-08, C7-09, C7-10 and C7-11 (they build on the first installer or come
after it).
""")
d.rep("""**Phase exit gates (PLAN §6), mapped.** Phase 4: C4-12's Playwright run (CI half) + the same sequence
on the rig (`RIG-V1-HAT`).""",
"""**Phase exit gates (PLAN §6), mapped.** Phase 4: C4-12's Playwright run (CI half) + the same sequence
on the rig (`RIG-V1-HAT`), with a kit that has no leader (every V1 today, owner R6).""")
d.rep("""`OWNER-GO-REMOVAL`, after the upload-first notice and the switch guide have shipped (C7-05) and the
update channel exists (C7-02), and after `release/2.41` is proven able to build and release without
`main` (`A-RELEASE-241-GREEN`). Today's fleet is kept working by fences that exist BEFORE anything is
deleted: spec A's WP-A8 (the branch has its own CI and release path), C4-00 (a tag on `main` builds
no client at all; the client jobs open only for `client_build == 'true'`), `test_legacy_client_contract.py` (C7-06: the cloud keeps every request a 2.41.x
client makes), and C7-02's test that the old `/version` keys are byte-identical.""",
"""`OWNER-GO-REMOVAL`, after the upload-first notice and the switch guide have shipped (C7-05), the
update channel exists (C7-02) and the iPad screen mode is in (C7-03, which the owner put into the
first release), and after `release/2.41` is proven able to build and release without `main`
(`A-RELEASE-241-GREEN`). Today's fleet is kept working by fences that exist BEFORE anything is
deleted — and, since revision 4, before the cloud changes at all: spec A's WP-A8 (the branch has its
own CI and release path), C4-00 (a tag on `main` builds no client at all; the client jobs open only
for `client_build == 'true'`), **`test_legacy_client_contract.py`, which lands with C4-00** and is
recorded from the `v2.41.3` tag (request AND response shapes of the cloud routes a 2.41.x client
uses, one Cloud-Inferenz exchange, the 2.41.x page's Supabase columns — F-9), and C7-02's test that
the old `/version` keys are byte-identical. The released `2.41.x` images are never cleaned from the
registries while `release/2.41` lives (C7-06).""")
d.save()
