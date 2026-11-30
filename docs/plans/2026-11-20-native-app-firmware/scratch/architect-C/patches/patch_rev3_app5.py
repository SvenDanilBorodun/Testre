"""Revision 3 of SPEC-C Appendix 5: Q-C13 = (b) (cloud-only release mode), SPEC-B §8.6, §8.9, §8.10."""
from _p import Doc

d = Doc('SPEC-C-appendix-wp-phase4-5.md')

d.rep(
    r'''**Revision 2 (2026-11-25).** The owner's answers (`SPEC-DECISIONS.md`), spec B §8.1–§8.8 as revised and
spec A's WP-A8 are folded in. New here: C4-0R and C4-05b. Rewritten: C4-00, C4-09, C5-01, C5-08,
C5-10. Touched: C4-01b, C4-04, C4-12, C5-02. The main file's §13 lists every change.
''',
    r'''**Revision 2 (2026-11-25).** The owner's answers (`SPEC-DECISIONS.md`), spec B §8.1–§8.8 as revised and
spec A's WP-A8 are folded in. New here: C4-0R and C4-05b. Rewritten: C4-00, C4-09, C5-01, C5-08,
C5-10. Touched: C4-01b, C4-04, C4-12, C5-02. The main file's §13 lists every change.

**Revision 3 (2026-11-25, final round).** Owner Q-C13 = (b): C4-00 is rewritten once more — `main`
gets a CLOUD-ONLY release mode instead of a refusal. Spec B's §8.6 (fixture shape confirmed), §8.9
(`heartbeat()` and `setpoint()` never block) and §8.10 (SETPOINT has no stream watchdog) are folded
into C4-0R and C4-09; a `setpoint_lost` latch now ENDS a cloud run (conductor's decision).
''')

# ── C4-0R: spec B confirmed the shape (§8.6) ─────────────────────────────────
d.rep(
    r'''- **The file (schema fixed here, from SPEC-B §8.6).** A JSON ARRAY, one entry per message; each entry
  is an object with EXACTLY these five keys:''',
    r'''- **The file (schema fixed here; CONFIRMED by spec B, SPEC-B §8.6 "the fixture's shape": B13's reader
  takes exactly this and fails — never skips, never coerces — on any deviation).** A non-empty JSON
  ARRAY, one entry per message in the order the producers emitted them; each entry is an object with
  EXACTLY these five keys:''')
d.rep(
    r'''(3) Every producer of the table occurs at least once; at least one message
  has more than 60 points and at least two have exactly one.''',
    r'''(3) Every producer of the table occurs at least once; at least one message
  has more than 60 points, at least two have exactly one, and at least one has `torque_on: false`
  (the three kinds spec B's reader requires and names when one is missing); `torque_on` is a JSON
  boolean, `sec` and `nanosec` are JSON integers.''')

