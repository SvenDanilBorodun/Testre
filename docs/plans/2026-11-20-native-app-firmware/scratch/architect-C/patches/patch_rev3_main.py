"""Revision 3 of SPEC-C-native-app.md and one wording fix in Appendix 6."""
from _p import Doc

a6 = Doc('SPEC-C-appendix-wp-phase6-7.md')
a6.rep(
    r'''binary there by hand); an anonymous GET, no free URL for a tagged build. Before embedding,
  `build.ps1` calls spec B's `edubotics_boardproto.fwcheck.verify_signed_image` — size, signed and''',
    r'''binary there by hand); an anonymous GET, no free URL for a tagged build. Before embedding,
  `build.ps1` runs its helper `native/packaging/fetch_firmware.py`, which fetches the bytes and hands
  them to spec B's `edubotics_boardproto.fwcheck.verify_signed_image` — size, signed and''')
a6.rep(
    r'''the build calls `fwcheck.verify_signed_image` and contains no
  hashing or signature code of its own (AST: `build.ps1`'s helper imports nothing from `hashlib` or
  `cryptography`);''',
    r'''the build calls `fwcheck.verify_signed_image` and contains no
  hashing or signature code of its own (`fetch_firmware.py` imports neither `hashlib` nor
  `cryptography`, by AST; `build.ps1` has no `Get-FileHash` on the firmware);''')
a6.save()

d = Doc('SPEC-C-native-app.md')

# ── header ───────────────────────────────────────────────────────────────────
d.rep(
    r'''revision. The spec now has 44 work packages (revision 1 had 42; my first returned index said 41, a
miscount).
''',
    r'''revision. The spec now has 44 work packages (revision 1 had 42; my first returned index said 41, a
miscount).

**Revision 3 (2026-11-25, final round).** Owner Q-C13 = (b): `main` gets a CLOUD-ONLY release mode
instead of a refusal (C4-00 rewritten; C7-01 replaces the mode by the native one). Spec B settled
the four open seam points (SPEC-B §8.6, §8.9–§8.11): the fixture's shape is confirmed; `heartbeat()`
and `setpoint()` never block; SETPOINT has no stream watchdog, so C4-09 has no idle mode switch, and
a `setpoint_lost` latch ENDS a cloud run (conductor's decision); `firmware.pin` is `none` or a build
number and spec B's `fwcheck` is the one check. §13 lists these changes after revision 2's.
''')

# ── §3.1 / §3.2 ──────────────────────────────────────────────────────────────
d.rep(
    r'''| one owner-signed `prod` image; the binary is a release asset, not in the repository; C's allowlist is generated from the manifest |''',
    r'''| one owner-signed `prod` image; the binary is a release asset in the public release channel (`hat-a-fw-b<n>` / `edubotics-hat_a-prod-b<n>.bin`, uploaded by the owner), not in the repository; `firmware.pin` is `none` or the build number, the URL is derived, spec B's `fwcheck.verify_signed_image` is the one check (SPEC-B §8.11); C's allowlist is generated from the manifest |''')
d.rep(
    r'''14. **R-14 `heartbeat()` must not block its caller.** A call that can wait for the arm-link process
    (a full pipe, a reply) would hold the heartbeat group's only callback. *Not stated by spec B*
    (§12.2 M19); C's adapter drops and counts a heartbeat it cannot write at once.
15. **R-15 SETPOINT mode must survive Cloud-Inferenz's legitimate holds.** The cloud tick may send
    nothing for up to 15 s (`stall_end_s`); the board's stream watchdog latches `setpoint_lost` after
    1.0 s. C leaves `setpoint` after 0.5 s without an action (`mode('hold')`) and re-enters on the
    next one. *Needs spec B's confirmation* that `mode('hold')` from SETPOINT keeps the last
    commanded goal and that re-entering needs no latch clear (§12.2 M18).''',
    r'''14. **R-14 `heartbeat()` must not block its caller.** A call that can wait for the arm-link process
    (a full pipe, a reply) would hold the heartbeat group's only callback. *Met* (SPEC-B §8.9):
    `heartbeat()` and `setpoint()` never block and never raise — one latest-wins slot each, a writer
    thread owns the pipe, `True` = handed over, `False` = the arm link is gone (code 69
    `armlink_gone`); request methods wait at most 2.0 s. C's adapter adds no drop layer.
15. **R-15 SETPOINT mode must survive Cloud-Inferenz's legitimate holds.** The cloud tick may send
    nothing for up to 15 s (`stall_end_s`). *Settled, not as I proposed* (SPEC-B §8.10): SETPOINT has
    NO stream watchdog; it holds its last goal through any gap while heartbeats arrive and latches
    `setpoint_lost` 1.0 s after they stop. So C4-09 stays in `setpoint` for the whole run, and a
    `setpoint_lost` latch ENDS the run through the node's one `_end_inference` with a German sentence
    (conductor's decision).''')

