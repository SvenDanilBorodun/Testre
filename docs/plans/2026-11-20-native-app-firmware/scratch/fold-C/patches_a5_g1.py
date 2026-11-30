import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-appendix-wp-phase4-5.md')

# ---------- header ----------
d.rep("""---

# Phase 4 — engine step 1
""", """**Revision 4 (2026-11-28/29, review fold; the main file's §14 has one row per fix).** New: C4-05c (the
Daten sidecar's owner, F-1). Merged: C4-01b into C4-01 (owner R13: the proof runs on `main` from C4-01).
Rewritten: C4-01, C4-06 (acceptance), C4-08a, C4-10, C4-12, C5-04, C5-05 (default), C5-06, C5-07.
Touched: C4-00, C4-02, C4-03, C4-04, C4-05, C4-05b, C4-07, C4-08b, C4-09, C4-11, C5-01, C5-02, C5-03,
C5-08, C5-09, C5-10. Release numbers are written as they now are (`SPEC-DECISIONS.md` Q1-B): Phase 0 is
2.41.3 and `release/2.41` is cut from `v2.41.3`. Seam terms are spec B's revision 4
(`scratch/fold-seam.md`, status FINAL).

---

# Phase 4 — engine step 1
""")

# ---------- C4-00 ----------
d.rep("""  1. `.github/workflows/docker-publish.yml`: remove the whole `push:` trigger (today `branches:
     [main]` with the paths `robotis_ai_setup/docker/**`, `open_manipulator/**`,
     `physical_ai_tools/**`, `tools/**` — CONFIRMED); keep `workflow_call` and `workflow_dispatch`.
     WP-A8 does not touch this file.""",
"""  1. `.github/workflows/docker-publish.yml`: remove the whole `push:` trigger (today `branches:
     [main]` with FIVE path globs: `robotis_ai_setup/docker/**`, `open_manipulator/**`,
     `physical_ai_tools/**`, `tools/**` and the workflow file itself — CONFIRMED, P42); keep
     `workflow_call` and `workflow_dispatch`. WP-A8 does not touch this file.""")
