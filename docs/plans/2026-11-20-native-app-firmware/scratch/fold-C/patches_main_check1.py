"""Main file after the independent check and spec B's final seam terms: §3, §4, §5, §6, §7."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')

# ---- §3.1
d.rep("| The update path `firmware_update` (B10) | as SPEC-B §8.3 | no update UI in the first release | C7-02 (`B-FIRMWARE-UPDATE`) |",
      "| The update path `firmware_update` (B10) | as SPEC-B §8.3; spec B's final rule: the board accepts an update only with torque mask 0 in every state (a held arm, an idle HOLD included, is refused `dfu_state`), so the station always calls `torque_off()` first | no update UI in the first release | C7-02 (`B-FIRMWARE-UPDATE`) |")
d.rep("(SPEC-B §8.1). It cannot exist before B18 AND the owner's answer to spec B's release gate `OWNER-FW-CI`",
      "(SPEC-B §8.1). In spec B's final plan this is its release gate **`PILOT-FW-1`**: it cannot exist before B18 AND the owner's answer to spec B's release gate `OWNER-FW-CI`; until then a kit is set up with spec B's reproducible `prod` build flashed by esptool")

# ---- §3.2
d.rep("""8. **R-8 Events** for every stop the board decides (collision, tracking stop, runaway torque-off,
   link loss, firmware restart, trajectory refused / done), each with a code and sentence. *Met in
   kind* (`on_event`, latches, `clear_latch`); the exact code list is spec B's appendix.""",
"""8. **R-8 Events** for every stop the board decides (collision, tracking stop, runaway torque-off,
   link loss, firmware restart, trajectory refused / done), each with a code and sentence. *Met in
   kind* (`on_event`, latches, `clear_latch`); the exact code list is spec B's appendix. Spec B's
   final rule: EVERY latch set in TELEOP or SETPOINT (`collision`, `tracking_stop`, `runaway`,
   `servo_torque_lost`, `bus_fault`, `stop_key`) ends that mode in the same cycle — HOLD, later
   setpoints refused `latched`, in teleop `on_teleop_state(LOST, <that code>)` — so C ends a cloud
   run and shows teleop as lost for each of them, not only for the three revision 3 knew (C4-09,
   C5-02).""")
d.rep("""    (owner R7). *Met* by spec B's revision 4: ONE pre-connected duplex pipe per arm-link process,""",
"""    (owner R7). *Met* by spec B's revision 4 — the arm link waits `IPC_HELLO_WAIT_S` = 120 s for
    the client's first hello (final value), so the robot tier connects before it imports the node
    (C4-09) —: ONE pre-connected duplex pipe per arm-link process,""")
d.rep("""    `setpoint_lost` latch ENDS the run through the node's one `_end_inference` with a German sentence
    (conductor's decision, confirmed by the owner 2026-11-25).""",
"""    `setpoint_lost` latch ENDS the run through the node's one `_end_inference` with a German sentence
    (conductor's decision, confirmed by the owner 2026-11-25). Revision 4: so does every other latch
    the board sets in SETPOINT (R-8), with that code's sentence.""")
d.rep("""16. **R-16 Stops the board decides without the engine are states the engine can read.** *Met* by spec
    B's revision 4, each a latch that only `clear_latch` clears and C clears only inside a student's
    activation: `RESTART_HOLD` (the board restarted and adopted a held arm), `STOP_KEY` (the HAT's
    BOOT key: stop and hold, owner R4; `clear_latch` is refused `stop_key_held` while it is pressed),
    `IDLE_TORQUE_OFF` (300 s without a heartbeat: torque off, owner R5 — the arm is limp when the app
    comes back, and the engine does not energise it by itself), `COLLISION` (C5-03).""",
"""16. **R-16 Stops the board decides without the engine are states the engine can read.** *Met* by spec
    B's revision 4, each a latch in STATE's `latch_mask` that C clears only inside a student's
    activation: `RESTART_HOLD` (the board restarted and adopted a held arm) and `STOP_KEY` (the HAT's
    BOOT key: stop and hold, owner R4; refused `stop_key_held` while it is pressed) are cleared ONLY
    by `clear_latch`; `IDLE_TORQUE_OFF` (300 s without a heartbeat while a servo is believed torqued
    or last read torqued: torque off, owner R5 — the arm is limp when the app comes back, and the
    engine does not energise it by itself), `RUNAWAY` and `SERVO_TORQUE_LOST` clear on the next
    successful `energise()` or by `clear_latch`; `COLLISION` is C5-03's. `clear_latch` has ten keys
    (final): `collision`, `link_lost`, `teleop_lost`, `setpoint_lost`, `tracking_stop`, `runaway`,
    `servo_torque_lost`, `restart_hold`, `stop_key`, `idle_torque_off`; `bus_fault` clears itself.""")
d.rep("""    on the heartbeat group. *Met* (`firmware_update` with `FW_UPDATE_TIMEOUT_S` = 120 s, a progress
    callback, an update-only session, the arm link's own confirm).""",
"""    on the heartbeat group. *Met* (`firmware_update` with `FW_UPDATE_TIMEOUT_S` = 120 s, a progress
    callback, an update-only session, the arm link's own confirm; precondition torque mask 0 in
    every state, else `dfu_state`).""")