# ── §4.2 index rows ──────────────────────────────────────────────────────────
d.rep(
    r'''| C4-00 | `main` stops building and tagging the WSL product (owner Q-C1) | — | `A-BRANCH-CUT`, `A-WP-A8` | high | M, O |''',
    r'''| C4-00 | `main` stops building the WSL product; a tag on `main` is a cloud-only release (owner Q-C1, Q-C13 = b) | — | `A-BRANCH-CUT`, `A-WP-A8` | high | M, O |''')
d.rep(
    r'''| C4-09 | The arm bridge (heartbeat, rail, stamps, thread budget) | C4-05, C4-08a |''',
    r'''| C4-09 | The arm bridge (heartbeat, rail, stamps, thread budget; a lost link ends a cloud run) | C4-05, C4-08a |''')
d.rep(
    r'''deleted: spec A's WP-A8 (the branch has its own CI and release path), C4-00 (`main` cannot ship a WSL
build by accident), `test_legacy_client_contract.py`''',
    r'''deleted: spec A's WP-A8 (the branch has its own CI and release path), C4-00 (a tag on `main` builds
no client at all; the client jobs open only for `client_build == 'true'`), `test_legacy_client_contract.py`''')

# ── §5 ───────────────────────────────────────────────────────────────────────
d.rep(
    r'''| A release path for the trainer image while `main` cannot tag (C4-00 → C7-01) | a trainer input must change in that window → Q-C13 |''',
    r'''| A cloud-only release AFTER C7-01 (a `main` tag that skips the native build) | the owner asks for it; C7-01 removes the `cloud-only` value on purpose so one mode exists at a time |
| Skipping the release-channel check for a cloud-only tag (it uploads nothing, the check still runs) | the check blocks a cloud release that had nothing to do with the channel |
| Making `docker-publish.yml` and `release-installer.yml` refuse a hand dispatch on `main` | someone dispatches one on `main`; until then the runbook forbids it |''')

# ── §6 ───────────────────────────────────────────────────────────────────────
d.rep(
    r'''| Cloud-Inferenz's holds never latch the board's stream watchdog | `test_arm_bridge_rail.py::test_a_fifteen_second_gap_latches_nothing` (soft board) |
| `main` cannot tag or publish the WSL product; the trainer inputs do not move while it cannot tag | `test_main_does_not_ship_wsl.py` (C4-00 … C7-01) |''',
    r'''| Cloud-Inferenz's holds latch nothing (SETPOINT has no stream watchdog) and need no mode switch | `test_arm_bridge_rail.py::test_a_fifteen_second_gap_latches_nothing` (soft board) |
| A `setpoint_lost` latch or a lost arm link ENDS a cloud run, once, in German, on the default group; nothing clears a latch but a student's new activation | `test_arm_bridge_rail.py::test_a_setpoint_lost_latch_ends_the_cloud_run_once_in_german` |
| A tag on `main` releases the cloud and builds no client; the mode comes from a committed marker, never from a missing value; a cloud-only tag is `v3.0.N` and has no GitHub Release | `test_deploy_approval_gate.py` (cloud-only arrivals, four mutations, `test_a_cloud_only_release_cannot_run_w4_w5_w5b`, `ReleaseProductIsDecidedByTheMarker`), `test_main_cloud_only_release.py` (C4-00 … C7-01) |''')

