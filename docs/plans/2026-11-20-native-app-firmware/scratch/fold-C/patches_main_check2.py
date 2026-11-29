"""Main file after the independent check and spec B's final seam terms: §10, §11, §12."""
import sys, re; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')

def replace_row(prefix, new_row):
    i = d.t.index('\n' + prefix) + 1
    j = d.t.index('\n', i)
    d.t = d.t[:i] + new_row + d.t[j:]

# ---- §10
d.rep("""39. **C7-01's `dependsOn` closure lacked the host**: computed from revision 3's index, C4-12, C4-08b,
    C5-03 and C5-04 were no ancestors of C7-01, and C4-09's acceptance read a fixture of C4-0R without
    depending on it (P46).
""",
"""39. **C7-01's `dependsOn` closure lacked the host**: computed from revision 3's index, C4-12, C4-08b,
    C5-03 and C5-04 were no ancestors of C7-01, and C4-09's acceptance read a fixture of C4-0R without
    depending on it (P46).
40. **A dataset name becomes a directory at four places, not one** (found by the independent check of
    revision 4 and re-found by me, P51): `daten/library.py`, `daten/node_service.py`,
    `data_processing/data_manager.py` (the recorder's `_save_path` and the old download's `save_dir`)
    and `communication/communicator.py`, while every sibling file is derived by six helpers of
    `dataset_sync.py`. Revision 4's first text of C5-05 said "ONE function" and allowed none of those
    files to be edited.
41. **`CollisionMonitorMixin._init_collision_monitor` returns before it creates any subscription when
    the profile says `collision_enabled=False`** (line 307; the three subscriptions follow at 361–386).
    C5-02's added subscription must therefore sit before that return (P52).
42. **Spec B does not display the event `boot`**, so "the code's sentence" does not exist for it; and
    `leader_absent` IS a displayed code with a fault-like sentence, which a kit without a leader must
    not show as a standing row (both from spec B's final terms, `scratch/fold-seam.md` §10; found by
    the independent check).
""")

# ---- §11
replace_row("| P46 |", "| P46 | `probes/p02_index_closure.py` over §4.2 and the two work-package appendices, before the fold, after it and after the independent check → `logs/p02_index_closure_{before_fold,after_fold,after_check}.log` | before: 44 packages, C7-01 had 23 ancestors, and C4-08b, C4-0R, C4-12, C5-03, C5-04 were not among them — „F-4 RULE VIOLATED\". After the fold: 29 ancestors, 14 on the exclusion list. After the check (C7-01 also depends on C4-13): 44 packages, 30 ancestors of C7-01, the 13 others exactly the stated exclusion list, no unknown id, no cycle, index and appendices state the same `dependsOn` — „F-4 RULE HOLDS\" |")
replace_row("| P50 |", "| P50 | `git status --porcelain`, `git rev-parse HEAD`, `git branch --show-current` during revision 4 | start (2026-11-28): `75f544d5` on `fix/sigint-spin-race`, one commit past `main`; from 2026-11-29: `c34c142e` on `main`. Modified by me: the seven SPEC-C files only; by others: `PLAN.md`, `SPEC-DECISIONS.md` and spec B's three files (`SPEC-B-proofs-firmware-armlink.md`, its two appendices) |\n| P51 | `grep -rn 'safe_child(\\|safe_under(\\|dataset_root()\\|confine(\\|confine_any(' --include=*.py PKG` (without `dataset_paths.py`); `grep -n '^def \\|RESERVED_SUFFIXES' PKG/data_processing/dataset_sync.py` | id → directory: `daten/library.py:203` (and its listing at 268–274), `daten/node_service.py:466` (listing at 1322), `data_processing/data_manager.py:279` (`_save_path`) and `:2490` (`save_dir`), `communication/communicator.py:1244` (`GetDatasetInfo`); `edit_worker.py` and `v3_surgery.py` only confine paths they are handed. Sibling helpers in `dataset_sync.py`: `folder_id`, `record_path`, `record_next_path`, `session_marker_path`, `lock_path`, `journal_path`; `listed_names`; `RESERVED_SUFFIXES` |\n| P52 | `grep -rhn 'std_msgs/String\\|std_msgs/msg/String' MGR/src` (non-test), counted; `sed -n 389,400p cloud_training_api/app/services/dataset_preflight.py`; `grep -n 'dataset_repo_id' …/hf_publish.py`; `grep -n '_init_collision_monitor\\|collision_enabled\\|create_subscription' PKG/safety/collision_monitor.py` | React names the type 22 times `std_msgs/String` and 19 times `std_msgs/msg/String`; `preflight_dataset(dataset_name, token, model_type, revision) -> dict`; `hf_publish.py:266` builds the model meta from the row (`dataset_repo_id`, `dataset_fps`, `policy_type`); `_init_collision_monitor` (line 223) returns at 307 for `collision_enabled=False`, its three `sensor_node.create_subscription` calls are at 361, 364, 386 |\n| P53 | the independent check: one read-only sub-agent (89 tool calls) over the seven files against `REVIEW-C2.md` §5, `SPEC-DECISIONS.md` R6–R15 and `scratch/fold-seam.md`; then `probes/p08_crossrefs.py` and `probes/p09_tables.py` over the result → `logs/p08_crossrefs.log` | 4 major, 10 minor findings and a list of nits, each verified in the text before it was acted on (§14.4); afterwards: every package id, probe id, RC row, K and M row and appendix section that the seven files name exists; every table row has its header's column count |")