# ── C4-00 (rewritten for Q-C13 = b) ──────────────────────────────────────────
C4_00 = r'''## C4-00 — `main` stops building the WSL product; a tag on `main` is a cloud-only release (owner Q-C1, Q-C13 = b)
- **Summary.** Starts only after spec A's WP-A8 is merged and `release/2.41` is cut (SPEC-A §12, steps
  8 and 11). From then on a WSL fix is a PR into `release/2.41`, and a 2.41.x tag there runs THAT
  branch's `release.yml` in maintenance mode. On `main` a tag becomes a CLOUD-ONLY release: it runs
  W1 (`supabase`), W2a (`trainer-image`), W2b (`trainer-image-var`), W2 (`cloud-api`) and W3
  (`teacher-web`) in today's order and builds NO client: W4 (`docker`), W5 (`installer`) and W5b
  (`pi-agent-tarball`) are skipped. The owner chose this over a refusal (Q-C13 = b, which pre-approves
  exactly this CI edit) so that the trainer image keeps a release path: a handler or lock edit
  still ships only with a tag, which rebuilds the trainer and redeploys the API together (CLAUDE.md
  Rule §3's coupling, unchanged).
- **The edits — beside WP-A8's lines, never inside them.**
  1. `.github/workflows/docker-publish.yml`: remove the whole `push:` trigger (today `branches:
     [main]` with the paths `robotis_ai_setup/docker/**`, `open_manipulator/**`,
     `physical_ai_tools/**`, `tools/**` — CONFIRMED); keep `workflow_call` and `workflow_dispatch`.
     WP-A8 does not touch this file.
  2. New file `.github/release-mode`, one line: `cloud-only`. This committed marker is the ONLY
     thing that says what a release from `main` builds. C7-01 changes it to `native`.
  3. `VERSION` on `main` becomes `3.0.0`, with the three fallback literals (the four-site rule,
     unchanged). Every cloud-only release is the next `3.0.N`. `release/2.41` stays on `2.41.x`, so
     the two tag lines can never meet.
  4. `.github/workflows/release.yml`, job `version-preflight`:
     - one new line under `outputs:` — `client_build: ${{ steps.product.outputs.client_build }}`
       (always `'true'` or `'false'` when the job succeeds);
     - ONE new step directly after WP-A8's step `id: mode` and before the channel check:
     ```yaml
           - name: Decide what this release builds (clients, or the cloud only)
             id: product
             env:
               MAINTENANCE: ${{ steps.mode.outputs.maintenance }}
               FILE_VERSION: ${{ steps.version.outputs.version }}
             run: |
               set -euo pipefail
               case "$MAINTENANCE" in
                 true)
                   echo "client_build=true" >> "$GITHUB_OUTPUT"
                   echo "Release product: clients (maintenance release from a release/* branch)."
                   exit 0 ;;
                 false) ;;
                 *)
                   echo "::error::The release mode is '${MAINTENANCE}', neither true nor false: nothing is released."
                   exit 1 ;;
               esac
               MARKER=.github/release-mode
               if [ ! -f "$MARKER" ]; then
                 echo "::error::${MARKER} is missing. What a release from main builds is never guessed: nothing is released."
                 exit 1
               fi
               MODE="$(tr -d '[:space:]' < "$MARKER")"
               if [ "$MODE" != "cloud-only" ]; then
                 echo "::error::${MARKER} holds '${MODE}'. This release.yml knows only 'cloud-only' (spec C, C4-00); nothing is released."
                 exit 1
               fi
               MAJOR="${FILE_VERSION%%.*}"
               if ! [ "$MAJOR" -ge 3 ] 2>/dev/null; then
                 echo "::error::A cloud-only release from main needs VERSION 3.0.0 or higher (found ${FILE_VERSION}): v2.x tags belong to release/2.41."
                 exit 1
               fi
               echo "client_build=false" >> "$GITHUB_OUTPUT"
               echo "Release product: cloud only (database, trainer image, cloud API, teacher web). No client is built."
     ```
     No `if:`, no `continue-on-error`, no `${{ }}` inside `run`.
  5. `release.yml`, job `docker`: ONE line appended at the end of its `if:` block, after the five
     lines WP-A8 wrote (which stay byte for byte, as do its `needs`):
     `&& needs.version-preflight.outputs.client_build == 'true'`. `installer` and `pi-agent-tarball`
     are not edited: they need `docker`, then `installer`, to have SUCCEEDED, so they skip with it.
     `next-step` is not edited either and is skipped with `installer`.
  6. `release.yml`, ONE new job `next-step-cloud` (so no line of WP-A8's `next-step` is touched):
     `needs: [version-preflight, teacher-web]`, `if: always() && needs.version-preflight.result ==
     'success' && needs.version-preflight.outputs.client_build == 'false' && needs.teacher-web.result
     == 'success'`, `permissions: {}`, `timeout-minutes: 2`, one step that writes the run summary:
     the tag is a cloud-only release from `main`; the database, the trainer image and its Railway
     variable, the cloud API and the teacher web were released; no Docker image, no installer and no
     Pi tarball was built and there is no GitHub Release for the tag; nothing is advertised to any
     PC or Pi, and `publish-gui-version` (W6) must NOT be run for it.
  Nothing else in `release.yml` changes. The cloud jobs need no edit at all: WP-A8's gates
  (`maintenance != 'true'`) already let them run for a commit on `main`.
- **How the mode is decided and switched off.** Decided by the committed marker, read by the step
  above; never by a missing value: a missing or unknown marker, or a `maintenance` output that is
  neither `true` nor `false`, FAILS the preflight and nothing runs. Fail closed twice over: the
  client jobs are gated with `== 'true'`, so an output that is somehow empty builds no client
  (WP-A8's own direction is kept for the cloud jobs, `!= 'true'`: a production deploy is never
  skipped by a missing value). Switched off by C7-01, which sets the marker to `native`, makes the
  step accept exactly `native` (→ `client_build=true`), replaces the three client jobs by
  `native-build` and deletes `next-step-cloud`.
- **Version numbering and W6.** A cloud-only tag is `v3.0.N` (`N` counts cloud-only releases); the
  step refuses a `2.x` VERSION, so it cannot collide with `release/2.41`'s `v2.41.x`. It creates no
  GitHub Release (only W5 does), so W6 can never advertise it: W6 is not run for it (the runbook
  says so), and if it is started by mistake it stops before it changes anything — its first proof
  is that the release `v<version>` exists with both assets (`test_publish_gui_version.py`'s case
  „no such release", CONFIRMED). The fleet's advertised version stays whatever the last W6 set.
  Trainer images are tagged `edubotics-trainer:3.0.N`.
- **The conflict surface with WP-A8, named.** Shared FILE `release.yml`: the `outputs:` block of
  `version-preflight` (one added line), the step list (one step after `mode`), `docker`'s `if:` (one
  appended line), one new job. No line WP-A8 wrote is edited: its `fetch-depth: 0`,
  `outputs.maintenance`, the `mode` step, the `if:` of `supabase`, `trainer-image`,
  `trainer-image-var`, `cloud-api`, `docker`'s first five lines and `needs`, and `next-step`. Shared
  TEST file `RAS/tests/test_deploy_approval_gate.py`: WP-A8's functions stay; WP-A8's two `main`
  ARRIVALS („a release tag", „a dispatched release", which expect every job to run) are replaced by
  the cloud-only arrivals below — that is the behaviour the owner changed — and every arrival gains
  the stated output `needs.version-preflight.outputs.client_build` (the evaluator refuses an
  unstated name). A tag on `release/2.41` runs the `release.yml` of its OWN commit, which never has
  these edits.
- **What stops on `main` with this package** (stated so nobody finds out later):
  (a) `:latest` freezes at the last build before this commit (the fleet pins `IMAGE_TAG`).
  (b) `docker-publish.yml::smoke-test` no longer runs for `main`: the LeRobot-only server tests and
  the recorder, Daten and code smokes inside the ROS images. The LeRobot-only tests return with
  C4-01's proof runs, the recorder and Daten smokes with C4-05b, the code smoke with C6-04 (main
  file §12.1, K13).
  (c) A hand dispatch of `docker-publish.yml` or `release-installer.yml` on `main` would still build
  from `main`'s frozen WSL sources; the runbook forbids it (they are dispatched on `release/2.41`).
  (d) The channel check of `version-preflight` still runs for a cloud-only tag (it is not edited):
  a cloud-only release needs a usable release channel although it uploads nothing.
  Unchanged: W2 and W3 on a merge by path, W1 by the owner's button, W6 dispatched from `main` for
  2.41.x releases.
- **dependsOn** — · **externalGates** `A-BRANCH-CUT` (2.41.1 shipped, `release/2.41` exists), `A-WP-A8`
  (WP-A8 is merged on `main`, hence in `v2.41.1` and on the branch). The CI edit is approved: owner
  Q-C1 (stop building the WSL product) and Q-C13 = (b) (the cloud-only mode), for exactly the edits
  above; anything more is a new ask.
- **layers** CI/CD, docs (the runbook)
- **files.may** `.github/workflows/docker-publish.yml`, `.github/workflows/release.yml` (the output
  line, the step, the appended line, the new job), `.github/release-mode` (new), `VERSION`,
  `RAS/installer/robotis_ai_setup.iss` (`AppVersion` only), `RAS/gui/app/constants.py` and
  `RAS/pi_agent/constants.py` (the fallback literal only), `RAS/tests/test_deploy_approval_gate.py`,
  `RAS/tests/test_main_cloud_only_release.py` (new), `RAS/tests/test_ci_supply_chain_pins.py` only
  where a shape it pins moves, `docs/deploy/DEPLOY.md` (one section: „A cloud-only release from
  main"), `CLAUDE.md` (Rule §6: one paragraph)
- **files.mustNot** `supabase-migrate.yml`, `railway-deploy-*.yml`, `publish-gui-version.yml`,
  `trainer-image.yml`, `release-installer.yml`, `ci.yml`, `.github/scripts/refuse_rollback.sh`,
  `.github/zizmor.yml`, every line of `release.yml` that WP-A8 wrote, the steps „Read the VERSION
  file", „Assert the pushed tag matches the VERSION file" and the channel check, anything else
- **Test changes in `test_deploy_approval_gate.py`** (no existing assertion is weakened):
  - `_arrivals()['release.yml']` becomes (label, context, must_run, must_skip), each context stating
    `maintenance` and `client_build`:
    „a cloud-only tag on main" (`push`, `refs/tags/v3.0.1`, `'false'`, `'false'`) and „a dispatched
    cloud-only release" (`workflow_dispatch`, `refs/heads/main`, `'false'`, `'false'`): must_run
    `{version-preflight, supabase, trainer-image, trainer-image-var, cloud-api, teacher-web,
    next-step-cloud}`, must_skip `{docker, installer, pi-agent-tarball, next-step}`;
    WP-A8's „a maintenance tag" with `client_build: 'true'`: its must_run and must_skip as WP-A8
    wrote them, plus `next-step-cloud` in must_skip;
    „a main tag whose product output is empty" (`'false'`, `''`): must_run the five cloud jobs and
    `version-preflight`, must_skip `{docker, installer, pi-agent-tarball, next-step, next-step-cloud}`
    — the job graph itself is closed even where the preflight's own failure is not modelled.
  - `release_call_problems` keeps proving, for the two cloud-only arrivals, that W1 is called with
    no input that skips `apply-production`.
  - `test_the_review_mutations_turn_it_red` gains four mutations, each with a unique anchor and
    each turning `workflow_problems()` non-empty: „W4 runs in a cloud-only release" (remove the
    appended line of `docker`'s `if:`); „clients on an empty mode" (`client_build == 'true'` →
    `client_build != 'false'` in `docker`'s `if:`); „the cloud half skipped" (add
    `&& needs.version-preflight.outputs.client_build == 'true'` to `cloud-api`'s `if:`); „no
    cloud-only summary" (`== 'false'` → `== 'true'` in `next-step-cloud`'s `if:`). WP-A8's own
    mutations keep their anchors (the five lines of `docker`'s `if:` are untouched) and stay red.
  - New `test_a_cloud_only_release_cannot_run_w4_w5_w5b`: for `client_build` in `'false'`, `''`,
    `'TRUE'`, `'yes'`, `'cloud-only'` and for both events, with `maintenance: 'false'`, the simulation
    answers `skipped` for `docker`, `installer` and `pi-agent-tarball`; and structurally `docker`'s
    `if:` contains `needs.version-preflight.outputs.client_build == 'true'`, `installer` still
    requires `needs.docker.result == 'success'` and `pi-agent-tarball` `needs.installer.result ==
    'success'` (there is no second way in).
  - New executed class `ReleaseProductIsDecidedByTheMarker` (modelled on WP-A8's
    `ReleaseModeIsDecidedByAncestry`: the step's `run` extracted with `yaml.safe_load`, run under
    `bash -c` in a temporary directory with a temporary `GITHUB_OUTPUT`): `MAINTENANCE=true` →
    rc 0, exactly `client_build=true`, whatever the marker; `false` + marker `cloud-only` +
    `FILE_VERSION=3.0.1` → rc 0, exactly `client_build=false`; marker absent, empty, `native`,
    `cloud-only` followed by a second line, or `Cloud-Only` → rc 1, one `::error::` line, no output
    line; `MAINTENANCE` empty or `maybe` → rc 1; `FILE_VERSION=2.41.5` or `x.0.0` with the marker →
    rc 1. Structure: the step's `id` is `product`, it follows the step with `id: mode` directly, has
    no `if:` and no `continue-on-error`, and `outputs.client_build` is
    `${{ steps.product.outputs.client_build }}`.
- **testCommands** T-DEPSFREE (`-p "test_deploy_approval_gate.py"`, `-p "test_main_cloud_only_release.py"`,
  `-p "test_ci_supply_chain_pins.py"`, `-p "test_publish_gui_version.py"`, `-p "test_refuse_rollback.py"`),
  `zizmor --offline --no-progress --min-severity low .github/workflows/`,
  `python3 -c "import yaml,sys; [yaml.safe_load(open(f)) for f in sys.argv[1:]]" .github/workflows/release.yml .github/workflows/docker-publish.yml`
- **acceptance** (1) `docker-publish.yml` has no `push` key under `on:`. (2) In the simulation a tag
  and a dispatch on `main` run exactly `version-preflight`, `supabase`, `trainer-image`,
  `trainer-image-var`, `cloud-api`, `teacher-web`, `next-step-cloud` and skip `docker`, `installer`,
  `pi-agent-tarball`, `next-step`; a maintenance tag behaves exactly as WP-A8 specified.
  (3) `ProductionJobsCannotBeSkippedSilently`, `ReleaseModeIsDecidedByAncestry`,
  `test_every_cloud_job_names_the_maintenance_gate`, `CiRunsOnReleaseBranches`, `MigrationsAreManual`
  and `W6IsManual` pass; every review mutation, WP-A8's and the four new ones, stays red.
  (4) `test_main_cloud_only_release.py`: the marker file holds exactly `cloud-only`; `VERSION` and
  the three literals are equal and their major is at least 3; no job of `release.yml` other than
  `installer` and `pi-agent-tarball` (and the workflow `installer` calls) uses
  `softprops/action-gh-release`; `docs/deploy/DEPLOY.md` says that W6 is not run
  for a cloud-only tag and that a trainer handler or lock edit ships with such a tag. (5)
  `git diff` of `release.yml` against WP-A8's state shows only added lines. (6) zizmor reports no
  finding.
- **Failing tests** `ProductionJobsCannotBeSkippedSilently.test_no_production_run_is_skipped_softened_or_redirected`
  with the cloud-only arrivals (red on WP-A8's `release.yml`: `docker`, `installer` and
  `pi-agent-tarball` run for a `main` tag — that is today's behaviour, CONFIRMED by reading the
  job `if:`s), `test_a_cloud_only_release_cannot_run_w4_w5_w5b`,
  `ReleaseProductIsDecidedByTheMarker` (no such step), and
  `test_main_cloud_only_release.py::test_docker_publish_has_no_push_trigger` (CONFIRMED red today).
- **risk** high (the pipeline that writes production; a third release mode) · **lenses** correctness, delivery, regression
'''
d.section('## C4-00 — ', C4_00)