# ── §7 ───────────────────────────────────────────────────────────────────────
d.rep(
    r'''| Editing CI/CD config | C4-00 | **Approved**: owner Q-C1 = yes. I read it as covering exactly C4-00's two edits (the `push` trigger of `docker-publish.yml`; one step in `release.yml::version-preflight`); the package says so |''',
    r'''| Editing CI/CD config | C4-00 | **Approved**: owner Q-C1 = yes (stop building the WSL product) and Q-C13 = (b) (the cloud-only release mode), for exactly the edits C4-00 lists: the `push` trigger of `docker-publish.yml`; in `release.yml` one output line, one step, one appended `if:` line and one new job; the marker file |''')
d.rep(
    r'''| Safety paths: Cloud-Inferenz's hold / stall / end rules | C4-09 (`mode('hold')` on an idle setpoint stream) | No rule changes: on an empty queue the node still publishes nothing and the arm holds its last commanded goal. Stated here because the board's mode changes underneath; part of C4-09's sign-off |''',
    r'''| Safety paths: Cloud-Inferenz's hold / stall / end rules | C4-09 | The hold rule is unchanged (on an empty queue the node publishes nothing; the board holds its last goal, SPEC-B §8.10). **One NEW end rule:** a `setpoint_lost` latch or a lost arm link ends the run through `_end_inference` — decided by the conductor on spec B's open point. It is the conservative direction (it only ever ends a run), but an end rule is on CLAUDE.md's ask-first list, so the owner confirms it with C4-09's sign-off (`OWNER-SIGNOFF-BOOT`) |''')
d.rep(
    r'''| The trainer image's production variable (`RUNPOD_TRAINER_IMAGE`) | no package sets it; C4-00 removes its only automated path until C7-01 | **New, for the owner: Q-C13.** Default: the four trainer inputs are frozen on `main` in that window, fenced by a test |''',
    r'''| The trainer image's production variable (`RUNPOD_TRAINER_IMAGE`) | no package sets it by hand; its one automated writer, `release.yml::trainer-image-var`, keeps running for every tag on `main` | **Decided, owner Q-C13 = (b)**: a cloud-only tag rebuilds the trainer, pins the variable and redeploys the API together (Rule §3's coupling); no freeze |''')
d.rep(
    r'''Blockers that still need the owner before their package: `OWNER-CI-EDIT` (C4-01b, C7-01, C7-02, C7-04,
C7-06), the `OWNER-SIGNOFF-*` set, `O5-geometry`, `OWNER-FW-CI` (spec B's, before any firmware can be
embedded), `OWNER-GO-REMOVAL`, and Q-C13. None of them blocks C4-0R, or C4-00 … C4-08b once spec A's
WP-A8 and the branch cut exist.''',
    r'''Blockers that still need the owner before their package: `OWNER-CI-EDIT` (C4-01b, C7-01, C7-02, C7-04,
C7-06), the `OWNER-SIGNOFF-*` set (C4-09's now includes the new cloud-run end rule), `O5-geometry`,
`OWNER-FW-CI` (spec B's, before any firmware can be embedded) and `OWNER-GO-REMOVAL`. No owner
question is open. None of the blockers stops C4-0R, or C4-00 … C4-08b once spec A's WP-A8 and the
branch cut exist.''')

# ── §9 ───────────────────────────────────────────────────────────────────────
d.rep(
    r'''C4-00's revert restores the `docker-publish` trigger and the tag path, and is meaningful only before C4-02 (afterwards `main`'s server package no longer matches the ROS images).''',
    r'''C4-00's revert restores the `docker-publish` trigger and the full release from a `main` tag, and is meaningful only before C4-02 (afterwards `main`'s server package no longer matches the ROS images). A bad cloud-only release is rolled back as a cloud release is today (W2 / W3 with `allow_rollback`, the trainer variable reset to the previous digest with `--skip-deploys`); there is no client to roll back.''')

# ── §10 ──────────────────────────────────────────────────────────────────────
d.rep(
    r'''19. **`RUNPOD_TRAINER_IMAGE` has exactly one automated writer**, `release.yml::trainer-image-var`
    (CONFIRMED by grep over `.github/workflows`). `SPEC-DECISIONS.md` Q-C1 ("the cloud API and the
    teacher web keep deploying from `main`") is silent on it: with `main` unable to tag and
    maintenance mode skipping W2a/W2b, nothing sets it between C4-00 and C7-01 (Q-C13).''',
    r'''19. **`RUNPOD_TRAINER_IMAGE` has exactly one automated writer**, `release.yml::trainer-image-var`
    (CONFIRMED by grep over `.github/workflows`). A `main` that refuses every tag, as revision 2's
    C4-00 did, would have left it without any path while maintenance mode skips W2a/W2b. Resolved by
    the owner (Q-C13 = b): a tag on `main` stays a release of the cloud half.''')