# ---- §12.1
replace_row("| K20 |", "| K20 | Ending a cloud run on `setpoint_lost` is a new end rule on an ask-first path | Low (it only ever ends a run) | **closed for `setpoint_lost` and `armlink_gone`: confirmed by the owner on 2026-11-25** (`SPEC-DECISIONS.md` M18). Open again in one respect since revision 4: the same end for every OTHER latch the board sets in SETPOINT (spec B's final general rule) is my extension, named in §7 and confirmed with C4-09's sign-off |")
d.rep("trigger to move early: a CPython 3.13 advisory that touches what the app exposes (the lan zone's HTTP parsing, `zipfile`/`tarfile` on downloaded files, `ssl`) — then the owner chooses between the unsigned standalone build under his own R10 rule and a 3.14 embeddable build (every wheel of the three locks must exist for cp314 first; `test_stack_lock.py` would say) |",
      "the release checklist rates every newer CPython 3.13 advisory against what the app reaches on a network path; if one is rated exploitable before signing exists, the owner is asked (C4-01 (d)): ship the `signed`-stage base unsigned for that release, reversing R10 once, or switch the lan zone off by policy on the pilot PCs. CPython 3.14 is no way out: the stack stops at cp313 (numpy 2.2.x, torch 2.7.0) |")
replace_row("| K24 (rev. 4) |", "| K24 (rev. 4) | Generation directories (C5-05) change what „the dataset's folder\" is on Windows, and a dataset name becomes a directory at four places of the code, not one (§10 item 40): a reader that still joins `<root>/<name>` itself reads nothing or a stale generation | High for C5-05 (it is that package's largest part) | the entry points are named and each calls `dataset_paths.dataset_dir`; the six sibling helpers key on the logical name; **the layout can be switched on under POSIX by a test seam, and the server suite's Daten tests and both smokes run a second time with it on the Linux leg** — a missed reader fails there, long before Windows; with the seam off the POSIX layout is byte-identical to today's; that the four are ALL the entry points is PLAUSIBLE until that run. If it does not go green inside the package, the coder stops and reports. S10 also records the junction shape (§5) |")
d.rep("C4-01 names the budget: timeouts 60 min (Linux leg) and 90 min (Windows leg, per base); ESTIMATED about 30 billed minutes more than today for a pull request that touches neither `native/**` nor the server, about 130 for one that does; the first three runs' measured durations replace the estimates in `native/ci/README.md`, and a Linux leg over 45 minutes is split into two shards with no test dropped. The Windows leg runs only for `native/**`, the server package and the workflow itself |",
      "C4-01 names the budget: timeouts 60 min (Linux leg) and 90 min (Windows leg, per base); ESTIMATED about 30 billed minutes more than today for a pull request that touches neither `native/**` nor the server, about 130 for one that does, plus what later packages add to the two legs (the smokes about 6 minutes per leg, the code smoke about 4, the reference re-check about 10 when it runs); the first three runs' measured durations replace the estimates in `native/ci/README.md`. The Windows leg runs only for `native/**` and the server package (R13's two paths). The workflow is written once: a leg near its timeout is a finding for the owner, since shards are a workflow edit |")
d.rep("`admit_arm_check` (C4-11) re-runs the arm check's own gates on every load and refuses anything outside them with „Bitte den Arm-Check erneut ausführen\"; `owner.lock` and the atomic writer keep two sessions from interleaving;",
      "`admit_arm_check` (C4-11, now risk high) re-applies the arm check's own parameter bounds before every robot-tier start and withholds a file outside them (the node then answers `needs_arm_check/none`); the System page names when and by which account the stored file was created; `owner.lock` and the atomic writer keep two sessions from interleaving;")

