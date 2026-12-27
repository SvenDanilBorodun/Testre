---
paths:
  - "robotis_ai_setup/docker/**"
  - "physical_ai_tools/physical_ai_server/Dockerfile*"
  - "physical_ai_tools/physical_ai_interfaces/**"
  - "open_manipulator/docker/**"
  - "robotis_ai_setup/runpod_training/**"
  - "robotis_ai_setup/modal_training/training_handler.py"
  - "robotis_ai_setup/modal_training/make_training_lock.py"
  - "robotis_ai_setup/modal_training/make_handler_hash.py"
  - "robotis_ai_setup/modal_training/training-lock.txt"
  - ".github/scripts/image_source_parity.sh"
  - "open_manipulator/open_manipulator_bringup/launch/camera_usb_cam.launch.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/lerobot_dataset_wrapper.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/v3_surgery.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/inference/cloud_protocol.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/robot_api.py"
  - "physical_ai_tools/physical_ai_server/test/test_daten_hub_timeout.py"
  - "physical_ai_tools/physical_ai_server/test/test_robot_api_generated.py"
  - "robotis_ai_setup/cloud_training_api/app/services/training_handler_hash.py"
  - "robotis_ai_setup/cloud_training_api/app/services/training_lock_hash.py"
  - "robotis_ai_setup/cloud_training_api/app/routes/training_worker.py"
  - "robotis_ai_setup/cloud_training_api/app/tests/test_platform_token_scope.py"
  - "robotis_ai_setup/gui/app/scene_split.py"
  - "robotis_ai_setup/modal_training/check_training_lock.py"
  - "robotis_ai_setup/pi_agent/identify_arm.py"
  - "robotis_ai_setup/tests/test_arm_dockerfile_copy_sources.py"
  - "robotis_ai_setup/tests/test_hf_token_compose.py"
  - "robotis_ai_setup/tests/test_trainer_image_shape.py"
  - "robotis_ai_setup/tests/test_training_handler_hash.py"
---

# rule-3-image-reflects-repo

_Rule §3 in full: COPY-wholesale images, the overlay chain, the trainer image, the Pi bases, parity; server packaging; building images. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Six non-negotiable rules

### 3. The shipped image must reflect the repo