d.rep("""  Nothing else in `release.yml` changes. The cloud jobs need no edit at all: WP-A8's gates
  (`maintenance != 'true'`) already let them run for a commit on `main`.""",
"""  Nothing else in `release.yml` changes. The cloud jobs need no edit at all: WP-A8's gates
  (`maintenance != 'true'`) already let them run for a commit on `main`.
  7. **`.github/dependabot.yml` (F-10; owner R15 pre-approves exactly this edit).** Dependabot is read
     from the default branch only, so `main`'s file serves both products:
     - the WSL product's entries get `target-branch: release/2.41` and keep their `ignore` lists —
       pip `/robotis_ai_setup/gui` and `/robotis_ai_setup/pi_agent`; docker
       `/physical_ai_tools/physical_ai_manager`, `/physical_ai_tools/physical_ai_server`,
       `/robotis_ai_setup/docker/code_runner`, `/robotis_ai_setup/docker/open_manipulator`,
       `/robotis_ai_setup/docker/physical_ai_server`, `/robotis_ai_setup/wsl_rootfs` — and those
       directories leave the entries that target `main` (frozen files are never bumped there);
     - on `main` stay: github-actions `/`, npm `/physical_ai_tools/physical_ai_manager` (also a second
       entry with `target-branch: release/2.41`), pip `/robotis_ai_setup/cloud_training_api`, docker
       `/robotis_ai_setup/cloud_training_api` and `/robotis_ai_setup/runpod_training`;
     - C4-01 adds pip `/native/packaging` (same `ignore` list as the Rule §5 pins, plus
       `opencv-python`, `pupil-apriltags`, `pywebview`); C7-06 removes every entry of a deleted directory.
     Stated limit (PLAUSIBLE, GitHub's documentation): Dependabot SECURITY updates are raised for the
     default branch only; `release/2.41` gets the monthly version-update pull requests, and a security
     fix there is a hand-made PR (`docs/KNOWN-ISSUES.md` says so).
  8. **The version-drift guard (F-10).** `RAS/cloud_training_api/app/main.py::_warn_optional_secrets`
     warns when Railway's `GUI_VERSION` differs from the in-tree `VERSION` (CONFIRMED; the file is
     staged into the image by W2). With `VERSION = 3.0.0` on `main` and `GUI_VERSION = 2.41.x` it would
     fire at every boot and hide a real one. Re-keyed: when the in-tree major is 3 or higher (the cloud's
     own line), the guard instead warns only when `GUI_VERSION` is not a WSL client version
     (`^2\\.\\d+\\.\\d+$`); below 3 it behaves as today. It deploys with this commit (W2 fires on the path).
  9. **The fence that keeps 2.41.x clients working lands HERE** (F-9; revision 3 had it in C7-06, after
     C5-07 and C7-02 had already changed two cloud answers). From this commit on every merge to `main`
     deploys the cloud while robots and Pis stay on `release/2.41`; `main`'s own lockstep tests compare
     `main`'s robot code with `main`'s cloud only. The fixtures are RECORDED FROM THE TAG the branch is
     cut from (`v2.41.3`) by `RAS/tests/tools/record_legacy_client_contract.py --tag v2.41.3`, which
     reads that tag's files with `git show <tag>:<path>` (no checkout, nothing written outside
     `RAS/tests/fixtures/legacy_client_241/`):
     - `cloud_api.json` — every cloud route a 2.41.x GUI, Pi agent and student build calls: method,
       path template (the tag's `_ANY_ORIGIN_BEARER_ROUTES`, `/version`, `/pi/tickets`,
       `/pi/tickets/redeem`), the request-body keys the client sends, and the RESPONSE keys with their
       JSON types as the tag's API answered them (its response models and literal answers, by AST);
       the OMX trajectory tag;
     - `cloud_inference.json` — one hello, one infer and one bye frame built by the tag's
       `cloud_protocol.py` (bytes as hex, with the decoded fields), the answer keys the tag's robot
       client reads, and the four anon `inference_session_*` RPCs with their argument names;
     - `supabase_reads.json` — the tag's `useSupabaseTrainings::LIVE_COLUMNS` and the columns of its
       Realtime channels.
     `RAS/tests/test_legacy_client_contract.py` (deps-free; today's `python-tests` runs it) holds
     `main` to them: every route is still declared and still on the any-origin list; no recorded
     response key is gone or changed its type (AST over `main`'s routes); `main`'s `cloud_protocol`
     decodes the three recorded frames to the recorded fields and `SERVER_ACCEPTS` holds their
     version; every recorded RPC name and argument exists in `main`'s migrations; the recorded column
     set is a subset of `supabase/request_role_allowlist.json`. `/version`'s recorded keys are also
     checked on the EXECUTED handler in `app/tests/test_legacy_version_keys.py`.""")
d.rep("""- **dependsOn** — · **externalGates** `A-BRANCH-CUT` (2.41.1 shipped, `release/2.41` exists), `A-WP-A8`
  (WP-A8 is merged on `main`, hence in `v2.41.1` and on the branch). The CI edit is approved: owner
  Q-C1 (stop building the WSL product) and Q-C13 = (b) (the cloud-only mode), for exactly the edits
  above; anything more is a new ask.""",
"""- **dependsOn** — · **externalGates** `A-BRANCH-CUT` (2.41.3 shipped, `release/2.41` cut from
  `v2.41.3`), `A-WP-A8` (WP-A8 is merged on `main`, hence in `v2.41.3` and on the branch),
  `OWNER-MERGE-CLOUD` (edit 8 changes one function of the cloud API: the merge deploys W2). The CI
  edits are approved: owner Q-C1 (stop building the WSL product), Q-C13 = (b) (the cloud-only mode)
  and R15 (the Dependabot file), for exactly the edits above; anything more is a new ask.""")
