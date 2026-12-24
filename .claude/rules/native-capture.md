---
paths:
  - "native/capture/edubotics_capture/**"
  - "native/engine/edubotics_robot/capture_ingest.py"
  - "native/engine/edubotics_proc/ingest_handshake.py"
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
  - "native/packaging/stage_base.ps1"
  - "native/bench/unmeasured.json"
  - "native/engine/edubotics_station/supervisor.py"
  - "native/engine/edubotics_station/kit_state.py"
  - "native/engine/edubotics_station/system_api.py"
  - "native/engine/edubotics_proc/net.py"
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
- **Nothing on the control channel waits for a camera.** A question has a thread of its own and says `working` at each step (the station waits for a sign of life, not for the end: a probe takes up to 70 s). The robot's environment comes first: `bridge_start` ends every preview and cuts a probe off (`stopped`), which judges nothing then; the station stores no profile for it. A probe pauses the previews and gives them back.
- **A call that hangs in a driver ends with the process and by nothing else.** Every call is counted in awake seconds (`cameras.HUNG_S`). The process ends itself (exit 7) only when no other camera delivers: a lesson keeps the camera that works.
- **No picture leaves the process but over its two ways** (the ingest, the previews' pipe): none in a log line, a file, an error text, nor in Windows' crash report (`WerSetFlags`). An event that fails is logged by its name and the error's type, since `bridge_start` carries the preamble.

## Which camera has which role (`mf_devices.py`, `roles.py`, `cameras.py`)

- **A role is bound to Media Foundation's symbolic link, never to a position.** OpenCV opens by position, so `Cameras.open` looks, opens and looks again; only between two equal looks (the time of arrival included) was the position that camera's. Nothing else in the process opens a camera, and none is ever open twice (`Cameras._claim`).
- **A link that is there again is not enough.** Without a serial number it comes from the socket: two of one kind that change sockets come back under each other's links. `Roles` has one rule for each kind: the ONE that is missing is the ONE that came. Else every role that lost its camera is `UNSURE`: nothing is opened, the kit forgets it, the student assigns it again. A camera that stood beside the lost one is never it. What was seen outlives a robot tier; only the student's own new choice begins anew. `test_capture_roles.py` walks it at random against a simulated PC that knows the truth.
- **Two things nobody can see**, by decision accepted: two of one kind swapped while the app was off, and another one of the kind that is plugged in when the app starts while the role's own is not (or that takes its socket): it is taken for the missing one, and the Protokoll says so. The V1's two cameras are of two kinds.
- **A camera's new place goes three ways**: into `kit.json`, into what the next capture process is told, and into the Protokoll (`Supervisor._keep_the_camera`). `kit.json` got no new key: the kind is read out of the link and the title it keeps anyway.

## What a picture must be (`bridge.py`, `picture.py`, `backend.py`)

- **A 640 × 480 JPEG of a camera is sent byte for byte.** Another size or format is decoded, cut to 4:3, resized and encoded once at `CAPTURE_JPEG_QUALITY` (held to the recording's CRF by `test_capture_quality_follows_profile.py`). The two exceptions change no bit of the picture: `picture.plain` puts the standard's Huffman tables in where a webcam left them out, and takes an APP1 segment out, since a browser follows an EXIF orientation and the recorder does not.
- **Every picture is judged twice**: whole and of its size at the read and before it is sent; the ingest judges it again. What is refused, too old (`bridge.STALE_NS`) or missed is counted in the state's `dropped`.
- **A read thread reads, stamps and checks, nothing else.** The stamp is `capture_clock_ns()` right after the read; Media Foundation's own time is a line in the log. What costs time takes the newest item of a `Mailbox`.
- **Silent is 3 s without a good picture; before the first one 10 s AND two failed reads**, for every camera, the tower's verifier and probe included (`bridge.Verifier`): one read of a silent camera already waits 10 s. A tower that is not plugged in is waited for second by second; the back-off is for one that is there and does not work.
- **Only `win_camera` sets a property of a camera** (guard G10 scans this process too). `ROLE_OPEN_PARAMS` asks Media Foundation for nothing: 640 × 480 at 30 is what it chooses, and asking costs 12 s. `backend.open_source` is the seam for another reader (C4-10c).
- `gui/app`'s modules run from where they lie until C7-06. What this process needs of them is a class attribute, a method or an argument whose default is the WSL GUI's behaviour; their own tests stay unedited.
- `DARK_LUMA` waits for its bench (`native/bench/unmeasured.json`).

## Who gets pictures, and from whom

- **Both ends of a camera's connection prove that they know the tier's preamble, and it never crosses the wire** (`ingest_handshake.py`): the port is on 127.0.0.1, which every account reaches, and a tier that dies frees it at once, so the camera's side must know its listener as well. Before that, 32 random bytes leave. Never replace it by sending the preamble first.
- **The ingest** (`capture_ingest.py::NativeCameraIngest`) is the arm container's node on a listener of `net.listen_exclusive`; no error of one connection ends it, at most `STRANGERS_MAX` unproven connections wait, a proven one has no idle limit. A tier whose ingest does not start is ready all the same, without an `ingest_port` and with a German line. A tier without a preamble takes no pictures.
- **A preview** goes over an inherited pipe: the preview's number and a JPEG; the number alone is its end, since on the control channel it would overtake the last picture. A camera that fell silent ends with a black one: a browser keeps the last picture on the page. `camera_pictures.Pictures` shares one camera between pages, lets the oldest of `VIEWS_MAX` give way, tells the process one line when somebody begins to look and one when nobody does any more, and ends a view with its connection. No preview while the environment runs.
- **The sentences are this package's** (`edubotics_capture/texts_de.py`) and `camera_bridge`'s for the tower's probe; the station passes them on and holds no copy (`test_system_scene_profile.py`).
