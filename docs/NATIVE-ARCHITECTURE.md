# The native app: who runs, who talks to whom, where things lie

For an engineer who has never seen it. The app drives the V1 on a Windows 11 PC, for a pupil without administrator rights, with no WSL, no
Docker and no ROS. The robot logic is the one of the earlier product: its server package (`physical_ai_tools/physical_ai_server`) runs
unchanged on a small stand-in for ROS. The page and the cloud are the same too.

This page is the map. The folders are in [`native/README.md`](../native/README.md), the invariants in `.claude/rules/native-*.md` (each
names the files it governs), what is proven and what is open in [`KNOWN-ISSUES.md`](KNOWN-ISSUES.md), and why a thing is as it is in spec C
([`docs/specs/2026-11-20-native-app-firmware/`](specs/2026-11-20-native-app-firmware/)). Where this page and the code disagree, the code
is right.

## The processes

```
 launcher           EduBotics.exe: starts the version current.txt names, and speaks where the app cannot
 └─ host            the window (WebView2) and nothing else of the robot
    └─ station      the page's web server on 127.0.0.1, owner of everything below
       ├─ capture   opens the cameras; lives as long as the app
       ├─ arm link  the USB line to the board       ┐ a pair: „Umgebung starten“ starts both,
       ├─ robot tier  today's server node           ┘ when one is gone the other is ended
       │   ├─ Daten sidecar      videos and thumbnails of the Daten tab
       │   ├─ Hugging Face worker    uploads
       │   ├─ download worker        one per download
       │   └─ edit worker            one per edit of a dataset
       └─ sandbox broker         starts with the tier
           └─ a pupil's Python or Java, in a Windows container without a network
 board (ESP32 on the V1)         its own firmware; stops the arm by itself after 1 s without a heartbeat
```

| Process | Starts as | What it must never do |
|---|---|---|
| host | `pythonw -X utf8 -I -m edubotics_host` | decide anything about the robot; end a station that may be saving a recording |
| station | `-m edubotics_station --control <n> --web <build>` | import the robot's stack: the System tab has to come up when that is broken |
| arm link | `-m edubotics_armlink --ipc-handle <n>` | serve a second client: it lives as long as its pipe |
| robot tier | `-m edubotics_robot --control <n> --arm-link <n>` | open a serial port or a camera |
| capture | `-m edubotics_capture --control <n> --pictures <n>` | write a picture anywhere but into its two ways out |
| sandbox broker | `-m edubotics_sandbox.broker --control <n> --runtime <dir>` | run a program without the container |

`<n>` is the number of an inherited handle. Every process is started by `edubotics_proc/spawn.py::spawn_child` (only a pupil's program needs
more, `edubotics_sandbox/win_spawn.py`): no console window, stdout and stderr read by the parent, secrets on stdin and never in the command
line or the environment. On Windows a child sits in its parent's kill-on-close job and dies with it. The one exception is the station: a
window that crashes leaves it, it saves what is being recorded and ends by itself, and the next window waits for that.

## What crosses between them

| From – to | Way | What |
|---|---|---|
| host – station | control channel (a pipe, one JSON line per event), first stdin line | `port`, `ready`, `shutdown`; the key that opens the page once |
| page – station | HTTP and WebSocket on `127.0.0.1:<port>`, session cookie | the page's files, `/api/system/…` |
| page – station – robot tier | `/rosbridge`, `/video/stream`, relayed | the rosbridge protocol as the page always spoke it, and MJPEG |
| page – station – sidecar | `/daten-api/`, relayed | datasets, videos |
| station – robot tier | control channel; the internal secret on stdin | `ready` with its ports, `arm_state`, `shutdown` |
| robot tier – arm link | a pipe made before both start | goals and motions down; readings, stops and the board's words up |
| arm link – board | USB serial, spec B's frames (`native/protocol`) | the same, and the heartbeat |
| capture – robot tier | TCP on 127.0.0.1, a preamble secret first | the pictures that are recorded |
| capture – station | control channel; a pipe for previews | which cameras there are, whether they work; the pictures of „Vorschau“ |
| robot tier – broker – program | two named pipes | a program's text, its commands to the robot, its output |
| page – cloud | HTTPS straight from the window | login, trainings, saved programs |
| robot tier – cloud | HTTPS | Hugging Face, and the pictures and joints of a cloud run |

Nothing listens on anything but 127.0.0.1. Cookies and other accounts of the PC know no ports, so three things guard each way together: the
session cookie with exact `Host` and `Origin`, the internal secret behind the front, and a look at whose process a port belongs to before
the secret is sent (`native-station-front.md`).

## A lesson, from the click to the end

1. **The app starts.** The host shows its window at once, takes the account's lock, starts the station and waits for `port` and `ready`. The
   station binds the account's own port (kept for good: the page's storage hangs on it), starts the capture process and looks once for the
   arms through a short-lived arm link.
2. **„Umgebung starten“.** The station takes the robot of this PC (one account at a time), prepares folders and environment, then starts arm
   link, robot tier, broker and, once the tier says `ready`, tells the capture process where to send its pictures. Nothing moves.
