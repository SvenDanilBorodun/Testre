"""Owner decisions R17 and R18 in the main file."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')

def replace_row(prefix, new_row):
    i = d.t.index('\n' + prefix) + 1
    j = d.t.index('\n', i)
    d.t = d.t[:i] + new_row + d.t[j:]

# ---- status header
d.rep("""what one independent check of the folded text found and what spec B's FINAL seam terms changed. Base of""",
"""what one independent check of the folded text found and what spec B's FINAL seam terms changed. The
owner then answered the two points this revision had left for him (2026-11-29, `SPEC-DECISIONS.md` R17
and R18; §14.5): the arm check lies in one calibration folder per Windows account and the kit uses
the newest admitted one of any account, and every board latch during a cloud run ends it. **No owner
question is open.** Base of""")

# ---- §3.2
d.rep("""(conductor's decision, confirmed by the owner 2026-11-25). Revision 4: so does every other latch
    the board sets in SETPOINT (R-8), with that code's sentence.""",
"""(conductor's decision, confirmed by the owner 2026-11-25). Revision 4: so does every other latch
    the board sets during a run (R-8), with that code's sentence — **confirmed by the owner on
    2026-11-29, R18** (`setpoint_lost`, `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`,
    `bus_fault`, `stop_key`, `idle_torque_off`).""")

# ---- §6
replace_row("| A stored arm check whose parameters lie outside the arm check's own bounds never reaches the node |",
 "| A stored arm check whose parameters lie outside the arm check's own bounds never reaches the node | `test_kit_admit.py` |\n"
 "| No Windows account can create, change, rename or delete anything in another account's calibration folder; a folder is used only when its owner is the SID in its name and its ACL lets nobody else write (owner R17) | `test_kit_calib_folders.py` (every platform, through the security seam); `test_kit_acl_two_accounts.py` (the Windows leg: two real local accounts against the installer's ACL); C7-01 acceptance 15 (the installed kit root); `SCHOOL-PC` |\n"
 "| The kit uses the newest ADMITTED original arm check of any account; a copy is never a candidate; the author named is the original's owner as the file system records it | `test_kit_admit.py`; `test_station_lifecycle.py::test_a_second_account_sees_the_kit_s_arm_check` |\n"
 "| The kit root's two ACLs have ONE source (`edubotics_proc/kit_calib.py`); the installer applies them and holds no copy | C7-01 acceptance 15, `test_packaging_shape.py` |")
d.rep("""the lan zone's plain HTTP (accepted by the owner); what an account can do to the kit files of a
shared PC INSIDE the arm check's bounds (OQ-1, §12.3); a window a student program creates (a written
residual of the sandbox sign-off).""",
"""the lan zone's plain HTTP (accepted by the owner); a forged arm check an account writes into its
OWN calibration folder, inside the bounds — it is used, under that account's name (decided, owner
R17); a window a student program creates (a written residual of the sandbox sign-off).""")
d.rep("| A `setpoint_lost` latch, a lost arm link, or ANY other latch the board sets in SETPOINT ENDS a cloud run, once, in German, on the default group;",
      "| A `setpoint_lost` latch, a lost arm link, or ANY other latch the board sets during a run (owner R18) ENDS a cloud run, once, in German, on the default group;")

# ---- §7
replace_row("| Safety-adjacent: which stored arm check the node is given |",
 "| Safety-adjacent: which stored arm check the node is given | C4-08a (the kit root, the account's folder, the ACL check), C4-11 (`admit_arm_check`), C7-01 (the installer's ACL) | **Decided: owner R8 and R17 (2026-11-29, answering OQ-1).** One calibration folder per Windows account inside the kit root, writable only by its creator; the kit uses the newest admitted arm check of any account and the System page names whose it is; no elevation at run time. The native code only ever withholds, retires or copies a stored calibration; it edits nothing under `workflow/`. Changing the two ACLs or the folder-trust rule later is ask-first |")
d.rep("each with its own sentence. Step 2 is mine, not yet the owner's: it is the conservative direction (it only ever ends a run whose setpoints the board already refuses), but an end rule is on CLAUDE.md's ask-first list, so it is named here and confirmed with C4-09's sign-off (`OWNER-SIGNOFF-BOOT`) |",
      "each with its own sentence — **confirmed by the owner on 2026-11-29 (`SPEC-DECISIONS.md` R18)**: every latch the board sets during a cloud run (`setpoint_lost`, `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key`, `idle_torque_off`) ends it at once through the one `_end_inference` with the latch's German sentence; the student activates again. The rig run is still part of C4-09's sign-off (`OWNER-SIGNOFF-BOOT`) |")