# ---- §4.1
old = d.t[d.t.index("| T-WIN | the `native-windows` leg (and the named job) of"):]
old = old[:old.index("\n")]
new = ("| T-WIN | the `native-windows` leg of `.github/workflows/native-proof.yml`, which is on `main` from C4-01 (owner R13) and is written ONCE: "
       "three jobs (`changes`, `native-linux`, `native-windows`), no job added later — later packages add tests under `native/tests` and extend scripts. "
       "A T-WIN run is the run of the package's pull request (`ci.yml` calls the workflow; the Windows leg runs when the pull request touches `native/**` or `physical_ai_tools/physical_ai_server/**`, R13's two paths and nothing more; the Linux leg runs for every pull request), "
       "or — before a pull request exists — a push of the package head to `spike/c-<package>-<yyyymmdd>-<n>` (the workflow's own trigger; both legs), or a `workflow_dispatch`. "
       "Spike pushes are made by the build session (owner pre-approved; no merge, tag or deploy); the run's summary is copied to `native/ci/results/<package>/`. "
       "Budget: Linux leg about 30 runner-minutes on every pull request, Windows leg about 50 (billed 2×) where it runs — estimates until C4-01 has measured three runs; what later packages add to the two legs is listed in C4-01; timeouts 60 and 90 minutes |")
d.t = d.t.replace(old, new)
d.rep("`OWNER-CI-EDIT` now stands only on C7-01, C7-02, C7-04 and C7-06: the proof workflow of C4-01 and the Dependabot file are pre-approved (R13, R15).",
      "`OWNER-CI-EDIT` now stands only on C7-01, C7-02, C7-04 and C7-06: the proof workflow of C4-01 and the Dependabot file are pre-approved (R13, R15) — and it is needed again for ANY later edit of `native-proof.yml` (a new job, a wider path filter, a split into shards): no package makes one. `OWNER-POLICY`: the owner agrees, before C7-03 is built, to what the per-machine installer's optional task writes on a school PC — the `LanMode` policy value and the scoped firewall rule (R12 decided the rule's shape; the gate is his go for shipping an installer that can open a port).")

# ---- §4.2 index
d.rep("| C4-08b | React: station mode (RC-1 … RC-6) | C4-08a | — | medium | M |", "| C4-08b | React: station mode (RC-1 … RC-6) | C4-08a | — | high | M |")
d.rep("| C4-11 | The tower kit is whole: inventory gate; the kit's arm check admitted at start | C4-09, C4-10 | `RIG-V1-HAT` | medium | M, R |",
      "| C4-11 | The tower kit is whole: inventory gate; the kit's arm check admitted at start | C4-09, C4-10 | `RIG-V1-HAT` | high | M, R |")
d.rep("and the pilot's preconditions (R10), parity gate, the embedded pilot firmware | C4-12, C5-03, C5-04, C5-07, C5-08, C6-04 |",
      "and the pilot's preconditions (R10), parity gate, the embedded pilot firmware | C4-12, C4-13, C5-03, C5-04, C5-07, C5-08, C6-04 |")
d.rep("""orderly end (C5-04). The rule, checked by a script over this table and the two work-package appendices
(`scratch/fold-C/probes/p02_index_closure.py`; §11 P46): every package is an ancestor of C7-01, or is""",
"""orderly end (C5-04), and on the package that creates the per-PC sheet it writes into (C4-13). The
rule, checked at SPEC time by a script over this table and the two work-package appendices
(`scratch/fold-C/probes/p02_index_closure.py`; §11 P46 — a check of this document, not a test in the
repository: the build pipeline's own dependency order is what enforces it afterwards): every package
is an ancestor of C7-01, or is""")
d.rep("""**Not ancestors of C7-01, by rule:** C4-13, C5-10 and C6-05 (phase documentation; C5-10 is a
dependency of C7-06 instead, because it holds the trial protocol);""",
"""**Not ancestors of C7-01, by rule:** C5-10 and C6-05 (phase documentation; C5-10 is a
dependency of C7-06 instead, because it holds the trial protocol);""")

# ---- §5
d.rep("| Reading the board's last 10 s of state (`ArmLinkClient.read_state_ring()`, optional in spec B's revision 4) | the first support case where the arm stopped while the PC was away and the latch in STATE does not explain it; then `/status.arm` gains the ring, read-only |",
      "| Reading the board's last 10 s of state (`ArmLinkClient.read_state_ring()`, optional in spec B's revision 4; it holds ONLY the last 10 s, so it can explain a stop during a short absence such as a robot-tier restart, never the 5-minute torque-off, which is known from its latch) | the first support case where the arm stopped across a robot-tier restart and the latch in STATE does not explain it; then `/status.arm` gains the ring, read-only |\n| A new job, a wider path filter or shards in the proof workflow | a leg comes within 15 minutes of its timeout, or the owner wants the Windows leg for interface-only or script-only changes; either is an `OWNER-CI-EDIT` |\n| A junction per dataset instead of generation directories behind a pointer file (C5-05's third shape: no entry-point change) | spike S10 shows a junction can be re-pointed while files of its old target are open AND the pointer design proves too wide in C5-05's generation-mode run |")

