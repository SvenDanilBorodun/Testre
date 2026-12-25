---
paths:
  - "native/capture/edubotics_capture/**"
  - "native/engine/edubotics_robot/capture_ingest.py"
  - "native/engine/edubotics_proc/ingest_handshake.py"
  - "native/engine/edubotics_proc/crash_report.py"
  - "native/engine/edubotics_station/capture_adapter.py"
  - "native/engine/edubotics_station/camera_pictures.py"
  - "native/packaging/requirements-capture.in"
  - "native/packaging/requirements-capture.win.lock"
  - "native/tests/test_capture_*.py"
  - "native/tests/test_camera_pictures.py"
  - "native/tests/test_system_scene_profile.py"
  - "native/tests/tools/fake_pc.py"
  - "native/tests/tools/capture_rig.py"
  - "robotis_ai_setup/tests/test_mf_devices.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "robotis_ai_setup/docker/open_manipulator/scene_split.py"
  - "native/packaging/stage_base.ps1"
  - "native/bench/unmeasured.json"
  - "native/engine/edubotics_station/supervisor.py"
  - "native/engine/edubotics_station/kit_state.py"
  - "native/engine/edubotics_station/system_api.py"
  - "native/engine/edubotics_proc/net.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/utils/platform_compat.py"
  - "native/bench/CAMERAS.md"
  - "robotis_ai_setup/gui/app/camera_bridge.py"
  - "robotis_ai_setup/gui/app/win_camera.py"
  - "robotis_ai_setup/gui/app/capture_clock.py"
  - "robotis_ai_setup/gui/app/scene_split.py"
  - "robotis_ai_setup/docker/open_manipulator/camera_ingest_node.py"
  - "robotis_ai_setup/tests/test_scene_capture_owner_guard.py"
  - "robotis_ai_setup/tests/test_capture_clock.py"
---

# native-capture

_Spec C, C4-10 and C4-10b: the native app's capture process and the robot tier's camera ingest: which OpenCV, which camera has which role, who has a camera open, what a picture must be, who may send and receive pictures. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

Two faults would be the worst: a picture of a classroom that goes where it should not, and a camera shown or recorded in another camera's role. A change here is judged by them first.

## The process (`edubotics_capture/__main__.py`, `ops.py`)

