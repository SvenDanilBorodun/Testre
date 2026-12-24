# CLAUDE.md

Guidance for Claude Code (claude.ai/code) working in this repository.

**How this memory is organised.** This file loads into every session and every subagent (the built-in Explore, Plan and web-fetch agents skip it). It holds only what every session needs: what the product is, where things live, the six non-negotiable rules as rules, the commands, when to ask, and the index of everything else. Every other invariant lives in a path-scoped rule file under `.claude/rules/`, which Claude Code loads automatically, in this session and in every subagent, the first time it reads, writes or edits a file its `paths:` globs match: through the Read, Write or Edit tool, or a Bash `cat`, `head`, `tail`, `nl`, `grep`, `rg` or `sed -n 'X,Yp'` of ONE file without pipes. Three consequences:
- **A file changed only through another Bash command (`sed -i`, a script, a heredoc) loads nothing**: read it with the Read tool first, so its rules arrive before the change.
- **To plan or answer before touching code, read the rule file itself**: the index at the end of this file says which one covers what.
- **After `/compact` this file is re-read at once, a rule file at the next matching read or edit.**
- **Rule files reach only files inside this checkout**, `.claude/worktrees/<name>/` included (the documented place for an agent's worktree), **but a session started in this checkout, and every agent it spawns, loads the CHECKOUT's copy, this file and its `.claude/rules/`, never the worktree's** (measured 2026-12-14 in a session and in a subagent; Claude Code's worktree documentation says the same for subagents). Working in a worktree on another branch, such an agent gets the checkout's version: older, or nothing where its branch added a rule file. It Reads its worktree's own `CLAUDE.md` and the rule files the index names for its area before changing code, and the worktree's copy wins; keep the checkout itself on a current `main`. A session STARTED in a worktree, or moved into one, loads that worktree's own copy instead, and by the documented rule that every `CLAUDE.md` above the working directory also loads, this checkout's copy of this file too, read before the worktree's (not measured). Work in a git worktree anywhere else (a session scratchpad, a sibling folder) gets this file but no rule file, and a session STARTED inside a scratchpad gets no memory at all: create worktrees under `.claude/worktrees/`, or Read the rule files the index names for the area before changing code there.

Six companions carry what does not belong in the memory:

| File | Holds | Read it when |
|---|---|---|
| `docs/AGENT-RULES.md` | How agents build, check and fix a package here | You build, check or fix a package, or start an agent that does: whole, FIRST |
| `docs/KNOWN-ISSUES.md` | Living status: rig gates VR1-VR16 (with the V1 gaps VG1/VG5) / A-R1-A-R7 / G1-G5 / CI-1-CI-6, open work, dead code, deliberate non-fixes | The task touches V1 bring-up, Orange-Pi parity, or you need to know what is currently broken or unproven |
| `docs/changelog/` + `docs/CLAUDE-CHANGELOG.md` | Dated narratives: why each rule exists, what it cost, the measurements behind it; one file per entry under `docs/changelog/` (`<YYYY-MM-DD>-<slug>.md`), the older file frozen with every story up to 2026-12-15 | You need the history behind a rule before changing it |
| `docs/decisions/` | Every owner decision from 2026-12-13 on, and an older one a later decision amends, one file each (`D-<YYYYMMDD>-<slug>.md`, template and id rule in its `README.md`) | You need what the owner decided, and when |
| `docs/specs/` | The durable spec folders builders work from (the native app and firmware with `SPEC-DECISIONS.md`, smooth motion, dataset fidelity); tracked, never a session's scratch or simulator output | You build or review a package those specs define |
| `docs/plans/` | Gitignored throwaway: spec-before-code one-pagers and session notes; tracks nothing | Starting a multi-layer feature |

**Maintenance rules for this memory.**
- Fold a new invariant into the rule file whose `paths:` cover the code it governs; only what every session needs goes into this file. A rule that governs code in several places lists every place in its `paths:` (one file, several globs), never a copy per directory. A new rule file needs a `paths:` list (a rule without one would load into every session) and a row in the index; keep it under 38,000 characters (Claude reads only the start of a longer on-demand file in a 200K-token window).
- `robotis_ai_setup/tests/test_claude_md_system.py` holds the set whole: this file under 40,000 characters, every rule file under 38,000 with frontmatter that YAML parses into a `paths:` list whose every glob matches a tracked file (and not most of the repository), every rule file in the index and every index row a file, every repository file a rule names (a path, a `module.symbol` or a distinctive name defined in the code) inside that rule's own `paths:` or its `mentions:`, and no line twice across the set. Its sibling `test_claude_md_citations.py` holds every citation of the set to the code: a path must be tracked, a symbol cited at a file, module or class (`gui_app.py::_on_cameras_changed`, `scene_fixture.HANDHELD_BOARD`) DEFINED there (an import is no definition), a `METHOD /route` declared by a server, and a name, env var, ROS topic, route, flag or pin must occur in the code (tracked text outside `docs/`, `.claude/` and Markdown, read without its comments (Python: every comment; other languages: whole-line comments), so neither the memory nor a stale comment proves it; a name spelled only in a Python docstring still counts); a citation that names nothing on purpose (a file the line calls deleted, a dependency's function, a run-time file) is an entry of `robotis_ai_setup/tests/fixtures/claude_md_citation_exemptions.json` (exact span, its count in that file, kind, reason), which fails once the citation resolves or its count changes. `docs/KNOWN-ISSUES.md` and the changelog are not held: naming what is gone is their purpose. The memory must also equal `robotis_ai_setup/tests/fixtures/claude_md_snapshot.json` (per file: paths, mentions, ordered line hashes): after a deliberate change, run `python3 robotis_ai_setup/tests/tools/claude_md_snapshot.py --accept "<why>"`, which writes the reason as one new file under `robotis_ai_setup/tests/fixtures/claude_md_accepts/`, so it shows beside the change and two branches never conflict on it.
- **Present-tense invariants only.** The dated story goes to a new file under `docs/changelog/`, living status to `docs/KNOWN-ISSUES.md`; never stack dated sections in the memory. State the rule and just enough "why" to stop someone undoing it. **Cite symbols, never line numbers** (`gui_app.py::_on_cameras_changed`). If the memory disagrees with the code, the code wins: fix the memory in the same change.

