---
paths:
  - "native/engine/edubotics_station/supervisor.py"
  - "native/engine/edubotics_station/arm_watch.py"
  - "native/engine/edubotics_station/system_api.py"
  - "native/engine/edubotics_station/robot_env.py"
  - "native/engine/edubotics_station/kit_state.py"
  - "native/engine/edubotics_station/policy.py"
  - "native/engine/edubotics_station/netcheck.py"
  - "native/engine/edubotics_station/protokoll.py"
  - "native/engine/edubotics_station/legacy_product.py"
  - "native/engine/edubotics_station/texts_de.py"
  - "native/engine/edubotics_station/__main__.py"
  - "native/engine/edubotics_proc/kit_calib.py"
  - "native/engine/edubotics_proc/identity.py"
  - "native/engine/edubotics_proc/log_drain.py"
  - "native/engine/edubotics_proc/spawn.py"
  - "native/armlink/edubotics_armlink/__main__.py"
  - "native/armlink/edubotics_armlink/teleop.py"
  - "native/ci/prepare_windows_leg.ps1"
  - "native/tests/system_contract_intentional.py"
  - "native/tests/fixtures/system_api_contract.json"
  - "native/tests/test_supervisor.py"
  - "native/tests/test_priorities.py"
  - "native/tests/test_arm_watch.py"
  - "native/tests/test_station_lifecycle.py"
  - "native/tests/test_station_children.py"
  - "native/tests/test_station_and_its_arm.py"
  - "native/tests/test_station_sandbox.py"
  - "native/tests/test_session_end.py"
  - "native/tests/test_hand_over.py"
  - "native/tests/test_stop_budget.py"
  - "native/tests/test_system_api_contract.py"
  - "native/tests/test_robot_env.py"
  - "native/tests/test_kit_state.py"
  - "native/tests/test_kit_calib_folders.py"
  - "native/tests/test_kit_acl_two_accounts.py"
  - "native/tests/test_policy.py"
  - "native/tests/test_netcheck.py"
  - "native/tests/test_recorded_paths.py"
  - "native/tests/test_protokoll.py"
  - "native/tests/test_legacy_product.py"
  - "native/tests/test_no_wsl_invocation.py"
  - "docs/NATIVE-UMSTIEG.md"
  - "native/tests/test_texts_de.py"
  - "native/tests/tools/supervisor_walk.py"
  - "native/tests/tools/arm_oracle.py"
  - "native/tests/tools/station_children.py"
  - "native/tests/tools/station_rig.py"
  - "native/tests/tools/fake_ntfs.py"
  - "native/tests/tools/hostile.py"
  - "native/tests/tools/kit_acl_probe.py"
  - "native/tests/tools/record_system_contract.py"
  - "native/tests/tools/recorded_paths.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "robotis_ai_setup/tests/test_native_armlink_teleop.py"
  - "native/tests/test_host_start.py"
  - "native/tests/test_host_window.py"
  - "native/engine/edubotics_robot/arm_bridge/heartbeat.py"
  - "native/tests/test_phase4_full_pc.py"
  - "native/engine/edubotics_proc/awake_clock.py"
  - "native/engine/edubotics_robot/kit_state.py"
  - "native/engine/edubotics_station/armlink_adapter.py"
  - "native/engine/edubotics_sources.py"
  - "native/engine/edubotics_station/front.py"
  - "native/engine/edubotics_station/settings.py"
  - "native/engine/edubotics_station/school_proxy.py"
  - "native/engine/edubotics_proc/net_trust.py"
  - "native/engine/edubotics_robot/__main__.py"
  - "robotis_ai_setup/pi_agent/agent.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/recording_shutdown.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/hf_token_store.py"
  - ".github/scripts/german_detail_lint.py"
---

# native-station-supervisor

_Spec C, C4-08a: the station's owner of every child process, `/api/system`, the robot kit and the accounts of a PC, the IT's policy, the environment of a start, the Protokoll. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## The children (`native/engine/edubotics_station/supervisor.py`)

