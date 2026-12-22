---
paths:
  - "physical_ai_tools/physical_ai_server/physical_ai_server/utils/platform_compat.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/dataset_paths.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/dataset_sync.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/hub_sync.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/data_editor_v3.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/edit_worker.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/v3_surgery.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/hf_api_worker.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/data_manager.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/daten/**"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/record_rule.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/scene_provenance.py"
  - "physical_ai_tools/physical_ai_server/test/generation_mode.py"
  - "physical_ai_tools/physical_ai_server/test/ntfs_like.py"
  - "physical_ai_tools/physical_ai_server/test/swap_steps.py"
  - "physical_ai_tools/physical_ai_server/test/test_dataset_generations.py"
  - "physical_ai_tools/physical_ai_server/test/test_daten_generations.py"
  - "physical_ai_tools/physical_ai_server/test/test_platform_compat.py"
  - ".github/scripts/daten_smoke.py"
  - ".github/scripts/record_fsm_smoke.py"
  - "robotis_ai_setup/tests/test_data_manager_generations.py"
  - "native/tests/smokes/test_recorder_resume.py"
mentions:
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/lerobot_dataset_wrapper.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/record_profiles.py"
  - "native/engine/edubotics_proc/jobs.py"
  - "native/engine/edubotics_robot/bootstrap.py"
---

# dataset-generations

