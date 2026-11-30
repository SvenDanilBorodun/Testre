import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-appendix-wp-phase4-5.md')

# ---------- C5-05 ----------
d.rep("""  `physical_ai_server.py::_init_code_rpc`'s directory and the four `EDUBOTICS_CALIB_DIR` defaults.
  The sidecar closes its readers of a dataset before a swap of that dataset (a lease notice on its
  control line) and the swap retries with back-off.""",
"""  `physical_ai_server.py::_init_code_rpc`'s directory and the four `EDUBOTICS_CALIB_DIR` defaults.
  **Two Windows traps named (F-19, both CONFIRMED in the code, P45):** `daten/download_worker.py`
  line 90 probes its parent with `os.kill(pid, 0)` — on Windows signal 0 is `CTRL_C_EVENT`, so that
  call does not ask, it SENDS (PLAUSIBLE, Python's documentation): `parent_alive` opens the process and
  waits on its handle instead; `daten/node_service.py` line 915 moves a dataset to the trash with
  `os.rename`, which fails onto an existing name on Windows: unique trash names through
  `rename_dir_with_retry`.
  **How a dataset is swapped on Windows (F-19: revision 3's default and alternative are exchanged).**
  NTFS refuses to rename a DIRECTORY while any file inside it is open, whatever the share flags, and
  `hub_sync.swap_in` is a two-step directory swap (`target.rename(bak)`, `tmp.rename(target)` —
  CONFIRMED); our own readers can be quiesced by protocol, a virus scanner's, the indexer's and
  Explorer's cannot (PLAUSIBLE, Microsoft's file-system documents as read by the reviewer's agent),
  and between the two renames the dataset's name does not exist. So on Windows there is NO directory
  rename: a dataset `<name>` is a pointer file `<name>.current` (one line: the generation number) and
  generation directories `<name>.gen-<n>`; an edit or a download builds its output DIRECTLY in
  `<name>.gen-<n+1>` and then replaces the pointer file atomically (`replace_with_retry`); readers
  that hold the old generation open keep it; `recover` shrinks to "an unreferenced generation is
  removed, best effort, rename-free, finished at the next start". Every place that turns a dataset
  name into a directory goes through ONE function, `dataset_paths.dataset_dir(name)` (POSIX: the
  directory `<root>/<name>` as today, byte for byte), and `dataset_sync.listed_names` lists logical
  names and hides generations and pointers (`RESERVED_SUFFIXES`). The siblings (`<name>.sync.json`,
  `.session.json`, the lock and the journal) keep their names. The sidecar needs no "lease notice"
  (revision 3 named a control line that does not exist): it resolves the pointer per request.
  `replace_with_retry` / `rename_dir_with_retry` retry exactly the Windows errors 5
  (`ERROR_ACCESS_DENIED`), 32 (`ERROR_SHARING_VIOLATION`) and 33 (`ERROR_LOCK_VIOLATION`), for at most
  `REPLACE_RETRY_S` = 5.0 s, never inside the record tick, and then fail with
  `record_texts_de.DATASET_FILE_BUSY_DE` („Eine Datei des Datensatzes wird gerade von einem anderen
  Programm benutzt, zum Beispiel vom Virenscanner. Bitte in ein paar Sekunden erneut versuchen.").""")
d.rep("""- **dependsOn** C4-11 · **externalGates** `B-S10`, `B-S9` (long paths), `SPIKE-RUN`""",
"""- **dependsOn** C4-11 · **externalGates** `B-S10` (as the main file's §3.1 now requires it: real-time
  protection ON, a foreign process holding one mp4 and one parquet open, at least 200 swaps),
  `B-S9` (long paths), `PROOF-RUN`, `SCHOOL-PC` (the same swap test under the school's own scanner)""")
