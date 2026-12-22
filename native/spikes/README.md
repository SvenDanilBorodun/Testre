# Windows spikes (spec B, B04 and B05)

What the native app needs Windows to do, measured on Windows as a **standard user** before anything
is built on it. Nothing here ships. Every spike writes one record
(`windows/schema/spike-record-1.json`); the records that count are committed under
`results/github/` and `results/schoolpc/`, and `DECISIONS.md` carries the decided fix for every
check that failed.

| Spike | Script | Measures | Where |
|---|---|---|---|
| S7 | `windows/s07_stack_imports.py` | the curated cp313 lock installs (hashes, wheels only), the recorder/Daten/cloud-client closure imports, libx264, LeRobot's own two-camera writer, and which modules block `record_fsm_smoke.py`; then gate B-S7-061 on a lock and venv of its own: LeRobot 0.6.1 installs, its closure imports, and it records with the recorder profile (`probes/recorder_061.py`) | GitHub (the school PC runs it to build the stack) |
| S8 | `windows/s08_install_size.py` | the stack's size, whole and with `torch/lib/*.lib` + `torch/include` stripped (S7's smoke re-run stripped) | GitHub |
| S9 | `windows/s09_paths.py` | `dataset_paths.confine` against Windows path shapes; pyarrow/PyAV under a 250-character root and umlauts | GitHub |
| S10 | `windows/s10_daten_concurrency.py` | `daten_smoke.py` with an `fcntl` stand-in; 2 × 200 dataset swaps while a foreign reader holds an mp4 and a parquet | GitHub + school PC |
| S11 | `windows/s11_timers.py` | timer jitter (3 primitives × 2 rates × 3 states), a 20 Hz timer beside a busy thread, one monotonic clock across processes (10 000 brackets), the full-pipe heartbeat, the pre-connected IPC (FX-E1) | GitHub + school PC (+ minimised window) |
| S12 | `windows/s12_session_cookie.py` | a loopback server's cookie against the same user and a second account; nobody takes or shadows its port | GitHub + school PC |
| S13a | `windows/s13_serial.py` | the CH343P without admin: driver, COM port, install policy, exclusive open | school PC (GitHub: the PC-side facts) |
| S16 | `windows/s16_msmf.py` | Media Foundation in the headless and the full OpenCV wheel; today's capture parameters on a real camera | GitHub + school PC |
| S1 | `windows/sandbox/s01_appcontainer_python.py` | CPython 3.13 in an AppContainer: the run pipe, `socket`/`ctypes`/`subprocess`, `sys.monitoring` work; loopback, the internet, the user's Documents and the engine process are refused; the start latency | GitHub + school PC |
| S2 | `windows/sandbox/s02_appcontainer_jvm.py` | the pinned Temurin 21 JDK (`sandbox/jdk.json`) in an AppContainer: `java` starts, `javac` compiles and reports real errors, the JIT runs, no PerfData/tmp failure | GitHub + school PC |
| S3 | `windows/sandbox/s03_job_limits.py` | Job Objects: the memory, process-count, CPU-rate and UI limits trip, a 30 Hz tick beside a capped load, nesting, kill-on-close | GitHub + school PC |
| S4 | `windows/sandbox/s04_code_rpc_pipes.py` | the server's code-RPC tests (`sandbox/s04_subset.json`) over named pipes through `sandbox/pipe_socket_adapter.py`, outside any container; `CODE_STOP_DEADLINE_S` holds | GitHub |
| S5 | `windows/sandbox/s05_escape_matrix.py` | the escape matrix (`sandbox/matrix.py`): eight attempts from inside the container and its job, an LPAC comparison | GitHub + school PC |
| S-J | `windows/sandbox/sj_jlink.py` | a jlinked runtime (`java.base,java.compiler,jdk.compiler`): its size; the runner's Java and `SmokeMain` inside the AppContainer | GitHub |

S13b and S13c need the `diag` firmware and are B03's bench scripts (`native/bench/`); S14 was dropped
(owner Q-C3). The sandbox spikes (B05) are spike results, never the product's rules: spec C's C6-02 and
C6-03 decide the product's sandbox (revision 7, seam SB2).

## How a spike runs

- **The interpreter** is pinned in `windows/stack/runtime.json` (python-build-standalone 3.13.18, the
  one base spec C pins; sha256 checked, unpacked with Windows' `tar.exe`). The stack spikes (S7–S10,
  S16) run their probes in a venv S7 builds from `windows/stack/spike-lock-cp313-win.txt` (S16 a
  second one from `capture-lock-cp313-win.txt`); S7's gate B-S7-061 builds its own,
  `stack/venv-061`, from `spike-lock-061-cp313-win.txt`. Regenerate the locks with the repository's
  pinned uv: `native/spikes/windows/stack/compile_lock.sh write` (`check` proves them current).