# ---- §12.2
d.rep("**Spec B's revision 4.** Every term below is taken from `scratch/fold-seam.md` (status FINAL, re-read on\n2026-11-29 after its last change; where it and SPEC-B §8 ever differ, §8 wins). None is \"pending\".",
      "**Spec B's revision 4.** Every term below is taken from `scratch/fold-seam.md` (status FINAL after spec B's\nown independent check; re-read on 2026-11-29 after its last change at 11:43, whose seven changed values\nand rules — the 120 s hello wait, torque mask 0 for an update, the two added `clear_latch` keys, the\nidle torque-off's trigger, „every latch ends TELEOP or SETPOINT\", the 10 s state ring, `PILOT-FW-1` —\nare each applied below; where the file and SPEC-B §8 ever differ, §8 wins). None is \"pending\".")
replace_row("| M17 |", "| M17 | The pilot firmware artefact | Adopted (SPEC-B §8.1): C7-01 embeds the `--channel pilot` image named by `SIGNED-MANIFEST.json`; gates `B-FIRMWARE-ARTIFACT` and `OWNER-FW-CI`. In spec B's final plan the first release-signed image and its upload are its release gate `PILOT-FW-1` (after B18 and `OWNER-FW-CI`) — that is what `B-FIRMWARE-ARTIFACT` waits for; before it a kit runs spec B's reproducible `prod` build flashed by esptool and the app embeds nothing |")
replace_row("| M18 |", "| M18 | SETPOINT across Cloud-Inferenz's holds (up to 15 s) | **Settled, not as I proposed** (SPEC-B §8.10): SETPOINT has no stream watchdog; the heartbeat watchdog guards it and latches `setpoint_lost` 1.0 s after heartbeats stop. C4-09 drops its idle mode switch. The latch ENDS the cloud run (C4-09: one default-group one-shot → `_end_inference`, a German sentence, no automatic `clear_latch`) — decided by the conductor, **confirmed by the owner on 2026-11-25**. Revision 4, from spec B's final general rule: every other latch set in SETPOINT ends the run the same way with its own sentence (M27) |")
d.rep("the station creates the pair, starts the arm link first, then the robot tier with the other end, then closes both of its own copies (else a dead peer is never seen); the tier uses `ArmLinkClient.from_handle`, the station's short-lived client `from_connection`; `spawn_child(inherit_handles=[h])` is the one place a handle is inherited | Appendix 4 B1.3; C4-05, C4-08a, C4-09 |",
      "the station creates the pair, starts the arm link first, then the robot tier with the other end, then closes both of its own copies (else a dead peer is never seen); the tier uses `ArmLinkClient.from_handle`, the station's short-lived client `from_connection`; `spawn_child(inherit_handles=[h])` is the one place a handle is inherited. The arm link waits `IPC_HELLO_WAIT_S` = 120 s for the FIRST hello (final value; a begun frame has 2 s; exit code 4 otherwise): the tier's `bootstrap` connects before it imports the node, and an exit 4 is a failed start of the pair | Appendix 4 B1.3; C4-05, C4-08a, C4-09 |")
replace_row("| M27 |", "| M27 | BOOT key (owner R4): latch `STOP_KEY` (clear key `'stop_key'`), event `stop_key` (121), `clear_latch` refused `stop_key_held` (35) while pressed. **General rule (final): EVERY latch set in TELEOP or SETPOINT ends that mode** — `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key` → HOLD in that cycle, later setpoints refused `latched`, in teleop `on_teleop_state(LOST, <that code>)`. `clear_latch` has ten keys (`runaway` and `servo_torque_lost` added; `bus_fault` clears itself) | each ends what owns the arm (a program, a jog, a replay; a cloud run through the one-shot of M18) with spec B's sentence for that code; teleop reads `LOST` with the code, the bridge stops publishing `/leader/action`, so a running recording ends by the recorder's own source-stop rule; cleared only by the student's activation (or `leader-enable`), with exactly the keys of the latches that are set; an activation while the key is pressed fails with the sentence of `stop_key_held` | C4-09, C5-02, C6-01 |")
d.rep("| M28 | Torque off after `T_IDLE_TORQUE_OFF_S` = 300 without a heartbeat (owner R5): latch `IDLE_TORQUE_OFF`, event `idle_torque_off` (122) |",
      "| M28 | Torque off after `T_IDLE_TORQUE_OFF_S` = 300 without a heartbeat while a servo is believed torqued or last read `Torque_Enable 1` (owner R5; final trigger wording): latch `IDLE_TORQUE_OFF`, event `idle_torque_off` (122); the latch clears on the next successful `energise()` or by `clear_latch` |")
