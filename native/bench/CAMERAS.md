# Bench runbook: the native app's cameras (spec C, C4-10 and C4-10b)

No real camera has been opened by this code yet. What the tests prove, they prove on a simulated PC
(`native/tests/tools/fake_pc.py`) and on GitHub's Windows machine, which has no camera. These rows are what only real cameras,
cables and a school's laptop show. A row that fails names the assumption that falls.

**You need**: the V1's tower camera (Innomaker U20CAM-1080P) and wrist camera (U20CAM-720P), a second U20CAM-720P, a webcam of
another make, a USB hub with a power supply that can be pulled, the slow school laptop.

**Where to read**: „the page" is the System page. „The log" is `%LOCALAPPDATA%\EduBoticsStation\logs\capture-process.log`. It says
for each change of what is plugged in: every camera's name, socket, serial number, time of arrival and link (the VID and PID
stand in it); for each open: the seconds it took and the mode; for each running camera once a second: pictures a second, dropped
ones, brightness of 255, and by how many milliseconds our clock ran away from Media Foundation's since the first picture.

**Which rows must pass before a class records** stands in one place: `docs/KNOWN-ISSUES.md`, „The cameras of the native app".

## First: which cameras these are

| # | Do | What must come | Which assumption falls if not |
|---|---|---|---|
| B0 | Plug in the tower's camera, the wrist's and the second U20CAM-720P. Write down from the log the VID, PID and serial number of all three, and the time of arrival of EVERY camera there is, the one built into the laptop too | The two models differ in name or PID. Two 720P with one serial number: one of the two has none in the log. Every USB camera has a time (not 0) | the V1's two cameras are told apart by their model; Windows gives every camera with a cable a time. **Without one of a single camera no camera opens** (`cameras.UNTIMED`), and a built-in one cannot be unplugged: restart the PC („Neu starten"), look again, and write it down |
| B1 | „Kameras suchen" | each name with „(USB-Anschluss n, Hub m)", no camera LED goes on | the list opens nothing; the socket is the parent device's |

## Pictures

| # | Do | What must come | Which assumption falls if not |
|---|---|---|---|
| B2 | Show each camera; reload the page five times; close it. Write down the seconds of each open | the picture within 15 s, after a reload at once; the LED goes out within 2 s of closing. An open of more than 60 s: the bound `cameras.OPEN_HUNG_S` of 120 s is too small. More than 40 s: a trained model's start refuses a camera that is still opening too early, `cloud_schedule.FIRST_MESSAGE_S` of 80 s goes up | a browser ends its stream; an open takes less than half the bound |
| B3 | Pull the shown camera | black within 5 s, one line „Die Kamera-Vorschau wurde beendet: …" | OpenCV's reads fail at once after a pull |
| B4 | Tick „Turm-Kamera" with the tower camera | within 20 s „ein"; the line „Turm-Kamera-Prüfung: Windows liefert MJPG 1920×1080 …, Direktdurchleitung aktiv" | Media Foundation chooses 1080p MJPG by size and rate |
| B5 | The same with the wrist camera | „kein Bild mit 1920 × 1080 Bildpunkten", the box stays off | |
| B6 | Start the environment, both roles, 10 min | the page says nothing of a camera; both at 29 to 31 pictures a second, dropped under 1 in 1 000; „passthrough=True" for both. Write down the clocks' number at the start, at the end and the largest jump between two lines (HC-2): it moves less than 10 ms. **Damage:** in the robot tier's log the last line „pictures damaged inside, of those looked into" (one a second of each camera, so about 600 each); write both numbers down, once as the kit is, once with every device on one hub and the cable moved now and then. In the capture process's log no line „refuses a picture": a camera that counts restart markers in its own way would lose every one | the wrist runs 640×480 MJPG by itself; both fit on the bus; the two clocks run alike |
| B7 | Record 60 s, take the dataset's first picture of `gripper` | the camera's own sharpness; no line of blocks | the passthrough |
| B18 | A webcam without MJPG | „kein komprimiertes Bild"; write down its rate | |
| B19 | Make the room darker step by step until the tags at the mat's far edge are lost; write down the brightness in the log, and the one at which the pictures come slower than 29 a second: `python native/bench/vr_checks.py --manual S-CAM-9 --arm-serial …` asks for both. At the darkest that is still used write down the pictures a second too (a slow camera's longest pause; ours for a silence is 3 s). Then cover the wrist's lens for 5 s | the number sets `DARK_LUMA` (S-CAM-9). „zu wenig Licht" after 3 to 5 s, gone 3 to 5 s after | |

