---
paths:
  - "native/tests/e2e/**"
  - "native/tests/test_phase4_*.py"
  - "native/tests/test_full_pc_judges.py"
  - "native/tests/tools/beat_path.py"
  - "native/tests/tools/full_pc.py"
  - "native/tests/tools/kit_camera.py"
  - "native/tests/tools/lesson_code.py"
  - "native/tests/tools/lesson_rig.py"
  - "native/tests/tools/lesson_takes.py"
  - "native/tests/tools/pc_looks.py"
  - "native/tests/tools/lessons.py"
  - "native/tests/tools/student_build.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/engine/edubotics_robot/arm_bridge/heartbeat.py"
  - "native/engine/edubotics_station/static.py"
  - "native/engine/edubotics_station/texts_de.py"
  - "native/tests/tools/host_windows_rig.py"
  - "native/tests/tools/robot_stand.py"
  - "native/tests/tools/station_rig.py"
  - "native/devboard/edubotics_devboard/serial_line.py"
  - "native/tests/tools/capture_rig.py"
  - "native/tests/tools/calibrations.py"
  - "physical_ai_tools/physical_ai_server/test/loopback_hub.py"
  - "native/tests/tools/studio_lesson.py"
  - "native/tests/tools/text_programs.py"
---

# native-phase4-lessons

_Spec C, C4-12b: whole lessons through the real page, station, robot tier, arm link and capture process, in Chromium and on Windows in the app's own window. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Who knows what is true