# ---- §6
d.rep("| Every package the first installer needs is an ancestor of C7-01 | `scratch/fold-C/probes/p02_index_closure.py` over this spec (§4.2) |",
      "| Every package the first installer needs is an ancestor of C7-01 | a spec-time check, not a repository test: `scratch/fold-C/probes/p02_index_closure.py` over this spec (§4.2, P46) |\n| The proof workflow has exactly three jobs, R13's path condition and no later edit | `RAS/tests/test_native_proof_workflow.py` (C4-01): job list, step names, path condition, timeouts |\n| On Windows a dataset's directory is resolved at the named entry points only, and its sibling files keep the logical name | C5-05: the generation-mode run on LINUX (`SRV/test/test_dataset_generations.py`, both smokes with `--generations`) and the AST fence |\n| The stop budgets are four named constants in order (30 < 40 < 120 < 130 s) | `native/tests/test_stop_budget.py` (C4-08a; extended by C5-04, run on Windows by C5-08) |")
d.rep("| A `setpoint_lost` latch or a lost arm link ENDS a cloud run, once, in German, on the default group; nothing clears a latch but a student's new activation | `test_arm_bridge_rail.py::test_a_setpoint_lost_latch_ends_the_cloud_run_once_in_german` |",
      "| A `setpoint_lost` latch, a lost arm link, or ANY other latch the board sets in SETPOINT ENDS a cloud run, once, in German, on the default group; nothing clears a latch but a student's new activation | `test_arm_bridge_rail.py::test_a_setpoint_lost_latch_ends_the_cloud_run_once_in_german`, `::test_any_latch_in_setpoint_ends_the_cloud_run_once` |\n| The board's restart (`boot`, not displayed by spec B) reaches the student only as C's own sentence; a kit without a leader shows no fault row | `test_arm_bridge_events.py::test_boot_alone_shows_only_our_sentence`, C4-09 acceptance 10 and 15 |")

# ---- §7
d.rep("with the timeouts and the expected cost C4-01 names. Later packages add jobs to that same file (C4-04, C4-05b, C5-08, C6-04) within the same approval; nothing else in `ci.yml` or any other workflow is covered |",
      "with the timeouts and the expected cost C4-01 names. **The file is written once**: later packages add tests under `native/tests` and extend the staging script, never a job (the independent check of revision 4 found the earlier „later packages add jobs\" wider than R13). What the two legs will contain by the end of Phase 6, with its estimated minutes, is listed in C4-01 so the owner sees the whole cost now. Any later edit of that file, and anything else in `ci.yml` or another workflow, is NOT covered (`OWNER-CI-EDIT`) |")
d.rep("recording and „Leader an\" are refused with a German sentence; `hardware_ready` needs no leader. Signed with the rig run of `OWNER-SIGNOFF-TELEOP-GATES` |",
      "recording and „Leader an\" are refused with a German sentence; `hardware_ready` needs no leader. Signed in two parts: the home-only activation with C4-09's rig run (`OWNER-SIGNOFF-BOOT` — every V1 today is such a kit), the refusals of recording and „Leader an\" with C5-02's (`OWNER-SIGNOFF-TELEOP-GATES`) |")
d.rep("**One NEW end rule:** a `setpoint_lost` latch or a lost arm link ends the run through `_end_inference` — decided by the conductor on spec B's open point. It is the conservative direction (it only ever ends a run), but an end rule is on CLAUDE.md's ask-first list, so the owner confirms it with C4-09's sign-off (`OWNER-SIGNOFF-BOOT`) |",
      "**One NEW end rule, in two steps:** (1) a `setpoint_lost` latch or a lost arm link ends the run through `_end_inference` — decided by the conductor on spec B's open point and **confirmed by the owner on 2026-11-25** (`SPEC-DECISIONS.md` M18); (2) revision 4, from spec B's final rule that EVERY latch set in SETPOINT ends that mode on the board: the same end for `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault` and `stop_key`, each with its own sentence. Step 2 is mine, not yet the owner's: it is the conservative direction (it only ever ends a run whose setpoints the board already refuses), but an end rule is on CLAUDE.md's ask-first list, so it is named here and confirmed with C4-09's sign-off (`OWNER-SIGNOFF-BOOT`) |")
d.rep("C7-06), `OWNER-MERGE-CLOUD` (C4-00, C5-07, C7-02), the `OWNER-SIGNOFF-*` set (C4-09's includes the\ncloud-run end rule and the leaderless activation),",
      "C7-06), `OWNER-MERGE-CLOUD` (C4-00, C5-07, C7-02), the `OWNER-SIGNOFF-*` set (C4-09's includes the\ncloud-run end rules and the home-only activation of a kit without a leader), `OWNER-POLICY` (C7-03),")
d.save()
