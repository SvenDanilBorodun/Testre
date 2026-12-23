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
  - "physical_ai_tools/physical_ai_server/test/test_no_command_waits_for_a_file.py"
  - "physical_ai_tools/physical_ai_server/test/test_copies_laid_over.py"
  - "native/tests/test_no_command_waits.py"
  - ".github/scripts/daten_smoke.py"
  - ".github/scripts/record_fsm_smoke.py"
  - "robotis_ai_setup/tests/test_data_manager_generations.py"
  - "native/tests/smokes/test_recorder_resume.py"
mentions:
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/save_journal.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/lerobot_dataset_wrapper.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/record_profiles.py"
  - "native/engine/edubotics_proc/jobs.py"
  - "native/engine/edubotics_robot/bootstrap.py"
  - "physical_ai_tools/physical_ai_manager/src/features/editDataset/datenContract.js"
  - "physical_ai_tools/physical_ai_manager/src/features/editDataset/model/cardModel.js"
  - "physical_ai_tools/physical_ai_manager/src/features/editDataset/hooks/useDatenSession.js"
  - "physical_ai_tools/physical_ai_manager/src/components/Daten/DatenPage.jsx"
---

# dataset-generations

_Spec C, C5-05: how a dataset is stored on Windows (generations behind a pointer file, inside the dataset's folder), the portability module `platform_compat`, the native app's data root and its Windows workers. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## The seam

- **`utils/platform_compat.py` is the one place of the server package that names a platform primitive**; with the switch off, every disk change of the Daten engine and its order are the ones from before it. `platform_compat.DATASET_GENERATIONS` (Windows only) selects the storage below. It is a module attribute, never an environment variable: only a test or `daten_smoke.py --generations` sets it, so no image can switch it on.
- **Why Windows needs it.** Windows refuses to rename a folder while any program has a file in it open (a virus scanner, the search indexer, a video a student watches), so the swap by two renames fails there, and a crash between the two leaves the dataset without its name on any system. Replacing ONE small file is refused only while that file itself is open. Never `ReplaceFile`: its failure 1176 leaves no file under the name.

## A dataset in generations

- **`<root>/<ns>/<name>` is the dataset**, on every platform: its id, its lease key, the stem of its sibling files (`<name>.sync.json`, the crash marker, the lock, the journal), what every function and process is handed. On Windows that folder holds `gen-<8 hex>/` (a content), `current` (the pointer: the name of the content that is the dataset), `gen-<8 hex>.incomplete` (the mark: that content is being built or removed) and `gen-<8 hex>.deleted` (the tombstone). They lie INSIDE the folder so that a copy by hand or a backup carries the whole dataset, no name of a student or of the Hub can clash with them, and the disk itself folds upper and lower case.
- **A content's NAME is its identity** (`dataset_paths.new_dir`): drawn at random, never made from what is there, never used again. Students copy folders over each other, with „Dateien ersetzen“ or „überspringen“: with counted names two PCs' first recordings were both `gen-1`, their files were mixed into one dataset, and a mark of the one had the other's episodes removed at the next start. Marks, tombstones, the note of a swap and the sync record name a content by that name alone.
- **A plain content** (`meta/`, `data/`, `videos/` directly in the folder: from before generations, or copied in) has no name of its own. It is called after the disk's number of its `meta` folder (`plain-<number>`), which a copy does not have, so a mark of it counts for no other one; its removal takes `meta` last.
- **Ask for the folder with the files, never build it**: `dataset_paths.live_dir(dataset)`, again inside a stage once it holds the dataset's lock, once per request in the sidecar. Never parse a generation's path back into its dataset. `test_dataset_generations.py::ENTRY_POINTS` lists every place that joins the root and a name and fails on a new one.
- **The rule that hides no recording** (`dataset_paths.read_layout`): the generation the pointer names while it is there and whole, else, for a missing or damaged pointer, the whole one that was WRITTEN last (its `info.json`). **Unreadable is not missing**: a pointer, a record, a journal or a folder that is there and cannot be read (held past the wait, no file handle left, content not on this PC) raises, and the stage then changes nothing.
- **After a copy laid over the folder the dataset is the one the pointer names, and every other content the copy does not bring along itself stays beside it, whole.** A removal waits while another program holds the old content, so its mark or tombstone may still be there when a backup brings that content back. No step of ours leaves the pointer on a marked or deleted content: one that is there with every part (`dataset_paths._has_every_part`) came from outside, and its mark goes. (A plain content's pointer names nothing on another disk: copied over another dataset it lies beside, unseen.) **Two states of ONE content are the limit**, and no name can separate them: a session recorded into it on both sides, or the copy was taken while an edit built it or a removal of it was pending, and brings half of it, or its mark, back over the finished one. `docs/KNOWN-ISSUES.md` has the cases.
- **A list asks the names alone** (`dataset_paths.is_listed`): which generations, marks, tombstones and whether a pointer are there. It opens no file and waits for nobody, because the node answers one in the group of `/task/command`: one pointer nobody could read held „Stopp“ up for 5 s.
- **The swap** (`hub_sync.begin_build` → build in place → `hub_sync.swap_in`): settle, mark, build, check, flush every file, note the next record and what it replaces, rename the mark to `current`, settle. The mark already says what the pointer will say, so that ONE rename makes the content whole and the dataset. Never two steps: a power cut between them and a backup laid over the folder made a committed edit look like one that never was, and it was removed. Up to the rename a failure leaves the old content and raises; after it the new content stands, and what is left (the record, folders another program holds) is finished by the next stage or start. The noted record counts from the commit on (`dataset_sync.read_record`), promoted or not; a crash marker goes only when it is the one the swap noted.
- **Only what a mark or a tombstone names is ever removed** (`hub_sync.settle`; every stage begins with it). What a swap replaced is named by its note (`.<name>.sync.next.json`) until it has its mark; then the record is promoted, the note goes, and only then the content. Another content, copied in by hand, stays, hidden behind the pointer, and is shown once the dataset is deleted.
- **A sync record names the content it was written for** (`dataset_sync.write_record`). For another one its state on the Hub does not count (`dataset_sync.SYNC_STATE`), what the student chose does (`display_name`, `private`): with the record of the content before it a restored older copy was refused as damaged, and after one edit its upload took the newer episodes off Hugging Face. A session recorded in place keeps its content and its record.
- **A delete is one rename**: the pointer becomes the tombstone. It needs no free space, and a refused one leaves nothing to undo. What the deleted content had replaced is marked before it, or it would be the dataset next.
- **A split is two swaps, the new dataset first, and is never rolled forward.** Its journal holds the digests of both contents; after a crash or a failure between the two, the new dataset is taken back while both are still exactly that, else both stay. The node does it at once: every edit or download worker that ends without success is recovered while its job still holds the lease, so nothing waits for a next start that could meet newer recordings.
- **One spelling per dataset: the disk's** (`dataset_paths.on_disk` at every entry; `lease_key` and `same_id` compare without case). On POSIX all three are the identity.
- **On POSIX nothing of this runs**: the two renames, the `tmp`/`bak` names, the cleaner process and `recover`'s rename states stay as they are.

- **The recorder's `_save_path` is the dataset, never the folder LeRobot opens.** A Start asks for that folder once nobody else holds the dataset (`DataManager._folder_at_start`, which first settles what an earlier edit left), and again after a sync download: the stamps, `record_profiles.dataset_encoder`, the read-only opening and `LeRobotDatasetWrapper.resume` all take the same answer; a new dataset is made in a folder of its own and gets its pointer before its first frame, so that every copy and every backup brings one along (a refused one is written by the next stage or start). An incomplete copy loses its own content only (`hub_sync.drop_content`), never the folder: before, the Start of an edited dataset removed every recording of it. A whole content copied in beside it is the dataset then, for this Start already.

## Files another program holds

- **THE RULE: a file or a folder of a dataset that is there and cannot be read is no answer.** It is not missing, not damaged, not empty and not „unbekannt“: the reader raises (`platform_compat.unreadable`), and who asked changes nothing, remembers nothing and says that another program holds it. A new reader opens a small file through `read_small`, any other one through `retry_busy`, and lists a tree through `files_below`: `Path.rglob` passes over a folder it may not list in silence, and an upload then deletes „missing“ videos on Hugging Face. On POSIX the same holds since 2026-12-24, by the list of what a PC cannot do just now (`_THE_PCS`): no handle or memory left, a disk that answers with an error, is full or read-only, an account without the right.
- **An error that is passed on keeps no caller** (2026-12-24): a frame that stores the error it raises again is a ring with its traceback, and every caller, its dataset and its open files stay in memory until Python's next collection. `retry_busy` did, and on Windows every look for a missing pointer ends there; it asks `_may_be_free_soon` now. **Our own open files are held like any other program's**: `save_journal.let_go` closes pyarrow's (`recording-session.md`), and the test double for them is `ntfs_like.OwnFiles`.
- **A thread waits only where it was given the time** (`platform_compat.patience`); everywhere else each of these is one try. The time is given in worker processes, the sidecar, Daten's own callback group and a Start before its first frame, and never in the group of `/task/command`: `test_no_command_waits_for_a_file.py` walks every callback of that group through the package, counts a lock that sleeps by itself (`hub_sync.stage_lock`) as a wait, and holds the list of all who have the time; `test_no_command_waits.py` boots the node and holds the list of callbacks to its real group.
- **A refused `open` carries no Windows code**: CPython opens through `_wopen` and reports EACCES alone, so `is_busy` counts that too while generations are on. A small file is waited for `REPLACE_RETRY_S` (5 s), the flush of a freshly written file `SCAN_WAIT_S` (60 s: the longest an administrator can let Defender hold one). A real permission error looks the same, so `patience` bounds all waits of one action together (`ACTION_WAIT_S`, a command's answer 1 s, a sidecar request 5 s). **After its Start the recorder never waits**: a dataset held at a checkpoint, or one of the three files LeRobot rewrites in a save (`DataManager._save_waits_for_a_file`), lets the step return, and the next tick tries again, for `SCAN_WAIT_S` at most, before the session ends as after any failed checkpoint. No take begins meanwhile, and FINISH works at any moment.
- **`v3_surgery` lets that OSError through** (`_verdict`; `Source`, `integrity`, `salvage`, `verify`), and an `info.json` that cannot be read is an error, never „unvollständig“: „Reparieren“ rebuilds from every episode file it can read, so one held at that moment would count as damaged and its episodes would be gone; and a whole dataset called incomplete is offered for deletion.
- **Each dataset is judged on its own.** In the library and in the node's recovery one that cannot be read costs the others nothing. Its entry is `{id, ns, name, state: 'unreadable'}` and says nothing else; the page shows one card with one sentence and no action (`cardModel.js`), never „Unvollständig“ and never a delete, leaves it out of a merge, and asks again by itself (`useDatenSession.js`: every 5 s, after two minutes every minute). A stamp (`scene_provenance`, `record_rule`) another program holds raises too, when the caller hands in `unreadable`: „unbekannt“ refuses nothing, so a `phase` session was recorded into a `grid` dataset.
- **What is said**: `texts_de.DATASET_FILE_BUSY_DE` for an action, an upload or a Start, the dataset unchanged; 503 `overloaded` from the sidecar for one dataset the page asks for, and nothing of it is cached. An upload whose commit has landed is never called failed because its record is held: the next decision knows the commit by its title.
- **Windows' lock is released before the descriptor closes** (`unlock_file`): Microsoft names no time for what a close releases.

## Windows: roots, workers, files

- **`EDUBOTICS_DATA_ROOT` is the native app's dataset folder** (`<user root>/datasets`; the robot tier refuses to start without it, `bootstrap.REQUIRED_ENVIRONMENT`); models lie beside it, and `runtime_dir` puts the clips and the link-secret folder under `<user root>/run`, never `/run` or `C:\tmp`. Unset, every path on POSIX is the image's.
- **A worker of the package starts through `worker_argv` and `start_worker`.** The native interpreter is isolated (`-I`) and reads no PYTHONPATH, so the child gets the package's folder in its own code. On Windows each worker has a kill-on-close Job Object of its own (`edubotics_proc/jobs.py`), which `kill_tree` ends, and a priority CLASS; never the background mode, which holds a process to 32 MB of memory. The Hugging Face worker joins the tier's Job (`end_with_this_process`).
- **The download worker has no cleaner process there** (no `dir_fd`, no `pass_fds`), and it needs none: its supervisor recovers the dataset, and a name is never given twice.
- **A file opened with `os.open` needs `O_BINARY` on Windows, and every text file its encoding** (cp1252 is the default there). A folder cannot be opened to flush it, so both stamp writers skip exactly that step on `PermissionError`.
- **A path's limit** is counted for a new content on LeRobot's longest video (240 characters, refused in German; below its account's folder a dataset's name shares them with 71 others); the hub client gives its own deeper files the extended path, and `remove_tree` removes by it.

## How it is held

- `test_copies_laid_over.py` lays copies taken at every step of an edit or a delete over datasets in every such state, both ways, with files held or not. `test_dataset_generations.py` kills a real child before each of its disk changes (`swap_steps.py`) for a swap, a delete, a split and a recovery, also with files held as NTFS holds them (`ntfs_like.py`, which refuses an `open` as CPython reports it), and runs the Daten suites a second time with every dataset in generations (`generation_mode.py`); `test_daten_generations.py` drives the real service and workers. Every file of a real dataset is held in turn while each edit runs, for a moment and for good (`test_a_file_held_for_a_moment_costs_an_edit_only_the_moment`). `daten_smoke.py --generations` runs the whole engine while a second process holds an mp4 and a parquet of four datasets; the recorder's Start is held by `test_data_manager_generations.py`, its sessions by `record_fsm_smoke.py --generations` and `test_recorder_resume.py`.
