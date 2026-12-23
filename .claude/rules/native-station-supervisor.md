---
paths:
  - "native/engine/edubotics_station/supervisor.py"
  - "native/engine/edubotics_station/system_api.py"
  - "native/engine/edubotics_station/robot_env.py"
  - "native/engine/edubotics_station/kit_state.py"
  - "native/engine/edubotics_station/policy.py"
  - "native/engine/edubotics_station/netcheck.py"
  - "native/engine/edubotics_station/protokoll.py"
  - "native/engine/edubotics_station/texts_de.py"
  - "native/engine/edubotics_station/__main__.py"
  - "native/engine/edubotics_proc/kit_calib.py"
  - "native/engine/edubotics_proc/identity.py"
  - "native/ci/prepare_windows_leg.ps1"
  - "native/tests/system_contract_intentional.py"
  - "native/tests/fixtures/system_api_contract.json"
  - "native/tests/test_supervisor.py"
  - "native/tests/test_station_lifecycle.py"
  - "native/tests/test_station_children.py"
  - "native/tests/test_session_end.py"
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
  - "native/tests/test_texts_de.py"
  - "native/tests/tools/supervisor_walk.py"
  - "native/tests/tools/station_children.py"
  - "native/tests/tools/station_rig.py"
  - "native/tests/tools/fake_ntfs.py"
  - "native/tests/tools/kit_acl_probe.py"
  - "native/tests/tools/record_system_contract.py"
  - "native/tests/tools/recorded_paths.py"