**physical-ai-server: COPY-wholesale, no overlays.** `build-images.sh` stages `physical_ai_tools/physical_ai_server/` as `pkg_src/` (excluding `test/`, the two base Dockerfiles, `CHANGELOG.rst`, bytecode); the thin `docker/physical_ai_server/Dockerfile` `rm`s the base's package, `COPY`s the staging tree and re-`colcon`s, so "image == repo HEAD" holds by construction (edits, new files and deletions propagate). The Dockerfile asserts that the stripped `safety_envelope.py` and the dead `training/trainers` + `evaluation` trees never re-enter (`build-images.sh` re-checks `safety_envelope.py` only). Seven build-time smoke gates: policy imports + `CODEBASE_VERSION == 'v3.0'`, node import, `control_msgs` gpio import, functional cv_bridge rgb8 decode, the `HF_TOKEN_PATH` gate (`get_token()` honours the path, re-reads a rewritten file, returns None after deletion, `HF_HUB_DISABLE_IMPLICIT_TOKEN` unset; its Python source must start in column 0, `tests/test_hf_token_compose.py` compiles it), and the `[DATEN]` gate (Daten 2.0: the sidecar `daten.http_server`, the download worker and `dataset_sync`/`hub_sync`/`v3_surgery` import, `v3_surgery.DEFAULT_DATA_PATH`/`DEFAULT_VIDEO_PATH` equal `lerobot.datasets.utils`'s, so a LeRobot bump that moves the layout fails the build, and `huggingface_hub.utils._http.default_client_factory` exists), and the `[CLOUD]` gate (Cloud-Inferenz: `aiohttp` is exactly `3.14.1`, the five robot-side `inference/cloud_*` modules and the generated `StartCloudInference` import, `CLOUD_BASE_URL` is `https://`). A separate `[TORCH]` gate (Rule §5) runs on every flavor and asserts torch 2.7.x, CPU-only where `build-images.sh` passes `TORCH_EXPECT_CPU=1`. The interfaces check also asserts the generated `_daten_command.py` and `_start_cloud_inference.py`. The thin Dockerfile also writes `SIGINT` as the s6 down-signal of the `physical_ai_server` service and asserts it (both flavors; the bases are untouched; „An environment stop finalizes a running recording").

**open-manipulator: still the overlay model.** `apply_overlay()` in `docker/open_manipulator/Dockerfile` does sha256 pre/post verification over the **7-file** chain (both `ros2_control.xacro`s, both `*_ai.launch.py`s, both controller-manager YAMLs, `camera_usb_cam.launch.py`); the build aborts on a missing upstream target. **A new overlay must join the chain with a unique path filter**, or the edit never reaches the image. Standalone scripts (`identify_arm.py`, `camera_ingest_node.py`, `scene_split.py`, `scene_camera_node.py`, `calibrate_collision_currents.py`, `feetech_arm_node.py`, `feetech_bus.py`, `feetech_geometry.py`, `activation_agent.py`) are plain `COPY`s (`scene_split.py` is imported from its own directory by the ingest node, the Pi's tower capture node and the V1 driver); `tests/test_arm_dockerfile_copy_sources.py` asserts every `COPY` source exists and that the `sed -i` and `chmod +x` lists name exactly the copied scripts. The broadcaster C++ lives in the BASE image's `git clone`, so editing this repo's `open_manipulator/` C++ ships nothing.

**code-runner: COPY-wholesale too, with its own parity kind.** The image's `/opt/edubotics/runner` is a verbatim copy of `robotis_ai_setup/docker/code_runner/runner/` minus what the build adds (`java-classes/`, bytecode). Four files under it (the Python stub and the three Java files) are GENERATED from `workflow/robot_api.py` and checked in, so an edit there without re-rendering fails `test_robot_api_generated.py`.

**All three are guarded by `image-source-parity`** (`.github/scripts/image_source_parity.sh`, per-arch in `docker-publish.yml::smoke-test`): byte-identity (`diff -r`) for the server package and the runner tree, sha256 for every overlay and plain-COPY script. Without the runner kind, an edit to the shipped stub library or the supervisor ships nothing, silently. The parity script mirrors `build-images.sh`'s staging exclusions; change one, change both. LeRobot is not overlaid but pip-installed from PyPI (Rule §5); `patches/fix_server_inference.py` is retained only so CI `overlay-guard` can test the patch harness. The server **amd64 BASE image is pulled, never built** (`robotis/physical-ai-server:amd64-0.8.2`, resolved via `docker manifest inspect`); `Dockerfile.amd64` is forward-compat scaffolding (keep its pins in lockstep).

**edubotics-trainer (the RunPod training image): four files on the training lock, digest-pinned, built by its own workflow.** `robotis_ai_setup/runpod_training/Dockerfile` (context: the repo root, `ARG BUILD_COMMIT`) installs the training lock (Rule §5) into `/opt/venv`, runs `check_training_lock.py --strict` at build and again in the runtime stage, bakes resnet18's ImageNet weights into `TORCH_HOME=/opt/torch` and COPYs exactly `training_handler.py`, `check_training_lock.py`, `training-lock.txt` and `entry.py` to `/app/`; it carries no secret. It is not one of W4's eight images: `trainer-image.yml` builds it (Rule §6), and the API accepts only a digest-pinned `RUNPOD_TRAINER_IMAGE` (`^ghcr\.io/svendanilborodun/edubotics-trainer(:[A-Za-z0-9._-]{1,128})?@sha256:[0-9a-f]{64}$`), so a pod runs exactly the bytes CI built; `tests/test_trainer_image_shape.py` fences the shape. The same `training_handler.py` is also the Modal worker (`add_local_python_source`), so an edit to it ships only with a new trainer image AND a Modal deploy, and `start` refuses whichever side is stale (`wrong_image`, Rule §5): the worker sends the sha256 of the lock it finds AND of the handler file it runs (`_handler_sha256`, its own `__file__`, the repo file's bytes in both images), and the API compares them with two generated constants, `training_lock_hash.py` (`make_training_lock.py`) and `training_handler_hash.py` (`modal_training/make_handler_hash.py`, stdlib; re-run it after EVERY edit to `training_handler.py`, `tests/test_training_handler_hash.py` fails until then). A `start` without the handler hash (an image from before it) is a stale image too. `.gitattributes` keeps both hashed files LF, so a Windows checkout hashes alike. Both constants live under `cloud_training_api/`, so a handler or lock edit that lands on `main` makes W2 deploy an API that refuses the current release's trainer image and Modal deploy until the next tag ships both: so name the handler that production's image runs in `routes/training_worker.py::EARLIER_HANDLER_SHA256` in the same change (allowed only while both speak the same words to the API and carry the same lock; it goes again with the first change after that release is live, `docs/decisions/D-20261227-two-trainers-during-the-change.md`), else land the edit with its release or keep `TRAINING_DISPATCH=legacy` meanwhile. Today it names v3.0.1's.

**The Orange Pi's two bases are ours, and no workflow builds them.** `BUILD_BASE_OPI=1 PLATFORM=opi` → `Dockerfile.arm64cpu` (the CPU server base); `BUILD_BASE_OPI_OMX=1 PLATFORM=opi` → the upstream `open_manipulator/docker/Dockerfile` (the arm base, CUDA/L4T-free), whose repository keeps its historical name `open-manipulator-jetson-base` (renaming needs a manual rebuild + push; it must not be deleted). CI only *resolves* the tags pinned in `build-images.sh`, so **editing those Dockerfiles ships nothing on its own**. Two fences: `ci.yml::base-version-guard` fails a non-comment edit to either base Dockerfile whose pin in `build-images.sh`'s opi case (`PAS_BASE_IMAGE` for `Dockerfile.arm64cpu`, `OMX_BASE_IMAGE` for `open_manipulator/docker/Dockerfile`) didn't move in the same commit; `docker/bump-upstream-digests.sh` reports the self-built pins and exits non-zero on a tag never pushed. The rebuild is a Rule §6 manual step.

## Critical architectural choices (don't undo silently)

### Server packaging + cloud invariants

- **Recording RAM is bounded by upstream `streaming_encoding=True`** (`lerobot_dataset_wrapper._apply_edubotics_defaults`): frames stream to ffmpeg as they arrive.
- **Roboter Studio is bolted onto `physical_ai_server`, not a separate container.** The thin Dockerfile rebuilds `physical_ai_interfaces` (the base predates the Workshop srvs) and installs `opencv-contrib-python==4.10.0.84` + `pupil-apriltags==1.0.4` (`CMAKE_POLICY_VERSION_MINIMUM=3.5` for CMake 4). Interfaces changes require an interfaces rebuild: the CI image build, never a workstation push.

- **`.s6-keep` is load-bearing.** `physical_ai_server` bind-mounts the 0-byte `./physical_ai_server/.s6-keep` at `/etc/s6-overlay/s6-rc.d/user/contents.d/physical_ai_server:ro`; that mount is what starts the ROS node. Remove it and s6 reports healthy while the node never runs.
- **The thin overlay disables the s6-agent service because it deletes that service's app.** The strip-bloat block `rm -rf /opt/talos_system_manager` (dev-only) would leave `docker/s6-agent/run`'s `uvicorn talos.agent.s6_agent:app` crash-looping, so the same `RUN` also `rm -f`s `…/user/contents.d/s6-agent`; keep the two together.

## Common commands

### Build images

**Default path for the thin images: GitHub Actions.** Since 3.0.0 `main` builds no image (spec C, C4-00): a `v2.41.x` tag on `release/2.41` builds both arches through that branch's `release.yml` (W4), or a hand dispatch of `docker-publish.yml` on `release/2.41`. Local builds are dev-only (never push from a workstation):

```bash
cd robotis_ai_setup/docker
SUPABASE_URL=... SUPABASE_ANON_KEY=... CLOUD_API_URL=... ./build-images.sh   # amd64
PLATFORM=opi ./build-images.sh                                               # Orange Pi repos, incl. manager + runner
```

**The two self-built bases are the exception; a workstation push is their only path** (Rule §6):

```bash
BUILD_BASE_OPI=1     PLATFORM=opi ./build-images.sh   # Dockerfile.arm64cpu → physical-ai-server-opi-base
BUILD_BASE_OPI_OMX=1 PLATFORM=opi ./build-images.sh   # open_manipulator/docker/Dockerfile → open-manipulator-jetson-base (historical name)
```

All three secrets are required even for a base-only build (every flavor builds the manager first, and `${VAR:?}` aborts before the base build). An image rebuild is required whenever you touch `docker/open_manipulator/`, `docker/physical_ai_server/`, the overlays, the entrypoint, the `physical_ai_server` package, `docker/code_runner/`, or `physical_ai_interfaces` msg/srv. Since 3.0.0 those images build only from `release/2.41` (W4 of a `v2.41.x` maintenance tag there, or a hand dispatch of `docker-publish.yml` on that branch; a dispatch on `main` is refused), never from `main`, which is cloud-only (Rule §6, „Since 3.0.0"): such an edit on `main` ships nothing until spec C's C7-01. Hot-deploys into a running container are ephemeral.
