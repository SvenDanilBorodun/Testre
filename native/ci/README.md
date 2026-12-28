# native/ci — the native app's proof in CI (spec C, C4-01)

`.github/workflows/native-proof.yml` proves the native stack on every pull request and push that
`ci.yml` runs for (its one job `native-proof` calls the file; owner R13 pre-approved exactly that
edit). The file keeps its three jobs: later packages add tests under
`native/tests` and extend the scripts here, never a job, a step or a path
(`robotis_ai_setup/tests/test_native_proof_workflow.py` pins them; a change is the owner's,
`OWNER-CI-EDIT`).

| Job | Runs | What |
|---|---|---|
| `changes` | always | `git diff --name-only` against the merge base: `windows` (R13's two paths `native/**` and `physical_ai_tools/physical_ai_server/**`), `packaging` (`native/packaging/**`, `python_locks.sh`, the uv pins), `differential` (C4-04's reference re-check: the runtime, the shim, the rosbridge subset, `native/tests/differential/`, the fixtures `native/tests/fixtures/rclpy_reference/`, `test_differential.py`, `test_reference_drift.py`, `native/engine/edubotics_idl/`). An unknown base turns all three on; a dispatch too. |
| `native-linux` | always, as six parts side by side, each on its own runner: `server`, `native-1` to `native-5` | Every part: CPython `python.pin`'s version from actions/setup-python, a fresh venv with `requirements-engine.linux.lock` and `requirements-test.linux.lock` (`--require-hashes --only-binary :all: --no-deps`, pip `--isolated`, PyTorch's CPU index as an extra index). Part `server`: `physical_ai_tools/physical_ai_server/test` (in parallel, the tower guard's runtime budget alone after it). Parts `native-1` to `-5`: a fifth of `native/tests'` files each; behind the first the cross-version fence (`native/tests/fence/`) in a venv of its own: `requirements-reference-lerobot051.linux.lock` on the runner image's CPython 3.12. |
| `native-windows` | `windows == 'true'`, every dispatch, every `spike/c-**` push, as seven parts side by side: `server-1`, `server-2`, `native-1` to `native-5` | Every part: `prepare_windows_leg.ps1` (the one administrator step), `native/packaging/stage_base.ps1` (python.pin's base, verified, with the engine and test sites, exactly as the product stages it). Then, on THAT interpreter and as a freshly created local standard user through `run_proof_as_standard_user.ps1`: parts `server-1` and `-2` half of the server suite's files each (behind the first, report-only, the tower guard's budget); parts `native-1` to `-5` a fifth of `native/tests'` each. |

Both legs set `EDUBOTICS_REQUIRE_PUPIL=1` (a lost detector fails) and `EDUBOTICS_NATIVE_STACK=1`,
the one switch under which `physical_ai_tools/physical_ai_server/test/conftest.py` applies
`native/tests/platform_skips.json` (anywhere else, python-tests and the WSL images included, it
changes nothing): every skip of the server suite is then an entry, or an import its `import_skips`
names (ROS: `cv_bridge`, `sensor_msgs`), and every `must_run` module a run covers runs at least one
test (none today: `test_chunk_engine_parity.py`, acceptance 3, moved with C5-00 into the Linux leg's
fence step, `native/tests/fence/`, which has the LeRobot the cloud runs). A predicted failure is a strict `xfail` entry:
it runs, and one that passes fails the run; only a test that would hang the leg or kill its worker
is a `skip` entry, which runs nothing (the conftest's docstring defines the four kinds). Each leg
calls pytest with exactly the options `test_native_proof_workflow.py` pins: no `-m`, `-k` or
`--deselect` beyond the tower budget's, and the part.

## The parts

`--proof-part=native-2` (an option of both suites' conftests, `native/tests/tools/proof_parts.py`) runs one part of a
root. Whole files are dealt out, the longest first and each to the part that has the least so far, by the seconds in
`native/tests/proof_times.json`; the same file says how many parts a suite has on each leg. **A new test needs no entry
anywhere**: a file without a time counts as five seconds and is dealt out like every other.
`native/tests/test_proof_parts.py` collects the whole suite and each of its parts on each system, every run, and holds
that every test is in exactly one.

**When the parts have drifted apart** (one takes minutes longer than the others, or a run says „Raise a bound“), take the
times of the last runs, the worst of each file counts:

    for run in <run> <run>; do gh run download $run -D runs/$run -p 'native-proof-*'; done
    python3 native/tests/tools/proof_parts.py runs/*

It prints what each part will have to do. For another number of parts change `parts` there and the matrix in the
workflow; `test_native_proof_workflow.py` holds the two together.

**A file named on the command line runs whatever the part.** So a spike that wants to see two files on Windows changes
`'native/tests'` in the step into their paths, as before, and the matrix into `part: [native-1]`, or the same two files run
on five machines. Its artifact is then `native-proof-windows-native-1`.

## Scripts

| Script | Runs as | What |
|---|---|---|
| `prepare_windows_leg.ps1` | the runner's administrator | switches Windows' long paths off, as on a school PC (GitHub's image has them on; a program reads the switch when it starts, so this comes first), creates `C:\ebproof` (`stage`, `results`, `work`, `evidence`) with its own ACL (Administrators and SYSTEM full, Users read) and writes `evidence\windows-leg.json`, which `native/tests/test_stack_lock.py` reads as the standard user (only the native tests' step names it: without it they fail, they never skip). It also makes two standard users for a moment and lets each try what it can do to the other's calibration (`tests/tools/kit_acl_probe.py`, owner R17); `kit_probe` in the same file, judged by `test_kit_acl_two_accounts.py`. Later packages extend it for what else needs administrator rights before the standard-user run. |
| `run_proof_as_standard_user.ps1` | the runner's administrator, for one command | creates the local standard user `ebproof1` (random password, masked, never on a command line), runs the command through a password-logon scheduled task (RunLevel Limited, normal priority) via a generated `.cmd` launcher that first runs `probe_stage.py` with the command's own interpreter and flags (exit 122, the command never run, when that account cannot read a file on the stage's `sys.path` or `-m NAME` resolves only to an unreadable package), prints its log, returns its exit code and deletes the user, its profile, its processes and the task. A command that took over half of its bound leaves the notice „Raise a bound“ (below). Spec B's `native/spikes/windows/run_as_standard_user.ps1` runs spike groups only (main spec §3.1: "C writes native/ci/run_as_standard_user.ps1"); this is that script, under its own name so the two never shadow each other. |
| `probe_stage.py` | the standard user, before every command | walks every directory and opens every file on `sys.path` and, for `-m NAME`, looks NAME and its `__main__` up without importing them; names the first 20 paths it cannot read. Standard library only, so it runs where pytest itself cannot be read (run 49098577330). |
| `run_as_pupil.ps1` | the runner's administrator, for one command of `native-build.yml` (C7-01) | makes the local standard user `ebpupil` with a profile of its own and starts the command on the desktop the runner is logged on to (`Start-Process -Credential`), where the app's window can open; `-NoNetwork` lets nothing of that account out through Windows' firewall and proves it with a connection of its own first; `-Keep` leaves the account for the next step |
| `read_setup_log.py` | anybody | an installation's log without its five lines for each file, and how long unpacking and self-test took |

## A proof run

A pull request's own run (the Windows leg when it touches the two paths), a push of the package
head to `spike/c-<package>-<yyyymmdd>-<n>` (both legs; never a pull request from it), or a
`workflow_dispatch` (both legs, the reference re-check included). Each job uploads
`native-proof-changes` or `native-proof-<linux|windows>-<part>` (kept 7 days; all
of Windows: `gh run download <run> -p 'native-proof-windows-*'`, a folder each): `summary-<job>.json` (schema
`edubotics-native-proof-summary/1`: the job's seconds, the `changes` outputs, `stack` — the
interpreter's implementation, version, build and compiler and the `pupil-apriltags` version, one
probe on both legs — and per suite the tests, failures, errors, skips and seconds of its JUnit
file), the JUnit files and, on Windows, the
logs, `stage.json`, the prepare step's evidence and the server suite's diagnostics. Copy the
summaries to `native/ci/results/<package>/` in the package's follow-up commit.

**The diagnostics** (`server-diagnostics/` and `budget-diagnostics/`, Windows only): the Windows
leg sets `EDUBOTICS_PROOF_DIAGNOSTICS` for its two server-suite steps, and the server suite's
conftest (only with `EDUBOTICS_NATIVE_STACK=1` too) then writes, as the run goes, `failures.txt`:
the timeline (the session started, all N tests finished, the test loop ended, the session
finished, pytest unconfigured, each with its seconds since the start) and every failure, error,
unexpected pass and refused skip the moment its report arrives, with its traceback's head and tail.
Once a process's tests are done it writes `session-end-<controller|main|gwN>.txt`: its threads, its
child processes and then, every 30 s until it ends, every thread's stack. So a run the runner stops
at its bound (run 49104414649: the dots to [100%], no summary) still says what failed and where it
waits: the timeline's last line names the stage, the newest stack the call. A test's child
interpreter gets its import path in its own code (`physical_ai_tools/physical_ai_server/test/child_path.py`),
never through PYTHONPATH, which the staged interpreter's `._pth` makes it ignore.

**A test that never ends** is ended from outside on Windows (`native/tests/tools/hang_guard.py`): the log then holds
every thread's stack and „… ran longer than … s (a wait that never ends)“, and the step is red with exit code 9 or, under
pytest-xdist, with „worker … crashed while running …“.

## Budget (R13)

Every bound is at least twice its worst measured time on the runner it runs on (owner rule,
2026-12-13). The comment beside each in the workflow names that time and its run in one form, which
`test_native_proof_workflow.py` reads and holds the bound to.

**When to look again: a run says it.** A step on Windows that took over half of its bound
(`run_proof_as_standard_user.ps1`), or a part on Linux over half of its job's (the run summary),
leaves the notice „Raise a bound“ at the run and stays green. Then raise the bound to twice the new
time or more, and put that time and its run into the comment. A part within 15 minutes of its bound
is still a finding for the owner (R13).

| Bound | Worst measured | The notice comes from |
|---|---|---|
| `changes` 5 min | 17 s (run 51526291983) | — |
| `native-linux` 90 min | `server` 2 301 s (run 51674203868); one of three native parts 2 948 s (run 52122896872), so there are five: 2 066 s by the table, not measured yet | 2 700 s |
| Windows, half of the server suite 4 200 s | 1 570 s (run 51727615085) | 2 100 s |
| Windows, a fifth of `native/tests` 5 400 s | a third took 3 655 s (run 52122896872), so there are five: 2 264 s by the table, not measured yet | 2 700 s |
| Windows, tower budget 900 s | 34 s (run 51496545916) | 450 s |
| `native-windows` 100 min | the steps' bounds and twice the other steps: 5 864 s | — |

The measured times are the worst since 2026-12-20, GitHub's own for each step (a whole job on
Linux). A machine is faster or slower than the next by a fifth and more: the native tests took 4 517 s in one run on Windows
(51711727596) and 5 329 in another, on three machines (51727615085). Two kinds are left out: the server suite of run 51196275383, which stood at 99 % until its old
bound of 4 200 s, a hang and not a slow runner; and the `spike/c-*` branches, which run something else
under a step's name (run 51652113121: the native tests, 4 822 s, as the „server suite“). The arm bridge
is in these times. To come are the simulated arm on Windows (144 s, run 51608759306), the recorder's
smokes (225 s) and the code smoke (its own run 333 s, 51585313086: one file, so one part gets it whole until the files are
dealt anew, and the notice has room for it); the board updates are not measured on Windows yet.

The sandbox's search for places a program can write (2026-12-25) took 109 s (run 51699293901), 59 to
82 s before: the machine's keys whole for the first time (650 018 in 24 s, it may have 300), sixty
seconds of folders, the rest from inside the container. On a machine so slow that a search has seen
too little it goes on for up to five times as long; the slowest of 55 runs would have needed 36 s more.

The simulated arm (2026-12-24) adds about 144 s to the native tests on Windows, the worse of two runs (51608759306): the arm
link's own 26 modules 125 s (two at once, each in a process of its own; 90 s in run 51604829693), its five tests on a serial
line 12 s, the board's vectors 7 s. On Linux only the serial line is new, about 13 s: the modules and the vectors run there in
ci.yml's native-tests, and nowhere twice.

`-n auto` gives the Windows runner two workers for the server suite, psutil's physical cores of its
4 vCPUs; the suite stays on them, since its timing tests (the wiring budget's 1.5 s of process time
failed at 1.54 s under python-tests' 4 workers, run 48978299539) would share a core's two threads.
`native/tests` runs in one process: a user has one AppContainer profile, one kit folder and one
station, and the sandbox's tests judge what a program leaves in that profile for the next one. That is
why the native tests are split over machines and never over workers.

Measured on a workstation, not on a runner (2026-12-12, Apple M5 Pro, 8 xdist workers, the
workstation venv of `make_dev_venv.sh`): the server suite on the native stack as the Linux leg runs
it 246 s (4 777 passed, 3 skipped, 0 failed), the tower budget alone 4 s, `native/tests` 10 s. What the legs will hold by the end of Phase 6 (estimates, spec C, C4-01): the
recorder and Daten smokes on the native stack, about 6 minutes on each leg (C4-05b, C5-08); the
code end-to-end smoke as a standard user, about 4 on the Windows leg (C6-04); the reference
re-check, about 10 on the Linux leg and only when its files change (C4-04). Each of those
packages writes its measured minutes here.

C4-04, measured on the same workstation (2026-12-14, the reference image already local, its amd64 code
emulated): `native/tests/test_differential.py` (30 scenarios under the runtime) 37 s, the whole of `native/tests`
88 s; `record_reference.sh` (every scenario, `rclpy_api.json` and r20 in the image) 66 s, and
`test_reference_drift.py` with `EDUBOTICS_REFERENCE_CHECK=1`, which records the same into a temporary directory,
65 s. The pull of the 7.2 GB image before it, the bulk of the re-check on a runner, is not measured yet: the
first proof run with `EDUBOTICS_REFERENCE_CHECK=1` measures it and replaces this sentence.

C4-05b, the recorder and Daten smokes (`native/tests/smokes/test_recorder_and_daten_smokes.py`, each test's
`seconds` property; 2026-12-14). On the workstation (Apple M5 Pro, the dev venv): the recorder smoke 125 s (17
scenarios, native mode) and the Daten smoke 15.5 s alone, 152 s and 22.5 s inside the whole of `native/tests`,
which took 458 s with them and 194 s before. In Docker `python:3.13.18-slim-bookworm` with the hash-checked
Linux locks installed as the Linux leg installs them, linux/amd64 emulated on that workstation with 7 GB: 388 s and
26 s under a 2-CPU quota (the slowest runs, which the tests' bounds of 900 s and 300 s double and more), 258 s and
20 s pinned to two cores; linux/arm64 on eight cores, the whole of `native/tests` with them: 134 s and 13 s. So the
smokes add about 3–7 minutes to the Linux leg, which took 24.9–34.6 minutes on `main` before them (runs
49287394891, 49324538120, 49367904649: the server suite 20–28 minutes, `native/tests` 2.0–5.7). The first proof run
measures them on a runner and replaces this estimate; a leg past 45 minutes is the owner's finding (R13). The
Windows leg runs them since C5-08: the recorder smoke 170 s and the first five resume tests 55 s in run 51401943431.

C5-00, the cross-version fence step (2026-12-22), run as the workflow has it in the trainer's base image, linux/amd64
emulated on the workstation with 4 CPUs: 7 min 35 s, of which the training 103 s, the server package's LeRobot tests on
0.5.1 80 s and the install most of the rest. On a runner (run 51042365273) the step took 3 min 20 s and the Linux leg
44 min 26 s, 34 s below the line at which it is the owner's finding (R13); the server suite alone was 7.5 minutes slower
than in the last run on `main`. The step is the leg's last one: a leg that runs into its bound is red without it.

**How the legs came to their parts.** The Linux leg runs its two suites side by side since 2026-12-22, when it had come
past R13's 45 minutes (50 min 49 s in run 51071734363), the Windows leg since 2026-12-24 (up to 79 minutes before). A day
later everybody waited for the native tests alone: 78 minutes on Windows and 72 on Linux in run 51711727596, every other
job under 40. No file of them took more than seven, so they were dealt out to three machines on each system, and
Windows' server suite, the next in the way with 39 minutes, to two. Since 2026-12-27 there are five: with the arm's long
files one of three took 61 minutes of its 90 on Windows, and the leader arm's are still to come. Nothing was dropped or thinned, and a part that fails
does not stop the others. Each part installs or stages for itself: about three minutes on Windows, one on Linux.
**GitHub gives none of its places to the longest job first.** About twenty run at once; which waiting one is next has no
order (run 51720754693). A short job holds a place for a minute at most, so it does not hold a long one back.