d.rep("""  where a shape it pins moves, `docs/deploy/DEPLOY.md` (one section: „A cloud-only release from
  main"), `CLAUDE.md` (Rule §6: one paragraph)""",
"""  where a shape it pins moves, `.github/dependabot.yml`, `RAS/cloud_training_api/app/main.py` (the
  drift guard only), `RAS/cloud_training_api/app/tests/test_version_drift_guard.py` (new),
  `app/tests/test_legacy_version_keys.py` (new), `RAS/tests/test_legacy_client_contract.py` (new),
  `RAS/tests/tools/record_legacy_client_contract.py` (new), `RAS/tests/fixtures/legacy_client_241/**`
  (new, recorded), `docs/deploy/DEPLOY.md` (one section: „A cloud-only release from main"),
  `docs/KNOWN-ISSUES.md` (the Dependabot limit), `CLAUDE.md` (Rule §6: one paragraph)""")
d.rep("""- **testCommands** T-DEPSFREE (`-p "test_deploy_approval_gate.py"`, `-p "test_main_cloud_only_release.py"`,
  `-p "test_ci_supply_chain_pins.py"`, `-p "test_publish_gui_version.py"`, `-p "test_refuse_rollback.py"`),""",
"""- **testCommands** T-DEPSFREE (`-p "test_deploy_approval_gate.py"`, `-p "test_main_cloud_only_release.py"`,
  `-p "test_ci_supply_chain_pins.py"`, `-p "test_publish_gui_version.py"`, `-p "test_refuse_rollback.py"`,
  `-p "test_legacy_client_contract.py"`), T-CLOUD (`test_version_drift_guard.py`, `test_legacy_version_keys.py`),
  `python RAS/tests/tools/record_legacy_client_contract.py --tag v2.41.3 --check`,""")
d.rep("""  `git diff` of `release.yml` against WP-A8's state shows only added lines. (6) zizmor reports no
  finding.""",
"""  `git diff` of `release.yml` against WP-A8's state shows only added lines. (6) zizmor reports no
  finding. (7) `test_legacy_client_contract.py` is green on this commit and RED on a branch that renames
  one `/version` key, drops one response key of a recorded route, removes a route from the any-origin
  list, changes one field of the recorded hello frame's decoding, or revokes one `LIVE_COLUMNS` grant
  (each mutation is a test of its own that patches a copy of the source). `--check` re-reads the tag
  and finds the fixtures equal. (8) `test_ci_supply_chain_pins.py`: every Dependabot entry of a
  WSL-only directory names `target-branch: release/2.41`; no entry that targets `main` names one of
  them; the `ignore` lists are unchanged. (9) With `VERSION = 3.0.0` and `GUI_VERSION = 2.41.3` the API
  boots without the drift WARNING; with `GUI_VERSION = 3.0.0` it warns; with `VERSION = 2.41.3` the
  guard behaves as today (three cases in `test_version_drift_guard.py`).""")
d.rep("""`ReleaseProductIsDecidedByTheMarker` (no such step), and
  `test_main_cloud_only_release.py::test_docker_publish_has_no_push_trigger` (CONFIRMED red today).""",
"""`ReleaseProductIsDecidedByTheMarker` (no such step),
  `test_main_cloud_only_release.py::test_docker_publish_has_no_push_trigger` (CONFIRMED red today), and
  `test_legacy_client_contract.py::test_every_recorded_route_is_still_served` (red: no fixture).""")

