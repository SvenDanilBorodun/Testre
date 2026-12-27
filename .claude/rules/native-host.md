---
paths:
  - "native/host/**"
  - "native/packaging/stage_host.py"
  - "native/packaging/webview2.pin"
  - "native/engine/edubotics_proc/awake_clock.py"
  - "native/tests/test_host_*.py"
  - "native/tests/tools/fake_webview2.py"
  - "native/tests/tools/fake_window.py"
  - "native/tests/tools/host_world.py"
  - "native/tests/tools/host_windows_rig.py"
  - "physical_ai_tools/physical_ai_manager/src/components/StationCloseGuard.jsx"
  - "physical_ai_tools/physical_ai_manager/src/components/__tests__/StationCloseGuard.test.jsx"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/engine/edubotics_proc/identity.py"
  - "native/engine/edubotics_proc/jobs.py"
  - "native/engine/edubotics_proc/spawn.py"
  - "native/engine/edubotics_station/__main__.py"
  - "native/engine/edubotics_station/system_api.py"
  - "native/engine/edubotics_station/static.py"
  - "native/engine/edubotics_station/arm_watch.py"
  - "native/engine/edubotics_station/kit_state.py"
  - "native/engine/edubotics_station/protokoll.py"
  - "native/engine/edubotics_station/supervisor.py"
  - "native/tests/test_spawn_child.py"
  - "physical_ai_tools/physical_ai_manager/src/utils/bootScrub.js"
  - "physical_ai_tools/physical_ai_manager/src/utils/piMode.js"
  - "physical_ai_tools/physical_ai_manager/src/components/ArmFalls/ArmFallsDialog.jsx"
  - "robotis_ai_setup/cloud_training_api/app/services/legal_links.py"
---

# native-host

_Spec C, C4-12a: the native app's own window. Its table of states, its two waits for a station, the X, the logoff, the browser in it and what a page may do, the glue to WebView2. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Who decides (`machine.py`), who does (`host.py`)

- **`Machine` is pure and knows three things beside each other: the station, the page, and what became of the robot** (`Machine.robot`: nothing, it runs, it is made to end, or it is alone). What is on the screen is a function of the first two; **no panel says anything of the robot itself**, the window puts `texts_de.ROBOT_DE` under every one of them, the questions and the closing too. A sentence kept for one part while another one changes was a false all-clear beside an arm that can fall. So **the end of a station ends everything that was known of its page**, and what is over is forgotten (a list or a moment that nobody empties makes the walk grow without an end).
- **Every sentence the window can show has the condition under which it is true** (`tools/host_world.py::SENTENCES`: panels, the arm's line, buttons, and what `StationCloseGuard.jsx` says at the X), written from what processes, a page, an arm and a student did, never from the machine's own variables: both would be wrong together. The walk (`test_host_machine.py`) holds the WHOLE screen to it in every state; a sentence without a row is red, and so are a row no state shows and a condition that is false in none. **Change a text, and its row changes with it.** The walk is whole and small (`test_host_machine.py::STATES`); twice as many states is a failure that prints the variables: what grows must end, or need not be told apart (the test says of each why), never raise the bound to get it through.
- **What nobody has told the window counts as the dangerous side**, so three things are never said there: that a recording WILL be saved (only „wenn das noch geht“), whose robot it is (the page may be shown beside another account's: „hast du ihn hier gestartet“), and „halte ihn fest“ of a robot that may still move of itself, which it may as long as a station lives whose page was on the screen, or the last start's.
- **Who knows of an arm is the robot's own file** (`owner.lock`, by `KitState`, only read; `__main__._what_is_said_of_the_arm`): no arm is left, for how long one may be under power, or **somebody has the robot** (`machine.HELD`: another account's lesson behind this window, or our own next station that looks at it; `KitState.arm_left_s` says 0.0 for that as well). The host asks at the start, after every end of a station, and every `host.AGAIN_S` while no page is on the screen: an answer gets old. Beside its thread, one question at a time, and only the newest answer counts. Until it has answered, and where it cannot be read, the arm may be under power for `machine.LEFT_S` (`arm_watch.LETS_GO_S`). The X asks then as well, also before anybody has looked; it switches nothing.
- **`Machine.used` means that the page was ON THE SCREEN**: one that loads under the window's question was seen by nobody, and nobody can have started anything there.
- **`Host` runs on one thread, the window's.** Whatever happens elsewhere comes there through `Window.soon`. Nothing that can take long runs on it but the wait of a logoff.
- **The host holds no job over the station** (`kill_on_close=False`): killed, it leaves a station that has to save a recording. So **a station is never started beside one that is still there**: another window that is closing, or the one `run/station.lock` names (`identity.named_in`: number, start and program must all match, and it is held by the one handle it was compared by), is waited for `machine.LAST_ONE_S`, above that one's own last resort, and ended only after it. Who clicks the icon while the app closes gets it again by itself. **Only whoever has the account's lock ends such a station** (`Host._kill_last_one`): without it, it may be a lesson in another Windows session.
- **A second start that nobody answers asks the lock before it says anything** (`single_instance.who_has_the_name`): the name is of this Windows session, so „nicht in dieser Windows-Sitzung“ is said only where the name was free. It reads and empties nothing of the first one's, its crash report either (`HostLock`'s `when_ours`).
- **The page of a dead station is closed before the next station starts** and gets a control and a key of its own; a port that stays refused after such an end is asked for again for `REBIND_S` before it is the student's question. Only „Mit neuem Anschluss starten“ moves the port: the page's storage lies under it.
- **A slow start is no dead one**: past `START_S` there is a panel with a button, and a late `ready` still opens the page. `PAUSES_S` then the student's click: a station that dies at every start is not started for ever. Exit 4 shows the station's own last line.
- **A page that breaks costs no robot**: `NEW_SESSION` and a new control. A browser that does not come back in a lesson is not „could not be started“: the line below it says that the robot goes on and that closing the window halts it, since „Stoppen“ is gone with the page. Only a station that gives no session within `SESSION_S` is restarted, only on a click (an answer that comes late opens the page: it was slow and does not hang), and **as at the X: told to end, and killed after `machine.CLOSING_S`**; it may be saving a recording. The panel of a browser that is missing stands over what the station has to say: its button takes it away, and the port's question or the station's sentence is read then.
- **The clock is `AwakeClock`** (`edubotics_proc`): a PC that sleeps uses no patience up, the station's nor ours.