d.rep("**One owner question is open: OQ-1** (§12.3; it blocks no package — the safe default is built).",
      "**No owner question is open**: OQ-1 was answered on 2026-11-29 (R17, §12.3).")

# ---- §12.1
replace_row("| K20 |", "| K20 | Ending a cloud run on a board latch is a new end rule on an ask-first path | Low (it only ever ends a run) | **closed**: confirmed by the owner for `setpoint_lost` and `armlink_gone` on 2026-11-25 (`SPEC-DECISIONS.md` M18) and for every latch the board sets during a run on 2026-11-29 (R18) |")
replace_row("| K22 (rev. 4) |", "| K22 (rev. 4) | The stored arm check is the arm model's and the tower guard's input, and with kit state per PC (owner R8) it would have been one file every account can rewrite | Medium since owner R17 (was High) | **decided, owner R17:** one calibration folder per Windows account (`kit\\calib\\<sid>\\`), writable only by its creator through the folder's ACL; a folder is used only when its owner is the SID in its name and its ACL lets nobody else write; the kit uses the newest ADMITTED original of any account (the arm check's own bounds, C4-11) and names its author. What remains, as decided: an account can forge an arm check of its OWN inside the bounds — it is used, under that account's name. What is not yet OBSERVED: the ACL design rests on Microsoft's documentation (P54) until the two-account probe on the Windows leg (C4-08a) and `SCHOOL-PC` with domain and Entra accounts; if that probe fails, the kit must not ship with a shared kit root — the coder stops and reports |")

# ---- §12.3
d.rep("""**One owner question is open: OQ-1.** It does not block Phase 4 (C4-11 folds the safe default); it
must be answered before the first school PC with two accounts uses a kit (`SCHOOL-PC`).""",
"""**Answered on 2026-11-29** (`SPEC-DECISIONS.md` R17, R18):

| Id | Answer (owner) | Folded into |
|---|---|---|
| R17 (answers OQ-1; refines R8) | Option (d): one calibration folder per Windows account inside the kit root (`…\\kit\\calib\\<sid>\\`, writable only by its creator through the folder's ACL); the kit uses the newest admitted arm check of any account and the System page names whose it is (from the file's NTFS owner). No elevation; nobody can alter another account's file. A forged file of one's own still carries the author's name | Appendix 4 B6 (the layout, the two ACLs, the trust rule, the selection), B4 (`/status.kit`, the reset), RC-6 (the kit line); C4-08a (`edubotics_proc/kit_calib.py`, the account's folder, the two-account probe), C4-11 (`admit_arm_check`), C4-12 (the host creates nothing there), C4-01 (the Windows leg's one administrator step), C7-01 (the installer applies the ACLs; uninstall); Appendix 2 T12; Appendix 3; §6, §7, K22; P54 |
| R18 (confirms my extension of M18) | Every latch the board sets during a cloud run (`setpoint_lost`, `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key`, `idle_torque_off`) ends it at once through the one `_end_inference` with the latch's German sentence; the student activates again | C4-09 (summary, acceptance 4b); §3.2 R-15; §6; §7; K20; M18, M27; Appendix 3 |

**No owner question is open.** For the record, OQ-1 as it was asked on 2026-11-29 (answer: (d), R17):""")
d.rep("""12. Spec B's final rule „every latch set in SETPOINT ends that mode" is answered by ending the cloud
    run for every such latch, not only `setpoint_lost` (§7 names it for the sign-off; K20).""",
"""12. Spec B's final rule „every latch set in SETPOINT ends that mode" is answered by ending the cloud
    run for every such latch, not only `setpoint_lost` — **confirmed by the owner on 2026-11-29
    (R18)**, which adds `idle_torque_off` to the list.""")