_Spec C, C5-05: how a dataset is stored on Windows (generations behind a pointer file, inside the dataset's folder), the portability module `platform_compat`, the native app's data root and its Windows workers. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## The seam

- **`utils/platform_compat.py` is the one place of the server package that names a platform primitive**; with the switch off, every disk change of the Daten engine and its order are the ones from before it. `platform_compat.DATASET_GENERATIONS` (Windows only) selects the storage below. It is a module attribute, never an environment variable: only a test or `daten_smoke.py --generations` sets it, so no image can switch it on.
- **Why Windows needs it.** Windows refuses to rename a folder while any program has a file in it open (a virus scanner, the search indexer, a video a student watches), so the swap by two renames fails there, and a crash between the two leaves the dataset without its name on any system. Replacing ONE small file is refused only while that file itself is open. Never `ReplaceFile`: its failure 1176 leaves no file under the name.

## A dataset in generations

- **`<root>/<ns>/<name>` is the dataset**, on every platform: its id, its lease key, the stem of its sibling files (`<name>.sync.json`, the crash marker, the lock, the journal), what every function and process is handed. On Windows that folder holds `gen-<n>/` (the content), `current` (the pointer: the generation that is the dataset, and the ones it replaced), `gen-<n>.incomplete` (the mark: that content is not whole, it is being built or removed) and `gen-<n>.deleted` (the tombstone: what it names is gone). They lie INSIDE the folder so that a copy by hand or a backup carries the whole dataset, no name of a student or of the Hub can clash with them, and the disk itself folds upper and lower case. `meta/`, `data/` and `videos/` directly in the folder are generation 0: a dataset from before generations, or one copied in.
- **Ask for the folder with the files, never build it**: `dataset_paths.live_dir(dataset)`, again inside a stage once it holds the dataset's lock, once per request in the sidecar. Never parse a generation's path back into its dataset. `test_dataset_generations.py::ENTRY_POINTS` lists every place that joins the root and a name and fails on a new one.
- **The rule that hides no recording** (`dataset_paths.read_layout`): the generation the pointer names while it is there and whole, else, for a missing or damaged pointer, the whole one that was WRITTEN last (its `info.json`), never simply the highest number. **Unreadable is not missing**: a pointer, a record, a journal or a folder that is there and cannot be read (held past the wait, no file handle left, content not on this PC) raises, and the stage then changes nothing; a list shows such a dataset.
- **The swap** (`hub_sync.begin_build` → build in place → `hub_sync.swap_in`): settle, mark, build, check, flush every file, note the next record with its generation, remove the mark, replace the pointer (the ONE step that commits an edit), settle. So what is pointed at is never marked, and what is not marked is whole and on the disk. Up to the pointer a failure leaves the old content and raises; after it the new content stands, and what is left (the record, folders another program holds) is finished by the next stage or start. The noted record counts from the commit on (`dataset_sync.read_record`), promoted or not; a crash marker goes only when it is the one the swap noted.
- **Only what a swap noted as replaced, a mark or a tombstone names is ever removed**, and it is marked first. A generation or a plain content copied in by hand stays, hidden behind the pointer. `hub_sync.settle` is that clean-up; every stage begins with it.
- **A delete is one rename**: the pointer becomes the tombstone. It needs no free space, and a refused one leaves nothing to undo.
- **A split is two swaps, the new dataset first, and is never rolled forward.** Its journal holds the digests of both contents; after a crash or a failure between the two, the new dataset is taken back while both are still exactly that, else both stay. The node does it at once: every edit or download worker that ends without success is recovered while its job still holds the lease, so nothing waits for a next start that could meet newer recordings.
- **One spelling per dataset: the disk's** (`dataset_paths.on_disk` at every entry; `lease_key` and `same_id` compare without case). On POSIX all three are the identity.
- **On POSIX nothing of this runs**: the two renames, the `tmp`/`bak` names, the cleaner process and `recover`'s rename states stay as they are.

- **The recorder's `_save_path` is the dataset, never the folder LeRobot opens.** A Start asks for that folder once nobody else holds the dataset (`DataManager._folder_at_start`, which first settles what an earlier edit left), and again after a sync download: the stamps, `record_profiles.dataset_encoder`, the read-only opening and `LeRobotDatasetWrapper.resume` all take the same answer, a new dataset is made in it. An incomplete copy loses its own content only (`hub_sync.delete_dataset`), never the folder: before, the Start of an edited dataset removed every recording of it. The first session's dataset has no pointer; its next edit or start writes one.

## Waiting for other programs

- **A refused `open` carries no Windows code**: CPython opens through `_wopen` and reports EACCES alone, so `is_busy` counts that too while generations are on. A small file is waited for `REPLACE_RETRY_S` (5 s), the flush of a freshly written file `SCAN_WAIT_S` (60 s: the longest an administrator can let Defender hold one). A real permission error looks the same, so `patience` bounds all waits of one action together (`ACTION_WAIT_S`, a command's answer 1 s, a sidecar request 5 s). The recorder waits only while a Start opens its dataset, never in a tick after it (`test_no_retry_can_hold_up_a_frame`).
- **A held file is no verdict about a dataset.** `v3_surgery` lets that OSError through (`Source`, `integrity`, `salvage`), and an `info.json` that cannot be read is an error, never „unvollständig“: „Reparieren“ rebuilds from every episode file it can read, so one held at that moment would count as damaged and its episodes would be gone; and a whole dataset called incomplete is offered for deletion.
- **What is said**: `texts_de.DATASET_FILE_BUSY_DE` for an action or a Start, the dataset unchanged; 503 `overloaded` from the sidecar, so the page asks again instead of showing a list without the dataset.
- **Windows' lock is released before the descriptor closes** (`unlock_file`): Microsoft names no time for what a close releases.

## Windows: roots, workers, files

- **`EDUBOTICS_DATA_ROOT` is the native app's dataset folder** (`<user root>/datasets`; the robot tier refuses to start without it, `bootstrap.REQUIRED_ENVIRONMENT`); models lie beside it, and `runtime_dir` puts the clips and the link-secret folder under `<user root>/run`, never `/run` or `C:\tmp`. Unset, every path on POSIX is the image's.
- **A worker of the package starts through `worker_argv` and `start_worker`.** The native interpreter is isolated (`-I`) and reads no PYTHONPATH, so the child gets the package's folder in its own code. On Windows each worker has a kill-on-close Job Object of its own (`edubotics_proc/jobs.py`), which `kill_tree` ends, and a priority CLASS; never the background mode, which holds a process to 32 MB of memory. The Hugging Face worker joins the tier's Job (`end_with_this_process`).
- **The download worker has no cleaner process there** (no `dir_fd`, no `pass_fds`), and it needs none: its supervisor recovers the dataset, and a number is never given twice while a folder, a mark or a tombstone of it is left.
- **A file opened with `os.open` needs `O_BINARY` on Windows, and every text file its encoding** (cp1252 is the default there). A folder cannot be opened to flush it, so both stamp writers skip exactly that step on `PermissionError`.
- **A path's limit** is counted for a new dataset on LeRobot's longest video (240 characters, refused in German); the hub client gives its own deeper files the extended path, and `remove_tree` removes by it.

## How it is held

- `test_dataset_generations.py` kills a real child before each of its disk changes (`swap_steps.py`) for a swap, a delete, a split and a recovery, also with files held as NTFS holds them (`ntfs_like.py`, which refuses an `open` as CPython reports it), and runs the Daten suites a second time with every dataset in generations (`generation_mode.py`); `test_daten_generations.py` drives the real service and workers. `daten_smoke.py --generations` runs the whole engine while a second process holds an mp4 and a parquet of four datasets; the recorder's Start is held by `test_data_manager_generations.py`, its sessions by `record_fsm_smoke.py --generations` and `test_recorder_resume.py`.
