"""Main file: the revision-4 section after the independent check and spec B's final seam terms; the status header."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')

d.rep("## 14. Revision 4 (2026-11-28): review fold", "## 14. Revision 4 (2026-11-28/29): review fold")
d.rep("""bundled into one of the 32 and is folded with it. **Count: 32 of 32 folded — 25 as written, 7 with a
deviation (F-7, F-8, F-14, F-15, F-24, F-27, F-30), none left out.** The deviations are also listed
for the owner in §12.3.""",
"""bundled into one of the 32 and is folded with it. **Count: 32 of 32 folded — 25 as written, 7 with a
deviation (F-7, F-8, F-14, F-15, F-24, F-27, F-30), none left out.** The deviations are also listed
for the owner in §12.3. After the fold ONE independent, read-only checker compared the seven files
with `REVIEW-C2.md` §5, R6–R15 and the seam terms; it found three fixes and two decisions only partly
folded (F-4, F-19, F-21; R6, R13) and a set of inconsistencies. Each finding was verified in the text
and is corrected; §14.4 lists them. Spec B then published its FINAL seam terms with seven changed
values or rules; §14.4 lists where each is applied.""")

# rows
d.rep("Appendix 2 T1–T4; Appendix 4 B1.2, B4; C7-01 (IT sheet line); P35, P36 |",
      "Appendix 2 T1–T4; Appendix 4 B1.2, B4; C7-03 (the IT sheet's Media Feature Pack line, acceptance 12); P35, P36 |")
d.rep("§4.2: C7-01 `dependsOn` += C4-12, C5-03, C5-04 (and C5-07, C5-08, C6-04, which it ships); C5-09 a named release condition;",
      "§4.2: C7-01 `dependsOn` += C4-12, C5-03, C5-04 (and C5-07, C5-08, C6-04, which it ships, and — since the independent check — C4-13, which creates the per-PC sheet C7-01 writes into); C5-09 a named release condition;")
d.rep("the rule „every package is an ancestor of C7-01 or on the stated exclusion list\" and its script (P46) | done.",
      "the rule „every package is an ancestor of C7-01 or on the stated exclusion list\" and its script (P46; a spec-time check: 30 ancestors, 13 excluded) | done.")
d.rep("| **deviation**: ONE workflow file and no copy, so C4-01b is merged into C4-01 and the review's `test_native_proof_copy.py` becomes `test_native_proof_workflow.py` (triggers, the one caller, pins). A copied file was the only reason two packages existed |",
      "| **deviation**: ONE workflow file and no copy, so C4-01b is merged into C4-01 and the review's `test_native_proof_copy.py` becomes `test_native_proof_workflow.py` (triggers, the one caller, the three jobs, their steps, pins). A copied file was the only reason two packages existed. Since the independent check the file is written ONCE with R13's two paths: later packages add tests under `native/tests`, never a job |")
d.rep("the second account (`port_busy`, `KIT_IN_USE_DE`); C5-04; Appendix 2 T17 | done |",
      "the second account (`port_busy`, `KIT_IN_USE_DE`); C5-04; Appendix 2 T17 | done. Since the independent check: the four stop budgets are named constants in one test (30 < 40 < 120 < 130 s, C4-08a), and ONE owner ends a stale station — the next host (C4-12); the station only writes its lock |")
d.rep("local NTFS only; the traps `os.kill(pid, 0)` and `os.rename`); P45 | done |",
      "local NTFS only; the traps `os.kill(pid, 0)` and `os.rename`); P45, P51 | done — and re-scoped after the independent check: the review's „one function\" met four entry points in the code that C5-05 was not allowed to edit. C5-05 now names a logical path and a physical directory, the entry points, the six sibling helpers, the files it may touch for exactly that, and proves the reach by running the generation layout on LINUX through a test seam |")
d.rep("a V1 refuses an unknown one with `OTHER_ROBOT_UNKNOWN_DE`); gate `OWNER-MERGE-CLOUD` | done |",
      "a V1 refuses an unknown one with `OTHER_ROBOT_UNKNOWN_DE`); RC-10 (the page reads the reserve's `null` on a V1 as unknown — revision 4's first text named a sentinel the API does not send); gate `OWNER-MERGE-CLOUD` | done |")
d.rep("— that would have to ride every fetch, the WebSocket and every image and video URL of the page and does not survive the reload Safari forces after a sleep. The residual and the trigger for the per-tab secret (iPads behind one NAT address) are in §5 |",
      "— that would have to ride every fetch, the WebSocket and every image and video URL of the page (a header cannot ride an image or a WebSocket request). The residual and the trigger for the per-tab secret (iPads behind one NAT address) are in §5; C7-03's acceptance 14 is the check from another VLAN |")

# §14.2 additions
d.rep("| N15 | `webview2_native.py` had no rule for a hook that cannot be attached; it now fails closed | C4-12 acceptance 5; K23 |",
      "| N15 | `webview2_native.py` had no rule for a hook that cannot be attached; it now fails closed | C4-12 acceptance 5; K23 |\n| N16 | The arm link waits 120 s for the first hello, counted from ITS start, and the node's imports can take tens of seconds: the tier must connect before it imports the node | C4-09 (`bootstrap`), Appendix 4 B1.3 |\n| N17 | `_init_collision_monitor` returns before its subscriptions for a profile without the OMX e-stop: the teleop-state subscription needs a stated home | C5-02; §10 item 41 |")

# §14.3
d.rep("- **Seam:** every term is spec B's revision 4 (`scratch/fold-seam.md`, FINAL); §12.2 M21–M33.\n- **Open:** OQ-1 (§12.3). Nothing else waits for the owner that was not already a gate.",
      "- **Seam:** every term is spec B's revision 4 (`scratch/fold-seam.md`, FINAL after spec B's own check); §12.2 M21–M33.\n- **Risk tags raised:** C4-08b and C4-11 are `high` (the login gate and Pi-mode decision; the arm check the tower guard is given).\n- **The index:** 44 packages; C7-01 has 30 ancestors, 13 packages are excluded by rule (C4-13 became a dependency).\n- **Open:** OQ-1 (§12.3). Nothing else waits for the owner that was not already a gate; two extensions of mine are named for his sign-off or overruling (§12.3 items 11 and 12).")

d.t = d.t.rstrip('\n') + '\n\n' + r'''### 14.4 The independent check, and spec B's final seam terms (2026-11-29)

**The check's findings**, each verified before it was acted on (P53):

| # | Finding | Verified | Correction |
|---|---|---|---|
| 1 | major, F-19: C5-05's „ONE function" meets four entry points in files it could not edit | yes (P51) | C5-05 re-scoped: logical path and physical directory, the entry points, the sibling helpers, the added `files.may`, the generation-mode run on Linux; K24; §10 item 40 |
| 2 | major: C4-11 tagged `medium` although `admit_arm_check` decides the tower guard's input | yes | C4-11 `high`, lenses + delivery; the index |
| 3 | major, seam: C4-09 demanded „the code's sentence" for `boot`, which spec B does not display | yes (seam §10) | `ARM_BOARD_RESTARTED_DE`, C's own; `test_boot_alone_shows_only_our_sentence`; §10 item 42 |
| 4 | major, R6: three places disagreed on a leaderless kit's leader row; `leader_absent` is a displayed code with a fault sentence | yes | ONE rule: as a link verdict the row has `message: ""` and no notice; as a refusal's answer the sentence is shown (Appendix 4 B4, RC-6, C4-09 acceptance 10) |
| 5 | minor, F-21: RC-10 waited for a sentinel `"unknown_legacy"` that C5-07 never sends | yes | RC-10 reads `null` on `v1_studio` |
| 6 | minor, R13: later packages added four jobs and a wider path filter to the pre-approved workflow | yes | the workflow is written once (three jobs, R13's two paths); the smokes, the code smoke and the reference re-check are tests; C4-04, C4-05b, C5-08, C6-04, C4-10, C4-12 no longer edit it; §4.1, §7, K25 |
| 7 | minor, F-4: C7-01 writes into a sheet C4-13 creates without depending on it; the ancestry „fence" is a scratch probe | yes | C7-01 `dependsOn` += C4-13; §6 calls the probe a spec-time check |
| 8 | minor: files a package must edit but may not (C4-10, C6-02, C7-01's IT sheet, the characterisation transcripts of C5-01 / C5-05 / C6-02, RC-6's package list, C5-04's budget test, C5-02's subscription) | yes, each | each `files.may` or attribution corrected; the subscription's home named (P52) |
| 9 | minor, F-13: „station stop 120 s" had no constant beside the 130 s one | yes | four named constants and one test, created by C4-08a |
| 10 | minor: K20, M18 and §7 still said the owner confirms the `setpoint_lost` end rule later; two sign-off gates for the leaderless activation | yes (`SPEC-DECISIONS.md` M18) | wording corrected; the sign-off split stated once |
| 11 | minor, F-13: three texts named three owners for ending a stale station | yes | the next host ends it (C4-12); the station writes the lock (C4-08a) |
| 12 | minor, seam: R-16 said only `clear_latch` clears `IDLE_TORQUE_OFF` | yes (seam §7) | R-16 rewritten |
| 13 | minor, F-30: the deviation's Safari reason does not hold; the VLAN check was only in the gate text | plausible (HTML storage rule; not observed on Safari) | reason withdrawn; C7-03 acceptance 14 |
| 14 | minor: C4-08b tagged `medium` although it changes the login gate and the Pi-mode decision | yes | `high`, lenses + delivery |
| 15 | nit: three CONFIRMED labels without a probe | yes | the VC++ observation relabelled PLAUSIBLE (round 1's); the two others re-observed (P52) |
| 16 | nits: the sidecar's `--native` in the tree; a bare test path; `OWNER-POLICY`'s meaning; three spec-B files in §12.4; `internal_secret` beside `secret=`; the 409 of `/scene-camera-profile`; three test names C4-09 did not name; K21 against C4-01 (d) | yes, each | each corrected where it stood |

**Spec B's seven changed terms** (`scratch/fold-seam.md`, top; no name or code number changed):

| # | Change | Applied in |
|---|---|---|
| 1 | The arm link waits `IPC_HELLO_WAIT_S` = 120 s for the first hello (was 2 s); a begun frame still has 2 s; exit code 4 | C4-09 (`bootstrap` connects before the node's imports; acceptance 1), Appendix 4 B1.3, §3.2 R-11, M21 |
| 2 | `firmware_update` needs torque mask 0 in every state; a held arm is refused `dfu_state` | C7-02 (summary, acceptance 5), Appendix 4 B4, §3.1, §3.2 R-17, M29 |
| 3 | `clear_latch` gains `runaway` and `servo_torque_lost` (ten keys) | C4-09 acceptance 9, §3.2 R-16, M27 |
| 4 | The idle torque-off also fires for a servo that last read torqued | §3.2 R-16, M28 (nothing visible to C changes) |
| 5 | Every latch set in TELEOP or SETPOINT ends that mode | C4-09 (a cloud run ends for each such latch; acceptance 4b), C5-02 (`on_teleop_state(LOST, <code>)` for each), §3.2 R-8 and R-15, §6, §7, M27, Appendix 3 |
| 6 | `read_state_ring()` holds only the last 10 s | §5, M33 |
| 7 | The first pilot firmware comes from spec B's release gate `PILOT-FW-1` (after B18 and `OWNER-FW-CI`) | C7-01's gate text, §3.1, M17 |
'''
d.t = d.t.rstrip('\n') + '\n'

# status header
d.rep("""§14 has one row per fix id, my own findings, the deviations and the one open owner question. Base of""",
"""§14 has one row per fix id, my own findings, the deviations, the one open owner question, and (§14.4)
what one independent check of the folded text found and what spec B's FINAL seam terms changed. Base of""")
d.save()