# ── C4-09: §8.9 and §8.10 ────────────────────────────────────────────────────
d.rep(
    r'''    `signal_status.INGEST_ALIVE_S` (1.0 s) is NOT this bound. The adapter's `heartbeat` waits for no
    reply and never blocks: a heartbeat it cannot write at once is dropped and counted.''',
    r'''    `signal_status.INGEST_ALIVE_S` (1.0 s) is NOT this bound. `client.heartbeat()` itself never
    blocks and never raises (SPEC-B §8.9: one latest-wins slot, a writer thread owns the pipe); it
    answers `True` (handed over) or `False` (the arm link is gone). The adapter adds NO drop layer of
    its own and only counts the `False` answers.''')
d.rep(
    r'''    Inference (the server node's `on_inference` is true): the FIRST message of a run switches the
    board to `mode('setpoint')`, and every message's last point is one `setpoint(q)`. The board's
    stream watchdog latches `setpoint_lost` after 1.0 s without a setpoint, while Cloud-Inferenz may
    legitimately send nothing for up to 15 s (`stall_end_s`); so the 20 Hz mode watch calls
    `mode('hold')` once no message arrived for `SETPOINT_IDLE_HOLD_S = 0.5` (the arm holds its last
    commanded goal), the next message re-enters `setpoint` first, and `on_inference` turning false
    calls `mode('hold')` at the next watch tick. One bridge-internal lock serialises mode changes
    and setpoints; it is held only around link calls, is no node lock and takes none.''',
    r'''    Inference (the server node's `on_inference` is true): the FIRST message of a run switches the
    board to `mode('setpoint')`, every message's last point is one `setpoint(q)` (which never blocks,
    §8.9), and the board STAYS in `setpoint` for the whole run: SETPOINT has no stream watchdog
    (SPEC-B §8.10) — while heartbeats arrive it holds the last goal through any gap, so
    Cloud-Inferenz's empty-queue holds of up to 15 s (`stall_end_s`) need nothing from the bridge.
    `on_inference` turning false calls `mode('hold')` at the next 20 Hz watch tick. There is no idle
    timer and no mode dance. One bridge-internal lock serialises the two mode changes and the
    setpoints; it is held only around link calls, is no node lock and takes none.
    **A `setpoint_lost` latch ENDS the cloud run** (conductor's decision on SPEC-B §8.10's open
    point; the board latched because heartbeats stopped for 1.0 s, so the engine was blind): the
    event, and likewise `armlink_gone` (code 69) during a run, makes the bridge create ONE one-shot
    timer on the server node WITHOUT a callback group — the default group, so the end is serialised
    with the cloud tick and `/task/command` (R1, R2) — whose callback calls the node's one idempotent
    teardown `_end_inference(texts_de.CLOUD_ARM_LINK_LOST_DE, end_reason='robot_error')` and cancels
    itself. `CLOUD_ARM_LINK_LOST_DE` is C's own sentence: „Die Cloud-Inferenz wurde beendet, weil die
    Verbindung zum Roboterarm länger als eine Sekunde unterbrochen war. Der Arm hält seine Stellung.
    Bitte starte die Inferenz neu." Nothing continues silently: after the latch the bridge sends no
    setpoint and no `mode`, and it NEVER calls `clear_latch` on its own. The event also sets the
    activation state to `failed` with spec B's sentence for the latch, exactly as a lost board does:
    the latch is cleared only inside a new `/edubotics/activate` (and C5-02's `leader-enable`), i.e.
    by a student's press. A cloud start before that meets the board's `latched` refusal at its first
    `mode('setpoint')`, and the bridge ends that run the same way with the refusal's `sentence_de`.''')
