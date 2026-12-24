---
paths:
  - "native/engine/edubotics_robot/kit_state.py"
  - "native/engine/edubotics_station/calibration.py"
  - "native/engine/edubotics_proc/kit_calib.py"
  - "native/tests/test_kit_admit.py"
  - "native/tests/test_kit_admit_windows.py"
  - "native/tests/test_station_calibration.py"
  - "native/tests/test_kit_calib_folders.py"
  - "native/tests/tools/calibrations.py"
  - "native/tests/tools/kit_acl_probe.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/autocal/store.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/autocal/arm_check.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/autocal/camera_only.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/engine/edubotics_robot/bootstrap.py"
  - "native/engine/edubotics_station/texts_de.py"
---

# native-kit-calibration

_Spec C, C4-11: which stored calibration a start of the native app takes, on a PC whose accounts share one arm; how the newest is known without a clock; what is let in; what the page is told. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

- **`bootstrap.boot` makes one call, `kit_state.admit_arm_check`, before the node file's import**, and afterwards ONE record lies in this account's `calibration` folder, or none: the newest one any account of the PC measured, an `arm_check.json` or a skip's `camera_only.json` (owner R17, OQ-C4). The unchanged `autocal/store.py` reads it. The other kind never stays beside it: `Store.read` would answer an old arm check before a newer skip.
- **No clock and no file's time says which one is the newest.** A school PC's clock is wrong, a copy keeps or sets times as it likes, and `Store.set_target_removed` writes a record anew. What counts is what an account had SEEN (`kit_calib.Record.is_newer_than`): one account has the robot at a time, each writes the fingerprints of all records that lie there into its own `seen.json` at every start, and what it measures afterwards is newer than all of them. New ones of its own go into the list before new ones of others (`Account._seen`). Nobody can have seen a record that is not measured yet, so a forged list claims nothing about what comes; a counter or a last holder in a file every account may write would.
- **Only what two records say of EACH OTHER counts** (`kit_calib.originals`), never the way over a third account: one account's list could then order two others' records. Two that claim each other prove nothing. Where nothing is known, the document's `created_utc` decides, then the camera-only record, then the smaller folder name.
- **A copy is told by `seen.json`'s `holds`** (whose record the last start took), never by its content alone, and it is never a candidate: with its original gone it is deleted. Its `target_removed` is this account's own click and stays.
- **What is judged is what is used.** A file is read once, through one handle whose owner and list are judged on that handle, while its two folders are held open against an exchange (`Windows.held`: without FILE_SHARE_DELETE, which counts only for a handle that may list). Those bytes go into `incoming/`, the REAL `Store` answers over them there, and they are renamed into place. No second parser.
- **The gates are `arm_check.gate_readings`, computed from the record alone** (`kit_state._readings`), and `kit_state.SHAPES` is every key today's product writes with its kind of value. No bound is written down (`test_no_gate_of_the_calibration_is_written_down_here`). A lens is judged by the gate it had passed: the strict band for `handheld`, the arm check's own for `arm_check` and `camera_only`. **A new key, a new gate or a new lens source of `autocal` reaches this file**: `test_another_kind_of_value_is_refused_wherever_it_stands`, `test_every_real_arm_check_is_admitted` and `test_a_lens_is_judged_by_the_gate_it_had_passed` fail until it does. A gate that gets narrower takes the calibrations it no longer lets in out of force.
- **A record of another contract never beats a valid one; without a valid one it is put in place**, because the node then says `needs_arm_check/contract_changed` and not that the robot was never measured.
- **The order of the steps is what a power switch needs** (`Account._take`): an old copy goes, then `seen.json`, then this account's own records aside, then the new one into place. A copy without its mark is never placed, a measurement is never overwritten, and what is set aside is named by its content (`arm_check.superseded-<16 hex>.json`, `…rejected-…`), so nothing piles up and nothing is lost. A start that changes nothing writes nothing.
- **„Not readable“ is not „not there“.** A held file is asked for again (`PATIENCE_S`, all together; one's own `OWN_S`), an open that never answers is left behind (`kit_calib.within`), our copy stands in for its original (`Account._stand_in`), and the page is told whose could not be read.
- **Nothing here refuses a program, stops a start or moves the arm.** What cannot be written is said, and what the folder then holds is what the station is told: `Account.word` reads it as the node will.
- **The tier says it in an event of its own, `arm_check`**, before `ready`, and again when this account measured. The station has the names and the German sentences (`texts_de.CALIBRATION_DE`, one for each `code`) and shows them as `/status.kit.arm_check`. Before a tier ran it looks itself, by the same `kit_calib.select` and the contract's hash alone, since it loads no numpy, and only while it holds the robot: a reader can keep a writer from replacing a file.
- **A file an elevated app wrote belongs to Administrators** and counts as its account's (`kit_calib._inside_verdict`); the folder's owner, which its creation set, says whose it is.
- `test_whatever_happens_the_last_measurement_holds` lets four accounts live a year at random, with clocks that jump, crashes between any two steps, copies and resets, beside an oracle that knows the true order. A change of the order goes through it first.
