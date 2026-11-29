"""Finding 6 of the independent check: the proof workflow is written once (C4-01); later packages add tests, never jobs."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
a = Doc('SPEC-C-appendix-wp-phase4-5.md')

a.rep("""  - job `native-linux` (ubuntu, **every** pull request): the engine and test locks on Python 3.13,
    `SRV/test` and `native/tests`, the real-detector tests;
  - job `native-windows` (`windows-2025`; **only** when the pull request touches `native/**`,
    `physical_ai_tools/physical_ai_server/**`, `physical_ai_tools/physical_ai_interfaces/**`, the
    smoke scripts or the workflow file; always on a push to `main`, a dispatch and a spike push): it
    stages the `pilot` base exactly as C7-01 will (the embeddable zip verified against `python.pin`,
    `site\\` filled with `pip --target` from the two locks) and runs `SRV/test` and `native/tests` with
    THAT interpreter, as a standard user through spec B's
    `native/spikes/windows/run_as_standard_user.ps1`; when `packaging` is true or `bases: both` it
    runs a second time on the `signed` base;
  - later packages add their jobs to the same file (`compat-differential` C4-04,
    `native-smokes-linux` C4-05b, `native-smokes-windows` C5-08, `native-code-e2e-windows` C6-04).
""",
"""  - job `native-linux` (ubuntu, **every** pull request): the engine and test locks on Python 3.13,
    then exactly two test roots, `SRV/test` and `native/tests` (the real-detector tests among them).
    When `changes.differential` is true, and on a dispatch, the job sets
    `EDUBOTICS_REFERENCE_CHECK=1`: C4-04's reference re-check, which pulls the pinned reference image,
    is a test under `native/tests` that runs only then;
  - job `native-windows` (`windows-2025`; **only** when the pull request or push touches `native/**`
    or `physical_ai_tools/physical_ai_server/**` — R13's two paths and nothing more —, and always on
    a dispatch and on a spike push): `native/packaging/stage_base.ps1 -Base pilot` stages the base
    exactly as C7-01 will (the embeddable zip verified against `python.pin`, the site directories
    filled with `pip --target` from the locks), and the same two test roots run with THAT
    interpreter, as a standard user through spec B's
    `native/spikes/windows/run_as_standard_user.ps1`; when `packaging` is true or `bases: both` it
    runs a second time on the `signed` base.

  **The file is written ONCE, here, and keeps exactly these three jobs** (R13 pre-approves exactly
  this edit; the independent check of revision 4 found that „later packages add their jobs" went
  beyond it). Later packages add TESTS and extend SCRIPTS, never the workflow: the smokes on the
  native stack (C4-05b, C5-08), the code end-to-end smoke (C6-04) and the reference re-check (C4-04)
  are tests under `native/tests/` that the two roots already collect (a marker selects the leg and
  the standard-user run); the capture and host site directories (C4-10, C4-12) are staged by
  `stage_base.ps1`. `test_native_proof_workflow.py` pins the job list, every job's step names, the
  path condition and the timeouts, so a later edit of the file cannot happen by accident — and it
  needs the owner (`OWNER-CI-EDIT`). A pull request that changes only `physical_ai_interfaces/**`, a
  smoke script or the workflow file does not start the Windows leg; the Linux leg, which collects the
  same tests, runs for every pull request.
