---
paths:
  - "physical_ai_tools/physical_ai_manager/src/utils/piMode.js"
  - "physical_ai_tools/physical_ai_manager/src/utils/pageHost.js"
  - "physical_ai_tools/physical_ai_manager/src/utils/authGate.js"
  - "physical_ai_tools/physical_ai_manager/src/utils/__tests__/piMode.station.test.js"
  - "physical_ai_tools/physical_ai_manager/src/__tests__/StudentApp.station.test.jsx"
  - "physical_ai_tools/physical_ai_manager/src/components/System/**"
  - "physical_ai_tools/physical_ai_manager/src/components/ArmFalls/**"
  - "physical_ai_tools/physical_ai_manager/src/pages/SystemPage.js"
  - "physical_ai_tools/physical_ai_manager/src/pages/__tests__/SystemPage.station.test.jsx"
  - "physical_ai_tools/physical_ai_manager/src/pages/__tests__/stationAnswers.fixtures.json"
  - "physical_ai_tools/physical_ai_manager/src/pages/__tests__/stationCalibrations.fixtures.json"
  - "physical_ai_tools/physical_ai_manager/src/components/Workshop/StationLeaderToggle.jsx"
  - "physical_ai_tools/physical_ai_manager/src/components/Workshop/__tests__/LeaderToggle.station.test.jsx"
  - "physical_ai_tools/physical_ai_manager/src/components/Workshop/__tests__/LeaderToggle.hosts.test.jsx"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "physical_ai_tools/physical_ai_manager/src/components/StationCloseGuard.jsx"
  - "physical_ai_tools/physical_ai_manager/src/pages/__tests__/SystemPage.cameraRoles.test.jsx"
  - "physical_ai_tools/physical_ai_manager/src/components/sucher/sucher.css"
  - "physical_ai_tools/physical_ai_manager/src/StudentApp.js"
  - "physical_ai_tools/physical_ai_manager/src/components/PiUpdateGate.jsx"
  - "physical_ai_tools/physical_ai_manager/src/components/StartupGate.js"
  - "physical_ai_tools/physical_ai_manager/src/components/HeartbeatStatus.js"
  - "physical_ai_tools/physical_ai_manager/src/components/Home/HealthCard.jsx"
  - "physical_ai_tools/physical_ai_manager/src/components/Workshop/LeaderToggle.jsx"
  - "physical_ai_tools/physical_ai_manager/src/components/Workshop/teach/TeachOverlay.jsx"
  - "physical_ai_tools/physical_ai_manager/src/hooks/useRsBridgeStatus.js"
  - "physical_ai_tools/physical_ai_manager/src/pages/RecordPage.js"
  - "physical_ai_tools/physical_ai_manager/src/utils/robotLocality.js"
  - "native/engine/edubotics_station/supervisor.py"
  - "native/engine/edubotics_station/system_api.py"
---

# react-station-pages

_Spec C, C4-08b: the page in the native app's window. Which of the four hosts a page is, what a marker without an answer means, the System tab of a Windows PC, a refusal's place, the arm under power. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Four hosts, two questions (`utils/piMode.js`)