# ---------- C4-01 (rewritten; C4-01b merged in) ----------
d.replace_section('C4-01', r"""## C4-01 — The native Python stack: hash locks, the interpreter pin, the proof workflow on `main`, and the server suite green on it
- **Summary.**
  **The locks.** `native/packaging/requirements-engine.in` and its hash locks
  (`requirements-engine.win.lock` for cp313 `x86_64-pc-windows-msvc`, `requirements-engine.linux.lock`
  for CI), written by `.github/scripts/python_locks.sh write` (which gains the CPU torch index for the
  Linux lock). It is a CURATED `--no-deps` set — LeRobot 0.5.1's recorder, Daten and cloud-client
  closure and nothing else. Start from the versions of spec B's S7 spike lock
  (`native/spikes/windows/stack/spike-lock-cp313-win.txt`, spike-only) when its record exists; the
  product lock is this package's. Named in the `.in` file with their reason:
  - `pupil-apriltags==1.0.4.post11` in BOTH locks: `1.0.4` (CI's and the server image's pin) has no
    cp313 Windows wheel, `1.0.4.post11` has cp313 wheels for `win_amd64` and manylinux x86-64
    (CONFIRMED, P35). The Linux leg runs the real-detector tests (`EDUBOTICS_REQUIRE_PUPIL=1`) on that
    SAME version, so the product never ships a detector build CI did not test;
  - `opencv-python-headless` (the engine's only OpenCV; LeRobot 0.5.1 requires it `<4.14`);
  - EXCLUDED: `rerun-sdk`, `wandb`, `cmake`, `imageio-ffmpeg`, and `pynput` with its Linux build
    dependencies `evdev` and `python-xlib` (LeRobot requires `pynput`; nothing on the recorder, Daten
    or cloud-client import path imports it, and on Linux it would build `evdev` from source, which
    `--only-binary :all:` forbids).

  `native/packaging/requirements-capture.in` + `requirements-capture.win.lock` (the capture process's
  own site directory, installed by C4-10): exactly the WSL GUI's `opencv-python` and `numpy` pins at
  the cut — `5.0.0.93` and `2.4.6` today (CONFIRMED in `RAS/gui/requirements.lock`; a cp37-abi3
  `win_amd64` wheel exists, P35) — held equal to that file by a lockstep test while it exists.
  `native/packaging/requirements-test.in` + `requirements-test.lock` (hashed, both platforms): pytest,
  pytest-xdist, execnet, PyYAML, `pefile` (C7-01's import walk). **A proof job installs the engine
  lock and the test lock with `--require-hashes --only-binary :all:` and nothing else.**
  `native/packaging/make_dev_venv.sh`: the one command that builds a development venv with LeRobot
  0.5.1 on a workstation (`.venv-native`, Python 3.13, the `.in` files' pins for the host platform,
  `--no-deps`, unhashed) — what every "a venv with LeRobot 0.5.1" in this spec means; never used by CI
  or by a build.

  **The interpreter (F-7, staged by owner R10).** `native/packaging/python.pin` names TWO bases, each
  with its source, version, file name, sha256 and the rule that verifies it:

  | stage | Used by | Source |
  |---|---|---|
  | `pilot` | every UNSIGNED build, i.e. the pilot | python.org's embeddable `python-3.13.17-embed-amd64.zip`: its executables and DLLs are Authenticode-signed by the Python Software Foundation, which is what an unsigned pilot has for reputation (R10). The build checks the zip's sha256 and each PE's signer |
  | `signed` | the first SIGNED release and every one after it | python-build-standalone, `cpython-3.13.<n>+<date>-x86_64-pc-windows-msvc-install_only_stripped`, at the 3.13 security level current then; unsigned upstream, signed by us with every other PE (C7-01) |

  Both run isolated the same way (`-I`, and a `python313._pth` beside the executable). The coupling is a
  rule, not a habit: **signing off ⇔ stage `pilot`, signing on ⇔ stage `signed`** (`test_packaging_shape.py`,
  C7-01). **python.org's last 3.13 Windows binary is 3.13.17** — `ftp/python/3.13.18/` holds source
  archives only (CONFIRMED, P40) and 3.13 is security-only until 2029 — so the pilot base can never take
  a CPython security fix. That is handled, not ignored:
  (a) `python.pin` states it (`patch_policy`), and the main file lists it as risk K21;
  (b) the release checklist (`docs/deploy/NATIVE-RELEASE.md`, C7-02; and monthly while a pilot runs)
  lists every CPython 3.13 security release newer than the pinned one and rates each advisory against
  what the app reaches on a network path (`ssl` / the bundled OpenSSL, `http`, `urllib`, `email`,
  `zipfile` / `tarfile` on downloaded data, `asyncio`, `socket`); the rating is written into
  `docs/KNOWN-ISSUES.md`;
  (c) the `signed` base is kept green by this package's proof from day one, so the switch is a signature
  and one line (`active_stage`), never a layout migration inside a shipped product;
  (d) if an advisory is rated exploitable in the pilot's deployment before signing exists, the owner is
  asked: ship the `signed`-stage base unsigned for that release (reversing R10 once), or switch the lan
  zone off by policy on the pilot PCs. No agent decides it.
  CPython 3.14 is closed by the stack (numpy 2.2.x and torch 2.7.0 stop at cp313; LeRobot caps
  `numpy<2.3`) — the upgrade path is a LeRobot bump and is tracked in `docs/KNOWN-ISSUES.md`.

  **The proof workflow runs on `main` from this package (owner R13, which reverses Q-C8 and
  pre-approves exactly this CI edit).** ONE file, `.github/workflows/native-proof.yml` — no source
  file under `native/ci/` and no copy to hold equal:
  - `on:` `workflow_call` (from `ci.yml`), `workflow_dispatch` (input `bases: pilot | both`) and
    `push: branches: ["spike/c-**"]` (a proof run before a pull request exists; the file is on `main`,
    so a spike branch needs no extra commit);
  - `ci.yml` gains ONE job, `native-proof`, that calls it for every pull request and push `ci.yml`
    already runs for;
  - job `changes` (ubuntu, plain `git diff --name-only` against the merge base, no third-party action):
    outputs `windows`, `packaging`, `differential`;
  - job `native-linux` (ubuntu, **every** pull request): the engine and test locks on Python 3.13,
    `SRV/test` and `native/tests`, the real-detector tests;
  - job `native-windows` (`windows-2025`; **only** when the pull request touches `native/**`,
    `physical_ai_tools/physical_ai_server/**`, `physical_ai_tools/physical_ai_interfaces/**`, the
    smoke scripts or the workflow file; always on a push to `main`, a dispatch and a spike push): it
    stages the `pilot` base exactly as C7-01 will (the embeddable zip verified against `python.pin`,
    `site\` filled with `pip --target` from the two locks) and runs `SRV/test` and `native/tests` with
    THAT interpreter, as a standard user through spec B's
    `native/spikes/windows/run_as_standard_user.ps1`; when `packaging` is true or `bases: both` it
    runs a second time on the `signed` base;
  - later packages add their jobs to the same file (`compat-differential` C4-04,
    `native-smokes-linux` C4-05b, `native-smokes-windows` C5-08, `native-code-e2e-windows` C6-04).

  **Budget, named (R13).** `timeout-minutes`: `changes` 5, `native-linux` 60, `native-windows` 90 per
  base. Expected per run on the 2-vCPU runners of a private repository — ESTIMATES until measured:
  Linux about 30 runner-minutes, Windows about 50 (billed at GitHub's 2× Windows rate, so about 100
  billed minutes). A pull request that touches neither `native/**` nor the server therefore costs about
  30 billed minutes more than today; one that does, about 130. The first three runs' measured durations
  replace these numbers in `native/ci/README.md`; if `native-linux` passes 45 minutes there, the
  server suite is split into two xdist shards (two jobs, no test dropped).

  Also here: the bridge test `RAS/tests/test_native_c_suite.py` (runs `python -m pytest native/tests -m
  depsfree` in a child process, so today's `python-tests` job proves the dependency-free part too);
  the registry `native/tests/platform_skips.json` (test id → reason → the package that closes it) and
  `SRV/test/conftest.py` failing the run when the set of tests skipped for the platform differs from
  the registry; `test_tower_guard.py::test_runtime_budget_here` on Windows report-only; and the
  Dependabot entry for `/native/packaging` (R15).
- **dependsOn** C4-00 · **externalGates** `B-S7`, `B-S8` (inform, do not block), `B-STDUSER-HARNESS`,
  `PROOF-RUN`. The CI edit needs no further approval: owner R13, for exactly the new workflow file and
  the one job in `ci.yml`.
- **layers** native-packaging, CI/CD, 5 (recording stack pins), tests
- **files.may** `native/packaging/requirements-engine.in`, `requirements-capture.in`,
  `requirements-test.in`, `native/packaging/requirements-*.lock`, `native/packaging/python.pin`,
  `native/packaging/make_dev_venv.sh`, `.github/scripts/python_locks.sh`,
  `.github/workflows/native-proof.yml` (new), `.github/workflows/ci.yml` (the ONE job `native-proof`),
  `.github/dependabot.yml` (the `/native/packaging` entry), `native/ci/README.md`,
  `native/ci/results/**`, `native/tests/conftest.py`, `native/tests/test_stack_lock.py`,
  `native/tests/platform_skips.json`, `SRV/test/conftest.py`, `RAS/tests/test_native_c_suite.py`,
  `RAS/tests/test_native_proof_workflow.py`, `RAS/tests/test_lerobot_pin_lockstep.py`,
  `RAS/tests/test_python_hash_locks.py`, `RAS/tests/test_ci_supply_chain_pins.py`
- **files.mustNot** every other workflow and every other job of `ci.yml`; `PKG/**` (no source change
  here), `RAS/cloud_training_api/**`, `RAS/modal_*/**`, `native/spikes/**` (spec B's)
- **testCommands** T-NATIVE (`tests/test_stack_lock.py`), T-SERVER on the native lock, T-DEPSFREE
  (`-p "test_native_c_suite.py"`, `-p "test_native_proof_workflow.py"`, `-p "test_lerobot_pin_lockstep.py"`,
  `-p "test_python_hash_locks.py"`, `-p "test_ci_supply_chain_pins.py"`),
  `bash .github/scripts/python_locks.sh check`, `zizmor --offline --no-progress --min-severity low .github/workflows/`, T-WIN
- **acceptance** (1) The engine lock pins `lerobot==0.5.1` (no extras), a numpy 2.x inside LeRobot's
  `>=2.0,<2.3`, `torch==2.7.0` (CPU), `pupil-apriltags==1.0.4.post11`, no `torchcodec`, and none of the
  excluded names; `test_stack_lock.py::test_the_recorder_closure_never_imports_an_excluded_package`
  imports the closure in a child interpreter and finds none of them in `sys.modules`. (2)
  `test_lerobot_pin_lockstep.py` reads the new site; the capture lock's two pins equal the WSL GUI
  lock's. (3) On ubuntu the server suite on the lock has 0 failures; every skip is in the registry or
  is an existing `importorskip`; the real-detector tests ran (a skip fails) and report
  `pupil_apriltags` 1.0.4.post11. (4) On `windows-2025`, on the `pilot` base, every failure is a
  registry entry with `closes_by` (expected today: `data_processing/hub_sync` and its importers and the
  Daten sidecar → C5-05, AF_UNIX code-RPC tests → C6-02); a packaging pull request also ran the
  `signed` base and the recorder closure imports on both. (5) No test file is edited to skip. (6)
  `test_native_proof_workflow.py`: the workflow's triggers are exactly `workflow_call`,
  `workflow_dispatch` and `push` to `spike/c-**`; `permissions: {contents: read}`; every `uses:` pinned
  to the SHA the repo already pins; `persist-credentials: false`; no `secrets.`; no `${{` inside
  `run:`; a timeout on every job; `native-linux` has no path condition and `native-windows` has
  exactly the one above; `ci.yml` gained exactly one job, which only calls this file. (7)
  `test_deploy_approval_gate.py` is green unchanged (the proof is no production workflow) and zizmor
  reports no finding. (8) `python.pin` holds exactly the two stages; `pilot` names a `python.org` URL
  ending `-embed-amd64.zip`; each stage has a sha256. (9) The run's summary JSON (durations per job
  included) is copied to `native/ci/results/C4-01/` and the three measured durations are in
  `native/ci/README.md`.
- **Failing tests** `native/tests/test_stack_lock.py::test_every_entry_is_hashed_and_the_recorder_closure_imports`
  (imports `torch`, `av`, `pyarrow`, `cv2`, `pupil_apriltags`, `lerobot.datasets.lerobot_dataset`,
  `aiohttp`, `cryptography`; asserts `av.codec.Codec('libx264','w')`; red today: no lock) and
  `RAS/tests/test_native_proof_workflow.py::test_ci_calls_the_one_proof_workflow` (red: no file).
- **Evidence I have.** On this host the server suite on Python 3.12.13 / numpy 2.2.6 / OpenCV 4.13.0
  ran 4 217 passed, 53 failed, 13 skipped, 14 errors; **none of the failures is a numpy-2 or OpenCV
  result** (28 × missing `cryptography`, 15 × the host's LeRobot is 0.5.2 not 0.5.1, 20 × the owner's
  then uncommitted `test_autocal_service.py` work) — CONFIRMED, so numpy 2 is PLAUSIBLY clean; the
  proof run on the real lock decides. Wheels for every pin named above exist for cp313 `win_amd64`
  (CONFIRMED, P35).
- **risk** high · **lenses** correctness, delivery, regression
""")