""")
a.rep("""  30 billed minutes more than today; one that does, about 130. The first three runs' measured durations
  replace these numbers in `native/ci/README.md`; if `native-linux` passes 45 minutes there, the
  server suite is split into two xdist shards (two jobs, no test dropped).""",
"""  30 billed minutes more than today; one that does, about 130. The first three runs' measured durations
  replace these numbers in `native/ci/README.md`. **What the legs will hold by the end of Phase 6, so
  that the owner sees the whole cost now** (ESTIMATES): the recorder and Daten smokes on the native
  stack, about 6 minutes on each leg (C4-05b, C5-08); the code end-to-end smoke as a standard user,
  about 4 on the Windows leg (C6-04); the reference re-check, about 10 on the Linux leg and only when
  the runtime, the rosbridge subset or the differential files changed (C4-04; most of it is the image
  pull). Each of those packages writes its measured minutes into `native/ci/README.md`. A leg that
  comes within 15 minutes of its timeout is a finding for the owner: splitting it into shards is a
  workflow edit (`OWNER-CI-EDIT`), not something a package does.""")
a.rep("""  `native/packaging/make_dev_venv.sh`, `.github/scripts/python_locks.sh`,
  `.github/workflows/native-proof.yml` (new), `.github/workflows/ci.yml` (the ONE job `native-proof`),""",
"""  `native/packaging/make_dev_venv.sh`, `native/packaging/stage_base.ps1` (new: the base interpreter
  and the engine's site directory; C4-10 and C4-12 add their site directories, C7-01's `build.ps1`
  calls it), `.github/scripts/python_locks.sh`,
  `.github/workflows/native-proof.yml` (new), `.github/workflows/ci.yml` (the ONE job `native-proof`),""")
a.rep("""`run:`; a timeout on every job; `native-linux` has no path condition and `native-windows` has
  exactly the one above; `ci.yml` gained exactly one job, which only calls this file.""",
"""`run:`; a timeout on every job; the file has exactly the three jobs `changes`, `native-linux` and
  `native-windows`, each with exactly the pinned list of step names; `native-linux` has no path
  condition and `native-windows` has exactly the one above (`native/**`, the server package);
  `ci.yml` gained exactly one job, which only calls this file.""")

# C4-04
a.rep("""recorder `native/tests/differential/record_reference.sh`, the checked-in reference fixtures, and the
  job `compat-differential` in `.github/workflows/native-proof.yml`. New in revision 4""",
"""recorder `native/tests/differential/record_reference.sh`, the checked-in reference fixtures, and the
  reference re-check `native/tests/test_reference_drift.py` (Appendix 1 A6: it runs only with
  `EDUBOTICS_REFERENCE_CHECK=1`, which the Linux leg of C4-01's workflow sets when the pull request
  touched the runtime, the rosbridge subset or the differential files; the workflow is not edited).
  New in revision 4""")
a.rep("""`win_timing.py`, `native/tests/test_win_timing.py`, `.github/workflows/native-proof.yml` (the job
  `compat-differential` only)""",
"""`win_timing.py`, `native/tests/test_win_timing.py`, `native/tests/test_reference_drift.py`,
  `native/ci/README.md` (the measured minutes)""")

# C4-05b
a.rep("""the server package only (CONFIRMED) and runs unchanged. Add the job `native-smokes-linux` to
  `.github/workflows/native-proof.yml` (ubuntu, the native lock, `HF_HUB_OFFLINE=1`; it runs with
  `native-linux`, on every pull request). The smoke's shutdown child""",
"""the server package only (CONFIRMED) and runs unchanged. Both run in CI as a TEST,
  `native/tests/smokes/test_recorder_and_daten_smokes.py` (it starts each script in a child
  interpreter with `HF_HUB_OFFLINE=1` and asserts exit code 0 and the scenario list in the JSON line):
  it is under `native/tests`, so the Linux leg of C4-01's workflow collects it on every pull request
  and the workflow is not edited. The smoke's shutdown child""")
a.rep("""- **files.may** `.github/scripts/record_fsm_smoke.py`, `.github/workflows/native-proof.yml` (the one
  job), `native/tests/test_smoke_modes.py`""",
"""- **files.may** `.github/scripts/record_fsm_smoke.py`, `native/tests/smokes/test_recorder_and_daten_smokes.py`,
  `native/tests/test_smoke_modes.py`, `native/ci/README.md` (the measured minutes)""")
a.rep("- **risk** medium (tests and a CI definition; no product code) · **lenses** correctness, regression, delivery",
      "- **risk** medium (tests; no product code, no workflow edit) · **lenses** correctness, regression, delivery")