d.rep(
    r'''21. **Revision 1's C7-06 gutted the moved driver file** ("the node class and the bus loops are
    deleted"). Spec B's tests read that file by AST as the reference of the firmware's guards
    (SPEC-B §8.8); C7-06 now moves it whole.''',
    r'''21. **Revision 1's C7-06 gutted the moved driver file** ("the node class and the bus loops are
    deleted"). Spec B's tests read that file by AST as the reference of the firmware's guards
    (SPEC-B §8.8); C7-06 now moves it whole.
22. **My revision-2 workaround for SETPOINT** (leave it with `mode('hold')` after 0.5 s without an
    action, re-enter on the next) would itself have latched against the protocol as then written:
    nothing restarted the stream clock on re-entry (spec B's reference model, SPEC-B §8.10 / P34).
    Settled instead: SETPOINT has no stream watchdog. The idle switch is gone from C4-09.
23. **Every end of a cloud run is serialised with the cloud tick only because it runs in the node's
    default group** (`_end_inference` is called from the tick and from default-group services;
    CONFIRMED by reading its call sites). An end started from the arm bridge's own group would run
    beside the tick. Hence C4-09 ends a run through a one-shot timer created on the server node with
    no callback group — the pattern the collision one-shots use (R2).
24. **A cloud-only tag creates no GitHub Release**: only `release-installer.yml` (W5) and the Pi
    tarball job publish one, and W6's first proof is that the release exists with both assets
    (`test_publish_gui_version.py`, case „no such release" — CONFIRMED by reading). So W6 cannot
    advertise a cloud-only tag even if it is started for one.''')

# ── §11 ──────────────────────────────────────────────────────────────────────
d.rep(
    r'''| P29 | `git status --porcelain` before and after this revision | the same six files the owner's session modified; nothing of mine |''',
    r'''| P29 | `git status --porcelain` before and after this revision | the same six files the owner's session modified; nothing of mine |
| P30 (rev. 3) | reads: SPEC-B §8.6 (the fixture's shape), §8.9, §8.10, §8.11; `release.yml`'s `version-preflight` and the `if:` / `needs` of every job; `test_deploy_approval_gate.py::_arrivals` and `workflow_problems`; `test_publish_gui_version.py::test_every_refusal_changes_nothing` | today a `main` tag runs `docker` (`always() && needs.teacher-web.result == 'success'`), `installer` (needs `docker` success), `pi-agent-tarball` (needs `installer` success) and `next-step`; the simulator evaluates `if:` expressions with STATED outputs and refuses an unstated name; W6 has the refusal case „no such release" |
| P31 | `grep -n "def _end_inference" -A32` and its call sites in `physical_ai_server.py`; the constants of `inference/cloud_texts_de.py` | `_end_inference(self, reason_de='', end_reason='robot_stop', publish=True)`, idempotent under `_cloud_end_lock`, called from the tick and from default-group callbacks; no sentence for a lost arm link exists yet |
| P32 | `git status --porcelain` before and after revision 3 | unchanged: the owner's six files |''')

# ── §12.1 ────────────────────────────────────────────────────────────────────
d.rep(
    r'''| K18 | Between C4-00 and C7-01 nothing can release a trainer image; a security fix to the trainer's lock would need the manual path | Medium | the freeze fence names the manual path; Q-C13 offers the alternative |''',
    r'''| K18 | `main` now has a third release mode. A cloud-only release bumps four version sites, three of them in frozen WSL files; its channel check still runs although nothing is uploaded; a hand dispatch of `docker-publish.yml` on `main` would still build from frozen sources | Low | the marker and the `== 'true'` gate fail closed; the runbook section in `docs/deploy/DEPLOY.md`; C7-01 ends the mode |
| K20 | Ending a cloud run on `setpoint_lost` is a new end rule on an ask-first path, decided by the conductor, not by the owner | Low (it only ever ends a run) | named in §7; confirmed with C4-09's sign-off |''')