d.rep("""(3) The data root is `<data root>\\datasets`, never under a roaming folder, and a dataset name whose
  longest file path would exceed 240 characters is refused at START in German.
- **Default / alternative.** Default: quiesce the sidecar's readers + retry. If S10 shows a swap still
  fails under a real-time scanner: generation directories (`<name>.gen-<n>` plus an atomically
  replaced pointer file), confined to `hub_sync.swap_in` / `recover` and `dataset_paths`.""",
"""(3) The data root is `<user root>\\datasets`, never under a roaming folder, on a local NTFS volume
  (C4-08a's policy check; the robot tier refuses to start on another one), and a dataset name whose
  longest file path would exceed 240 characters is refused at START in German. (4) The Daten smoke
  on Windows, with a second PROCESS holding one mp4 AND one parquet of the dataset open without
  delete sharing for the whole run: delete, split, merge, „Beide behalten" and a sync download each
  finish, the reader keeps reading its generation, the pointer names the new one, and after the
  reader exits the old generation is gone at the next start. (5) `test_platform_compat.py`:
  `replace_with_retry` retries 5, 32 and 33 and nothing else, gives up after `REPLACE_RETRY_S` with
  the German sentence, and is called from no function on the record tick's path (AST);
  `parent_alive` never calls `os.kill` on Windows; a trash name that exists does not fail the delete;
  `listed_names` lists a generation-stored dataset once, under its logical name. (6) An AST fence:
  in the modules named above no dataset directory is built by joining the root and a name outside
  `dataset_paths.py`.
- **Default / alternative.** Default on Windows: generation directories and the pointer file. The
  CI proof cannot decide it — GitHub's Windows image runs with real-time protection DISABLED
  (PLAUSIBLE: its `Configure-WindowsDefender.ps1`, fetched by the round-2 reviewer) — so a green
  `windows-2025` run is necessary, not sufficient: the proof is S10 as extended plus the `SCHOOL-PC`
  row. Alternative, only if generations turn out to break a LeRobot assumption the smokes expose:
  the two-step swap with our readers quiesced and the bounded retry, with its residual (a foreign
  open handle fails the edit with the sentence) written into `docs/KNOWN-ISSUES.md` — an owner
  information, not a silent switch.""")

# ---------- C5-06 (rewritten) ----------
d.replace_section('C5-06', r"""## C5-06 — The Hugging Face token lives in memory
- **Summary.** `hf_token_store` gets backends: the file slot (today, kept for POSIX test runs) and a
  memory slot owned by the robot-tier process, selected by `EDUBOTICS_HF_TOKEN_SLOT=memory`. The public
  token key file goes to `<user root>\run\robot-key\` (`hf_token_crypto.KEY_FILE_DIR` resolves through
  `platform_compat.runtime_dir`). What revision 4 adds (F-20):
  **The guard variable changes what a call without a token does.** With
  `HF_HUB_DISABLE_IMPLICIT_TOKEN` set, `token=None` sends NO token (PLAUSIBLE: `huggingface_hub`
  1.23.0 `utils/_headers.py`, fetched by the round-2 reviewer) — and the package has module-level hub
  calls that pass none: `snapshot_download(` in `hub_sync.py` (the D14 sync download and „Beide
  behalten"'s base) and in `data_manager.py`, `upload_large_folder(` in `data_manager.py` (the model
  upload), and bare `HfApi()` sites — 13 call sites in `data_manager.py`, 5 in `hub_sync.py`, 2 in
  `daten/hub_reads.py`, 1 in `daten/download_worker.py` (CONFIRMED by grep, P44). A fence that only
  forbids `HfApi(` would stay green while a PRIVATE dataset's sync answers 401/404 and the recorder
  reports the dataset missing. So:
  (a) **every hub call passes an explicit token** — the string from `hf_token_store.current()`, or
  `token=False` where it must be anonymous. One factory builds every client
  (`hf_token_store.hub_api()`), one helper wraps the module-level functions
  (`hf_token_store.hub_call(fn, …)` adds `token=`);
  (b) **the three variables are in the environment the STATION hands the robot tier** (C4-08a), never
  assigned after an import — `huggingface_hub.constants` reads them once;
  (c) **the token is PUSHED over channels that already exist**, not pulled over a new listener: the
  robot tier sends the current value at spawn and on every change — to the HF worker as a message on
  its request queue, to the download worker and the sidecar as a line on their stdin (the download
  worker keeps its rule: it requires the request's fingerprint and ends itself with `token_changed`);
  no `authkey`, no new socket or pipe name;
  (d) **LeRobot's own tokenless call sites are proven unreachable** (PLAUSIBLE that there are four —
  `get_safe_version`, `LeRobotDatasetMetadata`, `LeRobotDataset.__init__`, `push_to_hub` —, read in the
  wheel by the reviewer's agent): on the recorder, resume and Daten paths, with the hub unreachable
  and the variable set, the count of `list_repo_refs` and `snapshot_download` calls made THROUGH
  LeRobot is zero.
- **dependsOn** C5-05 · **externalGates** —
- **layers** 5, native-engine
- **files.may** `PKG/data_processing/hf_token_store.py`, `hf_api_worker.py`, `hub_sync.py` and
  `data_manager.py` (their hub call sites only), `PKG/daten/hub_reads.py`, `download_worker.py`,
  `http_server.py` (the token lines on stdin, `--native` only), `PKG/data_processing/hf_token_crypto.py`
  (`KEY_FILE_DIR` resolution), `native/engine/edubotics_robot/bootstrap.py`, `sidecar.py`,
  `SRV/test/test_hf_token_memory.py`, `SRV/test/test_hub_calls_carry_a_token.py`,
  `.github/scripts/daten_smoke.py` (ONE added scenario), transcript t03
- **files.mustNot** the wire (`SetHFUser.srv`, the state topic's keys), `hf_token_crypto`'s envelope,
  every other scenario of the Daten smoke
- **testCommands** T-SERVER, T-DEPSFREE (`-p "test_hf_*.py"`), T-NATIVE (t03),
  `python .github/scripts/daten_smoke.py` (both legs)
- **acceptance** (1) With the memory slot no file anywhere under the user root, the kit root or
  `%TEMP%` contains the token after a set, an upload and a download (the test greps the trees). (2) A
  child that was not pushed a token has none: its hub calls pass `token=False` and never fall back.
  (3) `test_hub_calls_carry_a_token.py` (AST over the package): every call of `HfApi(`,
  `snapshot_download(`, `hf_hub_download(`, `upload_large_folder(`, `upload_folder(`, `create_repo(`
  and `whoami(` passes `token=` explicitly; no call anywhere passes `token=True`; `HfApi(` appears
  only inside `hub_api()`. (4) In the node, the HF worker, the download worker and the sidecar
  `huggingface_hub.constants.HF_HUB_DISABLE_IMPLICIT_TOKEN is True` (each reports it; a child
  interpreter test), and no module under `native/engine/edubotics_robot` assigns the variable. (5)
  The Daten smoke's new scenario „sync a PRIVATE dataset with the memory slot", against a fake hub
  that answers 401 to every request without the right `Authorization`: the sync download and the
  following upload succeed, and the fake hub saw no anonymous request for that repository. (6) The
  LeRobot count of (d) is zero on the record, resume, edit and download paths. (7) The file slot's
  behaviour is unchanged (`test_hf_token_node_wiring.py` passes unedited). (8) After the robot tier
  exits the token is gone (a new tier reports `stored: false`); a token change reaches a running HF
  worker and sidecar within 1 s and ends a running download with `token_changed`, as today.
- **Failing tests** `SRV/test/test_hf_token_memory.py::test_no_file_holds_the_token` and
  `SRV/test/test_hub_calls_carry_a_token.py::test_every_hub_entry_point_passes_a_token` (CONFIRMED red
  today: the sites above pass none).
- **risk** high · **lenses** correctness, delivery, regression
""")

