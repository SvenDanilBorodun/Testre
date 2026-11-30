"""Independent-check finding 1 (C5-05's reach), 8 (file ownership) in Appendix 5."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
a = Doc('SPEC-C-appendix-wp-phase4-5.md')

a.rep("""  that hold the old generation open keep it; `recover` shrinks to "an unreferenced generation is
  removed, best effort, rename-free, finished at the next start". Every place that turns a dataset
  name into a directory goes through ONE function, `dataset_paths.dataset_dir(name)` (POSIX: the
  directory `<root>/<name>` as today, byte for byte), and `dataset_sync.listed_names` lists logical
  names and hides generations and pointers (`RESERVED_SUFFIXES`). The siblings (`<name>.sync.json`,
  `.session.json`, the lock and the journal) keep their names. The sidecar needs no "lease notice"
  (revision 3 named a control line that does not exist): it resolves the pointer per request.""",
"""  that hold the old generation open keep it; `recover` shrinks to "an unreferenced generation is
  removed, best effort, rename-free, finished at the next start".
  **Two kinds of path, and where each is made (revision 4, independent check: revision 4's first
  text named the rule and not its reach).** The LOGICAL path `<root>/<ns>/<name>` is a dataset's
  identity: the library's id, the lease key, and the stem of every sibling file. The PHYSICAL
  directory is `dataset_paths.dataset_dir(logical)` — on POSIX the logical path itself, byte for
  byte; on Windows `<name>.gen-<n>` as the pointer names it (for a name without a pointer: the
  generation a new dataset will be created in). A dataset id or name becomes a directory at exactly
  these ENTRY POINTS, found in the code (CONFIRMED, main file P51), and each calls `dataset_dir`:
  `daten/library.py` (`safe_child(safe_child(root, ns), name)`, the Daten sidecar's and the
  library's one resolver), `daten/node_service.py` (the same expression, every Daten job's path),
  `data_processing/data_manager.py` (the recorder's `_save_path`, and the old download's
  `save_dir`), `communication/communicator.py` (`GetDatasetInfo`'s confined wire path). Everything
  downstream of an entry point is handed the physical directory and opens files in it as today
  (LeRobot, `v3_surgery`, the upload, the hints: unchanged). The reverse direction has ONE function
  too, `dataset_paths.logical_path(directory)` (it strips a generation suffix; POSIX: identity),
  used by the six sibling helpers of `dataset_sync` (`folder_id`, `record_path`, `record_next_path`,
  `session_marker_path`, `lock_path`, `journal_path`) and by the lease registry's key — so
  `<name>.sync.json`, `.session.json`, the lock and the journal keep exactly their names.
  `dataset_sync.listed_names` lists logical names and hides generations and pointers; an edit's
  output directory (`data_editor_v3`, `hub_sync.swap_in`, the split's journal) is the next
  generation instead of `<name>.tmp_edit` plus a swap. That these are ALL the entry points is
  PLAUSIBLE from the grep, not proven by it; the proof is behavioural (acceptance 6): **the
  generation layout can be switched on for POSIX by a test seam** — the module attribute
  `platform_compat.DATASET_GENERATIONS` (`os.name == 'nt'` by default; set by tests and by the two
  smokes' `--generations` flag, never by an environment variable) — and the whole Daten and recorder
  test set and both smokes run a second time with it on the LINUX leg, where a reader that still
  joins `<root>/<name>` itself finds nothing and fails. The sidecar needs no "lease notice"
  (revision 3 named a control line that does not exist): it resolves the pointer per request.""")
a.rep("""- **files.may** `PKG/utils/platform_compat.py` and the files named above, their tests,
  `SRV/test/test_platform_compat.py`, `native/tests/platform_skips.json` (entries removed),
  `RAS/tests/test_daten_contract_lockstep.py`""",
"""- **files.may** `PKG/utils/platform_compat.py` and the files named above, their tests,
  `SRV/test/test_platform_compat.py`, `native/tests/platform_skips.json` (entries removed),
  `RAS/tests/test_daten_contract_lockstep.py`; and, ONLY for the dataset-directory resolution
  described above (each changed line named in the commit message): `PKG/daten/library.py` (the two
  path sites and the listing), `PKG/data_processing/data_manager.py` (`_save_path` and the
  download's `save_dir`; no line of the recording FSM), `PKG/communication/communicator.py` (the
  one `GetDatasetInfo` site), `PKG/data_processing/dataset_sync.py` (the six sibling helpers and
  `listed_names`), `PKG/data_processing/data_editor_v3.py` (where an edit's output directory is
  made and promoted); `SRV/test/test_dataset_generations.py` (new),
  `.github/scripts/record_fsm_smoke.py` and `daten_smoke.py` (the `--generations` flag only),
  `native/tests/smokes/test_recorder_and_daten_smokes.py` (the second, generation-mode run),
  `native/tests/characterisation/t05_*`""")
a.rep("""`listed_names` lists a generation-stored dataset once, under its logical name. (6) An AST fence:
  in the modules named above no dataset directory is built by joining the root and a name outside
  `dataset_paths.py`.""",
"""`listed_names` lists a generation-stored dataset once, under its logical name. (6) **The reach is
  proven by behaviour, on Linux:** with `platform_compat.DATASET_GENERATIONS = True`, the Daten and
  recorder test files of T-SERVER (`test_daten_*.py`, `test_hub_sync*.py`, `test_dataset_sync*.py`,
  `test_v3_surgery*.py`, `test_data_editor_v3*.py`, `test_data_manager_*.py`,
  `tests/test_data_manager_record_fsm.py`) pass unedited a second time, and
  `record_fsm_smoke.py --generations` and `daten_smoke.py --generations` exit 0 — the recorder
  resumes a dataset across two sessions, the sidecar serves a clip, an edit, a sync download and a
  „Beide behalten" each leave exactly one referenced generation, and the sibling files carry the
  LOGICAL name (`test_dataset_generations.py` asserts no file named `*.gen-*.sync.json`,
  `*.gen-*.session.json` or `.*.gen-*.lock` ever exists). Beside it an AST fence: in the package no
  dataset directory is built by joining the dataset root and a name outside `dataset_paths.py` and
  the entry points named above. (7) With the seam OFF (every POSIX product run) the on-disk layout of
  a recorded, edited and synced dataset is byte-identical to today's (the existing smokes, unedited
  flags).""")
a.rep("""- **Default / alternative.** Default on Windows: generation directories and the pointer file. The""",
"""- **Size.** This is the largest package of Phase 5 (it changes how a dataset is addressed on one
  platform); if the generation-mode run on Linux is not green within the package, the coder stops
  and reports — no partial switch ships.
- **Default / alternative.** Default on Windows: generation directories and the pointer file. The""")
a.rep("""  open handle fails the edit with the sentence) written into `docs/KNOWN-ISSUES.md` — an owner
  information, not a silent switch.""",
"""  open handle fails the edit with the sentence) written into `docs/KNOWN-ISSUES.md` — an owner
  information, not a silent switch. A third shape is named so that spike S10 can judge it (it would
  need NO entry-point change): the dataset's name stays a directory JUNCTION that points at the
  current generation and is re-pointed on a swap. It is not the default because nothing here proves
  that a junction can be re-pointed while files of its old target are open, and because the code's
  posture towards reparse points inside the data root is refusal; S10 records what Windows does.""")

# C5-04 / C5-01 file ownership
a.rep("""  `MGR/src/pages/SystemPage.js` (the two 409 branches), their tests, `native/tests/test_orderly_end.py`,
  `native/tests/test_stop_flow.py`, `SRV/test/test_rest_pose_route.py`""",
"""  `MGR/src/pages/SystemPage.js` (the two 409 branches), their tests, `native/tests/test_orderly_end.py`,
  `native/tests/test_stop_flow.py`, `native/tests/test_stop_budget.py` (C4-08a's file: the orderly
  end's order and its place inside `STATION_STOP_BUDGET_S` are added), `SRV/test/test_rest_pose_route.py`""")
a.rep("""  `native/tests/test_clock_jump.py` (the recorder's half),""",
"""  `native/tests/test_clock_jump.py` (the recorder's half), `native/tests/characterisation/t04_*`,""")
a.save()