d.rep("""14. C5-05 addresses a dataset by a logical path and a physical directory, with the entry points
    named and the layout testable on Linux by a seam; the junction shape is left to spike S10.""",
"""14. C5-05 addresses a dataset by a logical path and a physical directory, with the entry points
    named and the layout testable on Linux by a seam; the junction shape is left to spike S10.
15. Inside owner R17 (the decision fixes the folder per account, „newest admitted of any account"
    and the author from the NTFS owner; these details are mine): the account's folder IS its
    `EDUBOTICS_CALIB_DIR`, so another account's arm check is used through a COPY in the own folder
    with a marker, and a marked copy is never a candidate; an older own original is moved aside, not
    deleted, when a newer one of another account wins; „newest" is the file system's last-write time
    and a time more than 300 s in the future is not admitted; a squatted folder name costs a suffix
    (`<sid>.2` … `.9`) and nine of them refuse the start; a folder whose owner resolves to no account
    name stays usable; `kit\\` itself gets a tighter ACL than revision 4 said (Users may create and
    modify files there but not rename or delete the folder); `kit.json` stays one shared file.""")

# ---- §11
d.rep("| P53 | the independent check:", """| P54 | Microsoft's documentation, fetched and read on 2026-11-29 (nothing ran on Windows): `learn.microsoft.com/windows/win32/secauthz/ace-inheritance-rules`, `…/win32/fileio/file-access-rights-constants`, `…/win32/secauthz/owner-of-a-new-object`, `…/win32/api/aclapi/nf-aclapi-setnamedsecurityinfow`, `…/windows-server/identity/ad-ds/manage/understand-security-identifiers` | „No inheritance flags set: No effect on child container or noncontainer objects"; „the system maps generic security identifiers (SIDs), such as CREATOR_OWNER, to the appropriate SID. If an inherited ACE is an inherit-only ACE, any generic rights or generic SIDs are left unchanged"; `FILE_ADD_SUBDIRECTORY` 4 „For a directory, the right to create a subdirectory", `FILE_ADD_FILE` 2, `FILE_DELETE_CHILD` 0x40; „The owner of a new object is the default owner security identifier (SID) from the primary or impersonation token of the creating process … The system does not allow you to set a token's default owner to a SID that is not valid, such as the SID of another user's account"; „An object's owner implicitly has WRITE_DAC access to the object"; for the owner parameter: „If the caller does not have the SeRestorePrivilege constant …, this SID must be contained in the caller's token, and must have the SE_GROUP_OWNER permission enabled"; S-1-3-0 Creator Owner ID „A SID to be replaced by the SID of the user who creates a new object. This SID is used in inheritable access control entries"; for files created by members of the administrative groups „the default owner is the Administrators group". By this spec's own label rule that makes the ACL design PLAUSIBLE, not CONFIRMED |
| P55 | `git status --porcelain` and `sed -n 1,30p PKG/workflow/autocal/store.py` on 2026-11-29, while folding R17 | three code files are modified in the working tree by another session, uncommitted: `workflow/autocal/mat_check.py`, `store.py`, `texts_de.py` — `store.py` gains a camera-only record (`camera_only.json`, „owner request 2026-11-29") that `Store.read` never answers. Not mine, not touched; C4-11 names it as a change in flight |
| P53 | the independent check:""")

# ---- §12.2
d.rep("Revision 4, from spec B's final general rule: every other latch set in SETPOINT ends the run the same way with its own sentence (M27) |",
      "Revision 4, from spec B's final general rule: every other latch set during a run ends it the same way with its own sentence (M27) — **confirmed by the owner on 2026-11-29, R18** |")

# ---- §12.4
d.rep("""plan folder. (The plan folder's documents are tracked although `docs/plans/` is in `.gitignore`;
`scratch/` is not tracked.)""",
"""plan folder. (The plan folder's documents are tracked although `docs/plans/` is in `.gitignore`;
`scratch/` is not tracked.) While I folded R17 and R18 (2026-11-29) three CODE files became modified
by another session — `workflow/autocal/mat_check.py`, `store.py`, `texts_de.py` (a camera-only record
for a skipped arm check, uncommitted; P55). I did not touch them; C4-11 names the change as in flight.""")

# ---- §14
d.rep("| done, with my finding N6: a shared, user-writable arm check is the tower guard's input → `admit_arm_check` (C4-11) and the open question **OQ-1** |",
      "| done, with my finding N6: a shared, user-writable arm check is the tower guard's input → `admit_arm_check` (C4-11) and the question OQ-1, **answered by the owner on 2026-11-29 (R17, §14.5)**: one calibration folder per Windows account |")
