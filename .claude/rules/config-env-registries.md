---
paths:
  - "robotis_ai_setup/gui/app/config_generator.py"
  - "robotis_ai_setup/gui/app/constants.py"
  - "robotis_ai_setup/pi_agent/config_generator.py"
  - "robotis_ai_setup/pi_agent/constants.py"
  - "robotis_ai_setup/docker/docker-compose*.yml"
  - "robotis_ai_setup/pi_agent/docker/docker-compose.opi.yml"
  - ".github/scripts/compose_env_parity.py"
  - "physical_ai_tools/physical_ai_manager/nginx.conf"
  - "physical_ai_tools/physical_ai_manager/src/utils/authGate.js"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/data_converter.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/record_rule.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/robot_profiles.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/robot_api.py"
  - "physical_ai_tools/physical_ai_server/test/test_inference_rail_message.py"
  - "robotis_ai_setup/docker/open_manipulator/entrypoint_omx.sh"
  - "robotis_ai_setup/gui/app/docker_manager.py"
  - "robotis_ai_setup/pi_agent/docker_manager.py"
  - "robotis_ai_setup/pi_agent/setup.sh"
  - "robotis_ai_setup/tests/test_cloud_inference_dockerfile.py"
  - "robotis_ai_setup/tests/test_native_keys.py"
  - "robotis_ai_setup/tests/test_ros_domain_twin_lockstep.py"
---

# config-env-registries