- **One process for the life of the app, one OpenCV of its own.** `stage_base.ps1` makes an interpreter folder (`capture_adapter.FOLDER`) whose `python313._pth` names the standard library, the capture site and the import roots, nothing of the engine's. `opencv.check` proves it before a camera is asked for anything: one distribution each for `cv2` and `numpy`, the lock's versions, Media Foundation **built in** (`isBackendBuiltIn`; `getBackends()` names it in the engine's headless build as well, measured). What it takes from the engine and from `gui/app` (`today.py`) imports nothing but the standard library, numpy and OpenCV (`test_capture_sites.py`).
- **It stays when it can open no camera**: `state {opens: false, code, message}`, and every camera route answers 503 with that sentence. „Media Feature Pack“ is said only when Windows' own DLLs are missing; an OpenCV that does not load is a broken installation.
- **Nothing on the control channel waits for a camera or for Windows** (`ops.Operations`): a question has a thread of its own and a second one that says `working` as long as the first does not hang (the station waits for a sign of life, not for the end). The robot's environment comes first: `bridge_start` ends every preview and cuts a probe off (`stopped`), which judges nothing then; the station stores no profile for it. A probe pauses the previews and gives them back.
- **A call that hangs in a driver ends with the process and by nothing else.** Every call is counted in awake seconds against its own bound: `cameras.HUNG_S`, and `cameras.OPEN_HUNG_S` for an open, since users report 40 s and more (twice that, by the owner's rule; never one PC's number). A role without its first picture is said to be opening from `bridge.OPENS_S` on, any open past `cameras.SLOW_OPEN_S` in the Protokoll. The process ends itself (exit 7) only when no other camera works or may work: **„works“ is pictures that flow** (`bridge.Seat.may_work`): they have come for `bridge.DELIVERS_S` without a pause their reader calls a silence, in the last `bridge.TRIED_S`, or a try begun in that time is not over, which is waited for to its end. The first try begins that time (Windows' list may take longer than it), and **the first `bridge.TRIES` of a lesson are always waited for, with the pause between them**: a camera may need the second in every process anew, and one too many ends by itself. Nothing sets that count back. The word is worked out when it is asked for, never stored. Never „is being opened“ and the age of the last picture, between which lie the first read and the tower's first twenty pictures: the process ended just after an open of 40 s, in every process anew. And neither one picture nor a plug that went and came begins the time anew: then a camera that never works keeps the hung one from coming back for the whole lesson. `test_capture_may_work.py` holds both sides over whole lives; a new case goes in there first. Whoever judges a picture's age counts it from the moment there could be one, and `Seat.gives` alone says that a camera streams, after the time of its picture. The watch takes no lock and asks nobody who could hang.
- **How a camera is, is judged by its last good picture** (`Bridge._judge`), never by its thread's last word: a thread that hangs says nothing any more. Bad news of the thread stands at once, „streams“ only while pictures come, and `bridge.UNSENT` when they do not get to the robot.
- **OpenCV's hardware transforms are off** (`opencv.TRANSFORMS`), written before its library is loaded: later it does not see it.
- **No picture leaves the process but over its two ways** (the ingest, the previews' pipe): none in a log line, a file, an error text, nor in Windows' crash report. That guard (`crash_report.keep_memory_out`) is every process's that holds pictures: this one, the station, the robot tier, the Daten sidecar. An event that fails is logged by its name and the error's type, since `bridge_start` carries the preamble.

## Which camera has which role (`mf_devices.py`, `roles.py`, `watch.py`, `cameras.py`)

- **A camera is one plugging-in: its symbolic link and its time of arrival**, never a position and never a link alone. Without a serial number a link comes from the socket: two of one model that change sockets come back under each other's. The kit's entry has both and `sure`, how much is known (`roles.py`'s docstring is the table). Whoever is under that link and time is that camera.
- **The student's newest choice always wins**: an entry whose plugging-in is there is that camera, whatever was believed before. A choice names a camera the page showed, by the plugging-in of that scan; one that was changed since is refused (409), and so is every choice while a lesson runs, or the page would show another camera than the recording has. What the capture process finds out (`camera_is`) names the plugging-in it is about, and changes no entry of another one (`kit_state.with_camera`).
- **What is missing proves nothing, and never by being equal to another missing thing.** The time of arrival stays as Windows gave it (`Device.arrived`, 0 for none); that it is from before Windows' start is a word of its own (`Device.is_from_before`), since who was plugged in where while the PC was off nobody saw. Such a time or none is proof only in the process that heard the choice, while it sees the camera there (`Roles._is_proven`); a choice comes from the station under its own word (`roles` with `chosen`, `supervisor.tell_the_cameras`), because neither the page's list nor the kit is one. Without the times of all cameras with a cable no look around an open can be believed: `cameras.UNTIMED`, nothing opens. A camera without VID, PID or name is found only under its own link.
- **A plugging-in that is over is looked for by its model.** The only one of its model is the one that is missing, in whatever socket and however its plug bounces: the V1's two come back by themselves. With a second one ever seen only proof counts, and a quick return is none: it may be the other one, out of the hand. Serial numbers count once two were seen side by side with numbers that differ, and never again for a model where they did not. Else the role is `nobody`'s: nothing is opened, the entry stays in the kit, the page shows no camera for it and says why, over a stop, a start and a new app, until the student assigns. A start with such a role says so.
- **`test_capture_worlds.py` is the oracle**: whole lives of a PC, written from what the rules promise and not from how they do it. A new case goes into the world first.
- **What nobody can see**, by decision accepted: another one of a model of which two were never seen is taken for the one that is missing; and two of one model that changed places while the PC slept, when Windows keeps their old times (Windows' ordinary „Herunterfahren“ is such a sleep; bench B27). With two of one model the page says at the assignment that they cannot be told apart. The V1's two are of two models.
- **One thread asks Windows for the list, for the life of the app** (`watch.Watch`). A list Windows did not give is not an empty one. A role the kit does not use (the wrist's, switched off) is known all the same, or its camera would be taken for the scene's.
- **OpenCV opens by position**, so `Cameras.open` looks, opens and looks again; only between two equal looks was the position that camera's. Nothing else in the process opens a camera, and none is ever open twice (`Cameras._claim`, which waits for whoever has it until that one hangs).

## What a picture must be (`edubotics_capture/bridge.py`, `picture.py`, `backend.py`)

- **A 640 × 480 JPEG of a camera is sent byte for byte.** Another size or format is decoded, cut to 4:3, resized and encoded once at `CAPTURE_JPEG_QUALITY` (held to the recording's CRF by `test_capture_quality_follows_profile.py`). The two exceptions change no bit of the picture: `picture.plain` puts the standard's Huffman tables in where a webcam left them out, and takes every segment out that no decoder needs (EXIF, whose orientation a browser follows and the recorder does not; comments; what a maker writes there).
- **Every picture is judged twice**: whole, of its size and ONE picture (`picture.is_whole`: no marker inside its scan but restart markers in their order) at the read and before it is sent. The ingest judges it again, and the recorder's own OpenCV reads it at an eighth of its size, once for each header (`NativeCameraIngest._reads`): one that cannot be read would end the whole recording, and in a baseline picture only the header decides that. Never read every one there: it was a tenth of a core on a fast Mac, in the process of the arm. What is refused, too old (`bridge.STALE_NS`) or missed is counted and never ends anything; a reason is in the log when it is met first (`bridge.Refusals`). **A picture damaged inside is counted and published**: a lost piece leaves one that can be read, partly grey or shifted. The ingest looks into one picture a second of each camera with the engine's own FFmpeg (`capture_ingest._is_sound`; not into the scene's under the tower profile, which is made here), because it is the process of the arm. Whether such pictures are left out is the owner's question after bench B6.
- **After a stand still no picture from before it goes on** (`Camera.read`, every camera): OpenCV and the driver kept some, and they would get the stamp of now. The PC stops inside a read as a rule, so no count and no pause between two reads finds them; a picture's own time does: Media Foundation's went on since the last one, by more than `cameras.STALE_NS` less than ours. A clock that stands or goes back says nothing, and `cameras.KEPT` pictures at most are thrown away, so a clock that is worth nothing never costs the camera. Never bound this by seconds: a PC is busy after it stood still, and an old one came through.
- **A read thread reads, stamps and checks, nothing else.** The stamp is `capture_clock_ns()` right after the read; Media Foundation's own time is a line in the log. What costs time takes the newest item of a `Mailbox`.
- **Silent is 3 s without a good picture; before the first one 10 s AND two failed reads**, for every camera, the tower's verifier and probe included (`bridge.Verifier`): one read of a silent camera already waits 10 s. **A tower that streamed is silent after `scene_split.SILENCE_S`, believed at the second look of its timer (2.5 to 3 s after its last picture), and a picture in the hand never is one, however late it comes**: a PC that stood still for two seconds had its tower closed with the next picture there. The doubt goes by the picture it began after, so standing still again and again closes nothing. A tower that is not plugged in is waited for second by second; the back-off is for one that is there and does not work.
- **Only `win_camera` sets a property of a camera** (guard G10 scans this process too). `ROLE_OPEN_PARAMS` asks Media Foundation for nothing: 640 × 480 at 30 is what it chooses, and asking costs 12 s. `backend.open_source` is the seam for another reader (C4-10c).
- `gui/app`'s modules run from where they lie until C7-06. What this process needs of them is a class attribute, a method or an argument whose default is the WSL GUI's behaviour; their own tests stay unedited.
- `DARK_LUMA` waits for its bench (`native/bench/unmeasured.json`); every row only a real camera can show is in `native/bench/CAMERAS.md`.

## Who gets pictures, and from whom

- **Both ends of a camera's connection prove that they know the tier's preamble, and it never crosses the wire** (`ingest_handshake.py`): the port is on 127.0.0.1, which every account reaches, and a tier that dies frees it at once, so the camera's side must know its listener as well. Before that, 32 random bytes leave. Never replace it by sending the preamble first.
- **The ingest** (`capture_ingest.py::NativeCameraIngest`) is the arm container's node on a listener of `net.listen_exclusive`; no error of one connection ends it. **One thread serves every connection that has proved nothing**, at most `STRANGERS_MAX` of them, and closes them itself; only a camera gets a thread. No error ends it (`_start_over`), or no camera would get in for the rest of the lesson. Never end one thread's wait by another's `shutdown`: Windows need not wake it, and a hundred strangers were a hundred threads beside the arm. A proven connection has no idle limit. **Nothing is loaded once it listens** (`test_capture_ingest.py`): on Windows a library that loads waits for as long as any thread stands in a read of a standard handle, and the first picture did load two (`platform_compat.own_stdin` is the other half of that rule, `hf-token.md`). A tier whose ingest does not start is ready all the same, without an `ingest_port` and with a German line. A tier without a preamble takes no pictures.
- **A preview** goes over an inherited pipe: the preview's number and a JPEG; the number alone is its end, since on the control channel it would overtake the last picture. A camera that fell silent ends with a black one: a browser keeps the last picture on the page. `camera_pictures.Pictures` shares one camera between pages, lets the oldest of `VIEWS_MAX` give way, tells the process one line when somebody begins to look and one when nobody does any more, and ends a view with its connection. No preview while the environment runs.
- **The sentences are this package's** (`edubotics_capture/texts_de.py`) and `camera_bridge`'s for the tower's probe; the station passes them on and holds no copy (`test_system_scene_profile.py`).