d.replace_section('C4-01b', """## C4-01b — (merged into C4-01 in revision 4)
Owner R13 (2026-11-28) reversed Q-C8: the proof workflow is on `main` from C4-01, as ONE workflow file
that `ci.yml` calls. There is no separate package, no source file under `native/ci/` and no copy to
hold equal; `OWNER-CI-REASK` is gone. The id is kept here only so that older references resolve.
""")

# ---------- C4-02 ----------
d.rep("""  `download` mode of `/huggingface/control` (it answers one German refusal) and MyModels' robot
  download (RC-11); the OMX joystick subscription and `handle_joystick_trigger`.""",
"""  `download` mode of `/huggingface/control` (it answers one German refusal) and MyModels' robot
  download with its banner and toast, the dead `start_inference` case of `useRosServiceCaller.js`, and
  a guard around the one unguarded `navigator.clipboard` call (RC-11 as revision 4 completed it,
  F-15); the OMX joystick subscription and `handle_joystick_trigger`.""")
d.rep("""- **acceptance** (1) `test_wire_inventory.py`: the set of service and topic names the package serves
  (AST over `_init_ros_service`, `Communicator.init_services`, `DatenService._wire_ros`, every
  `create_publisher`) equals the set React names (resolved from `MGR/src`, non-test) plus the arm-side
  six plus an allowlist that holds exactly `/huggingface/control` (kept, refuses download) and
  `/leader/joint_trajectory`.""",
"""- **acceptance** (1) `test_wire_inventory.py`: the set of service and topic names the package serves
  (AST over `_init_ros_service`, `Communicator.init_services`, `DatenService._wire_ros`, every
  `create_publisher`) equals the set React names (resolved from `MGR/src`, non-test), with these
  NAMED exceptions (F-17; without them the equality cannot hold on the real tree): **relative names are
  resolved first** (`create_publisher(Empty, 'heartbeat', …)` is `/heartbeat`, Appendix 1 A1 rule 6);
  **config-made topics** (the camera and joint topics `Communicator` creates from the profile's YAML)
  are read from `SRV/config/*.yaml`, not from literals; **SEVEN names React uses are served by the arm
  and camera side, not by the package** (`/edubotics/activate`, `/edubotics/activation_state`,
  `/edubotics/scene_camera_profile`, `/edubotics/tower_state`, `/joint_states`,
  `/scene/image_raw/compressed`, `/gripper/image_raw/compressed` — CONFIRMED, P43; the test derives
  them from the files of `edubotics_sources.py` and fails when the set changes); and an allowlist that
  holds exactly `/huggingface/control` (kept, refuses download), `/leader/joint_trajectory`, and
  `/collision_flag` (published by the OMX collision monitor, named by React nowhere; it leaves the
  list with C7-07). The test passes on the real tree after this package's removals — a statement the
  coder proves by running it, not by narrowing it.""")