- **The page is never asked whether it is right.** `e2e/phase4.spec.mjs` has only the page; `lesson_rig.py` has the PC and answers what is so: how the SERVOS stand, whether the board hears somebody, when the camera made picture number n, what LeRobot reads off the disk, who is left. A step compares the two. „Aktiv“ on a card, a picture that is there and a toast prove nothing by themselves.
- **A picture has a number, the drawn arm has joints.** `kit_camera.py` writes the count into every picture (20 squares above the tags, read again from the tile and from a recorded take), so a tile that stands, that goes back or that is late is red. The drawn arm is read off the model at the moment three.js has drawn it, and each pose must be one the servos had in the last 1.5 s. Before anybody moves the arm the drawn one has to stand as it does: until the first joints arrive the page draws it at 0, 0, 0, 0, 0 and says „Wartet auf Gelenkdaten …“. **No picture of a running tile is older than 2 s: that is a promise to the pupil, who moves a hand and looks. The first one of a tile that was just opened only has to be made after that** (`shows`, `opened`): how long it takes is the PC's, and an empty tile has 8 s. How old they were stands beside every lesson that looks at them.
- **What the page showed, and when, the page writes down itself** (`lesson.mjs::lookIn`, `sees`: each tile's pictures, when it had none, „REC“ and what is „gespeichert“, how long it stood still). The test reads that afterwards. On a full PC it heard of a picture up to twenty seconds late, and called the page old for it. An act („Trotzdem schließen“, the end in the middle of a take) goes by what the page shows then, whichever take that is, and is judged by what was saved until then.
- **The policy that ships is the policy** (`static.PAGE_POLICY`). The build gets cloud addresses under `.invalid`, and Playwright answers them inside the browser. Whatever the policy refused, and whatever the page asked the cloud for that `aCloud` does not know, makes the lesson red: an unknown request is a new duty of the page, to be answered as the cloud would.
- **Every lesson has a PC of its own** and ends with nobody left of it. What a lesson costs is mostly the start (10 s) and what it is about; the arm check alone takes 20 poses, so it is one lesson, and the others begin with a kit that was measured (`--measured`: `calibrations.an_arm_check`, the real solver's record).
- **A pupil's program moves the arm** (`a lesson`): a click in the camera's picture, a program that goes there and home, „Stopp“ of the editor on the way, the next program. Where the fingertips were, beside the place and above the table, is asked of the servos and of the kit as it IS (`kit_camera.nearest_mm`), never of what the product has measured of it.

## The doubles

- Spec B's soft board with its simulated servos, the capture process' camera, the Hub on this PC: the ones other suites use. New are two. `kit_camera.py` is the camera over the kit: the calibration's own fixture seen through its own lens, with the target at the arm's hand where the servos have it, and a camera's noise, or the recorder says rightly that the picture stands. **The leader is a real one as far as a simulated one goes** (`robot_stand.py::Leader`): its servos are on a line of their own and lie in their holder until somebody takes them (`lesson_rig.py::does_lead`), the arm link reads them, and what makes the arm follow is what a student presses: „Roboter aktivieren“, and the leader's switch in Roboter Studio. Whether it follows is asked of the servos.
- **A class that writes code has a cube on its mat** (`lesson_code.py`, the rig's `--code`): the claw's servo stops at it (`studio_lesson.Mat`), and the claw is where this kit has it, so a cube is taken because the product knows its kit. Asked is what the claw did, and which line was lit then. On Windows the programs run in the product's sandbox, laid out for the test as the installer does it; elsewhere the tier serves them itself (`text_programs.py`), without the wall. What the wall keeps a program from is `native-sandbox.md`'s, not a lesson's.
- The rig reaches into the station's children only through `station_rig.STATION`'s values, before their boot. Nothing of the page, the station, the bridge, the recorder or the calibration is replaced.

- **`full_pc.py` gives the PC other things to do** (`test_phase4_full_pc.py`): `ordinary` (a video in a browser, an update), beside which every lesson has to come through. A model: no school's PC has been measured. A harder load is no bar (owner, 2026-12-27). **The made-up camera costs next to nothing, as a real one does** (`kit_camera.py`: finished pictures, drawn anew only where the arm stands): it took more than a processor once, and the lessons told that as the product's. The test's own share stands beside each number: the robot has a process of its own above the load (`robot_stand.Apart`), at the end of a serial line (`serial_line.Line`: pyserial's own port of the system, a named pipe on Windows), never of a network's, and says how long it was blind; a bare small program tells what gap nobody could have avoided. The load and the list of processes have one too (`full_pc.Beside`): in the process that played the robot they made the board deaf for half a second, and a piece of a motion counted as lost. **Nothing of a test runs in the robot tier while a gap is measured**: `faulthandler.dump_traceback_later` waits for its own thread with Python's one lock in its hand, and the run that had it there showed gaps of 12 to 26 s which say nothing of the product. By hand on a PC others work at: `EDUBOTICS_E2E_LIGHTLY`, or their tests turn red.
- **A robot tier that stands still alone** (`lesson_rig.py::does_freezes_the_tier`, a suspended process): a program goes to the board one second at a time, so the arm has mostly come to rest before the board's second is up, and the board has nothing to stop. What keeps it from setting off again when the tier wakes is `heartbeat.py::Heartbeat.beat` and the rail (`native-arm-bridge.md`); the two lessons hold it for the arm check between two poses and for a student's program.

## Measuring a gap

- **After every lesson the board is asked for its longest time without a heartbeat, and one second is red** (`lesson.mjs`, `lesson_rig.py::does_alone`), also when the window went in the middle. **It counts up to now**: a heartbeat that never comes back is no small gap. Whoever tells the app to let go of the arm („Stoppen“, the end of the window) asks `lesson_rig.py::does_lets_go` right before it, which is red when nobody was there any more; a lesson that forgets it is red. What the rig itself froze is taken off, and nothing else.
- **Every lesson, a green one too, notes who had the processors and the disk in its longest gap, and in all of it** (`pc_looks.py`, `lesson_rig.py::does_worked`), how late the test itself was woken, and **on which part of a heartbeat's way that gap arose** (`beat_path.py`: five hands in two processes, and in each a thread that only sleeps): a gap of 0.96 s in a green one could not be explained afterwards, because nothing was left of it. The notes are hooked in before the two processes' own start and write a line only after a gap.
- **The test's own programs go above the load** (`lesson.mjs`, `lesson_rig.py::main`): whoever looks and clicks is no program of this PC. At the ordinary priority they were woken up to 3.4 s late beside an ordinary load, and the page waited with them: because the lesson plays the cloud, the browser holds each of the page's requests, those to the station too, until the test lets it go. The page then said „EduBotics antwortet nicht mehr“ and did not take the X; in a school nothing sits in between. On the same five PCs 16 of 50 lessons were red without it and 1 of 50 with it (run 52249769063).
- **A lesson counts when it was held**: Playwright ends well with `test.skip(true, …)` and with `test.fail()`, `lessons.held` does not.
- **A measuring is shown gaps that somebody makes before it is believed**: a read that blocks, Python's lock held, the process stopped from outside, everything stopped. If two of them look alike in what it prints, it cannot say which it saw. A watch in the arm link (`faulthandler`, armed anew ten times a second) made hangs itself and was read as a finding.
- **A stack does not say whether a thread waits in a call or for Python's lock behind it**: the line is the same. The JSON of the program py-spy says who has the lock; its readable words do not when that thread waits.
- **The clearest sign is a thread that only sleeps**, in the process in question and in one that does nothing else: late in both, it was the PC.

## The runs

- **A lesson is a test of this suite** (`test_phase4_*.py`, `lessons.held`), so the proof deals it to a part like every file and no workflow changes. A file names its lessons in `LESSONS`; `test_phase4_lesson.py` holds that every lesson of the spec is some file's.
- **On Windows the lesson is held in the app** (`lesson_rig.Window`): the real host started as a click starts it, its real window, its WebView2, which Playwright reaches over the browser's own port for developer tools. **That port is the rig's alone, never the product's.** The host takes every `WEBVIEW2_*` out of its environment (`native-host.md`), or any program could open the student's page to itself; the rig, which starts the host with its own first lines, hands it a copy to clear. Nobody loosens the host for a lesson, and nobody takes the clearing out because a lesson goes on without it. The X is a real WM_CLOSE, the logoff the two messages Windows sends. Elsewhere the same spec plays the host's part on the station's channel (`Station.closes`, `logs_off`, `dies`).
- By hand: `npm ci` in `native/tests/e2e` and in `physical_ai_manager`, then `pytest native/tests/test_phase4_lesson.py`; where there is no Chrome, `lesson.mjs::given`'s `BROWSER` names another browser.
- **What the page says of the arm after „Stoppen“ is asked of the servos**: today the motors stay on and the board lets go within minutes (`texts_de.ARM_DE`, `STATION_STOP_*`). C5-04 lays the arm down and switches them off: `stops` turns red on that day, and the sentences change with it.