d.rep("| C4-11 `admit_arm_check`; Appendix 4 B6; K22; **OQ-1** |", "| C4-11 `admit_arm_check`; Appendix 4 B6; K22; OQ-1 → owner R17 (§14.5) |")
d.rep("- **Open:** OQ-1 (§12.3). Nothing else waits for the owner that was not already a gate; two extensions of mine are named for his sign-off or overruling (§12.3 items 11 and 12).",
      "- **Open:** nothing. OQ-1 is answered (R17) and the cloud-run end rule is confirmed (R18), both on 2026-11-29 (§14.5); one reading of mine stays named for the owner to overrule (§12.3 item 11: R13 read strictly).")
d.t = d.t.rstrip('\n') + '\n\n' + r'''### 14.5 The owner's answers of 2026-11-29 (R17, R18)

| Decision | What changed | Where |
|---|---|---|
| **R17** — OQ-1, option (d): one calibration folder per Windows account inside the kit root; the newest admitted arm check of any account; the author from the file's NTFS owner; no elevation | The folded default (one shared `calib\` folder, re-gated, with a provenance line) is REPLACED. `kit\calib\<sid>\` is the account's `EDUBOTICS_CALIB_DIR`; two ACLs with one source (`edubotics_proc/kit_calib.py`: `KIT_ROOT_SDDL`, `KIT_CALIB_SDDL`); a folder is used only when its owner is the SID in its name and its ACL lets nobody else write; `admit_arm_check` picks the newest admitted ORIGINAL among all trusted folders, copies another account's into the own folder with a marker (a copy is never a candidate), keeps the bound re-check, and names the original's owner; the station creates the account's folder at the first „Umgebung starten"; the per-machine installer applies the ACLs and the uninstaller removes every account's folder only after asking. The WebView profile and everything else per account are untouched | Appendix 4 B6, B4, RC-6; C4-08a (summary, files, acceptance 7 and 7b), C4-11 (rewritten glue and acceptance), C4-12 (one sentence), C4-01 (the Windows leg's one administrator step, `prepare_windows_leg.ps1`), C7-01 (the installer step, uninstall, acceptance 15); Appendix 2 T12; Appendix 3; §6, §7, K22, §12.3; P54, P55 |
| | **How sure:** the ACL design is PLAUSIBLE — it rests on Microsoft's documentation, quoted in P54, and nothing ran on Windows. It is proven by `test_kit_acl_two_accounts.py` on the Windows leg (two real local standard accounts against `apply_installer_acl`), again against the installed kit root (C7-01 acceptance 15), and on `SCHOOL-PC` with the school's account types (domain, Entra, roaming) | C4-08a, C7-01, `docs/NATIVE-SCHOOL-PC.md` |
| | **Details that are mine inside the decision** (listed for overruling in §12.3 item 15): the copy-with-marker mechanism, „newest" by last-write time with a 300 s future limit, the superseded own original moved aside, the squatted-name suffix, the tighter ACL on `kit\` itself, `kit.json` staying one shared file | §12.3 |
| **R18** — every latch the board sets during a cloud run ends it at once through the one `_end_inference` with the latch's German sentence | Marked owner-confirmed wherever it was flagged as awaiting sign-off; `idle_torque_off` joins the list (the owner's wording); no other change | C4-09 (summary, acceptance 4b), §3.2 R-15, §6, §7, K20, M18, §12.3 item 12, Appendix 3 |
'''
d.t = d.t.rstrip('\n') + '\n'
d.save()

a = Doc('SPEC-C-appendix-wp-phase4-5.md')
a.rep("the two SDDL constants `KIT_ROOT_SDDL` and `KIT_CALIB_SDDL` and `apply_installer_acl(kit_root)`\n  (called by the per-machine installer, C7-01; this package's tests call it on a temp root);",
      "the two SDDL constants `KIT_ROOT_SDDL` and `KIT_CALIB_SDDL` and `apply_installer_acl(kit_root)`\n  (also as `python -I -m edubotics_proc.kit_calib --apply-installer-acl <kit root>`, which the\n  per-machine installer runs elevated, C7-01; this package's tests call it on a temp root);")
a.save()
