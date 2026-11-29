"""Owner decisions R17 and R18 in Appendix 6 (C7-01), Appendix 2 (T12) and Appendix 3."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc

b = Doc('SPEC-C-appendix-wp-phase6-7.md')
b.rep("""otherwise); C7-03's acceptance 14 is the check from another VLAN.""",
"""otherwise); C7-03's acceptance 14 is the check from another VLAN. **Owner R17 (2026-11-29):** the
per-machine installer applies two ACLs to the kit root, so that each Windows account has its own
calibration folder under `kit\\calib\\` and cannot write into another's (C7-01).""")
b.rep("""(F-31) —, creates the kit root `%ProgramData%\\EduBoticsStation\\kit` with its ACL (Appendix 4 B6,
  owner R8), grants the sandbox's package SID""",
"""(F-31) —, creates `%ProgramData%\\EduBoticsStation\\`, `kit\\` and `kit\\calib\\` and applies the two
  ACLs of Appendix 4 B6 by running, elevated, the staged interpreter with
  `-I -m edubotics_proc.kit_calib --apply-installer-acl "<kit root>"` (owner R8 and **R17**: the
  constants `KIT_ROOT_SDDL` and `KIT_CALIB_SDDL` are C4-08a's and are never restated in the installer
  script; Inno Setup's own `Permissions:` cannot say „create a sub-folder here, and only its creator
  may write in it"; the step runs on every install and upgrade, is idempotent, leaves every existing
  `calib\\<sid>\\` folder and its owner as they are, and a failure ABORTS the install with a German
  message — a kit root with a wrong ACL is never left behind), grants the sandbox's package SID""")
b.rep("""  removes the firewall rule and the policy key and asks separately (default no) before it deletes the
  kit root `%ProgramData%\\EduBoticsStation`.""",
"""  removes the firewall rule and the policy key and asks separately (default no) before it deletes the
  kit root `%ProgramData%\\EduBoticsStation` — with it EVERY account's calibration folder
  (`kit\\calib\\<sid>\\`, owner R17), which only the elevated uninstaller can remove; the question says
  so („Die Kalibrierung aller Benutzerkonten dieses PCs wird gelöscht.").""")
# acceptance: add an item after (14)
i = b.t.index("(14) On a clean")
j = b.t.index("- **Failing test", i)
seg = b.t[i:j].rstrip('\n')
b.t = b.t[:i] + seg + """ (15) **The kit root's ACL (owner R17):** after the
  per-machine install `kit\\` and `kit\\calib\\` carry exactly `KIT_ROOT_SDDL` and `KIT_CALIB_SDDL`
  (read back as SDDL and compared with the constants of `edubotics_proc/kit_calib.py`), both owned by
  Administrators; the two-account probe of C4-08a passes against the INSTALLED kit root (the build
  job runs it with two local standard users); an upgrade install keeps an existing `calib\\<sid>\\`
  with its owner and its arm check; `test_packaging_shape.py` finds no SDDL string and no `icacls`
  call in the installer script (the ACL has one source); with the ACL step made to fail the
  installer exits non-zero and leaves no kit root.
""" + b.t[j:]
b.save()

t = Doc('SPEC-C-appendix-tower-kit.md')
t.rep("""once per PC in the per-machine install, not once per Windows account); and at C7-06""",
"""once per PC in the per-machine install, not once per Windows account — and since owner R17
(2026-11-29) each account that runs one keeps it in its own folder `kit\\calib\\<sid>\\`, the kit using
the newest admitted one of any account); and at C7-06""")
t.rep("""`EDUBOTICS_CALIB_DIR` is set by the station to `<kit root>\\calib` (Appendix 4 B6: one arm check per PC in the per-machine install, owner R8; `store._atomic_write_json` already guards its directory fsync with `except OSError`, CONFIRMED). Before the node starts, `edubotics_robot/kit_state.py::admit_arm_check()` re-applies the arm check's own parameter bounds to the stored file and moves a failing one aside (Appendix 4 B6; `store.read` itself checks no parameter, CONFIRMED P41) | C4-05, C4-08a (the kit root), C4-11 |""",
"""`EDUBOTICS_CALIB_DIR` is set by the station to THIS account's calibration folder `<kit root>\\calib\\<sid>` (Appendix 4 B6, owner R8 and R17: one folder per Windows account, writable only by its creator; `store._atomic_write_json` already guards its directory fsync with `except OSError`, CONFIRMED). Before the node starts, `edubotics_robot/kit_state.py::admit_arm_check()` picks the newest ADMITTED arm check among the trusted folders of ALL accounts — admitted = the arm check's own parameter bounds hold (`store.read` itself checks no parameter, CONFIRMED P41) —, copies another account's into the own folder with a marker (a copy is never a candidate), and moves a failing own one aside; the System page names the original's author | C4-05, C4-08a (the kit root, the account's folder, the ACL check), C4-11 (the selection) |""")
t.save()