# ---------- C4-03 ----------
d.rep("""(5) JSON → message refuses a wrong
  type and an unknown field with the two texts of Appendix 1 A5 rows 3 and 4.""",
"""(5) JSON → message refuses a wrong
  type and an unknown field with the two texts of Appendix 1 A5 rows 3 and 4. (6) Assigning an
  attribute a message type does not have raises `AttributeError`, as rclpy's `__slots__` classes do
  (a misspelt field must fail in the engine as it fails under ROS); scenario r20 records it.""")

# ---------- C4-04 ----------
d.rep("""  recorder `native/tests/differential/record_reference.sh`, the checked-in reference fixtures, and the
  job `compat-differential` in `native/ci/native-proof.yml`.""",
"""  recorder `native/tests/differential/record_reference.sh`, the checked-in reference fixtures, and the
  job `compat-differential` in `.github/workflows/native-proof.yml`. New in revision 4 (Appendix 1 A1
  rules 3, 5 and 6, A3 R14 and R22): the logger and its sink rule, relative-name resolution with
  scenario `r22_name_resolution`, the surface scan over the server package AND every file of
  `edubotics_sources.py`, `rclpy.impl.implementation_singleton` for `ros_shutdown.py`, the corrected
  shutdown scenario `r14_spin_ends_on_shutdown`, and `edubotics_proc/win_timing.py`.""")
