"""Owner decision R17 (OQ-1 option d) in Appendix 4: B6, B4, RC-6."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-appendix-system-api.md')

# ---- header note
d.rep("""carries no sentence (B4, RC-6); `firmware/update` only with torque mask 0; the 409 of
`/scene-camera-profile`; RC-10 reads `null`.""",
"""carries no sentence (B4, RC-6); `firmware/update` only with torque mask 0; the 409 of
`/scene-camera-profile`; RC-10 reads `null`. **Owner R17 (2026-11-29, answers OQ-1):** one
calibration folder per Windows account inside the kit root; the kit uses the newest admitted arm
check of any account; the System page names its author (B6, B4, RC-6).""")

# ---- B6 table row
d.rep("""| **Kit root** — `kit.json` (schema 1: `station_id`, `camera_roles`, `scene_camera_profile`, `wrist_camera`), `calib\\` (`EDUBOTICS_CALIB_DIR`: the arm check, `mat_check_last.json`, a pending handheld lens), `owner.lock` | `%ProgramData%\\EduBoticsStation\\kit\\` | `%LOCALAPPDATA%\\EduBoticsStation\\kit\\` |""",
"""| **Kit root** — `kit.json` (schema 1: `station_id`, `camera_roles`, `scene_camera_profile`, `wrist_camera`), `owner.lock`, and `calib\\<sid>\\` — ONE calibration folder per Windows account (owner R17), which is that account's `EDUBOTICS_CALIB_DIR`: the unchanged store's `calibration\\arm_check.json`, `mat_check_last.json`, a pending handheld lens | `%ProgramData%\\EduBoticsStation\\kit\\` | `%LOCALAPPDATA%\\EduBoticsStation\\kit\\` |""")

# ---- B6 bullets: replace from "- The channel is read" up to and including the OQ-1 sentence
i = d.t.index("- The channel is read from where the running app is installed")
j = d.t.index("What remains inside those bounds is an open owner question (main file §12.3, OQ-1).")
j = d.t.index("\n", j) + 1
new = r"""- The channel is read from where the running app is installed (under `%ProgramFiles%` → machine), never
  from a setting. The machine kit root — `%ProgramData%\EduBoticsStation\`, `kit\` and `kit\calib\` —
  is CREATED BY THE PER-MACHINE INSTALLER with the two ACLs below; the station never creates it and
  refuses, in German, a kit root that is a reparse point or whose owner is neither Administrators nor
  SYSTEM — any standard user can create a folder under `%ProgramData%` (spec A's D-A3), so an unowned
  one is never trusted. In the per-user install the station creates the same tree under
  `%LOCALAPPDATA%\EduBoticsStation\kit\` (the profile's own ACL keeps other accounts out; there is one
  `<sid>` folder).
- **One station holds the kit at a time**: `owner.lock` is opened without sharing and names the
  account; a second account's station runs without the kit (B1.4, `KIT_IN_USE_DE`).
- **`kit.json` stays ONE shared file (owner R8).** Every account may set the camera roles, the
  scene-camera profile and the wrist-camera flag at the PC — the same routes any signed-in user of that
  PC has anyway —, so a hand-edited `kit.json` reaches nothing the page does not.
- **The arm check is one file per ACCOUNT, and nobody can alter another account's (owner R17,
  2026-11-29; it answers OQ-1 and refines R8).** The arm model and the tower guard read the stored arm
  check, so it must not be a file every account of the PC can rewrite.
  - **Layout.** `kit\calib\<sid>\` is the calibration folder of the Windows account with that SID
    (string form, e.g. `S-1-5-21-…-1001`; an Entra account's `S-1-12-1-…` alike). It IS that account's
    `EDUBOTICS_CALIB_DIR`: the unchanged store reads and writes `calibration\arm_check.json` and its
    other files there. Nothing of the server package changes.
  - **The two ACLs** (constants of `native/engine/edubotics_proc/kit_calib.py`, applied by the
    per-machine installer, C7-01; both DACLs protected, owner Administrators):
    `KIT_ROOT_SDDL` on `kit\` = `O:BAG:BAD:PAI(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;;0x1200ab;;;BU)(A;OIIO;0x1301bf;;;BU)`
    — Users may read, create FILES in `kit\` and modify the files there (`kit.json`, `owner.lock`), and
    can neither delete nor rename `kit\` nor create a folder in it;
    `KIT_CALIB_SDDL` on `kit\calib\` = `O:BAG:BAD:PAI(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;0x1200a9;;;BU)(A;;0x4;;;BU)(A;OICIIO;0x1301bf;;;CO)`
    — Users may READ everything below (every account must be able to read every arm check), may create
    a SUB-FOLDER in `calib\` itself (`FILE_ADD_SUBDIRECTORY`, value 4, on this folder only) and nothing
    else there; CREATOR OWNER gets Modify on what it creates. So an account can create its own folder
    and write in it, and cannot create, change, rename or delete anything in another account's.
  - **What this rests on** — Microsoft's documentation, read by me on 2026-11-29 (main file §11 P54);
    nothing of it ran on Windows, so it is PLAUSIBLE until the two-account probe on the Windows leg
    (C4-08a) and `SCHOOL-PC` (domain and Entra accounts): an ACE with no inheritance flags has „no
    effect on child container or noncontainer objects" (so the create-a-sub-folder right does not reach
    into a sub-folder); the system maps CREATOR_OWNER „to the appropriate SID" in an inherited
    effective ACE and keeps the generic ACE inherit-only for the next generation; „the owner of a new
    object is the default owner SID from the … token of the creating process", and that default owner
    cannot be set to „the SID of another user's account"; without `SeRestorePrivilege` an owner SID
    „must be contained in the caller's token"; „an object's owner implicitly has WRITE_DAC".
    The last one cuts both ways: an account can always LOOSEN its own folder's ACL, which is why the
    ACL is checked on every use and never assumed.
  - **Who creates `calib\<sid>\`, and when:** the station of that account, at the account's first
    „Umgebung starten" that holds the kit (`kit_calib.ensure_own_folder`), with the folder's owner set
    explicitly to the token's USER SID — so a start with administrator rights also leaves a folder
    owned by the user, not by Administrators. The host creates nothing in the kit root.
  - **A folder is used only when it is trusted** (`kit_calib.folder_verdict`): its name is a SID
    string (optionally `<sid>.2` … `<sid>.9`, below); it is no reparse point; its owner, as the file
    system records it, can be read and IS the SID in its name; and its DACL — and the DACL of the file
    read from it — grants no right to create, write, delete or change permissions to anyone but that
    owner, Administrators and SYSTEM. Anything else is `untrusted`: nothing in it is read, one German
    `[WARNUNG]` line per start names the folder's verdict, and `/status.kit.untrusted_folders` counts
    it. A folder whose owner SID resolves to no account NAME (a deleted account, an unreachable domain)
    stays trusted — the SID is what is compared — and is shown as „unbekanntes Konto (…-<RID>)". A
    folder named with THIS account's SID but owned by someone else (a squatted name) is untrusted like
    any other; the station then creates and uses `<sid>.2` (… `.9`); when all nine are taken it
    refuses „Umgebung starten" with `KIT_CALIB_FOLDER_BLOCKED_DE` („Der Kalibrier-Ordner dieses Kontos
    ist auf diesem PC blockiert. Bitte die IT ansprechen."). Its OWN folder with a loosened ACL is
    repaired by the station (the owner may) and re-judged.
  - **Which arm check the kit uses:** before the node starts, `edubotics_robot/kit_state.py::admit_arm_check()`
    looks at the `calibration\arm_check.json` of every trusted folder. A file is an ORIGINAL unless it
    is a copy this mechanism made (below). An original is ADMITTED when the arm check's own parameter
    bounds hold — the constants are imported from `workflow/autocal/arm_check.py` (`OFFSET_MAX_RAD`,
    `TILT_MAX_RAD`, `MOUNT_MAX_M`, `MOUNT_MAX_RAD`, `DROOP_ENVELOPE_MAX_RAD`, finite numbers
    everywhere), never copied; `store.read` itself checks only schema, fixture id, contract hash,
    profile and image size (CONFIRMED, P41) — and its last-write time is not more than
    `KIT_FUTURE_SLACK_S` (300 s) in the future. **The newest admitted original of ANY account wins**
    (the file system's last-write time; a tie goes to the smaller SID string). When that is another
    account's, it is copied into the own folder as the working file and marked by
    `calibration\arm_check.adopted.json` (`{v, from_sid, fingerprint}`; the fingerprint is the sha256
    of the document without its one volatile key, `target_removed`); an older own original is moved
    aside first (`arm_check.superseded-<utc>.json`, never deleted). A file whose fingerprint equals its
    folder's marker is a COPY and is never a candidate, for anyone — so adopting cannot launder an
    author, and a marker a forger writes into their own folder only takes their own file out of the
    race. With no admitted original the own folder's copy is removed and an own original that fails
    the bounds is moved aside (`arm_check.rejected-<utc>.json`), each with one German `[WARNUNG]` line;
    the node then answers `needs_arm_check/none`.
  - **Whose it is:** the account that owns the ORIGINAL as the file system records it — for an
    adopted copy the source folder's owner, never the copier. The System page's kit line names it
    (RC-6).
  - **What remains, as decided:** an account can still write a forged arm check of its OWN, inside
    the bounds, with a new date; the kit then uses it — under that account's name. Nobody can alter or
    remove another account's file, and nobody can make a file look like another account's.
"""
d.t = d.t[:i] + new + d.t[j:]

# ---- B4 /status.kit and factory reset
d.rep("""`kit: {scope: "machine" \\| "user", holder: <account or null>, arm_check: {present, created_utc, account} \\| null}` (B6; `account` is the file's owner as the file system records it — who created the file —, `null` where it cannot be resolved; C4-11)""",
"""`kit: {scope: "machine" \\| "user", holder: <account or null>, arm_check: {present, created_utc, account, own} \\| null, untrusted_folders: int}` (B6, owner R17: `account` is the owner of the ORIGINAL arm check as the file system records it — for an arm check adopted from another account that account, `null` when the SID resolves to no name, with `sid_tail` then; `own` says whether it is this account's; C4-11)""")
d.rep("Deletes THIS account's `datasets`, `hf`, `run`, `settings.json` and the kit state this station uses (arm check, camera roles, profile, wrist flag, `station_id`), revokes every lan session and rotates the pairing secret; other accounts' data is out of reach and untouched;",
      "Deletes THIS account's `datasets`, `hf`, `run`, `settings.json` and its own calibration folder `kit\\calib\\<sid>\\`, resets `kit.json` (camera roles, profile, wrist flag, `station_id`), revokes every lan session and rotates the pairing secret; other accounts' data and calibration folders are out of reach and untouched, so the answer says whether an arm check of another account is still in force (`kit_arm_check_remains`);")

# ---- RC-6 kit line
d.rep("the kit line „Arm-Check vom {Datum} (Konto {name})\" from `agentStatus.kit`;",
      "the kit line from `agentStatus.kit` (owner R17): „Arm-Check vom {Datum} (dein Konto)\" / „Arm-Check vom {Datum}, erstellt von {Konto}\" / „Arm-Check vom {Datum}, erstellt von einem unbekannten Konto\", and while `untrusted_folders` > 0 the line „{n} Kalibrier-Ordner auf diesem PC werden nicht verwendet. Bitte die IT ansprechen.\";")
d.save()