# ---------- C5-07 (rewritten) ----------
d.replace_section('C5-07', r"""## C5-07 — A model from another robot is refused
- **Summary.** A V1 model and an OMX model are both six wide and, with the wrist camera, name the same
  cameras, so `_preflight_contract` cannot tell them apart; only the training DATASET's robot type and
  joint names can. Revision 3 read them from Hugging Face at reserve time and started "as today" when
  the read failed — exactly when the dataset was deleted or made private after training, and for every
  training made before this change, all of which are OMX (F-21). Now **the cloud stores the answer
  when it has it, and the V1 refuses what it cannot know**:
  - `POST /trainings/start`: `dataset_preflight` already downloads and parses `meta/info.json` at the
    pinned revision (CONFIRMED: `preflight_dataset` returns the parsed dict with `features`); the route
    stores `dataset_robot_type` (`info["robot_type"]`) and `dataset_joint_names`
    (`features["action"]["names"]`) in `training_params` — JSON, no migration.
  - The publish (`hf_publish.py`, which writes `edubotics_model_meta.json` itself — today
    `dataset_repo_id`, `dataset_fps`, `policy_type`, CONFIRMED) adds the two as additive keys.
  - `POST /inference/sessions` answers two additive keys, `dataset_robot_type` and
    `dataset_joint_names`, **from the training's ROW** — no network, no cache, a private or deleted
    dataset included. Only for a row created before this change it falls back to the anonymous read of
    `meta/info.json` at the pinned revision (the pattern of `inference_sessions.dataset_scene_profile`:
    capped body, bounded wait, never fails a reserve) and answers `null` when that read gives nothing.
  - `StartCloudInference.srv` gains `string model_robot_type` and `string[] model_joint_names`; the
    page keeps and sends them (RC-10).
  - The node, before the mode claim: on `v1_studio` a start is refused unless `model_robot_type`
    equals the robot's `data_robot_type` AND the joint-name lists are equal — so an UNKNOWN model is
    refused there too, with `cloud_texts_de.OTHER_ROBOT_UNKNOWN_DE` („Für dieses Modell ist nicht
    bekannt, mit welchem Roboter es trainiert wurde. Es kann nur ein älteres OMX-Modell sein und läuft
    auf diesem Roboter nicht."), a known other robot with `cloud_texts_de.OTHER_ROBOT_DE`. On any other
    profile the old rule holds (refuse on proof only); after C7-07 there is none. The page disables
    Start with the same reasons.
- **dependsOn** C5-01 · **externalGates** `OWNER-MERGE-CLOUD` (a merge to `main` deploys W2)
- **layers** 7, 8, 6, interfaces
- **files.may** `RAS/cloud_training_api/app/routes/training.py` (the two keys into `training_params`),
  `app/services/hf_publish.py` (the two meta keys), `app/services/inference_sessions.py`,
  `app/routes/inference.py`, `app/tests/test_inference_dataset_robot.py`,
  `app/tests/test_platform_token_scope.py`, `app/tests/test_hf_publish*.py` (the meta's key set),
  `physical_ai_tools/physical_ai_interfaces/srv/StartCloudInference.srv`,
  `PKG/physical_ai_server.py` (`start_cloud_inference_callback`), `PKG/inference/cloud_texts_de.py`,
  `PKG/inference/cloud_contract.py`, the files of RC-10, `RAS/tests/test_cloud_inference_lockstep.py`,
  `RAS/tests/test_managed_training_lockstep.py` (only if it pins the meta's key set),
  `SRV/test/test_cloud_inference_node.py`
- **files.mustNot** `RAS/modal_inference/**` (no Modal deploy), `RAS/modal_training/**` and the trainer
  image (the worker is untouched: the API writes the meta), any migration, `cloud_protocol.py`
- **testCommands** T-CLOUD, T-SERVER, T-DEPSFREE (`-p "test_cloud_inference_lockstep.py"`,
  `-p "test_legacy_client_contract.py"`), T-REACT
- **acceptance** (1) An OMX-trained model (`robot_type omx_f`, names ending `gripper_joint_1`) on a V1
  is refused in German at the page and at the node; nothing is claimed, no client is started. (2)
  `test_inference_dataset_robot.py`: a row with stored values is answered WITHOUT any HTTP call (the
  transport is a stub that fails the test when used); a row from before the change whose dataset is
  unreadable answers `null`, sends no `Authorization` header and never delays the reserve beyond the
  scene lookup's bound; a start with that `null` is REFUSED on `v1_studio` with
  `OTHER_ROBOT_UNKNOWN_DE`. (3) A new training's row carries both values and its published
  `edubotics_model_meta.json` both keys; the three old keys are byte-identical. (4) The reserve's two
  keys and the start's two keys are additive: `test_legacy_client_contract.py` (C4-00) stays green —
  a 2.41.x page ignores them and a 2.41.x node is never sent them.
- **Failing tests** `SRV/test/test_cloud_inference_node.py::test_a_model_of_another_robot_is_refused_before_the_claim`
  and `::test_an_unknown_model_is_refused_on_the_v1`.
- **risk** high · **lenses** correctness, delivery, regression
""")