**After B6 has its numbers, a question for the owner:** „When a USB cable loses a piece of a picture, that picture is partly grey for a
thirtieth of a second. We can leave such pictures out; then the robot repeats the one before. Leave them out?" (The checker's advice: yes,
once B6 shows that the sound pictures of both cameras pass, 0 of 600. One picture in a thousand harms no training, one in twenty does.)

## Which camera is whose

| # | Do | What must come | Which assumption falls if not |
|---|---|---|---|
| B8 | In the lesson pull the wrist camera, put it back | „ausgefallen" within 5 s, back within 5 s of plugging in; the scene never stops | |
| B9 | Pull it and put it into another socket; then stop and start | after 2 s „steckt jetzt an einem anderen Anschluss"; the page shows it with the new socket; after the start it is there at once | the name and VID/PID stay |
| B10 | Pull both and put each into the other one's socket | both come back in THEIR roles (two models) | |
| B11 | Give both roles to the two U20CAM-720P. The answer says that they must be assigned after every replug. Swap their sockets. Then stop, assign again, start, look at both pictures | both roles „nicht mehr sicher", no picture in either; the page shows no camera for them; a start without assigning says so again. After assigning each role has the camera you gave it | the time of arrival changes with a replug (`DEVPKEY_Device_LastArrivalDate`) |
| B12 | Wiggle the tower's cable for 30 s, then the wrist's; then out and in again quickly, five times | never a picture of the wrong camera; at most one line of each kind; each role comes back by itself within 5 s of the last contact | the V1's two are two models |
| B17 | Both U20CAM-720P on a hub, pull the hub's power, give it back; then assign again, start, look | as B11 | |
| B21 | Restart Windows; update the camera's driver; log in as another account | the page shows the same cameras in the same roles each time, and the lesson has them | links are stable |
| B27 | Two U20CAM-720P in both roles, and write down their times of arrival from the log. Then swap them (a) while the PC is off by the ordinary „Herunterfahren", which is a hibernation (fast start), (b) by „Neu starten", (c) with the lid shut for 10 min. Each time write the times down again | the roles are asked for, and the times are new. If the pictures come in each other's roles, Windows kept a time over that state: two of one model are then never sold as a kit, and C4-10c does not help | Windows gives a camera a new time over each of the three; only (b) is likely, and none is proven |

## Other programs, Windows, and what breaks

| # | Do | What must come | Which assumption falls if not |
|---|---|---|---|
| B13 | Open Teams' camera first, then start | „von einem anderen Programm benutzt"; after Teams is closed the picture within 5 s | Windows answers an open with something other than access denied |
| B14 | Start first, then Teams | Teams gets none, or the lesson's camera goes on; write down which | exclusive use |
| B15 | Windows' switch „Desktop-Apps den Zugriff auf Ihre Kamera erlauben" off, then show a camera | the privacy sentence, also in the probe | `ActivateObject` answers `E_ACCESSDENIED` |
| B16 | Shut the lid for 1 min and for 30 min in a running lesson, a clock with seconds in front of the tower | both pictures back within 15 s, the same roles; the first recorded picture after it shows the time of after, not of before; one process number in the log, or one restart after a hang. Then, with the lid open, stop the camera process for 5 s (Ressourcenmonitor, „Prozess anhalten“): the same, and no second „open after“ in the log | the camera keeps its time of arrival over standby; a picture OpenCV or the driver kept is told by its own time (the clocks' number of B6 is what it is held against) |
| B22 | Two Windows accounts by fast user switching: the first one's lesson runs, the second shows a camera | „von einem anderen Programm benutzt" | |
| B23 | Windows 11 N without the Media Feature Pack | the sentence about it on every camera route, everything else works | |
| B24 | Kill `python-capture\python.exe` in a lesson | pictures again within 7 s, the arm does not move | |
| B25 | A virtual camera (OBS) installed | it is in the list or not; no other camera's place moves | |
| B26 | `EDUBOTICS_CAMERA_BACKEND=dshow` for the account, B1 and B6 | the same links, each role its camera | DirectShow's order by its own list |
