"""Owner decisions R17 (per-account calibration folders) and R18 (every latch ends a cloud run) in Appendix 5."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
a = Doc('SPEC-C-appendix-wp-phase4-5.md')

# ---------------- header note
a.rep("""sentence, the leaderless row rule, the ten `clear_latch` keys and „every latch in SETPOINT ends the
cloud run".""",
"""sentence, the leaderless row rule, the ten `clear_latch` keys and „every latch in SETPOINT ends the
cloud run". **Owner decisions of 2026-11-29:** R17 (answers OQ-1) — one calibration folder per Windows
account inside the kit root, the newest admitted arm check of any account is used (C4-08a, C4-11,
C4-12, C4-01's one administrator step); R18 — every board latch during a cloud run ends it, now
owner-confirmed (C4-09).""")

# ---------------- C4-01: one administrator step in the write-once workflow
a.rep("""    a dispatch and on a spike push): `native/packaging/stage_base.ps1 -Base pilot` stages the base
    exactly as C7-01 will""",
"""    a dispatch and on a spike push): ONE administrator step first, `native/ci/prepare_windows_leg.ps1`
    (here it only creates the scratch directories; like every script it may be EXTENDED by later
    packages for what needs administrator rights before the standard-user run — C4-08a adds the
    two-account kit probe of owner R17 — and it writes its evidence as JSON that a test under
    `native/tests` reads); then `native/packaging/stage_base.ps1 -Base pilot` stages the base
    exactly as C7-01 will""")
a.rep("""  `native/packaging/make_dev_venv.sh`, `native/packaging/stage_base.ps1` (new: the base interpreter""",
"""  `native/packaging/make_dev_venv.sh`, `native/ci/prepare_windows_leg.ps1` (new: the Windows leg's
  one administrator step), `native/packaging/stage_base.ps1` (new: the base interpreter""")

# ---------------- C4-08a
a.rep("""`settings.json`), `kit_state.py` (the KIT root: `kit.json`, `owner.lock`, the channel rule and the
  kit-root trust check — Appendix 4 B6, owner R8), `policy.py`""",
"""`settings.json`), `kit_state.py` (the KIT root: `kit.json`, `owner.lock`, the channel rule and the
  kit-root trust check — Appendix 4 B6, owner R8), `native/engine/edubotics_proc/kit_calib.py` (owner
  R17, below), `policy.py`""")
a.rep("""the values the station computes for a child: the three `HF_*` variables, `EDUBOTICS_CALIB_DIR` =
  `<kit root>\\calib`, `EDUBOTICS_DATA_ROOT`,""",
"""the values the station computes for a child: the three `HF_*` variables, `EDUBOTICS_CALIB_DIR` =
  this account's own calibration folder `<kit root>\\calib\\<sid>` (owner R17), `EDUBOTICS_DATA_ROOT`,""")
a.rep("""  **`hardware_ready` and `arms_identified`** are defined as in Appendix 4 B4 (owner R6: a follower""",
"""  **One calibration folder per Windows account (owner R17, 2026-11-29; Appendix 4 B6 has the whole
  rule).** `edubotics_proc/kit_calib.py` (stdlib and `ctypes` only; a small seam for the three things
  it asks the file system — owner SID, DACL, reparse point — with a POSIX twin for tests) holds:
  the two SDDL constants `KIT_ROOT_SDDL` and `KIT_CALIB_SDDL` and `apply_installer_acl(kit_root)`
  (called by the per-machine installer, C7-01; this package's tests call it on a temp root);
  `ensure_own_folder(kit_root)` — creates `calib\\<sid>\\` for the running account with its owner set
  explicitly to the token's USER SID, re-judges it, repairs its own folder's loosened ACL, and falls
  back to `<sid>.2` … `<sid>.9` when the name is held by a folder it does not own; and
  `folder_verdict(path)` — `ok`, or the reason a folder is not trusted: `name`, `reparse`,
  `owner_unreadable`, `owner_mismatch`, `dacl` (any ACE that grants a right to create, write, delete
  or change permissions or the owner to a SID other than the folder's owner, Administrators or SYSTEM;
  the inherit-only CREATOR OWNER entry is the one generic entry it accepts; a NULL DACL or an ACE
  type it does not know is `dacl` too). **The station creates the folder at the account's first
  „Umgebung starten" that holds the kit** — not at app start, and never the host — and hands it to
  the robot tier as `EDUBOTICS_CALIB_DIR`; when no own folder can be had it refuses the start with
  `KIT_CALIB_FOLDER_BLOCKED_DE`. In the per-user install the same code runs under
  `%LOCALAPPDATA%\\EduBoticsStation\\kit\\`. Which arm check the kit then USES is C4-11's.
  **`hardware_ready` and `arms_identified`** are defined as in Appendix 4 B4 (owner R6: a follower""")