- **`Machine` decides, `Supervisor` does.** The machine is pure (no process, thread or clock) and is fed on ONE thread, so two clicks, a crash and the app's end are always one after the other. `tools/supervisor_walk.py` walks every state it can reach, with and without a capture process, and holds the invariants (`test_supervisor.py`). A new event or phase goes into the machine and the walk, never into a condition of the supervisor.
- **Arm link and robot tier are a pair**: one new pipe per start, the station keeps neither end, and when one is gone the other is ended, since an arm link serves one client in its life. The camera bridge runs exactly while a tier is ready and ends with EVERY tier, a crashed one too: its port is free from that moment, and any account may bind it.
- **A pair that ends unasked comes back after `RESPAWN_S`, whatever its exit code.** `CRASHES` in a row stop that with one German line; `supervisor.STABLE_S` of being up begins the count anew. No `ready` within `READY_S`, or a child no kill ends, is never tried again by itself. **No end is silent**: a restart that cannot be prepared says its reason (`Machine._no_start`), and so does a child no kill ends (`Machine.stuck`); the walk holds „an environment that is gone and told nobody“. The capture process is tried for the whole session (`CAPTURE_PAUSE_S`).
- **Only `POST /environment/start` starts a tier.** „Stoppen“ also ends a start that is on its way. A look at the arms starts a short-lived arm link, never beside a pair; one younger than `supervisor.FRESH_S` is not repeated.
- **Four budgets, each inside the next** (`test_stop_budget.py`): the node's own `SHUTDOWN_FINALIZE_WAIT_S`, loaded from `recording_shutdown.py`, never copied; `ROBOT_TIER_STOP_BUDGET_S`; `STATION_STOP_BUDGET_S`, the sum of its parts, which nothing counts down; `STATION_PARENT_GONE_BUDGET_S`, after which the last resort ends the process (exit 6). **The last resort (`_LastResort` in `__main__.py`) depends on nothing**: its threads run before the first child does, the channel's reader arms it, and it acts first and speaks beside that, bounded, since the reader of its line may be dead. No stream of the station waits for a reader (`log_drain.Aside`), and the process ends with `log_drain.end_now` (TerminateProcess), never by the interpreter's own end nor by `os._exit`: that is ExitProcess, which waits for good for a thread that hangs in the loader. They count on `AwakeClock`: a PC that sleeps uses none up.
- **A logoff** (`shutdown {reason: "session_end"}`, also in the middle of an orderly end) gives the tier `SESSION_END_BUDGET_S`, tells the arm link nothing, and the station is gone within 6 s, also when its host reads nothing any more (`LAST_LINES_S`).
- **On a PC that has more to do than it can there is one order, in one place** (`spawn.py`: `HOLDS_THE_ARM`, `STUDENT_SEES`): what holds the arm (arm link, robot tier), then what the student sees and presses (the window, its browser, the station, the camera process), then every other program. Each half alone was wrong on Windows: with the browser before the arm the board went without a heartbeat for seconds and stops the arm after 1.0; with the page among the ordinary programs a click on „Stopp“ did not get through in 30 s. Nothing helps a heartbeat along (`heartbeat.py`) and no rule of the arm changes: its programs get their turn. Never realtime, which takes the mouse and the disk theirs. Nothing any of them starts is raised (Windows hands only a lowered class down); a student's own program and the server package's downloads and edits stay below normal. The Daten sidecar and the broker of the students' programs are in the normal class, beside other programs: a student waits for them, and below normal the sidecar did not say READY within 120 s beside a video, an update and a model (it starts nothing itself: every worker is the tier's, with a class of its own). `test_priorities.py`, `test_host_window.py` and `test_host_start.py` hold the places, `test_phase4_full_pc.py` asks Windows for them in a lesson.
- **Nobody asks Python for its lock more often than once a millisecond** (the arm link's `SWITCH_INTERVAL_S`, 0.001; `test_nobody_asks_for_a_turn_that_windows_cannot_wait_for`, over every process of ours). CPython waits for it on Windows in whole milliseconds; with 0.0005 it did not wait, each thread that wanted the lock filled a processor, and in lessons the arm got no heartbeat for 5 s. Windows' clock of 1 ms goes with it (`teleop.fine_clock`), or the wait is up to 16. No Mac and no Linux shows any of this.
- **Nothing that can take long runs on the supervisor's thread**: Windows' proxy, a look, a preparation have threads of their own and come back as events; the environment it copies for the capture process reads no file. **Each child has a writer of its own** (`_Child.tell`), because a full pipe holds whoever writes into it: `UNTOLD_MAX` orders not taken are a hung child, which is ended, never a lost line; so is a child that lives on without an order that could not be written, whatever the reason (one that has died says so by its exit, `GONE_S`). A click is never a line to a child, but the first and the last look at a camera are (`native-capture.md`). A question to the capture process is one at a time, and `CAPTURE_ANSWER_S` without an answer or its `working` ends that process.
- **How it ended stays readable: `Machine.end`**, set by every end nobody asked for and by a start that was cancelled, gone with the next start alone (a refusal by the arms also with the next look); the supervisor notes it with its time before anybody is answered (`Supervisor.last_end`), and `/status` gives it with its age. The walk remembers by itself, from the events, how it must have ended (`World.remembers`), so a reason that is told for another one is seen. A new way to end needs its outcome in the machine and the walk and its sentence in `system_api._not_started` or `_last_end`: a look that hangs (`LOOK_HUNG`) is no stuck part, and a run that broke (`BROKE`) no start that failed. „Stoppen“ at rest answers `NOTHING_RAN`.
- **Whether somebody holds the arm is a dead man's switch, `arm_watch.py`, and its docstring is the whole contract with a robot tier** (what it says of its arm, how often, what follows): change it there first. The arm counts as held only while its tier said so within `SILENT_S`; a cable that is pulled, a tier that hangs, a line that is lost give no event, so „nobody holds it“ is the default. `/status` says why (`texts_de.ARM_DE`; `STUCK_DE` wins) until the board has let go for certain: `LETS_GO_S` is above the LONGEST the board holds on, read from its own constants by `test_arm_watch.py`. An arm that was limp the last time somebody knew is warned of by nobody. A word counts when it is read, not when the supervisor comes to it (`Supervisor._heard`), and a tier's last one also after its end (`_Child.heard`). An arm outlives its station: who takes the robot reads what the last one left before it writes a word of its own (an empty lock would look written), believes that note also where it says „nothing“ and its own watch says otherwise, then writes into `owner.lock` since when, who lets go of it until when the board holds the arm, and whoever comes next is told (`KitState.arm_left_s`, `ArmWatch.was_left`). **Every way a station can end leaves a word** (`test_hand_over.py` walks them): what still counts of a pair ends with the station, seen or not (`ArmWatch.left_s`), and a note nobody finished or a name nobody took away is no all clear. A new way out joins that test. Those moments are `time.monotonic`'s, never a file's; the calendar counts only when the PC was started since, so that an arm of yesterday is none this morning. When the time is over the station looks once (`ArmWatch.over`).
- **`tools/arm_oracle.py` judges that switch and nothing in it comes from the switch**: a board, an arm and a tier beside the real `Supervisor` and the real lock of the robot, over stations that come and go. Silent beside an arm that can fall, false beside one that is held, late beside one that is limp: each is a red test. A new way for a tier and its arm to part is a line in its `FAULTS`. The real tier stands beside the real station in `test_station_and_its_arm.py`.
- **No sentence about an end says what the arm does then** (`test_texts_de.py`): it is read an hour later as well. So `KIT_IN_USE_DE`, which is also why a start or a reset came to nothing, says nothing of the arm; `KIT_IN_USE_NOW_DE` does, in `/status` alone and while it is so.
- **The broker of the students' programs (C6-03, `native-sandbox.md`) stands beside the pair and outside the machine**: `_start_sandbox` starts it right after the tier with the tier's environment, `_tier_gone` tells it to end, no start waits for it and none fails without it (Blockly needs none of it). Never two, since each empties the account's one folder: one that is still there is killed, and the event of its END starts the next (`_next_sandbox`), never a wait on this thread. Its word is `/status.sandbox`.
- **`arm_link`, `capture` and the tier's events are contracts** (`Supervisor`'s docstring, with the table of `arm_state`: a part of it is added to the last look; of `torqued` only a last „limp“ outlives the tier, `native-arm-bridge.md`). `children()` has both, the arm link's `armlink_adapter.ArmLink` (C4-09) and the capture process's (C4-10). `test_station_children.py` is the ONE test the stand-ins pass and the real ones run against too, spec B's own process without a board and with a soft one.
- Every child goes through `_spawn`: secrets on stdin alone, output through `Protokoll.pump`, the kill-on-close job.