# ── §12.2 ────────────────────────────────────────────────────────────────────
d.rep(
    r'''| M14 | The fixture's outer shape | C: a JSON ARRAY of entries with exactly SPEC-B §8.6's five keys, provenance in a sibling `.meta.json`. §8.6 says "one entry per message" and does not say array or object: **spec B to confirm its reader** |''',
    r'''| M14 | The fixture's outer shape | **Settled** (SPEC-B §8.6): B13's reader takes exactly C's shape — a non-empty JSON array, the five keys, integer `sec` / `nanosec`, six finite measured values, a real boolean `torque_on`; the meta file is not read — and requires one message over 60 points, one single-point message and one with `torque_on: false`. C4-0R's acceptance names all three |''')
d.rep(
    r'''| M18 | SETPOINT's stream watchdog (1.0 s) against Cloud-Inferenz's legitimate holds (up to 15 s) | **Open — needs spec B.** C leaves `setpoint` with `mode('hold')` after 0.5 s without an action and re-enters on the next. It assumes `mode('hold')` from SETPOINT keeps the last commanded goal without motion and that re-entering needs no latch clear. Alternative: spec B gives SETPOINT a stream-less hold |
| M19 | `heartbeat()` must return without waiting for the arm-link process | **Open — needs spec B** (§8.3 does not say). C's adapter drops and counts a heartbeat it cannot write at once |
| M20 | Where the signed pilot binary is fetched from, and its file name | **Open — spec B / the owner** ("a release asset", B10). `firmware.pin` takes any https location or local path; the sha256 comes only from the manifest |''',
    r'''| M18 | SETPOINT across Cloud-Inferenz's holds (up to 15 s) | **Settled, not as I proposed** (SPEC-B §8.10): SETPOINT has no stream watchdog; the heartbeat watchdog guards it and latches `setpoint_lost` 1.0 s after heartbeats stop. C4-09 drops its idle mode switch. On spec B's open point the conductor decided: the latch ENDS the cloud run (C4-09: one default-group one-shot → `_end_inference`, a German sentence, no automatic `clear_latch`) |
| M19 | `heartbeat()` must return without waiting for the arm-link process | **Settled** (SPEC-B §8.9): `heartbeat()` and `setpoint()` never block and never raise; `True` / `False`; code 69 `armlink_gone` through `on_link_state`; request methods wait at most 2.0 s. C4-09's adapter has no drop layer and its budget table uses 2.0 s for a link request |
| M20 | Where the signed pilot binary is fetched from, and its file name | **Settled** (SPEC-B §8.11): release `hat-a-fw-b<n>`, asset `edubotics-hat_a-prod-b<n>.bin` in the public release channel, uploaded by the owner; `firmware.pin` is exactly `none` or the build number; the URL is derived; the build calls spec B's `fwcheck.verify_signed_image`, never a check of its own (C7-01) |''')
d.rep(
    r'''**Spec A.** (1) C4-00 is built on WP-A8 and composes with it: the shared file is `release.yml`, job
`version-preflight` only (one new step after WP-A8's `mode` step, no shared line); the shared test
file `test_deploy_approval_gate.py` is expected to stay as WP-A8 leaves it.''',
    r'''**Spec A.** (1) C4-00 is built on WP-A8 and composes with it without editing a line WP-A8 wrote:
in `release.yml` it adds one output line and one step (after WP-A8's `mode` step) to
`version-preflight`, appends one line to `docker`'s `if:` and adds one job. In the shared test file
`test_deploy_approval_gate.py` WP-A8's functions and its maintenance arrival stay; its two `main`
arrivals (every job runs) are replaced by the cloud-only arrivals, because that is the behaviour
the owner changed.''')