d.rep("""  `native/tests/test_compat_isolated.py`, `native/tests/test_node_file_is_where_tests_expect.py`,
  `native/ci/native-proof.yml` (job `compat-differential`; plus its copy if C4-01b has landed)""",
"""  `native/tests/test_compat_isolated.py`, `native/tests/test_node_file_is_where_tests_expect.py`,
  `native/tests/fixtures/shim_callers.json`, `native/engine/edubotics_proc/__init__.py` and
  `win_timing.py`, `native/tests/test_win_timing.py`, `.github/workflows/native-proof.yml` (the job
  `compat-differential` only)""")
d.rep("""- **acceptance** Every row of Appendix 1 A3 marked "differential" passes on ubuntu, `windows-2025` and
  macOS; the reference fixtures carry the image digest; `test_runtime_surface.py` finds no attribute
  call on a shimmed name that the runtime lacks;""",
"""- **acceptance** Every row of Appendix 1 A3 marked "differential" passes on ubuntu, `windows-2025` and
  macOS, r22 and the corrected r14 included (r14's reference side is judged by the package's own
  `ros_shutdown.ended_by_shutdown`: real rclpy may raise `RCLError` on a shutdown, the runtime must
  RETURN); the reference fixtures carry the image digest and the reference's rosbridge version;
  `test_runtime_surface.py` finds no attribute call on a shimmed name that the runtime lacks, over the
  server package and every file of `edubotics_sources.py`, and writes `shim_callers.json`; a logger call
  with a keyword option raises `TypeError`, a DEBUG record is dropped, 3 000 records logged while
  `stderr` is not read block nobody and are reported as one overflow line;""")