## What this is

**EduBotics**: a vertically integrated stack for teaching Physical AI on **ROBOTIS OpenMANIPULATOR-X** arms (plus the EduBotics Feetech arm V1) to **German-speaking students**. Student lifecycle: install `.exe` → setup wizard → record demos (ROS 2 teleop) → train policy (cloud GPU: ACT on a RunPod GPU, cheapest first and usually outside the EU, paid in training hours from the teacher's pool (1 hour = 1 started hour of counted GPU training time)) → inference („In der Cloud" on a Modal GPU while the arm stays at the student's robot; the shipped robot images carry CPU torch, so there is no local GPU target, and the classroom Jetson was retired on 2026-11-09) → optional **Roboter Studio** (Blockly or real Python/Java authoring + AprilTag perception + manual arm control).

Students run Windows 11 PCs without GPUs; a managed ACT training runs on a RunPod pod (Community in any region, then Secure in the EU GDPR data centres, then Secure in any region, owner E42; a Modal L4 as a last rung only while the operator's emergency switch `MANAGED_MODAL_RUNG=1` is set; only ACT is trained; the legacy Modal path takes no new rows), its checkpoints passing through the Cloudflare R2 bucket (default jurisdiction, owner E40); Cloud-Inferenz runs on a Modal T4 in the EU (an L4 when no T4 is free). The product ships as one `.exe` that installs a bundled WSL2 Ubuntu 22.04 distro named `EduBotics` containing Docker Engine + four containers; **no Docker Desktop**. Images pull from **GHCR (primary) with Docker Hub fallback**. The teacher/admin web dashboard is a separate Railway deploy. Installs are online-only. Single git repo, no submodules; ROBOTIS upstream (`open_manipulator/`, `physical_ai_tools/`) is absorbed as plain directories.

## Repository topology

| Path | Role |
|---|---|
| `VERSION` | Single-line product version (source of truth for the 4-site bump, see Deploy) |
| `open_manipulator/` | Absorbed upstream ROS 2 arm bringup + Dynamixel + C++ `ros2_control` (reaches the image via the **overlay** model) |
| `physical_ai_tools/physical_ai_server/` | The ROS node package: LeRobot recorder, inference, **Roboter Studio `workflow/`**, safety. **COPY-wholesale** into the image |
| `physical_ai_tools/physical_ai_interfaces/` | ROS msgs/srvs (the wire-int contract with React) |
| `physical_ai_tools/physical_ai_manager/` | React 19 SPA on Vite 8; one codebase, student + teacher-web builds |
| `robotis_ai_setup/` | EduBotics-authored core: `gui/` (EduBotics.exe), `installer/`, `wsl_rootfs/`, `docker/`, `cloud_training_api/`, `modal_training/`, `runpod_training/` (the trainer image, its proof and E2E harness), `modal_inference/`, `supabase/`, `pi_agent/`, `tests/`, `scripts/` |
| `docs/` | Checked-in docs; `docs/decisions/` the decision record, `docs/specs/` the durable specs, `docs/plans/` gitignored (see the companions above) |
| `tools/` | Operator utilities: `docker-hub-cleanup.sh`, `modal-cleanup.sh`, URDF export, the tower kit's print generators, every one reading the fixture contract (`generate_scene_mat.py --arm v1|omx`, `generate_calibration_target.py --arm v1|omx` / `--fixture-tags`, the Kamera-Tafel `generate_kamera_tafel.py` (it reads `scene_fixture.HANDHELD_BOARD`, below the contract block), and the object-tag sheet `generate_apriltags.py`, which refuses the calibration's reserved ids 400–586 in every mode), the classroom safety poster `generate_safety_page.py` (it reads the kit guide's „Sicherheit an der Roboterstation“ and embeds the OFL faces `tools/fonts/`), the contract's React export `export_scene_fixture.py`, the tower guard's arm-cell generator `export_arm_cells.py`, `build_v1_urdf_assets.py` (+ `v1_fullres_link_extents.py`, the box test's full-resolution fixture), `feetech_provision.py` |
| `classroom_kit/` | The tower kit's generated print files (`scene_mat_v1.pdf`, `scene_mat_omx.pdf`, `calibration_target_v1.pdf`, `calibration_target_omx.pdf`, `fixture_tags.pdf`; printed by a print shop and shipped with each kit, D26), the Kamera-Tafel `kamera_tafel.pdf` (A4, printed by the school on any printer at any size; byte for byte also `physical_ai_manager/public/kamera_tafel.pdf`, the panel's „Kamera-Tafel drucken (PDF)“), the object-tag sheet `apriltags.pdf/.png`, and the safety poster `sicherheit_im_unterricht.pdf` (A3, its fonts embedded, printed and laminated by the print shop, one per robot station); the teacher's kit guide is `tools/classroom_kit_README.md`, the tower assembly `docs/TURM-KIT-AUFBAU.md` |
| `native/` | The native arm kit (spec B/C; `native/README.md`): the board protocol, the HAT firmware, the arm link, the development doubles, the bench tools and the Windows spikes. Its tests are `robotis_ai_setup/tests/test_native_*.py` (CI job `native-tests`) |
| `.github/` | `ci.yml` (32 validator jobs), 9 deploy/build workflows (`trainer-image.yml` and the installer's read-only build `installer-build.yml` among them), the native app's `native-proof.yml`, the weekly canary on the newest runner images `canary-latest-images.yml`, the nightly full-history secret scan `secret-scan-nightly.yml`, lint/parity scripts |

Never treat as source: `robotis_ai_setup/gui/dist/` and `installer/output/` (build output, absent from the tree), `installer/assets/edubotics-rootfs.tar.gz(+.sha256)` (gitignored, produced by `wsl_rootfs/build_rootfs.sh`). `docker/versions.env` is CI-generated and absent from the tree (GUI readers fall back to `latest`; the Pi's `pi_agent/constants.py` falls back to `APP_VERSION`). `supabase/_archive/` holds 20 pre-squash `.sql` files (19 numbered 002-021, 014 absent, plus `migration.sql`): git-blame reference only, never applied; its README's "21" count is wrong. The parent `C:\Users\svend\cloud\CLAUDE.md` is a 2-line pointer stub; leave it alone.

### Licence headers (every new or changed file)

The licensing principle (EduBotics' own code proprietary, ROBOTIS-derived code Apache-2.0), the not-yet-settled licensor placeholders the bullets below refer to, the licence files, the manifests and the generated licence lists: `.claude/rules/licensing.md`.

- **A new EduBotics file's header** reads `Copyright <year> Sven Danil Borodun (EduBotics). All rights reserved.` (owner decision 2026-11-09: the source headers keep this name; only the legal documents and installer texts carry the placeholders above) followed by `Proprietary and confidential. Licensed under the EduBotics End-User Licence Agreement; see LICENSE at the repository root.`
- **A ROBOTIS file** keeps its ROBOTIS copyright, its whole Apache notice and its `Author:` lines. Once EduBotics changes its CONTENT relative to the absorbed upstream (`b0b601fa`), it gains `Modifications copyright 2026 Sven Danil Borodun (EduBotics)` directly under the copyright line (Apache-2.0 §4(b)/(c)).
  - A file byte-identical to upstream carries no such line: judge by a content diff, never by `git log --follow`, which mis-follows tiny identical files.
  - A file split out of a ROBOTIS file is a ROBOTIS file: `StudentApp.js` came out of `App.js`.
- **Never** put an Apache header on EduBotics code, and never replace a ROBOTIS copyright line. A 2026-03-28 rebrand did exactly that to 46 files (`tests/test_licence_headers.py`).

## Big-picture architecture

9 layers, top to bottom:

1. **Windows installer + WSL2 rootfs**: `robotis_ai_setup/installer/` (Inno Setup + PowerShell), `robotis_ai_setup/wsl_rootfs/` (Ubuntu 22.04, Docker `5:27.5.1-1~ubuntu.22.04~jammy` + containerd `1.7.27-1` pinned)
2. **Windows tkinter GUI (`EduBotics.exe`)**: `robotis_ai_setup/gui/` (PyInstaller); wraps every Docker call as `wsl -d EduBotics -- docker …`
3. **Robot-arm bringup (ROS 2 Jazzy + Dynamixel / Feetech)**: `open_manipulator/`, overlay + plain-COPY scripts in `robotis_ai_setup/docker/open_manipulator/`
4. **Docker Compose (3 containers on `ros_net`, plus the network-less `code_runner`)**: `robotis_ai_setup/docker/`
5. **Dataset recording (LeRobot 0.5.1, in the native engine 0.6.1; dataset codebase v3.0)**: `physical_ai_tools/physical_ai_server/`
6. **React 19 SPA (student + web dashboard)**: `physical_ai_manager/`; `Dockerfile` (student), `Dockerfile.web` (Railway), `Dockerfile.opi` (Orange Pi)
7. **Cloud training (Railway + RunPod + Modal + Cloudflare R2 + Supabase)**: `cloud_training_api/`, `modal_training/`, `runpod_training/`, `supabase/` (see „Managed ACT training")
8. **Inference**: Cloud-Inferenz only (`main` has no local inference since spec C's C4-02; `release/2.41` keeps its GPU-gated one) = `physical_ai_server/inference/cloud_*.py` + `chunk_engine.py`, `robotis_ai_setup/modal_inference/`, `cloud_training_api/app/routes/inference.py` + migration 048 (see „Cloud-Inferenz")
9. **Roboter Studio**: `physical_ai_server/workflow/` (Blockly and the Python/Java coding suite; the camera tower's fixture contract `scene_fixture.py`, its guard `fixture_guard.py`, the arm model `arm_model.py` and the automatic calibration `autocal/`) + `robotis_ai_setup/docker/code_runner/` + `cloud_training_api/app/routes/workflows.py` + migrations 008→041

The tenth layer, the classroom Jetson Orin Nano (a shared remote inference target), was retired on 2026-11-09: its agent, its cloud routes and its React flow are deleted and migration 053 drops its database objects; old `inference_runs` rows with `backend = 'jetson'` stay readable.

```
Windows GUI ─wsl→ EduBotics distro (Docker; images from GHCR, Hub fallback)
              ├─ open_manipulator   (ROS 2 + Dynamixel/Feetech + USB)
              ├─ physical_ai_server (ROS 2 + PyTorch + LeRobot + s6 + Roboter Studio)
              │        ▲  two unix sockets in the code_runner_ipc volume
              ├─ code_runner        (CPython + JDK sandbox; no network, no device)
              └─ physical_ai_manager (nginx + React, :80)
                        │  HTTPS
   Railway FastAPI (cloud_training_api, scintillating-empathy-production-1068)
   ├─ Modal SDK .spawn() ─→ Modal worker (L4 / A100 GPU) ─→ HuggingFace Hub    (legacy: takes no new rows since 052)
   ├─ dispatcher ─ RunPod REST v2 ─→ RunPod pod (edubotics-trainer; Community anywhere, then Secure EU, then Secure anywhere) ─┐ managed ACT, one attempt at a time;
   │            └─ Modal SDK .spawn() ─→ Modal train_managed (L4) (only with MANAGED_MODAL_RUNG=1) ──────────┤ the attempt calls
   │        ▲ POST /trainings/worker/{id}/{attempt}/… (worker token) ◄───────┘ the API back
   │          checkpoints: presigned PUT/GET ─→ Cloudflare R2; the API publishes to HuggingFace (one commit)
   ├─ Modal SDK sessions.start / terminate ─→ Modal edubotics-inference (sessioned @app.server, T4 or L4, EU)
   │        ▲ HTTPS from physical_ai_server, one request per observation, edge + connect token on each;
   │          the container reaches Supabase only through four anon RPCs
   └─ supabase-py (service-role) ─→ Supabase (Auth/Postgres/Realtime)
```

## Six non-negotiable rules

These exist because we paid for the lesson. Don't undo without explicit user agreement.

Each rule below is the binding statement; its full text, with every sanctioned exception and the tests that fence it, is the rule file named after it, which loads by itself when you touch the code it governs.

### 1. German UI / English code

German, with literal `ä ö ü ß`, for everything a student, teacher or admin reads (tkinter labels, React UI, API `detail` fields, user-visible log strings, toasts); English for everything the maintainer reads (code, comments, docstrings, internal logs, JSON keys, commit messages). The one sanctioned exception is the `[TECHNIK] ` line. Full rule and its CI lint: `.claude/rules/rule-1-german-ui.md`.

### 2. Hardware safety lives in xacro + entrypoint, not software overlays

Inference runs the upstream policy's actions raw: protection is hardware-enforced (the xacro limits, the gripper current limits, torque-off on shutdown) or warning-only. The sanctioned exceptions are the activation gate (nothing moves at container start), the teleop force/collision e-stop, the code runner's four conditions, Cloud-Inferenz's owner-decided hold and end rules, and the two camera-tower guards; further owner sign-offs under this rule (the arrival trim, the Position floor check, the grasp height, a few more) live in the rule file of the code they govern. **Any OTHER software safety guard that modifies the pipeline: stop and ask the user.** Full rule: `.claude/rules/rule-2-hardware-safety.md`.

### 3. The shipped image must reflect the repo

physical-ai-server and code-runner are COPY-wholesale, open-manipulator ships through the sha256-verified overlay chain (a new overlay must join it), the RunPod trainer image is digest-pinned and built by its own workflow, the Orange Pi's two bases are built by hand, and `image-source-parity` guards the rest. Full rule: `.claude/rules/rule-3-image-reflects-repo.md`.

### 4. Service-role key bypasses RLS: authorization is your job

Every cloud-API query runs as service-role, so every endpoint touching another user's data calls an ownership assert (the teacher, workgroup and workflow helpers answer a German 404, never a 403, so existence never leaks). The request roles are default-deny in the database since 057: a new table, column, sequence or function is invisible to them until its own migration grants it and `supabase/request_role_allowlist.json` names it. Full rule: `.claude/rules/rule-4-authz-database.md`.

### 5. Don't introduce drift between the LeRobot pinning sites

`lerobot[pi,smolvla,peft]==0.5.1` agrees across its pin sites (the inference app's plain `lerobot==0.5.1` is one of them) and the generated training lock; a bump is one PR across every site. Only the native engine's lock names another (0.6.1, the recorder and Daten), while the cross-version fence proves that the 0.5.1 trainer trains what it records; `numpy==1.26.4` and `scipy>=1.14.0,<1.18` cap every server image; no server image carries torchcodec. Full rule: `.claude/rules/rule-5-lerobot-pins.md`.

### 6. CI/CD deploys

A push to `main` deploys the cloud API (W2) and the teacher web (W3), never the database; migrations (W1) run only from `release.yml` on a tag (or that workflow dispatched by hand) or by the „Run workflow" button; advertising a client release (W6, `publish-gui-version.yml`) runs only by hand; since 3.0.0 a tag on `main` is cloud-only and the WSL product ships from `release/2.41`; the Modal apps and the Orange Pi bases deploy manually. Full rules: `.claude/rules/rule-6-ci-cd-pipeline.md` (with the release steps and the four-site version bump), `.claude/rules/rule-6-manual-deploys.md`, `.claude/rules/ci-guardrails.md`; building images by hand: `.claude/rules/rule-3-image-reflects-repo.md`.

## Common commands

Test counts are dated snapshots (re-measured 2026-11-21 at release 2.41.0 on a macOS host with CI's pinned Python 3.12.13 venv, no `pwsh`, no tkinter in that venv); what is durable is the SHAPE. A number that no longer matches is a stale doc, not a regression; only a non-zero failure count means something.

### Run tests

```bash
# GUI / installer / deps-free contract tests (Ran 3390 on 2026-11-21, ~200 s; cross-platform)
cd robotis_ai_setup && python -m unittest discover -s tests -v
# tests/ has no __init__.py: dotted paths FAIL; use discover. In CI's pinned venv without pwsh and tkinter it ends
# `FAILED (errors=5, skipped=76)`: the 5 are test_gui_theme (no tkinter; that is the environment, not a regression), and the
# executed installer tests skip without pwsh (under GitHub Actions a missing pwsh fails). Skipped off Windows:
# test_device_manager, test_docker_manager(_wsl), test_wsl_path_convert; opt-in: EDUBOTICS_GUI_RENDER_TESTS=1 (Tk render).

# Orange Pi agent (deps-free; also NO __init__.py)
cd robotis_ai_setup/pi_agent && python -m unittest discover -s tests -v   # Ran 769, OK (skipped=1), ~65 s

# Server tests: Roboter Studio workflow + IK + the tower calibration and guard + node + Daten 2.0 (4176 pass / 25 skip on
# 2026-11-21, Python 3.12; ~4.5 min with pytest-xdist `-n 8 --dist loadfile`, a local tool, not a repo dependency; the serial
# run takes several times longer). The real-detector tests (test/pupil_required.py) need pupil_apriltags==1.0.4 and skip
# without it unless EDUBOTICS_REQUIRE_PUPIL=1 (CI sets it).
# Needs numpy + opencv and, for the Daten modules, pyarrow, av and huggingface_hub (CI pins the server image's versions on
# Python 3.12: pyarrow==25.0.0 av==15.1.0 huggingface_hub==1.23.0). A Python without those three still collects and runs
# everything else: each dependent module skips through pytest.importorskip. The LeRobot-only tests skip outside the server
# image; CI runs them inside it (docker-publish.yml::smoke-test).
cd physical_ai_tools/physical_ai_server && python -m pytest test/ -q -n auto --dist loadfile --max-worker-restart=0   # pytest-xdist; serially ~20 min on an M5 Pro

# Cloud API tests (Ran 1374, OK on 2026-11-21, Python 3.12 with CI's pins (ci.yml python-unit-tests) incl. boto3/botocore and, since
# the local token check, "PyJWT[crypto]==2.15.1"; stubs fastapi/supabase via sys.modules). EDUBOTICS_HF_TOKEN_KEY is
# CI's dummy (32 zero bytes, base64): a required secret since 2026-10-04, so app.main does not import without it.
cd robotis_ai_setup/cloud_training_api
SUPABASE_URL=http://ci.test SUPABASE_SERVICE_ROLE_KEY=ci_test \
MODAL_TOKEN_ID=ci_test MODAL_TOKEN_SECRET=ci_test \
EDUBOTICS_HF_TOKEN_KEY=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA= \
python -m unittest discover -s app/tests -v

# Cloud-Inferenz Modal app, Modal-free (server core under TestClient, session backend against a fake PostgREST, the app
# file read as an AST). Needs numpy + fastapi, httpx, aiohttp and "uvicorn[standard]" at CI's pins (ci.yml python-unit-tests);
# pytest, not unittest (shared conftest.py fixtures). The robot-side cloud tests are in the server suite (aiohttp: importorskip).
cd robotis_ai_setup/modal_inference && python -m pytest tests -q

# React (vitest, 349 files / 5969 passed + 2 expected fail on 2026-11-21, ~22 s). Run in CI as ci.yml::react-tests, the WHOLE suite.
cd physical_ai_tools/physical_ai_manager && npm test

# `--ext .js,.jsx` is NOT optional: without it eslint lints only `.js` and every `.jsx` goes unread.
npx eslint --ext .js,.jsx --max-warnings 0 src/
```

### Lint / validate

```bash
# Shell (mirrors ci.yml::shell-lint, 7 scripts)
shellcheck -S error robotis_ai_setup/docker/build-images.sh \
                    robotis_ai_setup/docker/open_manipulator/entrypoint_omx.sh \
                    robotis_ai_setup/wsl_rootfs/build_rootfs.sh \
                    robotis_ai_setup/wsl_rootfs/start-dockerd.sh \
                    robotis_ai_setup/pi_agent/setup.sh \
                    robotis_ai_setup/pi_agent/systemd/edubotics-pi-firstboot.sh \
                    physical_ai_tools/physical_ai_manager/scripts/railway-deploy.sh

# Compose (CI writes a fake .env first; without one expect "variable is not set" noise)
docker compose -f robotis_ai_setup/docker/docker-compose.yml \
               -f robotis_ai_setup/docker/docker-compose.gpu.yml config

# The hash locks (ci.yml::python-locks; needs the uv of .github/scripts/uv-requirements.txt; `write` after editing an input)
bash .github/scripts/python_locks.sh check

# Python compileall: NINE roots, exactly as CI has them (CI carries a per-root zero-file floor)
python -m compileall -q robotis_ai_setup/gui robotis_ai_setup/scripts \
  robotis_ai_setup/cloud_training_api robotis_ai_setup/modal_training robotis_ai_setup/modal_inference \
  robotis_ai_setup/runpod_training \
  robotis_ai_setup/pi_agent \
  physical_ai_tools/physical_ai_server/physical_ai_server \
  robotis_ai_setup/docker/physical_ai_server/patches
```

### Bootstrap (run once)

```bash
cd robotis_ai_setup && python scripts/bootstrap_admin.py --username admin --full-name "Sven"
```

## When to ask the user

Act autonomously on: reading files, editing code with low blast radius, running local tests/lints, building images locally, spawning sub-agents for research.

**Ask first** for:

- `git push` (never force-push to `main`)
- `wsl --unregister EduBotics` (destroys the VHDX → volumes `ai_workspace`, `huggingface_cache`, `edubotics_calib` gone)
- `docker compose down -v` or `docker volume rm` of `huggingface_cache` / `edubotics_calib`
- Force-push, `git reset --hard`, `git clean -fd`, `--no-verify`
- Stopping a student's running training (charges its started hours)
- RunPod: creating, locking or deleting pods on the production account, and changing `TRAINING_DISPATCH`, `RUNPOD_LADDER`, `MANAGED_ACT_CAP_S` or `MANAGED_MODAL_RUNG` on Railway (each spends money or moves where student data is processed); running `runpod_training/e2e/pod_key_check.py --run` (creates pods); any paid end-to-end check beyond the owner's budget (E7: $5 in total)
- Starting W6 (`publish-gui-version.yml`): it offers the release to every school PC and Pi, and nothing moves them back
- `modal deploy`, `modal container stop` or `modal app stop` on `edubotics-inference` (a stop ends every live cloud run on it)
- `supabase.auth.admin.delete_user` calls
- Rotating production secrets, editing CI/CD config, revoking any Supabase signing key or API key or any provider token (Modal, Cloudflare R2, RunPod, Hugging Face) that production may still use
- Setting `AUTH_VERIFY_MODE`, `CLIENT_IP_SOURCE` or `TRUSTED_PROXY_HOPS` on Railway, or removing an admin's MFA factor (each changes who the API believes a caller is)
- Changing this repository's visibility, creating or writing the public release repository, setting `vars.RELEASES_REPO` / `secrets.RELEASES_REPO_TOKEN`, or changing the Railway `GUI_RELEASE_REPO` / `GUI_DOWNLOAD_URL` by hand (every GUI and Pi updates from them; `docs/deploy/PRIVATE-REPOSITORY.md`)
- Changing safety-critical paths (torque-disable, sync-verification tolerance, ownership assertions, Dynamixel current limits, the manual-mode arbiter/lock order, the motion-lock policy, collision gating, the Feetech torque-on guards and their edge ceilings, `LINK_RADIUS_M + ZONE_MARGIN_M`, the two HOME families and the V1's HOME, the Cloud-Inferenz ceilings and its hold / stall / end rules, the camera-tower guard and the V1 driver's tower check with every constant of the fixture contract they read, the OMX joint-1 window, the arm check's own motion, the arrival trim)
- Renaming files other layers reference (overlay targets, ROS topics, env var names, RPC signatures)
- Touching the training-hour ledger: `start_training_safe`, the `credit_*` functions, `stop_training`, `requeue_training`'s lost-time rule, the settlement / close / reparent / guard triggers or the immutability trigger (the workgroup pool and the teacher pool are load-bearing)
- Reintroducing software-side inference safety guards (Rule §2)

## Spec-before-code for multi-layer features

Any feature touching more than one of the 9 layers gets a one-page dated spec+plan in `docs/plans/` BEFORE the first commit, with an explicit **"Non-goals (this round)"** section carrying trigger conditions. The page is throwaway: delete it once the feature lands, record an owner decision it carries in `docs/decisions/`, and move a spec that must outlive its feature to `docs/specs/` (never a force-add into `docs/plans/`). Durable invariants graduate into this file; dated narratives go to `docs/changelog/`; living status goes to `docs/KNOWN-ISSUES.md`.

## When in doubt

The single source of truth is **the code**. This file describes invariants at the time it was written; verify against `git log` and the current file when stakes are high, and fix this file in the same change when it disagrees.

When you find an obstacle, **find the root cause** instead of bypassing it (never `--no-verify`, never `@pytest.skip`, never short-circuit an `apply_overlay` sha256 assertion that is telling you upstream renamed something).
## Where the rest lives

Every file under `.claude/rules/` loads by itself when a session reads, writes or edits a file its `paths:` match (see the top of this file). Read one directly to plan or answer before touching code.

| Rule file | Covers |
|---|---|
| `.claude/rules/rule-1-german-ui.md` | Rule §1 in full: the `[TECHNIK]` exception, the `german-strings-lint` scopes |
| `.claude/rules/rule-2-hardware-safety.md` | Rule §2 in full: protection in xacro/entrypoint, the activation gate, the teleop e-stop, the code runner's four conditions, Cloud-Inferenz on the rail, the camera-tower guards |
| `.claude/rules/rule-3-image-reflects-repo.md` | Rule §3 in full: COPY-wholesale images, the overlay chain, the trainer image, the Pi bases, parity; server packaging; building images |
| `.claude/rules/rule-4-authz-database.md` | Rule §4 in full: ownership asserts, local JWT verification, admin aal2, default-deny request roles, the training-hour ledger, managed-training and inference-session tables |
| `.claude/rules/rule-5-lerobot-pins.md` | Rule §5 in full: the LeRobot pin sites, the training lock, numpy/scipy caps, no torchcodec, the torch surface |
| `.claude/rules/rule-6-ci-cd-pipeline.md` | Rule §6, workflows: W1–W6, the two shipping branches, release.yml, production gates, the release channel, hash locks, the Pi tarball, the native app's proof workflow; the release steps and the version bump |
| `.claude/rules/rule-6-manual-deploys.md` | Rule §6, manual deploys: the Modal apps, managed-training operator state and rollback order, the Pi bases, applying migrations |
| `.claude/rules/licensing.md` | The licence files, manifests, generated licence lists, fonts |
| `.claude/rules/windows-gui-installer.md` | Windows host/WSL2/container lifecycle, the GUI, the installer: disk and unregister safety, finalize exit codes, the virtualization verdict |
| `.claude/rules/config-env-registries.md` | The GUI-managed `.env`, image/compose coupling, registries, `versions.env`, `ROS_DOMAIN_ID`, `EDUBOTICS_*` env forwarding |
| `.claude/rules/hf-token.md` | The student's Hugging Face token: storage, the encrypted relay to the robot, the node's token slot (a file in the images, memory in the native app) |
| `.claude/rules/orange-pi-agent.md` | The Orange Pi agent: self-repair, robot login and claiming, maintenance roles, firewall, version skew, the lifecycle lock |
| `.claude/rules/robot-activation-collision.md` | The activation gate, the command rail, the teleop collision e-stop and its recovery |
| `.claude/rules/cameras.md` | The native camera bridge, the scene-camera profile, the tower camera's capture split, usb_cam |
| `.claude/rules/robot-profiles-wizard.md` | Robot types and the ArmProfile registry, adding a robot type, the profile-aware setup wizard |
| `.claude/rules/v1-studio-feetech.md` | The Feetech V1: assets, IK, HOME, link boxes, the driver's torque and edge guards, provisioning, scan |
| `.claude/rules/cloud-api.md` | Cloud API invariants: one worker, schema fingerprint, /health and /version, GDPR deletion and export, rate limits, CORS, routes, admin MFA, passwords |
| `.claude/rules/supabase-migrations.md` | The migration list, rollback order, timestamp ordering |
| `.claude/rules/daten-datasets.md` | Daten 2.0: sidecar, link tokens, download worker, node service, sync model, guarded uploads, the edit engine, the Daten tab |
| `.claude/rules/dataset-repair.md` | A damaged dataset: what proves a take, what „Reparieren“ keeps, what a removal waits for, an edit that was cut off |
| `.claude/rules/dataset-generations.md` | How a dataset is stored on Windows: generation folders behind a pointer file, `platform_compat`, the native data root, the workers and their clean-up there |
| `.claude/rules/recording-session.md` | Recording: path confinement, private uploads, the FSM, environment-stop finalize, checkpoints, the recorder lock |
| `.claude/rules/recording-capture.md` | Capture: decided slots, the record rules, never overwriting a dataset, names and disk floors, signal status |
| `.claude/rules/dataset-provenance.md` | D14 and the scene-camera and record-rule stamps of a dataset |
| `.claude/rules/inference-hf-worker.md` | The processor allowlist, local inference's removal, the HF upload worker |
| `.claude/rules/cloud-inference.md` | Cloud-Inferenz end to end: contract, Modal server, reserve/arm/connect, robot schedule, node, page |
| `.claude/rules/managed-training.md` | Managed ACT training on RunPod: ladder, worker, resume, artifact judging, lost GPUs, cap and continuation, the Training tab |
| `.claude/rules/studio-code-runtime.md` | Roboter Studio overview; the coding suite's runtime: `robot_api.py`, sockets (named pipes on Windows), debugger, errors, output bounds, live values, sandbox |
| `.claude/rules/studio-code-editor.md` | The code editor: Sammlung for code, tokenizer, indentation, paste, checked insertion, code autosave |
| `.claude/rules/studio-mode-arbiter.md` | Roboter Studio mode and lifecycle; the manual-mode arbiter, lock order, re-lock and home glide, callback groups |
| `.claude/rules/studio-motion.md` | Motion, IK and floors: home guard, arm model, velocity floor, motion-lock policy, arrival trim, destinations, Positions, grasping |
| `.claude/rules/studio-calibration.md` | The tower-kit calibration: fixture contract, mat check, arm check, Kamera-Tafel lens step, skip, state topic |
| `.claude/rules/studio-perception-replay.md` | AprilTag perception, the object catalog, grasp verification and reclaim, trajectory record/replay |
| `.claude/rules/studio-vormachen.md` | Vormachen: the teach session, its windows, leader mode, recording clean-up, inserting as a program |
| `.claude/rules/studio-simulation.md` | The simulator world, previews, the sim table and stage, no-go zones and the path guard, workflow caps |
| `.claude/rules/studio-blockly-contract.md` | The Blockly ↔ server contract: block ids, the preview, sentinels, procedure frames, interpreter errors and caps |
| `.claude/rules/studio-editor-canvas.md` | Editor UI 1/2: document content, dock, mode frame, panes, header, save status, Blockly canvas, Sammlung, UrdfTwin |
| `.claude/rules/studio-editor-state.md` | Editor UI 2/2: interpolated twins, server-pushed fields, variable names, SAVE/RUN allowlists, deserialization, document identity |
| `.claude/rules/react-app-core.md` | React app core: build, Sucher, primitives, rosbridge, the MJPEG reader, dual build and CSP, lazy chunks, icons, self-update |
| `.claude/rules/react-home-record.md` | The Startseite, the V1 tower placement hint, the Aufnahme page |
| `.claude/rules/react-session-pi.md` | Tab gating, the login gate, legal links, Pi mode, port-80 nginx rules, browser storage, handover, sign-out |
| `.claude/rules/react-station-pages.md` | The page in the native app's window (spec C, C4-08b): which of four hosts a page is, the System tab of a Windows PC, refusals, the arm under power |
| `.claude/rules/ci-guardrails.md` | The ci.yml jobs and the deploy-workflow hardening |
| `.claude/rules/native-firmware.md` | The HAT firmware: two tasks and what crosses between them, what each may do, restarts, the QEMU proofs and their limits, the bench programs that move its arm, the unmeasured list |
| `.claude/rules/native-wire-inventory.md` | The wire inventory (spec C, C4-02, C4-02b): the typed manifest of every ROS name between React and the robot, both halves that hold the code to it, what each refuses |
| `.claude/rules/native-engine.md` | Spec C's native engine: messages built from the IDL text, the `compat_ros` shim packages, rosbridge's JSON conversion, the compatibility runtime under rclpy's vendored scheduler, the differential proof, the robot tier and how every process is spawned |
| `.claude/rules/native-rosbridge-mjpeg.md` | Spec C's robot-tier HTTP: the internal secret and the exclusive listener, the rosbridge 2.4.2 subset, the MJPEG source, their transcripts against the reference image |
| `.claude/rules/native-station-front.md` | Spec C's station front: the rules of a request in their order, the window's session, static files by manifest, the hops to the robot tier and the Daten sidecar, the account's port, what its log may hold |
| `.claude/rules/native-station-supervisor.md` | Spec C's station behind the front: the owner of every child process and its budgets, whether somebody holds the arm, `/api/system` held to the Pi agent's answers, the robot kit shared by a PC's accounts, the IT's policy, the environment of a start, the Protokoll |
| `.claude/rules/native-arm-bridge.md` | The arm bridge: heartbeat, rail, power, home |
| `.claude/rules/native-capture.md` | Spec C's cameras: the capture process and its own OpenCV, which camera has which role, what a picture must be, the proof between camera and robot tier, the previews |
| `.claude/rules/native-network-trust.md` | The engine's own HTTPS calls in a school's network (P17): Windows' certificate store in every process, the school's proxy through WinHTTP, what stays on loopback |
| `.claude/rules/native-sandbox.md` | The wall around a student's Python and Java on Windows (C6-03): AppContainer and Job Object, the broker and its self-test, the one folder a program reads and the one it writes |