## The X

- **It never ends anything by itself.** The host raises `edubotics:close-requested` in the page and reads `preventDefault()`: taken, or not. `StationCloseGuard.jsx` takes it on every page of the app's window, the login too, asks only what is true for the arm (`armMayFall`; that it would fall on the tower only while the robot's word is `back`; nothing for an arm that is limp or another account's), sends `POST /host/close`, and the station says `close` once nothing of the robot runs.
- **The page does not take it when it knows the station to be silent**, and a page that crashed, hangs (`PAGE_ANSWER_S`) or is not there takes nothing: then the window asks in its own controls. That question has „Seite neu laden“: F5 is off, and this is the moment a student needs it.
- **It switches nothing off that „Stoppen“ does not**, and never leaves an arm without a word: its line stands under the question and while the window closes. A second X is no answer to a question, and the question stays until it is answered, whatever the station or the page do under it, **with its buttons where they are** (`Machine.question` holds them). **No click counts for `host.DEAF_S` after another panel has come**, also one with the same button (`Screen.is_the_panel_of`): the second one of a double click on „Abbrechen“ met „Erneut versuchen“, which ends a station. Where no robot can run and no arm is left there is no question.
- **The window stays until the station is gone**, with the reason on it, up to three minutes (155 s, 175 s for the last start's station); there is no way back once it was answered. The page's own request has the same bound (`CLOSING_MS`): a station that hangs answers none, and „wird beendet“ stood for ever.

## The end of a Windows session

- `WM_QUERYENDSESSION` is answered yes at once, with a reason Windows shows; the work is in `WM_ENDSESSION`, where Windows waits for us: `shutdown {reason: "session_end"}`, then `host.LOGOFF_S` for the station's process. The host asks to be told before its children (`SetProcessShutdownParameters`).
- **A setup program that wants our files (Restart Manager, `ENDSESSION_CLOSEAPP`) is told no at once.** An update of ours goes another way (C7-02); a yes that does not end costs its installer half a minute.

## The window and its browser (`app_window.py`)

- **The window is there before anything is asked of anybody**, and every panel is Windows' own controls (`texts_de.PANELS_DE`): none of them needs the browser that may be missing. What the page says of the same moment is said word for word (`test_host_session.py`).
- **One control is made for one address and closed for good.** A dead one is never revived and never sent anywhere else.
- **Locked before it gets its address, or it gets none** (`Control._lock`, the panel `unlocked`). It goes to its own origin alone, and **a document it asks for elsewhere is answered here, before the request leaves** (`Control._on_request`): a navigation that is only cancelled has already sent its request, and **cookies do not know ports**: without the rule every way out took the station's own session cookie to another server of 127.0.0.1 (7 of 7, run 51699759560). The rule is the wall, not the cookie's `SameSite=Strict`. It is asked for documents alone, by a call Microsoft has deprecated for frames of another origin; **what a page loads or frames without going anywhere is the station's `static.PAGE_POLICY`'s** (`native-station-front.md`), and neither wall may lean on the other: the Windows tests hold each with the other one taken away. **A handler that decides refuses first and takes it back** for what is ours: the browser takes no notice of an error in it, so one that fails before it has decided lets everything through. New windows are links for `external_links.target_of` (the rules of the cloud's `legal_links.py`, and the one PDF of the app, by name and never by address). No permission, no program of Windows, no download from elsewhere, no way for the page to call the host.
- **It is never waited for without a bound of ours**: WebView2 says nothing at all of a folder it cannot use, so the folder is written to first, and `app_window.BROWSER_S` bounds its first answer.
- **The browser stands where the student's window stands** (`jobs.hold_to`, for each new control; the order: `native-station-supervisor.md`): behind the arm's programs, whatever Chromium's graphics process asks for, and before other programs, or a page on a full PC does not hear „Stoppen“. A job's class is the one way that stays, since a process in it cannot change its own; the first job takes the browser and all it starts later, and what it had started already gets one each. They end nobody: a browser that is killed loses what the page had stored. A Windows that refuses costs a line in `host.log`. **Never one job for the window's own process instead**: whatever it starts would sit in there, and `os.startfile` (`external_links.py`) starts the student's own browser. With a process of its own for the window (C4-12c), which opens no links, that process can start in such a job, and `hold_to` goes.
- **SmartScreen is off** (`IsReputationCheckingRequired`): it sends addresses to Microsoft and asks for a notice to every user, and this window has one address, our own. The passwords, the forms, the history and the list of downloads of the last student are forgotten at the first control of a start; the page's own storage is `bootScrub.js`'s.
- **Crash dumps stay on the PC and are few** (`app_window.crash_dumps`; `IsCustomCrashReportingEnabled`): one may hold a picture of a class.
- **`fresh` goes along until the page has shown that it scrubbed, and never again in that start** (`session.Session.page_said`): the page's latch lies in its `sessionStorage`, which a new control does not have, so the same word twice signs out the student who works.
- Another program's `WEBVIEW2_*` variables are taken out of the environment: they move the profile and open ports. The lessons need such a port and make it for themselves in the test's own start (`native-phase4-lessons.md`); it is no reason to let one through here.

## The glue (`webview2_com.py`), and the way back

- **A mistake here is no exception: it ends the process.** So nothing is ever given back (there is no `Release`), nothing of ours is ever freed, **what a handler is handed is refused after its call** unless `Object.keep` was asked for, and no number is typed: `webview2_api.py` is made by `stage_host.py --api` out of Microsoft's description and held to their C header. What stays behind is 0.12 MB after ten reopened windows (run 51704181549). Never add a `Release`, a `__del__` or a number by hand. Another thread is refused. On Windows `ctypes` makes an ordinary error of an access violation inside a call of ours, and it ends the process all the same.
- **Nothing but `app_window.py` imports it**, and what the rest of the host knows of the window is the list in `host.py`'s docstring, held equal for the real one and the stand-in. That is the way back to a C# window (its trigger is in `docs/decisions/D-20261225-window-through-com.md`) and the seam at which C4-12c puts the window into a process of its own: no tenth call without need.
- Microsoft's loader comes out of the archive `webview2.pin` names by its hash; their licence goes with it (`stage_host.py`) and stands beside the table made of their description (`native/host/edubotics_host/webview2_api.LICENSE.txt`), which keeps Microsoft's notice and holds nothing of ours (`licensing.md`).
- `tools/fake_webview2.py` builds its objects without the glue, so a mistake cannot cancel itself out, and writes down what the real browser would end the process for: another thread, a `Release`, an object that was only lent, a wrong answer to `QueryInterface`, a text nobody freed. A new mistake that kills goes into it first (`test_the_stand_in_sees_the_mistakes_that_kill`).

## Its end, for whoever started it

- **Exit 0 and 3 have said what there was to say; any other code is an end nobody spoke of** (`__main__.py`): the launcher then says one sentence and offers to open the app again, never by itself (`native-packaging.md`). The next start waits for the station and writes into `host.log` that the last window did not come to its own end (`HostLock.last_ended_badly`) and the crash report `faulthandler` wrote, which on Windows also names errors that were caught; the student reads of it only what they wait for.
- **No address, no key and no event's text in a line of the log.** `host.log` goes through `protokoll.py`'s rules.
- Links are opened by `os.startfile` in `external_links.py` alone, the fence's one exception (`test_spawn_child.py`), and never on the window's thread.