d.rep("""- **Default / alternative.** Default timer wait: one scheduler thread per executor, `time.monotonic()`
  deadlines, `time.sleep` slices, `timeBeginPeriod(1)` and the power-throttling opt-out set by the
  robot tier at start. If S11 shows the bar is missed: a high-resolution waitable timer through
  `ctypes` behind the same `runtime/timer.py::_wait_until`.""",
"""- **Default / alternative (rewritten, F-16).** Default timer wait: one scheduler thread per executor,
  `time.monotonic()` deadlines, and `time.sleep` as the ONLY pacing wait — on CPython 3.13 it already
  is a high-resolution waitable timer on Windows (PLAUSIBLE, CPython's documentation), so revision 3's
  "alternative" was the default. `timeBeginPeriod(1)` is NOT redundant: every wait that is not
  `time.sleep` (`Condition.wait(timeout)`, lock and socket timeouts — what an executor is made of)
  still follows the PROCESS's timer resolution. It and the power-throttling opt-out are per process,
  so `edubotics_proc/win_timing.py::apply()` is called at the start of the robot tier and of the
  capture process (the arm link sets its own, SPEC-B §8.2), and `test_win_timing.py` reads the
  effective state back (`GetProcessInformation(ProcessPowerThrottling)`, the timer resolution) on the
  Windows leg. Windows 11 does not honour a raised resolution for a window-owning process that is
  minimised or occluded (PLAUSIBLE, Microsoft): none of the three processes owns a window, and
  `SCHOOL-PC` measures the tick jitter with the app's window minimised and the laptop on battery.
  If S11 shows the bar is missed: a dedicated deadline thread per periodic lane that only sleeps, plus
  a raised priority class for the robot tier, behind the same `runtime/timer.py::_wait_until`.""")
d.save()