d.rep("C7-02's job thread (never the heartbeat group, never `REQUEST_TIMEOUT_S`); progress to `/firmware/update/status/<id>`; C calls `torque_off()` first and asks for „Arm abgelegt\"; C sends no confirm; every refusal through the generic sentence path |",
      "C7-02's job thread (never the heartbeat group, never `REQUEST_TIMEOUT_S`); progress to `/firmware/update/status/<id>`; C asks for „Arm abgelegt\" and calls `torque_off()` first — the board's final precondition is torque mask 0 in EVERY state (a held arm, an idle HOLD included, is refused `dfu_state`), so C never starts an update on an arm that is only holding; C sends no confirm; every refusal through the generic sentence path |")
replace_row("| M33 |", "| M33 | `ArmLinkClient.read_state_ring()` (optional for C): the board's last 10 s only — a short absence such as a robot-tier restart, never the 5-minute torque-off, which is known from its latch | not used this round (§5 names the trigger) | §5 |")

# ---- §12.3
d.rep("| R13 | The native proof runs in CI on `main` from C4-01 (pre-approved CI edit, exactly this one) | C4-01 (C4-01b merged into it); §4.1 T-WIN, `PROOF-RUN`; §7 |",
      "| R13 | The native proof runs in CI on `main` from C4-01 (pre-approved CI edit, exactly this one) | C4-01 (C4-01b merged into it; the workflow written once, three jobs, R13's two paths; later packages add tests, never jobs); §4.1 T-WIN, `PROOF-RUN`; §7 |")
d.rep("(a) the folded default: re-gate at every robot-tier start, and the System page's kit line names when the stored arm check was made (`created_utc`); ",
      "(a) the folded default: re-gate at every robot-tier start, and the System page's kit line names when and under which account the stored arm check was created (`created_utc` and the file's owner — who created the file; an edit in place does not change it); ")
d.rep("""   a per-tab secret beside the cookie: a per-tab secret needs every fetch, the WebSocket and every
   `<img>`/`<video>` URL of the SPA to carry it (a React change in `piAuth.js` and in three stream
   builders), and it does not survive the reload Safari forces after a sleep. The residual (another
   page in the same Safari on the same iPad) is stated in the IT sheet.""",
"""   a per-tab secret beside the cookie: a per-tab secret needs every fetch, the WebSocket and every
   `<img>`/`<video>` URL of the SPA to carry it — a header cannot ride an image or a WebSocket
   request, so it would have to go into URLs — which is a React change in `piAuth.js` and in the three
   stream builders. (Revision 4's first text also argued with Safari's reload after a sleep; the
   independent check pointed out that `sessionStorage` survives a reload of the same tab, so that
   reason is withdrawn.) The residual (another page in the same Safari on the same iPad) is stated in
   the IT sheet.""")
d.rep("""10. Windows keeps `REPLACE_RETRY_S` = 5.0 s for the pointer swap and names errors 5, 32 and 33 as the
    retried ones; anything else fails at once with `DATASET_FILE_BUSY_DE`.""",
"""10. Windows keeps `REPLACE_RETRY_S` = 5.0 s for the pointer swap and names errors 5, 32 and 33 as the
    retried ones; anything else fails at once with `DATASET_FILE_BUSY_DE`.
11. R13, read strictly: the proof workflow is written ONCE (three jobs) and its Windows leg runs for
    exactly R13's two paths (`native/**`, the server package). The smokes, the code end-to-end smoke
    and the reference re-check are therefore TESTS under `native/tests`, not jobs; a change of the
    interfaces, of a smoke script or of the workflow alone starts only the Linux leg. If the owner
    wants the wider filter or separate jobs, that is one `OWNER-CI-EDIT`.
12. Spec B's final rule „every latch set in SETPOINT ends that mode" is answered by ending the cloud
    run for every such latch, not only `setpoint_lost` (§7 names it for the sign-off; K20).
13. A board restart while the app runs (`boot`, which spec B does not display) is told to the student
    with C's own sentence `ARM_BOARD_RESTARTED_DE` and sets the activation state to `failed`; a kit
    without a leader shows NO fault row although spec B's `leader_absent` has a sentence — that
    sentence appears only where the student asked for the leader.
14. C5-05 addresses a dataset by a logical path and a physical directory, with the entry points
    named and the layout testable on Linux by a seam; the junction shape is left to spike S10.""")

# ---- §12.4
d.rep("""(§10 item 38). `git status --porcelain` at the end shows, inside the plan folder, my seven SPEC-C files
and — modified by others — `PLAN.md`, `SPEC-DECISIONS.md` and spec B's two files; nothing outside the
plan folder.""",
"""(§10 item 38). `git status --porcelain` at the end shows, inside the plan folder, my seven SPEC-C files
and — modified by others — `PLAN.md`, `SPEC-DECISIONS.md` and spec B's three files; nothing outside the
plan folder. (The plan folder's documents are tracked although `docs/plans/` is in `.gitignore`;
`scratch/` is not tracked.)""")
d.save()