c = Doc('SPEC-C-appendix-invariants.md')
c.rep("""ask-first additions in C5.
""",
"""ask-first additions in C5. **Owner decisions of 2026-11-29:** R17 (one calibration folder per Windows
account in the kit root; the newest admitted arm check of any account) and R18 (every board latch ends
a cloud run, owner-confirmed).
""")
c.rep("replaced by the kit state (`kit.json` and `calib\\`: camera roles, scene-camera profile, wrist-camera flag, `station_id`, the arm check — ONE per PC under `%ProgramData%\\EduBoticsStation\\kit\\` in the per-machine install, owner R8),",
      "replaced by the kit state under `%ProgramData%\\EduBoticsStation\\kit\\` in the per-machine install (owner R8: `kit.json` with camera roles, scene-camera profile, wrist-camera flag and `station_id`, one per PC; and — owner R17 — the arm check in ONE calibration folder per Windows account, `calib\\<sid>\\`, writable only by its creator, the kit using the newest admitted arm check of any account),")
c.rep("The stored arm check is re-gated before the node sees it (`admit_arm_check`; open question OQ-1) | C4-08a, C4-11, C7-01, C7-06 |",
      "Every candidate arm check is re-gated before the node sees it and its author is named (`admit_arm_check`; OQ-1 answered by R17) | C4-08a, C4-11, C7-01, C7-06 |")
c.rep("""   state per PC it is the tower guard's input from a shared, writable file. Fenced from C4-11 by
   `test_kit_admit.py`; what stays open is OQ-1.""",
"""   state per PC it would be the tower guard's input from a shared, writable file. Since owner R17
   each account's arm check lies in a folder only that account can write, and the kit uses the newest
   ADMITTED one of any account. Fenced from C4-08a by `test_kit_calib_folders.py` and the two-account
   probe on the Windows leg, from C4-11 by `test_kit_admit.py`. What remains, as decided: a forged
   file of one's own, inside the bounds, under one's own name.""")
c.rep("| §2 Cloud-Inferenz drives the arm on the same rail and adds nothing (one end rule joins, owner-confirmed 2026-11-25 for `setpoint_lost` and generalised in revision 4 to every latch the board sets in SETPOINT; main file §7) | K |",
      "| §2 Cloud-Inferenz drives the arm on the same rail and adds nothing (one end rule joins, owner-confirmed: 2026-11-25 for `setpoint_lost`, and 2026-11-29, R18, for EVERY latch the board sets during a run — `setpoint_lost`, `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key`, `idle_torque_off`; main file §7) | K |")
c.rep("a Cloud-Inferenz run is ENDED once with that code's sentence (the same one-shot as for `setpoint_lost`) |",
      "a Cloud-Inferenz run is ENDED once with that code's sentence (the same one-shot as for `setpoint_lost`; owner R18) |")
c.rep("writing or replacing a kit's stored arm check by anything but the arm check itself,",
      "writing or replacing a kit's stored arm check by anything but the arm check itself, changing the kit root's two ACLs or the folder-trust rule (owner R17),")
c.rep("| Configuration, registries, version coupling | replace by „Kit state per PC, user state per account, policy, update channel, N / N−1\" |",
      "| Configuration, registries, version coupling | replace by „Kit state per PC with one calibration folder per account, user state per account, policy, update channel, N / N−1\" |")
c.save()
