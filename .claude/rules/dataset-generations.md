---
paths:
  - "physical_ai_tools/physical_ai_server/physical_ai_server/utils/platform_compat.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/dataset_paths.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/dataset_sync.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/hub_sync.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/data_editor_v3.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/edit_worker.py"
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
mentions:
  - "native/engine/edubotics_proc/jobs.py"
  - "native/engine/edubotics_robot/bootstrap.py"
---

# dataset-generations

_Spec C, C5-05: how a dataset is stored on Windows (generation folders behind a pointer file), the portability module `platform_compat`, the native app's data root and its Windows workers. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## The seam

- **`utils/platform_compat.py` is the one place of the server package that names a platform primitive**, and on POSIX each of its functions is exactly the call its caller made before. `platform_compat.DATASET_GENERATIONS` (Windows only) selects the storage below. It is a module attribute, never an environment variable: only a test or `daten_smoke.py --generations` sets it, so no image can switch it on.
- **Why Windows needs it.** Windows refuses to rename a folder while any program has a file in it open (a virus scanner, the search indexer, a video a student watches), so the swap by two renames fails there, and a crash between the two leaves the dataset without its name on any system. Replacing ONE small file is refused only while that file itself is open, which `retry_busy` waits out (`REPLACE_RETRY_S`, 5 s). Never `ReplaceFile`: its failure 1176 leaves no file under the name.

## A dataset in generations

- **The LOGICAL path `<root>/<ns>/<name>` is the dataset**: its id, its lease key, the stem of its sibling files (`dataset_sync`'s helpers accept any folder of it). Its files lie in `<name>.gen-<n>`; the pointer `<name>.current` holds the number; `.<folder>.unfinished` marks a folder that is not a dataset yet or no longer. A plain folder `<name>` is generation 0: adopted, and removed only by the edit that replaces it (one copied in by hand stays).
- **The rule that hides no recording** (`dataset_paths.live_generation`): the generation the pointer names while its folder exists, else the newest one without a mark. Neither file alone decides, so an empty, cut-off, missing or wrong pointer still finds the recording. A dataset the recorder makes has no pointer until its first edit or the next start. A number is used once (`next_generation`: above every folder, mark and pointer). A link is no generation.
- **Ask for the folder, never join it.** `dataset_paths.dataset_dir(logical)` at every entry point (it refuses a name that ends like a generation and, for a new dataset, one whose files would pass Windows' path limit, both in German); `live_dir(path)` again inside a stage once it holds the dataset's lock, because another stage may have finished meanwhile. `test_dataset_generations.py::ENTRY_POINTS` lists every place that joins the root and a name and fails on a new one.
- **The swap** (`hub_sync.begin_build` → build in place → `hub_sync.swap_in`): settle, mark, build, check, flush every file (`fsync_tree`), write the next record with its generation, replace the pointer (the ONE step that commits), then `settle`. Before the pointer a failure leaves the old content and raises; after it the new content stands, and what is left (the record, old folders another program holds, marks) is finished by the next stage or the next start. `discard` never removes the current generation. `settle` removes only a marked folder or one below a valid pointer.
- **A delete** marks every generation, then unlinks the pointer. **A split** writes its journal after both outputs are flushed, points the NEW dataset first and is only ever rolled forward, and only while both outputs hold every file of their records; a split that failed takes the rest's folder away before the journal, so no later start repeats it over newer recordings.
- **On POSIX nothing of this runs**: the two renames, the `tmp`/`bak` names and `recover`'s rename states stay as they are.

## Windows: roots, workers, clean-up

- **`EDUBOTICS_DATA_ROOT` is the native app's dataset folder** (`<user root>/datasets`; the robot tier refuses to start without it, `bootstrap.REQUIRED_ENVIRONMENT`); models lie beside it, and `runtime_dir` puts the clips and the link-secret folder under `<user root>/run`, never `/run` or `C:\tmp`. Unset, every path is the image's.
- **A worker of the package starts through `worker_argv` and `start_worker`.** The native interpreter is isolated (`-I`) and reads no PYTHONPATH, so the child gets the package's folder in its own code; without that no edit and no download starts in the native app on any platform. On Windows each worker has a kill-on-close Job Object of its own (`edubotics_proc/jobs.py`), which `kill_tree` ends, and a priority CLASS; never the background mode, which holds a process to 32 MB of memory. The Hugging Face worker joins the tier's Job (`end_with_this_process`).
- **The download worker has no cleaner process on Windows** (no `dir_fd`, no `pass_fds`), and it needs none: `DownloadProcess` waits for the worker and runs `hub_sync.recover` under the dataset's lease and stage lock after every end without `ok`. That removes only marked generations or ones below the pointer, and a number is never given twice while anything of it is left, so a stalled clean-up can never meet the next download's folder.
- **A binary file opened with `os.open` needs `O_BINARY` on Windows** (the two stamps, the link secret): text mode writes CR LF. A folder cannot be opened there to flush it, so both stamp writers skip exactly that step on `PermissionError`.
- **What the student reads** when another program holds the pointer beyond the wait: `texts_de.DATASET_FILE_BUSY_DE`; the dataset is unchanged.

## How it is held

- `test_dataset_generations.py` kills a real child before each of its disk changes (`swap_steps.py`) for a swap, a delete and a split, also with a file held open like NTFS holds it (`ntfs_like.py`), and runs the Daten suites a second time with every dataset in generations (`generation_mode.py`); `test_daten_generations.py` drives the real service and workers. `daten_smoke.py --generations` runs the whole engine while a second process holds an mp4 and a parquet of four datasets.