_The GUI-managed `.env`, image/compose coupling, registries, `versions.env`, `ROS_DOMAIN_ID`, `EDUBOTICS_*` env forwarding. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Critical architectural choices (don't undo silently)

### Configuration, registries, version coupling

- **The GUI-managed `.env` (`%LOCALAPPDATA%\EduBotics\.env`) is the compose interface.** Compose resolves `${REGISTRY}`/`${IMAGE_TAG}`/camera keys only from the `--env-file` the GUI passes; Windows env vars do not cross `wsl.exe`. `config_generator.MANAGED_KEYS` (10: `FOLLOWER_PORT, LEADER_PORT, ROS_DOMAIN_ID, REGISTRY, REGISTRY_FALLBACK, IMAGE_TAG, EDUBOTICS_CAMERA_NAMES, EDUBOTICS_FOLLOWER_ONLY, EDUBOTICS_ROBOT_TYPE, EDUBOTICS_SCENE_CAMERA_PROFILE`, plus `_MANAGED_PREFIXES` `CAMERA_DEVICE_`/`CAMERA_NAME_`) are re-emitted on every regenerate, so a hand-pinned value is superseded; everything else is preserved verbatim by `_read_unmanaged_lines`, except a legacy `HF_TOKEN` + `HF_TOKEN_MACHINE` pair, which is dropped unconditionally (no Hugging Face token lives in the `.env` any more, see the account-token bullet below). **Keep `MANAGED_KEYS` in lockstep with the emitted lines.** Per-rig overrides go through env vars (`EDUBOTICS_IMAGE_TAG`, `EDUBOTICS_REGISTRY`); writes are atomic (temp + `os.replace` + fsync). The Pi has its own `MANAGED_KEYS` (14 vs 10; both gained `EDUBOTICS_SCENE_CAMERA_PROFILE` in 2.41.0); the divergences read as deliberate but nothing asserts them (`docs/KNOWN-ISSUES.md`).

- **IMAGE and COMPOSE are version-coupled, so `EDUBOTICS_IMAGE_TAG` is NOT a one-variable rollback on Windows.** `docker-compose.yml` ships with the installer (`{app}\docker\`, `constants.COMPOSE_FILE`) while the tag pins only the images. Three boundaries: the rosbridge move (`nginx.conf`'s `location = /rosbridge` and `= /video/stream` live in the manager image), the v2.15.0 student login gate (`utils/authGate.js`, also in that image) and 042's token slot (the compose sets `HF_TOKEN_PATH` plus the `/run/edubotics-hf` tmpfs and no longer forwards `HF_TOKEN`: a server image from before 042 under the new compose has no token at all, and the new image under an old compose has no slot to write). **Rollback is two-step: install the older `.exe` AND pin, or pin nothing.**

- **Registry resolution: env override → `docker/versions.env` → default**, shared by `REGISTRY` (`ghcr.io/svendanilborodun`), `REGISTRY_FALLBACK` (`nettername`) and `IMAGE_TAG` (`latest`) in `gui/app/constants.py::_resolve_setting`. **`EDUBOTICS_REGISTRY=nettername` IS a one-variable rollback to Hub** (the registry does not change what the image contains). The runtime fallback pulls the digest-identical Hub twin and `docker tag`s it to the GHCR name; that ref is a prefix swap, never `split('/')`, and the auto-pull digest pre-check uses set membership of the remote candidate set. `prune_superseded_tags()` is a no-op while `EDUBOTICS_IMAGE_TAG` is set (GUI and pi_agent twins, `.strip()`-guarded); `check_for_updates` additionally gates on `any_updated and not any_failed`, and `pull_images` (the missing-image recovery) prunes only after every image is present.

- **Both fleets pin `IMAGE_TAG` via a baked `versions.env`.** Windows gets `docker/versions.env` from `installer-build.yml` (W5's read-only build); the Pi gets `pi_agent/docker/versions.env` from `release.yml::pi-agent-tarball` at `/opt/edubotics/pi_agent/docker/versions.env`, the first path `pi_agent/constants.py::_read_versions_env`'s upward walk probes (nearest wins per key). Two writers on the Pi: the tarball and `pi_agent/setup.sh` at provision time. **With no `versions.env` the Pi falls back to `APP_VERSION`, its own release, not `latest`** (`_default_image_tag()`; only an actually-read VERSION counts, via `_VERSION_IS_AUTHORITATIVE`), so a release whose `-opi` images never published fails loudly, and `pi_agent/docker_manager.py` names the missing version in German.

- **Per-machine `ROS_DOMAIN_ID`: derived every time on Windows, cached on the Pi.** `config_generator::_resolve_ros_domain_id` on both: `EDUBOTICS_ROS_DOMAIN` env clamped to [0, 232] → (Pi only) the persisted `/var/lib/edubotics/.ros_domain_id` → `int.from_bytes(sha256(seed).digest()[:2], "big") % 233` (`tests/test_ros_domain_twin_lockstep.py` pins the 2-byte truncation by AST statement order and asserts both intended divergences, seed source and cache). The seed is a stable machine identity, never `getnode()` first (unstable on multi-NIC/VPN/dock PCs; last resort only): `gui/app/config_generator::_read_machine_id` composes `HKLM\SOFTWARE\Microsoft\Cryptography\MachineGuid` (opened `KEY_WOW64_64KEY`) plus the computer name from `ActiveComputerName`, falling back to `%COMPUTERNAME%` then `socket.gethostname()`; all three go through `_canonical_computer_name` (`upper(strip(name.split('.')[0]))`), itself an invariant, since with no cache the seed alone pins a PC to one domain. The Pi twin reads `/etc/machine-id`; `EDUBOTICS_MACHINE_ID` is the test seam. **Windows has no cache and must not grow one back; the Pi keeps its cache and that is correct.**

### Robot control, cameras, env forwarding

- **`EDUBOTICS_*` env vars reach a container only if listed in a compose `environment:` list** (compose's `${VAR}` interpolation is config-time). Two CI jobs do different halves: `env-forwarding-guard` proves a name is forwarded SOMEWHERE (a union over all composes; blind to a key missing from one target or on the wrong service); `compose-env-parity` is the per-target, per-service check (student vs opi). `EDUBOTICS_FOLLOWER_ONLY` is forwarded to both student containers for parity, but the server does not read it. **`EDUBOTICS_ROBOT_TYPE` has two readers in two containers**: the server (`robot_profiles.resolve`) and `entrypoint_omx.sh`, which branches the whole arm bringup on it (`case` → `FEETECH_ARM`). It plus the five `EDUBOTICS_FEETECH_*` knobs sit on the `open_manipulator` list of the student, the opi and the twin compose. Defaults: student + opi `omx_full`. 2.41.0 added `EDUBOTICS_SCENE_CAMERA_PROFILE` on `open_manipulator` and `EDUBOTICS_ARM_TRIM` (default `1`) on `physical_ai_server`, each in the student, the opi and the twin compose, and removed the ten legacy calibration keys (`EDUBOTICS_BOARD_ORIGIN_X_M`, `…_Y_M`, `EDUBOTICS_BOARD_TABLE_Z_M`, `EDUBOTICS_BOARD_YAW_DEG`, `EDUBOTICS_EXTRINSIC_REGION_X_MIN`, `…_X_MAX`, `…_Y_ABS`, `EDUBOTICS_EXTRINSIC_BURST_FRAMES`, `…_INTERVAL_S`, `EDUBOTICS_FORCE_RECALIBRATION`); a fielded `.env` line naming one of them is kept verbatim and reaches nothing. 2.41.6 added `EDUBOTICS_RECORD_RULE` (default `grid`) on `physical_ai_server` in the student, the opi and the twin compose; the code default is also `grid` (`record_rule.rule_from_env`), so a new image under an older compose records `grid` too. 2.41.11 added `EDUBOTICS_INFERENCE_NEXT_ROW` (default `1`) on `physical_ai_server` in the student, the opi and the twin compose, the inference rail message's one-variable rollback (`0`: one point at 1.5/fps); the code default is also on (`data_converter.next_row_enabled`: only `0` turns it off), and `test_inference_rail_message.py` fences the three composes. It shares the `EDUBOTICS_INFERENCE_*` prefix with the Modal deploy settings but is a ROBOT variable, read by `data_processing/data_converter.py` for local and cloud inference alike. Otherwise Cloud-Inferenz forwards nothing to any container: its robot modules (`inference/cloud_*`) read no `EDUBOTICS_*` variable, and the `EDUBOTICS_INFERENCE_*` deploy settings live in `modal_inference/`, which the guard does not scan (`tests/test_cloud_inference_dockerfile.py::test_no_compose_forwards_anything_for_the_cloud`).