# Named in this rule but governed by another one: no load from these.
mentions:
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
- **A pair that ends unasked comes back after `RESPAWN_S`, whatever its exit code.** `CRASHES` in a row stop that with one German line; `supervisor.STABLE_S` of being up begins the count anew. No `ready` within `READY_S`, or a child no kill ends, is never tried again by itself. The capture process is tried for the whole session (`CAPTURE_PAUSE_S`).
- **Only `POST /environment/start` starts a tier.** „Stoppen“ also ends a start that is on its way. A look at the arms starts a short-lived arm link, never beside a pair; one younger than `supervisor.FRESH_S` is not repeated.
- **Four budgets, each inside the next** (`test_stop_budget.py`): the node's own `SHUTDOWN_FINALIZE_WAIT_S`, loaded from `recording_shutdown.py`, never copied; `ROBOT_TIER_STOP_BUDGET_S`; `STATION_STOP_BUDGET_S`; `STATION_PARENT_GONE_BUDGET_S`, after which `__main__` ends the process itself (exit 6). They count on `AwakeClock`: a PC that sleeps uses none up.
- **A logoff** (`shutdown {reason: "session_end"}`, also in the middle of an orderly end) gives the tier `SESSION_END_BUDGET_S`, tells the arm link nothing, and the station is gone within 6 s.
- **Nothing that can take long runs on the supervisor's thread**: Windows' proxy, a look, a preparation have threads of their own and come back as events; the environment it copies for the capture process reads no file. **A click is never a line to a child that may hang**: a full channel holds whoever writes into it. A question to the capture process is one at a time, and `CAPTURE_ANSWER_S` without an answer ends that process.
- **`arm_link` and `capture` are contracts** (`Supervisor`'s docstring). `children()` is empty until C4-09 and C4-10 fill it, so a start is refused in German. `test_station_children.py` is the ONE test the stand-ins pass and the real ones run against too; spec B's arm link already does, through its adapter.
- Every child goes through `_spawn`: secrets on stdin alone, output through `Protokoll.pump`, the kill-on-close job.

## `/api/system` (`system_api.py`)

- **The Pi agent's answers are the contract.** `record_system_contract.py` drives the real `agent.py` and writes `native/tests/fixtures/system_api_contract.json`; the station answers the same status, keys and types but for what `system_contract_intentional.py` names with a reason, and an entry nothing needs fails. After a change of the agent: `--write`, then read the diff.
- `hardware_ready` needs a follower that is found, set up and speaks this app's protocol, on a PC whose robot this account holds; never a leader (owner R6). What is wrong is spec B's own sentence.
- **The zone is the accepting socket's** (`zone.name`), never the request's: what sets the PC up is `LOCAL` and answers `403 local_only` elsewhere (owner R12). A new route says its rule in `_routes`.
- **`_beside`, never `asyncio.to_thread`**: a process waits for the executor's threads before it ends, so a network check in a network that swallows everything held a logoff. Each answer has a bound; a click beside another operation waits `system_api.BUSY_WAIT_S` for it.
- `/status` reads `kit.last_read`: a `kit.json` somebody holds costs a start, never the page. The tower's profile is the probe's to decide (a refusal stores `legacy`). Only a camera of the last scan is ever opened.
- The factory reset takes the kit first, stops the environment, starts nothing meanwhile, keeps `run/station.lock` and `run/host.lock`, takes a link away and nothing behind it, and leaves another account's arm check (`kit_arm_check_remains`).

## The robot, its accounts and the IT

- **`kit_state.py`: what belongs to the robot lies in the kit root**, one per PC in an install for the machine: `kit.json` (any account may write it, so whatever is no value of its kind is the default), `owner.lock` (open while the app runs, shared for reading: a second account is told whose robot it is), a calibration folder per account. A root that is not Administrators' is refused and never made here.
- **`kit_calib.py` (owner R17): a folder under `calib` counts only when its owner is the account its name says and nobody else may write in it**, judged at every use through ONE handle on the folder itself. **Our own folder has owner and list in the descriptor of its CREATION and takes no entry from above**: judged like a stranger's, one entry a school's image hands down (a teachers' group that may write, Python's own `mkdir(mode=0o700)`) refused „Umgebung starten“ to every account under it. OWNER RIGHTS is the owner, TrustedInstaller and the Domain and Enterprise Admins are administrators, everybody else who may write is a stranger. A taken name means the next one (`.2` to `.9`); a loosened list of our own is put back whole. A refusal writes `kit_calib.described` into the log: which entry it was. The installer runs `--apply-installer-acl`, which moves a folder a user made first aside instead of repairing it: its maker may hold a handle with every right. The descriptors are the module's constants; what they mean on real NTFS is `kit_acl_probe.py`'s, two local users on the Windows leg, judged by `test_kit_acl_two_accounts.py`.
- **`policy.py`** reads `HKLM\SOFTWARE\Policies\EduBotics` in the 64-bit view and nothing opens it for writing. `DataRoot` must name the account and lie on a fixed NTFS disk in no synced folder; else exit 4 with the German reason. An app under Program Files is `managed`, whatever a key says. The WebView's profile never follows `DataRoot`.
- **`robot_env.py` decides every variable of a child**: `robot_env.COMPUTED`, `robot_env.FORWARDED`, `robot_env.RETIRED` with the reason. A new `EDUBOTICS_*` read of the server package joins one (`test_robot_env.py` scans for it). No token variable of the PC reaches a child. `HF_DATASETS_CACHE` is `<user root>\c` and goes with the tier.
- **Never a longer name, never deeper**: `datasets` writes the whole path of that folder into a lock's name inside it, so it counts twice against Windows' 259 characters. `robot_env.ROOT_MAX` (73, a profile name of 33) is the longest account's folder a recording fits below; past it „Umgebung starten“ is refused in German, unless an administrator switched long paths on (`policy.long_paths`). `test_recorded_paths.py` holds the rule to the paths the recorder's own writer and the installed `datasets` really open.
- `identity.py`: `run/station.lock` names this process by pid, creation time and program, written before the port is bound. Only the next HOST may end what it names (C4-12); a station ends nobody but its own children.

## Protokoll, texts, network check

- **Every line of every child and of the station itself goes through `hf_token_store._scrub` before a file or the page sees it**; a line with a path of `SECRET_PATHS` goes nowhere. The page gets the marked German lines (`MARKERS`; `[INFO] ` only behind the logger's own prefix), the rotating file everything.
- **A sentence for a student is a constant of `texts_de.py`**, passed by name: `test_texts_de.py` holds each to the rules of `german_detail_lint.py`, whose own scope here catches one typed at its answer.
- `netcheck.py` asks each address as the engine does, and one of them by certifi alone on `net_trust.PythonsOwnContext`: only that shows a school that opens TLS. `ALL_ASKED_S` bounds it, since no socket timeout covers the look-up of a name.