# ---------- C5-08 ----------
d.rep("""  `native-smokes-windows` to `native/ci/native-proof.yml`: it runs `record_fsm_smoke.py`""",
"""  `native-smokes-windows` to `.github/workflows/native-proof.yml` (with `native-windows`' path
  condition): it runs `record_fsm_smoke.py`""")
d.rep("""- **dependsOn** C4-05b, C5-05, C5-06 · **externalGates** `B-STDUSER-HARNESS`, `SPIKE-RUN`""",
"""- **dependsOn** C4-05b, C5-05, C5-06 · **externalGates** `B-STDUSER-HARNESS`, `PROOF-RUN`""")
d.rep("""  `native/ci/native-proof.yml` (plus its copy if C4-01b has landed), `native/tests/test_stop_budget.py`;""",
"""  `.github/workflows/native-proof.yml` (the one job), `native/tests/test_stop_budget.py`;""")

# ---------- C5-09 ----------
d.rep("""- **acceptance** `phasePicture('v1_studio', 'warmup'|'reset'|'collision')` answer strips whose files
  are pinned by size and sha256; an unknown profile still draws none.""",
"""- **acceptance** `phasePicture('v1_studio', 'warmup'|'reset'|'collision')` answer strips whose files
  are pinned by size and sha256; an unknown profile still draws none.
- **A named release condition, not a build dependency (F-4).** The app runs without these pictures
  (the Aufnahme overlays and the collision modal then draw no robot for the V1), so C7-01 does not
  depend on this package; `docs/deploy/NATIVE-RELEASE.md` (C7-02) lists "C5-09 merged, or waived by the
  owner in writing" among the conditions of the first pilot release.""")

# ---------- C5-10 ----------
d.rep("""- **dependsOn** C5-08 · **externalGates** —
- **layers** docs · **files.may** `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md`, `docs/NATIVE-TRIAL.md`""",
"""- **dependsOn** C5-08 · **externalGates** —
- **layers** docs · **files.may** `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md`, `docs/NATIVE-TRIAL.md`, `docs/NATIVE-SCHOOL-PC.md` (Phase 5's rows: the dataset swap under the school's scanner, the heartbeat soak)""")
d.save()