## `/api/system` (`system_api.py`)

- **The Pi agent's answers are the contract.** `record_system_contract.py` drives the real `agent.py` and writes `native/tests/fixtures/system_api_contract.json`; the station answers the same status, keys and types but for what `system_contract_intentional.py` names with a reason, and an entry nothing needs fails. After a change of the agent: `--write`, then read the diff.
- `hardware_ready` needs a follower that is found, set up and speaks this app's protocol, on a PC whose robot no other account has at this moment; never a leader (owner R6). What is wrong is spec B's own sentence.
- **The zone is the accepting socket's** (`zone.name`), never the request's: what sets the PC up is `LOCAL` and answers `403 local_only` elsewhere (owner R12). A new route says its rule in `_routes`.
- **`POST /host/close` is the X of the app's window** (LOCAL; `native-host.md`): one „Stoppen“ for however many presses, then `close` to the host, and nothing starts any more. What did not end is said, and only `force: true` closes all the same.
- **`_beside`, never `asyncio.to_thread`**: a process waits for the executor's threads before it ends, so a network check in a network that swallows everything held a logoff. Each answer has a bound; a click beside another operation waits `system_api.BUSY_WAIT_S` for it.
- **One answer holds one moment**: `_status` waits for everything that takes time first, then reads the supervisor without a pause, each thing once and in the reverse of the order in which `Supervisor._step` sets it: the phase, the end, what is stuck, the verdict, the arm (`test_no_answer_tells_of_an_end_without_its_arm` interrupts it between any two reads). `/status` reads `kit.last_read`: a `kit.json` somebody holds costs a start, never the page. The tower's profile is the probe's to decide (a refusal stores `legacy`, one that was cut off nothing). **What was read before a long wait is written only onto the same kit** (`KitState.change(since=…)`, judged under the file's lock; `None` and `BUSY_DE` else): the probe takes seconds, and a choice of another window, a doubt of the capture process or a reset was written over by what the question had read. Only a camera of the last scan is ever opened. **A choice names the plugging-in the page showed** (`path` and `arrived` of its list; no Pi has the second), never what is under a link by now: two of one model that changed sockets were taken from an old list, of a second window too. An entry without a time is the kit's own and stays as it is. The wrist's camera while it is switched off is on no page and in no choice, so a choice keeps it (or it would be taken for the scene's one day), unless the choice gives that camera the scene. What a camera lacks is said in the capture process's words, never in a copy.
- The factory reset shuts every start out before it waits for anything (`_resetting`), holds the robot itself, stops the environment, goes on when its page is closed, says in `last_reset` how it ended (data that is still there and a student who thinks it is gone; a success is no news after `RESET_SAID_S`), keeps `run/station.lock` and `run/host.lock`, takes a link away and nothing behind it, and leaves another account's calibration, an arm check or a skip's record (`kit_arm_check_remains`; `native-kit-calibration.md`).