a.rep("""  `native/tests/test_kit_state.py`, `native/tests/test_robot_env.py`, `native/tests/test_policy.py`,
  `native/tests/test_stop_budget.py`,""",
"""  `native/tests/test_kit_state.py`, `native/tests/test_robot_env.py`, `native/tests/test_policy.py`,
  `native/tests/test_stop_budget.py`, `native/engine/edubotics_proc/kit_calib.py`,
  `native/tests/test_kit_calib_folders.py`, `native/tests/test_kit_acl_two_accounts.py`,
  `native/ci/prepare_windows_leg.ps1` (the two-account probe only),""")
a.rep("- **testCommands** T-NATIVE (the nine test files), T-DEPSFREE (`-p \"test_scene_profile_value_table.py\"`),",
      "- **testCommands** T-NATIVE (the eleven test files), T-WIN (the two-account probe), T-DEPSFREE (`-p \"test_scene_profile_value_table.py\"`),")
a.rep("""German and never created; **`test_a_second_account_sees_the_kit_s_arm_check`** (two user roots, one
  kit root: the second account's station reads the first one's `kit.json` and hands the same
  calibration directory to its robot tier); **`test_a_second_account_is_told_who_holds_the_kit`**""",
"""German and never created; **`test_a_second_account_sees_the_kit_s_arm_check`** (two user roots, one
  kit root, two accounts through the security seam: the second account's station reads the first
  one's `kit.json`, hands ITS OWN folder `calib\\<sid B>` to its robot tier, and — with C4-11's
  selection — that folder then holds a marked copy of the first account's arm check, attributed to
  the first account); **`test_a_second_account_is_told_who_holds_the_kit`**""")
a.rep("""  answers). (8) `test_policy.py`: a `DataRoot` without `%USERNAME%` or `%USERSID%`, on a network share,""",
"""  answers). (7b) **`test_kit_calib_folders.py`** (owner R17; every platform, through the seam):
  `ensure_own_folder` creates `calib\\<sid>\\` only at the first `environment/start`, owned by the
  account; a folder of that name owned by another account is `owner_mismatch`, is never read or
  written, and the station uses `<sid>.2`; with `.2` … `.9` taken too the start answers 409
  `KIT_CALIB_FOLDER_BLOCKED_DE`; each verdict of `folder_verdict` has a case (a non-SID name, a
  reparse point, an unreadable owner, an owner that is not the name's SID, an ACE granting Users
  write, a NULL DACL); an own folder with a loosened ACL is repaired and then `ok`; a folder whose
  owner SID resolves to no name is `ok`. **`test_kit_acl_two_accounts.py`** (the Windows leg; it
  reads the JSON `prepare_windows_leg.ps1` wrote as administrator: a temp kit root with
  `apply_installer_acl`, two local standard users A and B, each action tried as that user): A creates
  its folder and an arm check in it; B reads A's file; B can NOT create a file in A's folder, nor
  overwrite, rename or delete A's file or folder, nor create a file directly in `calib\\`, nor change
  the DACL or the owner of A's folder, nor delete or rename `kit\\` or `calib\\`; B CAN create its own
  folder; both folders read back with their creator as owner and `folder_verdict` `ok`; after A
  grants Users write on its own folder the verdict is `dacl`. Skipped off the Windows leg with one
  `platform_skips.json` entry; `SCHOOL-PC` repeats it with the school's account types.
  (8) `test_policy.py`: a `DataRoot` without `%USERNAME%` or `%USERSID%`, on a network share,""")