d.rep(
    r'''  „recording" (a record tick across the 1 s discard, a `/task/command`, the rail callback, two HF
  waits), „manual" (a jog drive, the hand-guide exit waiting for `_manual_lock`, the rail callback,
  the torque service, two HF waits).''',
    r'''  „recording" (a record tick across the 1 s discard, a `/task/command`, the rail callback, two HF
  waits), „manual" (a jog drive, the hand-guide exit waiting for `_manual_lock`, the rail callback,
  the torque service, two HF waits). The bridge's own entries follow SPEC-B §8.9: the `hb` callback
  never waits (`heartbeat()` returns in microseconds), a setpoint never waits, and a request method
  (`traj`, `energise`, `mode`, `stop`, …) waits at most `REQUEST_TIMEOUT_S` = 2.0 s — the
  `worst_block_s` of the `rail` callback and of each `svc` callback's link call.''')
d.rep(
    r'''(4) During inference each message is exactly one `setpoint`; a 15 s gap
  between two messages produces, against spec B's soft board, no `setpoint_lost` event, unchanged
  goal registers during the gap, and exactly one `mode('hold')` / `mode('setpoint')` pair;
  `SETPOINT_IDLE_HOLD_S + 2 × 0.05 < 1.0` is asserted.''',
    r'''(4) During inference each message is exactly one `setpoint`; a 15 s gap
  between two messages produces, against spec B's soft board with heartbeats flowing, no
  `setpoint_lost` event, unchanged goal registers during the gap, and NO `mode` call between the
  run's `mode('setpoint')` and its closing `mode('hold')`. (4b) With a cloud run open (a node whose
  `_cloud_run` is set and `on_inference` is true), a `setpoint_lost` event from the link — and,
  separately, `armlink_gone` — ends the run within 1 s: `_end_inference` ran exactly once, inside a
  default-group callback of the server node, with `CLOUD_ARM_LINK_LOST_DE` and `end_reason=
  'robot_error'`; `/task/status` READY carries the sentence; the link saw no `clear_latch`, no
  `setpoint` and no `mode` after the event; a second event ends nothing (idempotent); the
  activation state is `failed`. A cloud start while the latch stands ends at once with the board's
  `latched` sentence and sends no setpoint; a following `/edubotics/activate` sends `clear_latch` for
  the set latches before its home glide, and a cloud run after it works. (4c)
  Killing the arm-link process: `heartbeat()` answers `False`, the bridge calls no further link
  method, `/status` shows spec B's sentence for `armlink_gone`, and the station restarts the arm
  link and the robot tier as a pair (a new process needs a new client and a new authkey, §8.9),
  with the supervisor's back-off.''')