- **The earlier product (the one with WSL) is looked for and never touched** (`legacy_product.py`, C7-05; owner Q-C3: nothing is taken over). Two registry keys are read and one file is asked for; no process, `wsl.exe` least of all. A signal Windows does not answer is `None`, never a no, so the state is `unknown` and the sentence begins with „Falls". **Up to 2.41.17 the earlier product deletes its data without asking**: its question is judged when it is INSTALLED (Inno Setup's `Check:` of an `[UninstallRun]` entry), so no text of ours leans on that question or on a „Nein". Each of the four notices has to be true for the PC it is shown on: an uninstall leaves `%LOCALAPPDATA%\EduBotics\.env` behind, so that file alone says „was used", never „data is left". `/status` reads it anew each time (`legacy_product`); „Verstanden" (`POST /legacy-product/ack`, LOCAL) counts for the one notice it was said to (`texts_de.LEGACY_PRODUCT_DE`), or whoever clicked „is still installed" away never hears that data was left behind; `legacy_notice_ack` in this account's `settings.json` lists them, and a reset takes it along. `test_no_wsl_invocation.py` reads all the app is built from: a new place that names the folder `EduBotics` joins its table with a reason. Whoever changes a button or a word the guide `docs/NATIVE-UMSTIEG.md` quotes changes the guide.