# ── §12.3 ────────────────────────────────────────────────────────────────────
d.rep(
    r'''| spec B's Q-B4 | The OMX train-and-run baseline is skipped; the V1's bar is the owner's judgement | owner | `TRIAL-PASSED`, C5-10 |

**New in this revision (one genuine fork).**

| Id | Question | Options | Recommendation | Why |
|---|---|---|---|---|''',
    r'''| spec B's Q-B4 | The OMX train-and-run baseline is skipped; the V1's bar is the owner's judgement | owner | `TRIAL-PASSED`, C5-10 |
| Q-C13 | (b): a cloud-only release mode on `main` (W1, the trainer jobs, W2, W3 run; W4, W5, W5b do not) | owner | C4-00 (rewritten), C7-01, §5–§7, Appendix 3 |

**No owner question is open.** For the record, Q-C13 as it was asked in revision 2:

| Id | Question | Options | Recommendation (not taken) | Why |
|---|---|---|---|---|''')
d.rep(
    r'''the smokes C4-00 takes from `main`); I read Q-C1 as approving exactly C4-00's two workflow edits.''',
    r'''the smokes C4-00 takes from `main`). In revision 3: the cloud-only mode is decided by a committed
marker `.github/release-mode` (not by a VERSION rule alone); `main`'s `VERSION` becomes `3.0.0` and a
cloud-only tag is `v3.0.N`; the cloud-only summary is a job of its own (`next-step-cloud`), so that
WP-A8's `next-step` is not touched; a `setpoint_lost` latch ends the cloud run in C4-09 through a
default-group one-shot and also sets the activation state to `failed`, so that only a student's new
activation clears a latch.''')

# ── §12.4 ────────────────────────────────────────────────────────────────────
d.rep(
    r'''2.41.1 will carry, `SPEC-DECISIONS.md` Q1). Before and after revision 2 the status shows exactly
those six and nothing else; HEAD is still `66382d27` on `main`.''',
    r'''2.41.1 will carry, `SPEC-DECISIONS.md` Q1). Before and after revisions 2 and 3 the status shows
exactly those six and nothing else; HEAD is still `66382d27` on `main`.''')

# ── §13: revision 3 ──────────────────────────────────────────────────────────
d.text = d.text.rstrip('\n') + r'''

### Revision 3 (2026-11-25, final round)

| # | Change | Where | Because |
|---|---|---|---|
| 1 | C4-00 rewritten again: no refusal; a tag on `main` is a CLOUD-ONLY release (W1, W2a, W2b, W2, W3 run; W4, W5, W5b skipped). Decided by the committed marker `.github/release-mode` through one new step after WP-A8's `mode` step; `docker` gated with `client_build == 'true'` (fail closed); a new job `next-step-cloud`; `VERSION` on `main` becomes `3.0.0`, cloud-only tags are `v3.0.N`; no GitHub Release, so W6 cannot advertise one; the runbook section; the trainer-input freeze is dropped | Appendix 5 | owner Q-C13 = (b) |
| 2 | `test_deploy_approval_gate.py`: cloud-only arrivals with must_run / must_skip, an empty-output arrival, four review mutations, `test_a_cloud_only_release_cannot_run_w4_w5_w5b`, the executed `ReleaseProductIsDecidedByTheMarker` | Appendix 5 (C4-00) | the coordinator's test list |
| 3 | C7-01: replaces the cloud-only mode by the native mode (marker `native`, `native-build` takes `docker`'s whole `if:`, `next-step-cloud` deleted) | Appendix 6 | Q-C13 = (b) |
| 4 | C4-09: no idle `mode('hold')`; the board stays in `setpoint` for the whole run; a `setpoint_lost` latch or `armlink_gone` ENDS the cloud run through a default-group one-shot → `_end_inference` with `CLOUD_ARM_LINK_LOST_DE`; no automatic `clear_latch`; the activation state turns `failed`; new failing test | Appendix 5 | SPEC-B §8.10; conductor's decision |
| 5 | C4-09: `heartbeat()` / `setpoint()` never block (no drop layer in the adapter); request methods wait at most 2.0 s in the budget table; `armlink_gone` handled | Appendix 5 | SPEC-B §8.9 |
| 6 | C4-0R: the shape is confirmed by spec B; acceptance names the three kinds its reader requires (over 60 points, one point, `torque_on: false`) | Appendix 5 | SPEC-B §8.6 |
| 7 | C7-01 / C7-02: `firmware.pin` is `none` or the build number; the URL is derived from the channel and the manifest's `release_tag` / `asset_name`; spec B's `fwcheck.verify_signed_image` is the one check | Appendix 6 | SPEC-B §8.11 |
| 8 | This file: R-14 and R-15 settled; M14, M18, M19, M20 settled; Q-C13 answered; K18 replaced, K20 added; §5, §6, §7, §9; §10 items 19 and 22–24; P30–P32; Appendix 3 gains the cloud-only row | here, Appendix 3 | all of the above |
'''
d.n += 1
d.save()