3. **„Roboter aktivieren“** is the first press that moves the arm.
4. **„Stoppen“, the X of the window, a logoff** end things in the reverse order. The tier finishes a running recording first; each budget lies
   inside the next one (`supervisor.py`, `test_stop_budget.py`). **The motors are not switched off by this today**: nobody holds the arm any
   more, and the board lets go of it by itself after some minutes. The page warns of that on every tab. C5-04 will lay it down.

| When this dies | then |
|---|---|
| the page or the browser | the lesson goes on; the host opens a new page |
| the robot tier or the arm link | both end and come back by themselves after 2 s; the arm stops. The third end in a row stops the environment, and the page says so |
| the capture process | it is started again for as long as the app runs; meanwhile the page says that the cameras are away |
| the sidecar | the tier starts it again |
| the broker | block programs go on; Python and Java say why they do not |
| the station | the host starts a new one; the robot's environment is gone with it |
| the host | the station saves, ends its children and itself |

`Supervisor` and `Host` are each two halves: a pure `Machine` that decides (no process, no clock) and a part that does it. The tests walk
every state of both machines. A new case goes into the machine and its walk, never into an `if` beside it.

**When the PC has more to do than it can** (pull request 271): what holds the arm goes first (arm link, tier), then what the pupil sees and
presses (window, station, capture), then everything else. The one order is in `spawn.py`.

## Where things lie

| Folder | Whose | What |
|---|---|---|
| `%LOCALAPPDATA%\EduBoticsStation\` | the Windows account's; the policy `DataRoot` can move it | `settings.json` (the port, `arm_trim`, `legacy_notice_ack`), `datasets\`, `hf\`, `run\`, `logs\` (a file for each process that said something), `c\` (a cache that goes with the tier) |
| `%LOCALAPPDATA%\EduBoticsStation\webview\` | the account's, never moved | the browser's profile: it holds the login |
| the kit root: `%ProgramData%\EduBoticsStation\kit\`, in an install for one account below its own folder | the robot's, one per PC | `kit.json` (cameras, tower), `owner.lock` (who has the robot), `calib\<account>\` (the arm check; written by its own account only) |
| `HKLM\SOFTWARE\Policies\EduBotics` | the school's IT; the app only reads it | `DataRoot`, `UpdateMode`, `LanMode` |
| the installed app: `%LOCALAPPDATA%\Programs\EduBotics Station\` or `C:\Program Files\EduBotics Station\` | the installer's, nobody else writes there | `EduBotics.exe`, `current.txt` (the version that starts), `app-<version>\`, two at the most |

A pupil's Hugging Face token is in no file: it lives in the memory of the tier and of its workers. A dataset on Windows is a pointer file and
a folder per version (`dataset-generations.md`). The earlier product's folders are looked at and never touched (`legacy_product.py`).

## Which old code runs here

`native/engine/edubotics_sources.py` is the list of files taken from the earlier product where they lie: the server package, the V1's driver
(as a library of functions: its ROS node class is never started), the camera modules, the code runner. `compat_ros` puts packages with ROS's
names on the import path, `edubotics_runtime` is what they are made of; both exist for the robot tier alone. So a change in the server package is a change
of the native app. The WSL product that schools use today is built from the branch `release/2.41` and not from here.

## Run it from a checkout

On macOS or Linux, with a C compiler, Node, and the `uv` version that `.github/scripts/uv-requirements.txt` names:

```bash
bash native/packaging/make_dev_venv.sh                                              # .venv-native: Python 3.13 and the locked packages
(cd physical_ai_tools/physical_ai_manager && npm ci --ignore-scripts)
.venv-native/bin/python native/tests/tools/lesson_rig.py /tmp/a-pc                  # pull request 271; builds the page, then the whole app
```

The last command starts the real station with all its children, a simulated V1 at the end of a real serial line and a made-up tower camera. It prints
`{"ready": {"origin": "http://127.0.0.1:…", "key": "…"}}`. Open `<origin>/__session?k=<key>&next=/` in a browser, once: the key is good for one
page. The account's folder is below `/tmp/a-pc`, its logs in `logs/`. Ctrl-D ends everything.

- What is not the real thing there: the arm, the camera, the cloud, and the sandbox, which needs Windows (the station says so and goes on
  without it). The window is your browser.
- The cloud's addresses lead nowhere, so by hand you get as far as the tab „System“: arms, cameras, start and stop. What lies behind the
  login is reached by the whole lessons, which answer for the cloud themselves (`native/tests/e2e/phase4.spec.mjs`, pull request 271).
- The station does not start by hand alone: it wants a control channel and a key from its parent.
- Tests: `.venv-native/bin/python -m pytest native/tests/test_<one>.py` (spec C), `cd robotis_ai_setup && python -m unittest discover -s tests -p
  'test_native_<one>.py'` (spec B). The Windows half runs on GitHub: `.github/workflows/native-proof.yml`, `native/ci/README.md`.
- **A venv belongs to one checkout.** Its `.pth` names the folders it starts the app from; copied beside another tree it still starts the first.

## Not built yet

Updates from inside the app (C7-02; a new installer over the old one works), an iPad as a second screen (C7-03), the way the arm is laid down at the end (C5-04), and the window
in a process of its own (C4-12c). Joined movements and running a model on the V1 are finished on branches and come next (pull requests 274, 275).