- **`piMode` means a robot behind a network others share** (the robot login, the encrypted token, `robotIsRemote`), **`systemHost` a page that sets the robot up itself** (the System tab, `/api/system` as control bridge, the sentences that name that tab). An Orange Pi and an iPad at a station are both; the native app's window (`stationMode`: the marker `{"pi": false, "station": "windows"}` on a loopback page) is `systemHost` alone; today's Windows window and the teacher web are neither. A new place that asks for the host asks one of these questions, never „is it a Pi?".
- A component takes `{ piMode, systemHost = piMode }` from `usePiMode()`: a test's stand-in that knows only `piMode` then stays the Pi or the Windows page it was, which is how the old hosts' tests prove that nothing changed for them.
- **The app's window is told what it is** (`piMode.js::readHostBlock`, a data block the station writes into the page it serves), so it knows it in its first picture and asks nobody. Everything below about a marker is for a page without that block.
- **Only an answer makes the app's window the old Windows page.** Where that window can be (`pageHost.js::mayBeStationPage`: a loopback page with a port of its own), a network error, a timeout, a body cut off or any status but 200 and 404 is asked again with the agent's back-off, and `piModeResolved` stays false. The old product may run on the same PC: its bridge on `http://localhost:8769` answers a GET to every page, so this one would show the state of another product's robot beside a switch that is refused (it takes a POST from its own page on port 80 alone). On `http://localhost/` a marker that fails still resolves at once, as it always did, or every school PC would wait.
- `StudentApp` opens the System tab there without a login (`authGate.js`'s `stationLocal`) and nothing else; `StartupGate` never covers it.

## The System tab on a Windows PC (`pages/SystemPage.js`)

- **`onWindows` chooses the words, `components/System/stationModel.js::readStation` what is so.** Every part of `/status` can be missing (an older station) or hold what nobody knows yet, and this tab is where a student would repair it: nothing in the model throws, an unknown code gets the station's own sentence or a neutral one, never a promise. The station's sentences are shown as they are. The Pi's page is held to a snapshot the page before station mode wrote (`SystemPage.station.test.jsx`): never write those entries anew with today's code; a sentence that changes there on purpose is changed in them by hand, that sentence alone. Two of them see each piece of text by itself: a sentence cut in two by `{…}` is placed otherwise by a browser, which serialised HTML does not show.
- `ENVIRONMENT_DE` has every phase of `edubotics_station/supervisor.py`, and `stationAnswers.fixtures.json`, recorded from the real station, every key of `/status`; both are held to the Python source. A key or a phase the station gains is red there first.
- **How something ended is the station's to say, never the page's to remember**: `last_end` (a start, or what it brought up, until the next start), `last_reset`, `scene_camera_hint` (why the tower's switch went off, while the camera it was said of has the scene's place) and `arm.warning`, each with its age or for exactly as long as it is true. So a change of the tab, a reload, a second window and a crash nobody clicked all show the same. `refuse` asks `/status` first and keeps only what is no such end („Ein anderer Vorgang läuft gerade“), in the card whose control was pressed, until the next press; a toast is gone after six seconds. Success is a toast. The Pi keeps its toasts. A new answer whose loss costs something gets a key in `/status`, and joins `isSaidByStation`.
- **Where a hand is at risk it stands above every tab, and before any login** (`components/ArmFalls/ArmWarning.jsx`): the station's `arm.warning`, taken back by nobody but the station. Only its silence is the page's to say: after `SILENT_AFTER_MS` without an answer from a station whose environment ran, since the arm's process ends with it. Nothing may lie on its words: a toast stands below it, and a login that is higher than the rest of the window scrolls there (`sucher.css`).
- **`usable` is the one word for an arm that works** (`stationModel.js::armOf`), and every sentence, the pill, the cables' help and the way to the Aufnahme ask it: an arm can be plugged in, have a port, and be the wrong one, not set up or newer than the app. `absent` is no fault of an arm.
- **A silent station claims no state**: neither „läuft" nor „gestoppt", and no word that it comes back by itself: a station that was replaced answers this window 401 for good.
- **The state comes from the station, not from the click**: after a reload in the middle of a start the button is still shut and the word still „startet"; a click counts only until the station's next word. „Stoppen" ends a start on its way, so it stays open then, and while the arm may be under power without any environment.
- **The arms' card always has a Leader well, and a kit without a leader is whole** (owner R6): the pill follows what is usable, its colour `hardware_ready`; `leader_absent` is never a fault. Until a leader works the card says to whoever plugs one in which supply is its own and that the follower's 12 V destroys it (`STATION_DE.leaderSupply`). Swapped arms are said once, in red (`readStation().swapped`), and in neither well: a hand goes to the plugs next.
- **Whether the arm can fall is `arm.torqued`, unknown counts as yes** (`ArmFallsDialog.jsx::armMayFall`), never the arm link's process, which lives beside a limp arm too; every other host keeps `armContainerRunning`. **No press on a station switches the motors off, „Stoppen" and the reset neither** (until C5-04 lays the arm down): afterwards nobody holds it, and the board lets go by itself within minutes. So nothing here says „beim Stoppen wird der Arm weich": whoever holds it only then lets go of a stiff arm that falls later. `STATION_ARM_DE`, `STATION_RESET_DE`, `STATION_STOP_*` and `CLOSE_DE.running` are the sentences that are true.
- **A station's camera list begins with what the station knows at that moment** (`handleScanCameras` asks `/status` first), never with a role picked of an earlier list: a camera that was moved has another link, and under a link that stayed there may be another one of its model. A search whose `/status` fails is a search that failed, and while one runs nothing is picked or saved. One that is not in the list keeps its role unless one in the list has taken it, since each role is given once. **The time of its list goes back with each camera** (`arrived`): the station takes no choice without it. The Pi's page keeps every role it ever showed, as in schools (`SystemPage.cameraRoles.test.jsx`).
- **`capture.message` is shown whenever there is one**, beside a camera that works too (too little light, no MJPG, a role found again in another socket); the answer to a press that says the same stands alone.
- **The X of the window is taken by `components/StationCloseGuard.jsx`**, on every page of it and before any login (`native-host.md`).
- **„Frühere EduBotics-Version" stands above every card** while the station has something to say of the earlier product (`stationModel.js::earlierOf`), in the station's own sentences, each line a paragraph; never on a page of another device, whose „Verstanden" would be for an account that is not its own.
- **„Handgelenk-Kamera" is the station's** (`POST /wrist-camera`; C5-01): shown only where `/status` names it, frozen for a student's session as the tower's switch is, and the role list follows it. While it is off the page sends no wrist camera along, and the station keeps the one it knows.
- **The leader's switch announces a movement and shows it** (`components/Workshop/StationLeaderToggle.jsx`; `LeaderToggle.jsx` takes it for `stationMode`, every other host keeps its own switch, held to a snapshot): five seconds with „Jetzt fahren“ and „Abbrechen“, then the station's own words of the way with „Stopp“, until the station says that the arm follows. **It never counts down to that**: „folgt dem Leader“ is the arm link's word, at once where the way is skipped. A refusal stands beside the switch until the next press.
- **„Leader prüfen“ reads and moves nothing** (the arms' card; `POST /leader/check`): offered while the arm link has a leader, a broken one too (`stationModel.js::armOf`'s `connected`).
- What is not here yet: the two refusals of „Stoppen" that ask about the tower (C5-04), an update and the firmware (C7-02), a page of another device (C7-03).