d.rep(
    r'''- **Failing tests** `native/tests/test_arm_bridge_home.py::test_a_refused_glide_calls_no_link_method_and_keeps_torque`
  (input: joints from `RAS/tests/fixtures/v1_limp_starts_b.json` that the driver's check refuses) and
  `native/tests/test_arm_bridge_heartbeat.py::test_no_heartbeat_once_the_sensor_stamp_is_a_quarter_second_old`.''',
    r'''- **Failing tests** `native/tests/test_arm_bridge_home.py::test_a_refused_glide_calls_no_link_method_and_keeps_torque`
  (input: joints from `RAS/tests/fixtures/v1_limp_starts_b.json` that the driver's check refuses),
  `native/tests/test_arm_bridge_heartbeat.py::test_no_heartbeat_once_the_sensor_stamp_is_a_quarter_second_old`,
  and `native/tests/test_arm_bridge_rail.py::test_a_setpoint_lost_latch_ends_the_cloud_run_once_in_german`
  (input: the fake link raises the event `setpoint_lost` 0.2 s into an open cloud run; asserts
  acceptance 4b; red until the bridge exists — and a bridge that only logs the event, or that clears
  the latch and goes on, fails it).''')
d.rep(
    r'''- **Default / alternative.** Default: spec B's client is SPEC-B §8.3 as revised on 2026-11-25. If a
  method changes before B18, only `link_adapter.py` changes; `link_iface.py` is this package's. Two
  points still need spec B's word (main file §12.2, M18 and M19): that `mode('hold')` from SETPOINT
  keeps the last commanded goal and that re-entering needs no latch clear (alternative: spec B gives
  SETPOINT a stream-less hold, and `SETPOINT_IDLE_HOLD_S` goes), and that `heartbeat()` returns
  without waiting for the arm-link process.''',
    r'''- **Default / alternative.** Default: spec B's client is SPEC-B §8.3 and §8.9–§8.10 as settled on
  2026-11-25. If a method changes before B18, only `link_adapter.py` changes; `link_iface.py` is
  this package's. Nothing of this package waits for an answer of spec B any more (M18 and M19 are
  settled, main file §12.2). The node's `_end_inference` is a private name this bridge calls: an
  AST check in `test_arm_bridge_rail.py` holds its signature (`reason_de`, `end_reason`, `publish`).''')

d.save()