# ---------------- C4-11
i = a.t.index("  **Glue this package adds (Appendix 4 B6; my finding N6, owner question OQ-1):**")
j = a.t.index("- **dependsOn** C4-09, C4-10 · **externalGates** `RIG-V1-HAT` + the kit (the arm check itself)")
a.t = a.t[:i] + r"""  **Glue this package adds: which arm check the kit uses (Appendix 4 B6; my finding N6; owner R17,
  2026-11-29, which answers OQ-1).**
  `native/engine/edubotics_robot/kit_state.py::admit_arm_check(own_dir, kit_calib_root)`, called by
  `bootstrap` before the node's `main()`, and three functions it adds to
  `edubotics_proc/kit_calib.py` (`fingerprint`, `originals`, `select`). `autocal/store.py::read`
  checks schema, fixture id, contract hash, profile and image size but NO parameter (CONFIRMED, P41),
  and the stored arm check is the arm model's and the tower guard's input. The rule:
  1. **Candidates** are the `calibration\arm_check.json` of every TRUSTED folder under
     `kit\calib\` (`folder_verdict == ok`, C4-08a), each a regular file of at most 256 KiB that is no
     reparse point, is owned by its folder's owner and whose DACL lets nobody else write. A file whose
     `fingerprint` — the sha256 of the canonical JSON without the one volatile key `target_removed` —
     equals the `fingerprint` in the same folder's `calibration\arm_check.adopted.json` is a COPY and
     is never a candidate.
  2. **Admission:** the arm check's own bounds on the stored parameters — `OFFSET_MAX_RAD`,
     `TILT_MAX_RAD`, `MOUNT_MAX_M`, `MOUNT_MAX_RAD`, `DROOP_ENVELOPE_MAX_RAD`, every number finite,
     the constants imported from `workflow/autocal/arm_check.py` — and a last-write time at most
     `KIT_FUTURE_SLACK_S` = 300 s ahead of the PC's clock (a date in the future would win for ever).
  3. **The newest admitted original of ANY account wins** (last-write time; a tie → the smaller SID
     string). The own one: nothing is copied and a stale marker is removed. Another account's: an
     own ORIGINAL is first moved aside (`arm_check.superseded-<utc>.json`), then the winner is copied
     into the own folder (temp file, replace) and the marker `arm_check.adopted.json` =
     `{"v": 1, "from_sid": …, "fingerprint": …}` is written. None: an own copy is removed, an own
     original that fails admission is moved aside (`arm_check.rejected-<utc>.json`); the node then
     reads no arm check and refuses real programs until a new one. Every such step is one German
     `[WARNUNG]` line; another account's file is never touched (it cannot be).
  4. **Attribution** for `/status.kit.arm_check`: the owner of the ORIGINAL as the file system
     records it — for a copy the source folder's owner —, resolved to an account name where one
     exists.
  A new arm check of this account is written by the unchanged store into the own folder, so it IS an
  original the moment it exists (its fingerprint no longer equals the marker's), and the next
  account's start adopts it; `Store.set_target_removed` changes only the volatile key, so a copy
  stays a copy. `admit_arm_check` only ever withholds, retires or copies a file; it edits nothing
  under `PKG`. **A change in flight, seen in the working tree on 2026-11-29 and not committed:** a
  concurrent session adds a camera-only record (`camera_only.json`, a skipped arm check) to
  `store.py`. `Store.read` never answers it and the tower guard never reads it, so it is outside this
  rule; when it lands, the coder states here whether it is carried between accounts — it is NOT
  copied by this package.
""" + a.t[j:]
a.rep("""  `native/engine/edubotics_robot/kit_state.py`, `bootstrap.py` (the one call),
  `native/tests/test_kit_admit.py`,""",
"""  `native/engine/edubotics_robot/kit_state.py`, `bootstrap.py` (the one call),
  `native/engine/edubotics_proc/kit_calib.py` (ONLY the three added functions `fingerprint`,
  `originals`, `select`), `native/tests/test_kit_admit.py`,""")