# C5-08
a.rep("""- **Summary.** The native modes of both smokes exist since C4-05b (Linux). Add the job
  `native-smokes-windows` to `.github/workflows/native-proof.yml` (with `native-windows`' path
  condition): it runs `record_fsm_smoke.py`
  (`EDUBOTICS_SMOKE_RUNTIME=native`) and `daten_smoke.py` as a local standard user through spec B's
  `native/spikes/windows/run_as_standard_user.ps1`, now that the portability layer (C5-05) and the
  memory token (C5-06) make them runnable there. Add the stop-budget test.""",
"""- **Summary.** The native modes of both smokes exist since C4-05b (Linux), as the test
  `native/tests/smokes/test_recorder_and_daten_smokes.py`. This package removes that test's Windows
  entry from `platform_skips.json`, so the Windows leg of C4-01's workflow — which already runs
  `native/tests` as a local standard user through spec B's
  `native/spikes/windows/run_as_standard_user.ps1` — runs `record_fsm_smoke.py`
  (`EDUBOTICS_SMOKE_RUNTIME=native`) and `daten_smoke.py` there, now that the portability layer
  (C5-05) and the memory token (C5-06) make them runnable. The workflow is not edited. It also runs
  the stop-budget test (created by C4-08a) on Windows.""")
a.rep("""- **files.may** `native/ci/run_as_standard_user.ps1` (only if spec B delivers none),
  `.github/workflows/native-proof.yml` (the one job), `native/tests/test_stop_budget.py`;""",
"""- **files.may** `native/ci/run_as_standard_user.ps1` (only if spec B delivers none),
  `native/tests/smokes/test_recorder_and_daten_smokes.py`, `native/tests/platform_skips.json`,
  `native/tests/test_stop_budget.py`, `native/ci/README.md` (the measured minutes);""")
a.rep("- **testCommands** T-WIN (`native-smokes-windows`); on ubuntu the two commands of C4-05b",
      "- **testCommands** T-WIN; on ubuntu the two commands of C4-05b")
a.rep("""- **acceptance** Both smokes exit 0 as a non-admin user on `windows-2025`; the job fails when the
  process token is elevated (it asserts `IsUserAnAdmin() == False` first); the shutdown twins load
  exactly the two saved episodes and leave no crash marker; `test_stop_budget.py` holds node 30 s <
  robot-tier kill 40 s < station stop 120 s.
- **Failing test** the job itself (red until C5-05).""",
"""- **acceptance** Both smokes exit 0 as a non-admin user on `windows-2025`; the test fails when the
  process token is elevated (it asserts `IsUserAnAdmin() == False` first); the shutdown twins load
  exactly the two saved episodes and leave no crash marker; `test_stop_budget.py` holds the chain of
  C4-08a on Windows too (node 30 s < `ROBOT_TIER_STOP_BUDGET_S` 40 s < `STATION_STOP_BUDGET_S` 120 s
  < `STATION_PARENT_GONE_BUDGET_S` 130 s).
- **Failing test** `native/tests/smokes/test_recorder_and_daten_smokes.py` on the Windows leg (red
  until C5-05; its `platform_skips.json` entry names this package).""")

# C4-10 / C4-12 workflow mentions
a.rep("`.github/workflows/native-proof.yml` (the Windows leg builds and uses the capture site)",
      "`native/packaging/stage_base.ps1` (the capture site directory; the workflow is not edited)")
a.save()

b = Doc('SPEC-C-appendix-wp-phase6-7.md')
b.rep("""two containers), add the job `native-code-e2e-windows` (standard user) to
  `.github/workflows/native-proof.yml`, and write""",
"""two containers), run it in CI as the test `native/tests/smokes/test_code_e2e_smoke.py` (the Windows
  leg of C4-01's workflow runs `native/tests` as a standard user already; the workflow is not
  edited), and write""")
b.rep("- **files.may** `.github/scripts/code_e2e_smoke.py`, `.github/workflows/native-proof.yml` (the one job),",
      "- **files.may** `.github/scripts/code_e2e_smoke.py`, `native/tests/smokes/test_code_e2e_smoke.py`, `native/ci/README.md` (the measured minutes),")
b.rep("- **testCommands** T-WIN (`native-code-e2e-windows`), T-NATIVE (`tests/test_four_conditions.py`)",
      "- **testCommands** T-WIN, T-NATIVE (`tests/test_four_conditions.py tests/smokes/test_code_e2e_smoke.py`)")
b.save()
