# native/ — the native arm kit (firmware and arm link)

Who runs, who talks to whom and where things lie: [`docs/NATIVE-ARCHITECTURE.md`](../docs/NATIVE-ARCHITECTURE.md). This page is the folders.

Everything of the native product lives here (spec B, decision D-B1): the board protocol, the
firmware of the Waveshare Bus Servo Driver HAT (A), the arm-link process, the development doubles,
the bench tools and the Windows spikes. Spec C adds its own siblings later. Every test of `native/`
lives in `robotis_ai_setup/tests/test_native_*.py` (D-B2), which CI's `native-tests` job runs (its
own job since 2026-12-11, split from `python-tests` by `.github/scripts/unit_test_partition.py`); a
test that needs the C compiler asks `hostbuild.need_compiler` and fails there instead of skipping when
the runner has none (review CI-20).

| Folder | What | Shipped |
|---|---|---|
| `protocol/` | The wire and the arm spec as data, rendered into the C and Python codecs and the vectors | `edubotics_boardproto` in the app |
| `firmware/` | The board core in portable C11, the HAT (A) build and its host checks | the firmware image |
| `armlink/` | The arm-link process: board client, discovery, the command rail, the leader | in the app |
| `devboard/` | Simulated hardware for development and CI: the soft board, the servo bus, the PC's USB ports ([README](devboard/README.md)) | never |
| `bench/` | The owner's bench scripts and their records ([README](bench/README.md)) | never |
| `spikes/` | What Windows must do, measured as a standard user ([README](spikes/README.md)) | never |
| `engine/` | Spec C's robot-tier engine: `edubotics_idl` (messages built from the IDL text, C4-03), `compat_ros` (the ROS import names: the message packages and `rclpy`, whose scheduler is rclpy 7.1.4's own four files), `edubotics_runtime` (the thin layer beneath them, C4-04), `edubotics_robot` (the robot tier: `python -X utf8 -I -m edubotics_robot --control <n>`, today's node on the runtime, C4-05), `edubotics_station` (the station: the page's web server on 127.0.0.1, `python -X utf8 -I -m edubotics_station --control <n> --web <dir>`, C4-07), `edubotics_proc` (process helpers: `spawn_child`, the control channel, the kill-on-close Job, `win_timing`), `edubotics_sources.py` (today's files the engine imports); the invariants are `.claude/rules/native-engine.md`, `.claude/rules/native-station-front.md` and `.claude/rules/native-network-trust.md` | in the app |
| `capture/` | Spec C's capture process, `edubotics_capture` (C4-10, C4-10b): the only one that opens a camera, on an interpreter folder and an OpenCV of its own; `gui/app`'s camera modules run in it | in the app |
| `sandbox/` | `edubotics_sandbox` (C6-03): the broker of the students' Python and Java programs, their AppContainer and Job Object; the invariants are `.claude/rules/native-sandbox.md` | in the app |
| `host/` | `edubotics_host` (C4-12a): the app's window, which starts the station, shows its page and ends in order; the invariants are `.claude/rules/native-host.md` | in the app |
| `packaging/` | The app and its two installers (C7-01): `build.ps1`, below. Spec C's Python stack (C4-01): `python.pin` (the python-build-standalone base), the hash locks, `stage_base.ps1`, `make_dev_venv.sh`, `import_roots.py` (C4-05); `stage_sandbox.py` with `jdk.pin` (C6-03): the folder a student's program can read | the base, the locked sites, the import roots and the sandbox's folder |
| `ci/` | Spec C's proof workflow `.github/workflows/native-proof.yml`: the Windows leg's scripts ([README](ci/README.md)) | never |
| `tests/` | Fixtures and their tools (spec B's tests are under `robotis_ai_setup/tests/`), and spec C's pytest root on the native stack | never |
| `KEYS.md` | The custody runbook of every signing key | — |

## protocol/ — one source of the wire (B01) and of the arm spec

| Path | What |
|---|---|
| `bp_schema.py` | The board protocol and the arm-link IPC as data: every message, field, size kind, ACK deadline, code and enumeration (appendix protocol §1–§4). |
| `arm_spec.py` | The V1 follower and its leader as data: windows, speed limits, margins, the provisioning fingerprint, the collision stop's model and scope (B16; its gravity chain and link masses read from the driver geometry's source); its hash (`ARM_SPEC_HASH`) is what the board states in ARM_SPEC after every HELLO_ACK and the arm link refuses on (owner D6). |
| `render.py` | Renders the C codec, the Python codec, the arm spec's C header and Python module, and the vectors. `--check` exits 1 on any drift and on a changed frozen layout. |
| `edubotics_boardproto/` | The Python package (stdlib only; shipped in the app): `frame.py` (COBS, CRC-32, the stream decoder, the IPC body; hand-written), `_generated.py`, `codes.py` and `arm_spec_gen.py` (generated), `convert.py` (radians to ticks the driver's way), `texts_de.py` (the German sentence of every displayed code) and `reference/` (the Python references of the kernel's integer families and of the collision stop's float model, `collision.py`). `fwcheck.py` checks a signed firmware against its manifest, `passthrough_client.py` is a servo bus through the board (B10; only `fwcheck.py` needs more than the standard library: `cryptography`). |
| `vectors/` | The shared vectors both sides must reproduce: `codec_v0.json`, `guards/`, `executor/` (generated by `gen_guard_vectors.py` and `gen_kernel_vectors.py` from today's driver through `driver_ref.py`), `collision/` (`gen_collision_vectors.py`: the gravity model within 1·10⁻⁴ N·m, the detector's decisions exactly). |
| `FROZEN-BOOTSTRAP.json` | The framing and the seven bootstrap layouts, frozen at B01 (written once by `render.py --freeze-bootstrap`). |
| `reference_paths.py` | The one place naming today's reference files: the V1 driver, bus, geometry, provisioning tool and `ClockMap` (`PATHS`, §8.8), and the server, Daten and GUI files the spikes and the rail fixture read (`PRODUCT_PATHS`). |
| `fuzz/RUNS.md` | The libFuzzer runs. |

The protocol version under development is 1; it is frozen when `FROZEN-1.json` exists (B18).

## firmware/

| Path | What |
|---|---|
| `core/` | The board core in portable C11, no ESP-IDF include: the framing (`bp_frame`), the board session (`board`: PROBE, HELLO, ARM_SPEC, the diagnostics), the Feetech bus (`fbus`, `busio`), the boot probe and guards (`probe`, `guards`), the kernel (`kernel`: command queue and duplicate memory, `executor`, `generator`, `tracker`, `watchdog`, `health`, `monitor`; the collision stop, `gravity` and `collision`, B16), `diag`, `xcore.h` (all that crosses between the two tasks); `generated/` holds the rendered codec, codes and arm spec. The signed update with rollback and the provisioning gate are `dfu` and `passthrough` (B10). |
| `hat_a/` | The ESP32 build for the HAT (A) in the digest-pinned ESP-IDF image (`build.sh`; in CI the job `firmware-build`), its HAL and image descriptor (`main/`: the bus task `hal_bus.c`, the link task `hal_link.c`, the flash and keys of an update `hal_update.c`), signing (`sign_release.sh`, `tools/`), the QEMU vector and cycle-cost runs (`qemu_vectors/`), the whole image under QEMU against the simulated arm (`tools/qemu_board.py`, `qemu_board/`), and the same with the app as its host (`tools/qemu_serve.py`, for `native/tests/test_whole_chain.py`). |
| `host/` | The host checks: `bp_host.c` (codec vectors, unit checks, seeded stream robustness), `guard_vectors.c`, `kernel_vectors.c`, `core_harness.c` (the core on a recording HAL, driven by `coreharness.py`), `softboard_glue.c` (the core with the kernel as a library for the soft board), `trace_replay.c`, `two_tasks.c` (the core on two real threads under ThreadSanitizer), `idle_walk.c` (thousands of restarts at random against the 300 s without a host), `robust_streams.py`; `hostbuild.py` builds them for the tests, `Makefile`, `fuzz/` (the libFuzzer target and its container script). |

## armlink/ — the arm-link process (B13a–B14)

`edubotics_armlink`: `transport.py` (the one safe serial open: exclusive, DTR and RTS deasserted before
the open; the EN pulse), `board_client.py` (PROBE, HELLO, the arm-spec check, ACK deadlines, the
command window, CONFIG re-application, boot epochs), `discovery.py` (which port is the follower's board
and which the leader's adapter), `rail.py` (the command rail), `leader.py` / `leader_bus.py` /
`mapping.py` (the read-only leader and its mapping to follower radians), `clock.py` (the injectable
clock); B10: `dfu.py` (the board's signed update, and the confirm of an image on trial at any connect); B14: `ipc.py` (the pre-connected pipe, the IPC frames and the outbound queue), `teleop.py` (the
handover bound, the leader's stillness, the relay's slope and clock), `link.py` (the core: the engine's
requests, the liveness gate, the relay), `client.py` (`ArmLinkClient`, the engine's side) and `__main__.py`
(`python -I -m edubotics_armlink --ipc-handle <int>`). pyserial is imported only where a real port opens.

## bench/ and spikes/

`bench/` holds the owner's bench scripts and their runbook: for the HAT (B03: B1 bus timing, B3 port-open
resets, S13c echo latency; B09, the arm moving behind it: B4 link loss, B5 stalls, B10 the seam, the HIL checklist; B16: B6 and X11's re-run of it, the collision stop's load maps, trip force and soak, and their fit) and for today's V1 on its plain adapter (B02: RG-H1, B2b–d, B7, B9, the VR checks,
PULL-IN),
plus X7 and the OMX's teleop lag recorded on today's WSL product (`x7/`, `omx/`, `teleop_lag.py`). Its `lib/`:
`hat_link.py` speaks the board protocol frame by frame, `hat_arm.py` moves the arm over it and `hat_bars.py` says what a good arm must show, whatever the board reports; `driver_ast.py` loads today's V1 driver read-only, and
`bench_arm.py` / `bench_bus.py` compose the driver's own functions over its bus module (the bench's energise is
the driver's `set_torque` byte for byte); `record.py` writes every record and validates it against
`schema/bench-record-1.json` first; `ros_capture.py` is the recorders' rclpy-side capture. Every port opens
with the arm link's own transport (exclusive, DTR and RTS low). `unmeasured.json` lists the constants and the bars nobody has
measured yet; `python3 native/bench/unmeasured.py` prints them and exits 1 while one is left.
`spikes/` holds the Windows spikes (`windows/`), their GitHub workflow (`github/`), the committed
records (`results/`) and the decided fixes (`DECISIONS.md`); the school-PC kit is built by
`windows/schoolpc/make_kit.sh`.

## tests/

`fixtures/rail_messages_v1.json` (+ `.meta.json`) holds the rail messages today's driver produces, which
the arm link's rail is held to; `tools/make_rail_fixture.py --write | --check` writes and checks them
(CI requires an exact match, `EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE`). `tools/dump_lane_table.py --write | --check` dumps
the server node's callback groups into `fixtures/lane_table_step1.json`, the snapshot engine step 2's lane table is held to.
`tools/sink_report.py <stderr file> <lines> <logger>` judges what the runtime's log sink wrote against its guarantee,
and `tools/ast_fence.py` resolves the names the process-start and `sys.path` fences follow (C4-05).

Spec C's tests are a pytest root of their own (C4-01): `native/tests/test_*.py`, each marked
`depsfree` (any interpreter; `robotis_ai_setup/tests/test_depsfree_native_suite.py` runs them in
CI's `python-tests`), `stack` (the native locks installed), `windows` or `linux` (one leg only),
`firmware` (Docker and the board's flash images: `test_whole_chain.py`, the app's processes against the real image, in ci.yml's
`whole-chain`).
The compatibility runtime is proven against real rclpy (C4-04): `differential/scenarios/*.py` run under the runtime
(`test_differential.py`) and were recorded from the reference image (`differential/record_reference.sh`, never a
pull, into `fixtures/rclpy_reference/`); `test_reference_drift.py` re-records when `EDUBOTICS_REFERENCE_CHECK=1`.
`platform_skips.json` is the server suite's platform-skip registry: what cannot pass on a native
platform yet, each entry with its reason and the package that closes it. The server suite's
conftest applies it only under `EDUBOTICS_NATIVE_STACK=1`, which both legs of
`.github/workflows/native-proof.yml` set (its jobs and scripts: [ci/README.md](ci/README.md)).

## packaging/ — the native Python stack (C4-01)

`python.pin` names the one interpreter: a python-build-standalone CPython 3.13 Windows build, its
SHA-256 and its patch policy (it moves for a CPython security release and for a rebuild whose bundled
library carries a security fix). The `requirements-*.in` inputs are resolved by
`.github/scripts/python_locks.sh` into hash locks per platform (`*.win.lock` the product's sites,
`*.linux.lock` the proof's Linux leg; the engine's `#! exclude` lines leave packages out on purpose).
`stage_base.ps1` builds a stage from the pin and the Windows locks (hash-checked, isolated by its
`._pth`, every site reset to inherit the stage's ACL after pip moved it in); `make_dev_venv.sh`
builds `.venv-native` from the Linux locks for a workstation. Both put the native app's import roots
(`import_roots.py`: `native/engine`, `native/host`, `native/sandbox` and the others) on the interpreter's path, `stage_base.ps1` in its `._pth` and
`make_dev_venv.sh` in ONE `.pth`, so `python -X utf8 -I -m edubotics_robot` runs on either (C4-05).

`stage_sandbox.py --destination <dir> --python <the staged base>` makes the students' own runtime (C6-03): an interpreter
that knows the standard library alone, today's runner, and a Java linked from the JDK `jdk.pin` names. It runs on any
platform, with that platform's JDK as `--jdk`.

`stage_host.py --destination <dir>` fetches what the window needs beside its own code (C4-12a): Microsoft's 195 KB loader, by the hash
`webview2.pin` names, its licence, and the window's icon. `stage_host.py --api` makes `webview2_api.py`, the numbers of WebView2's
methods, out of the same archive, and `--api --check` compares.

### The app and its installers (C7-01)

`build.ps1 -Output <dir>` makes the app out of HEAD, `<dir>\app-<version>\`, and `EduBotics_Setup_User.exe` and
`EduBotics_Setup_Machine.exe` out of it. It runs on Windows with Visual Studio, Node and Inno Setup; `.github/workflows/native-build.yml`
runs it, by hand or on a push to `spike/c7-**` (on a pull request that touches the installer only its small half), and then installs, tests, updates and removes the app as a standard user. What is
in the app is one list, `edubotics_sources.py::SHIPPED`. The invariants are `.claude/rules/native-packaging.md`.

| Script | What |
|---|---|
| `stage_app.py` | the sources, the page, the licences, Microsoft's C++ runtime (`vcruntime.pin`) and the bytecode; takes out what only a compiler reads |
| `app_source_parity.py <app>` | holds a stage or an installed app to HEAD |
| `fetch_firmware.py` | the board's image `firmware.pin` names (today `none`), judged by `fwcheck`; `--allowlist` writes `firmware_allowlist.py` |
| `installers.ps1` | compiles `launcher/launcher.c` and, twice, `installer/native_setup.iss` with the Inno Setup `innosetup.pin` names |
| `handed_on.py` | gives both their names and their German out of the app |
| `sign.ps1` | signs with the command in `EDUBOTICS_SIGN_CMD`; without it the build is unsigned and says so |
| `release_gate.py <tag>` | every reason why a build of a tag stops |

**To go back to the version before by hand,** as long as it lies there (the next installation begins with deleting it): in the app's folder (`%LOCALAPPDATA%\Programs\EduBotics Station` or
`C:\Program Files\EduBotics Station`) write the name of the other folder, without `app-`, into `current.txt` and start EduBotics again.

## Commands (from the repository root)

```bash
python3 native/protocol/render.py            # re-render after a schema or arm-spec change
python3 native/protocol/render.py --check    # what CI's tests also check
native/packaging/make_dev_venv.sh            # .venv-native: CPython 3.13 with the Linux locks
.venv-native/bin/python -m pytest native/tests -q
# The server suite on the native stack; on Linux, EDUBOTICS_NATIVE_STACK=1 judges it as the proof's Linux leg does.
(cd physical_ai_tools/physical_ai_server && ../../.venv-native/bin/python -m pytest test/ -q -n auto --dist loadfile --max-worker-restart=0)
cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_*.py' -v
python3 native/tests/tools/make_rail_fixture.py --check
native/firmware/host/fuzz/run_fuzz_container.sh frame 10000000   # local, Docker; not CI
native/firmware/hat_a/build.sh --variant prod --scratch-key --check-repro --map-check --check-key --qemu-vectors --qemu-board
```