i = a.t.index("  `test_kit_admit.py`: an arm check written by the real `arm_check.run` on the synthetic kit is")
j = a.t.index("- **Failing test** `native/tests/test_tower_kit_inventory.py::test_every_piece_is_live`")
a.t = a.t[:i] + r"""  `test_kit_admit.py` (through C4-08a's security seam, two and three accounts): an arm check written
  by the real `arm_check.run` on the synthetic kit into account A's folder is admitted and A's file
  is byte-identical afterwards; account B's start then holds a byte-identical copy plus the marker,
  the node reads `ok`, and `/status.kit.arm_check` names A with `own: false`; a newer arm check by B
  makes B's the winner at A's next start (A's older original is moved aside, never deleted); a copy
  is never a candidate (C's start with only B's COPY of A's deleted original present finds none); a
  marker a forger writes beside their own file takes exactly that file out of the race; a file with
  one joint offset of 0.2 rad, one tilt of 0.1 rad, a NaN, a droop envelope above the cap, or a
  last-write time 10 minutes ahead is not admitted — another account's is skipped with its line, an
  own one is moved aside — and with no admitted original the node answers `needs_arm_check/none`;
  a file in an untrusted folder, a file owned by someone other than its folder's owner and a file
  over 256 KiB are never read; the fingerprint is unchanged by the REAL `Store.set_target_removed`
  and changed by a new `Store.write`; `kit_calib.py` and `kit_state.py` contain no numeric literal of
  a bound (AST: every bound is an imported name). `/status.kit.arm_check` is `{present, created_utc,
  account, own}` and `/status.kit.untrusted_folders` an integer: `account` is the owner of the
  ORIGINAL as the file system records it (`null`, with `sid_tail`, where the SID resolves to no
  name), and the System page's kit line names it (RC-6).
""" + a.t[j:]

# ---------------- C4-12: the host creates nothing in the kit root
a.rep("""    profile `%LOCALAPPDATA%\\EduBoticsStation\\webview` (never under a `DataRoot`, Appendix 4 B6).""",
"""    profile `%LOCALAPPDATA%\\EduBoticsStation\\webview` (never under a `DataRoot`, Appendix 4 B6;
    per account as before — owner R17 changes nothing here). The host creates and writes NOTHING
    under the kit root: the account's calibration folder `kit\\calib\\<sid>\\` is the station's to
    create, at the first „Umgebung starten" (C4-08a).""")

# ---------------- C4-09: R18 owner-confirmed, idle_torque_off joins the list
a.rep("""    B's sentence for THAT code in place of `CLOUD_ARM_LINK_LOST_DE`. A run never goes on feeding
    setpoints to a board that refuses them. It only ever ENDS a run and is named for the owner with
    C4-09's sign-off (main file §7).""",
"""    B's sentence for THAT code in place of `CLOUD_ARM_LINK_LOST_DE`. A run never goes on feeding
    setpoints to a board that refuses them. **Confirmed by the owner on 2026-11-29 (`SPEC-DECISIONS.md`
    R18):** every latch the board sets during a cloud run — `setpoint_lost`, `collision`,
    `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key`, `idle_torque_off` —
    ends it at once through the one `_end_inference` with the latch's German sentence; the student
    activates again.""")
a.rep("""activation state is `failed`. The same case, parametrised over the events `stop_key`,
  `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault` and `collision`, ends the run once""",
"""activation state is `failed`. The same case, parametrised over the events `stop_key`,
  `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `collision` and `idle_torque_off`
  (owner R18's list), ends the run once""")
a.save()