- **The standard user**: every spike's first check reads its own token (no Administrators group —
  enabled or deny-only — and Medium integrity). A run that is not a plain standard user writes a
  record the validator refuses.
- **On GitHub** `windows/run_as_standard_user.ps1 -Group <g>` (Windows PowerShell 5.1, elevated)
  creates `ebspike1` and `ebspike2` with random passwords (masked, never printed), runs each spike as
  `ebspike1` through a password-logon scheduled task with `RunLevel Limited` and `-Priority 4` (normal
  priority, as a student's own process; the default 7 is below normal and every child inherits it), a
  companion as `ebspike2` where `windows/groups.json` names one (S11's third process, S12's foreign
  account), and deletes users, profiles and tasks again. Before it, `spike_common.py gate-self-test` runs the
  same token reader as the runner's own elevated administrator and fails the job unless the gate
  refuses it (the negative control of the standard-user gate on real Windows). `windows/spike_common.py
  summarize` is the job's verdict; a passing spike that judged nothing (S13a without USB) reads
  `PASS (nothing judged …)`.
- **On a school PC** the owner runs `windows/schoolpc/run_all.ps1` as a standard user
  (`windows/schoolpc/README.md`). School-PC records never carry the account's or the computer's name
  (`school-standard-user`, `%USERPROFILE%`, `<computer>`).

## Running the GitHub spikes (the owner; main spec §3.4, decisions Q16 and Q18)

From `main` after round 1 has merged, clean tree, `<yyyymmdd>` today, `<n>` the attempt. First check
that the repository is still public: Actions minutes are free only then (a private repository bills
each Windows minute twice; one full attempt is up to 2 × (90 + 210) minute-equivalents).

```bash
git switch main && git pull --ff-only
git switch -c spike/platform-<yyyymmdd>-<n>
python3 native/spikes/github/stage_workflow.py .github/workflows/windows-spikes.yml
zizmor --no-progress --min-severity low .github/workflows/windows-spikes.yml
actionlint .github/workflows/windows-spikes.yml
git add .github/workflows/windows-spikes.yml
git commit -m "spike: enable the Windows spike workflow (never merge)"
git push -u origin spike/platform-<yyyymmdd>-<n>      # needs a token with the workflow scope
```

`stage_workflow.py` copies the draft and writes the repository's current pin of every action into the
copy (with its version comment), read from `.github/workflows/*.yml`: Dependabot updates those
workflows every week but never the draft, whose own SHAs may be stale and never run as written. It
refuses an action the repository does not pin, or pins with more than one commit (merge the open
Dependabot pull request first). Never copy the draft by hand.

Then the same for `spike/stack-…` and `spike/sandbox-…` (`spike/all-…` runs all three jobs).
**Never open a pull request from a spike branch** (it would wake supabase-migrate.yml's
branch-preview jobs). A public repository's Actions logs are public: the harness writes no school data
on a runner and masks the generated passwords. When a run ends, download its artifact
`spike-records-<group>` (kept 3 days) and **delete the spike branch at once** (a live workflow sits on
it). Copy each `<spike>.json` into `native/spikes/results/github/`, fill `DECISIONS.md`'s
observed-failures rows, run the audit and commit them in a follow-up pull request from `main`:

```bash
python3 native/spikes/windows/spike_common.py audit             # every failed check decided
python3 native/spikes/windows/spike_common.py audit --complete  # once every record is in
```

## Checking the workflow draft before a push

Lint a staged copy in a temporary directory (the repository's own `.github/workflows/` never holds
one outside a spike branch):

```bash
d=$(mktemp -d)
python3 native/spikes/github/stage_workflow.py "$d/.github/workflows/windows-spikes.yml"
(cd "$d" && zizmor --no-progress --min-severity low .github/workflows/ && actionlint .github/workflows/windows-spikes.yml)
```

zizmor at CI's pin (1.25.2, `ci.yml::actions-security`). `robotis_ai_setup/tests/test_native_spikes_*.py`
fence the draft, the staged copy and its pins, the PowerShell encoding, the record schema and the
spikes' logic; `test_native_spikes_sandbox.py` the sandbox spikes' tables, judgements, ctypes layouts and
the pipe adapter's socket semantics. S4's lock is `windows/sandbox/s04-lock-cp313-win.txt`
(`windows/sandbox/compile_s4_lock.sh write`, `check`, with the same pinned uv).

## Adding a spike

A script `windows/sNN_<what>.py` that calls `spike_common.run_spike(...)`, a row in
`windows/groups.json`, its failure classes in `DECISIONS.md`. The camera design's S-CAM-1…9 (not yet
decided by the owner) slot into `windows/s16_msmf.py::PROBES` as new keys with probe functions in
`windows/probes/camera_probe.py`, run with `s16_msmf.py --spike S-CAM-<n>`.