## The robot, its accounts and the IT

- **`kit_state.py`: what belongs to the robot lies in the kit root**, one per PC in an install for the machine: `kit.json`, `owner.lock` (open while the robot is held, shared for reading: a second account is told whose robot it is; behind the name a random word that changes exactly when the robot changes hands, `KitState.robot`, never a file's time), a calibration folder per account. A root that is not Administrators' is refused and never made here.
- **The installer makes the kit's two files, and an account can only write IN them** (`KIT_FILE_SDDL`: no deleting, no replacing, no access list, no attributes; `KIT_ROOT_SDDL`: nothing is added). With more, one account takes the robot from all others for good. So `kit.json` is written in place: two slots of `SLOT` bytes, each with a number and a sum, a change writes the older one, and a write that was cut off counts for nothing. The numbers go round (`ROUND`): each has a next one. Such a file does not open for Python's `open(…, "r+")`, which asks for more: `_open_as_it_is`. **A file somebody has and one nobody can open are two sentences**: `KIT_IN_USE_DE` only for a sharing or lock violation.
- **What another account or a hand can write is read by one rule: exactly what this program could have written, and everything else is as if it were not there.** `_kit_in` builds the kit, writes it again with the writer (`_slot`) and compares the bytes; the writer asks it before it writes, so „gespeichert“ is what the next one reads. Never a check of one more value beside it: that list missed a number without a next one, half a letter and a length in another unit. `owner.lock`'s name goes by it too (`_name_in`), and its note of the arm, with one difference: there „not a station's“ means that nobody knows. Each reader suppresses `Exception`, never a list of kinds: one missed what a number of 400 digits raises, and `/status` ended for every account. `settings.json` keeps what `store` can write again, a camera is offered only as the kit can keep it (`camera_of`), and what is sent is ASCII, so no text can fail to be. `tests/tools/hostile.py` holds it over thousands of files. **After the first release a changed form (a new key, one byte) gets a file of its own**, and its version reads this one as well: an older app on the same PC takes the newer file for none and writes its own over it, only to show its status.
- **The installer's step believes nothing it finds**: what is not Administrators' is moved aside through a handle opened with the rights to back up and to restore, both of them (`Windows.move`: a user can shut a folder to every administrator, and `os.rename` is refused there), and nothing of it is taken over. A place that is taken is seen by looking, not by the number of the error, which is another one for a folder.
- **The robot is held while something of the station runs or looks, never for the life of the app**: `Place.take(use)` and `let_go(use)`, one number from `DOWN` to `DOWN`; a class that switches users would lose it to whoever locked the screen first. Whoever talks to the board (a firmware update, an arm that is lowered without a tier) takes a use of its own.
- **`kit_calib.py` (owner R17): a folder under `calib` counts only when its owner is the account its name says and nobody else may write in it**, judged at every use through ONE handle on the folder itself. **Our own folder has owner and list in the descriptor of its CREATION and takes no entry from above**: judged like a stranger's, one entry a school's image hands down (a teachers' group that may write, Python's own `mkdir(mode=0o700)`) refused „Umgebung starten“ to every account under it. OWNER RIGHTS is the owner, TrustedInstaller and the Domain and Enterprise Admins are administrators, everybody else who may write is a stranger. A taken name means the next one (`.2` to `.9`); a loosened list of our own is put back whole. A refusal writes `kit_calib.described` into the log: which entry it was. The installer runs `--apply-installer-acl`, which moves a folder a user made first aside instead of repairing it: its maker may hold a handle with every right. The descriptors are the module's constants; what they mean on real NTFS is `kit_acl_probe.py`'s, two local users on the Windows leg, judged by `test_kit_acl_two_accounts.py`.
- **`policy.py`** reads `HKLM\SOFTWARE\Policies\EduBotics` in the 64-bit view and nothing opens it for writing. `DataRoot` must name the account and lie on a fixed NTFS disk in no synced folder, and its folder must be nobody else's to write in nor everybody's to read (`ensure_private_folder`; a group the IT named is the IT's decision); else exit 4 with the German reason. An app under Program Files is `managed`, whatever a key says. The WebView's profile never follows `DataRoot`.
- **`robot_env.py` decides every variable of a child by a list of what goes in**: `robot_env.COMPUTED`, `robot_env.HANDED_ON` (Windows' own and the school's proxy), `robot_env.FORWARDED`, and `robot_env.RETIRED` with the reason; the arm link of a look gets no other, and the capture process alone `robot_env.CAPTURE_VARIABLES` beside them. A list of what stays out misses the next one: `HF_HUB_CACHE` takes a student's datasets to where others read them, `HF_ENDPOINT` gets the token. A new `EDUBOTICS_*` read of the server package or of the capture process joins one (`test_robot_env.py` scans both). `HF_DATASETS_CACHE` is `<user root>\c` and goes with the tier.
- **Never a longer name, never deeper**: `datasets` writes the whole path of that folder into a lock's name inside it, so it counts twice against Windows' 259 characters. `robot_env.ROOT_MAX` (73, a profile name of 33) is the longest account's folder a recording fits below; past it „Umgebung starten“ is refused in German, unless an administrator switched long paths on (`policy.long_paths`). `test_recorded_paths.py` holds the rule to the paths the recorder's own writer and the installed `datasets` really open.
- `identity.py`: `run/station.lock` names this process by pid, creation time and program, written before the port is bound. Only the next HOST reads it (`identity.named_in`, `native-host.md`); a station ends nobody but its own children.

## Protokoll, texts, network check

- **Every line of every child and of the station itself goes through `hf_token_store._scrub` before a file or the page sees it**; a line with a path of `SECRET_PATHS` goes nowhere. The page gets the marked German lines (`MARKERS`; `[INFO] ` only behind the logger's own prefix), the rotating file everything. A file's lock is its own: the ring's is held for a moment, since the page's loop takes it too.
- **A sentence for a student is a constant of `texts_de.py`**, passed by name: `test_texts_de.py` holds each to the rules of `german_detail_lint.py`, whose own scope here catches one typed at its answer.
- `netcheck.py` asks each address as the engine does, and one of them by certifi alone on `net_trust.PythonsOwnContext`: only that shows a school that opens TLS. `ALL_ASKED_S` bounds it, since no socket timeout covers the look-up of a name. Whatever is no answer (no HTTP, no https address) is an address that is blocked, with its name.
